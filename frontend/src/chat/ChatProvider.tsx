// Holds the conversation for the whole signed-in app (it survives route changes) and turns typed
// questions into answer cards through POST /api/explain.
import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef, type ReactNode } from "react";
import { ApiError, request } from "@/lib/api";
import { toast } from "sonner";
import { dataChanged } from "@/lib/dataBus";
import { pagesApi } from "@/lib/pages";
import { fallbackCard, parseCard, type AnswerCard } from "@/lib/card";
import { describeError } from "@/lib/api";
import { useVoiceState } from "@/state/voice";
import { chatReducer, initialChat, type ChatState } from "./reducer";

interface ChatValue {
  state: ChatState;
  ask(text: string): Promise<void>;
  simpler(cardMsgId: string): Promise<void>;
  undo(addedMsgId: string): Promise<void>;
  clear(): void;
}

const ChatContext = createContext<ChatValue | null>(null);

export function useChat(): ChatValue {
  const v = useContext(ChatContext);
  if (!v) throw new Error("useChat outside ChatProvider");
  return v;
}

type Raw = Record<string, unknown> & { card?: unknown; refusal?: unknown; sentences?: unknown; citations?: unknown };

/** One explanation: a refusal, a valid card (one retry if the card is malformed), or a
 *  plain-text card built from the spoken sentences. Exported for tests. */
export async function cardFromExplain(question: string, fetchRaw: () => Promise<unknown>) {
  const first = (await fetchRaw()) as Raw;
  if (first && typeof first.refusal === "string" && first.refusal) return { card: null, refusal: first.refusal };
  if (first?.card == null) return { card: withPages(fallbackCard(question, first?.sentences ?? first), first), refusal: null };
  const p = parseCard(first);
  if (p.ok) return { card: p.card, refusal: null };
  // A malformed card: one retry, then the plain-text fallback.
  const again = (await fetchRaw()) as Raw;
  const p2 = parseCard(again);
  return { card: p2.ok ? p2.card : withPages(fallbackCard(question, again?.sentences ?? again), again), refusal: null };
}

/** Book page chips for a fallback card, from the explanation's citations. */
function withPages(card: AnswerCard, raw: Raw | null | undefined): AnswerCard {
  const cites = Array.isArray(raw?.citations) ? (raw!.citations as { page?: unknown }[]) : [];
  const pages = [...new Set(cites.map((c) => c?.page).filter((p): p is number => typeof p === "number" && p >= 1))].slice(0, 4);
  return pages.length ? { ...card, sources: pages.map((page) => ({ kind: "book" as const, page })) } : card;
}

export function ChatProvider({ children }: { children: ReactNode }) {
  const voice = useVoiceState();
  const [state, dispatch] = useReducer(chatReducer, initialChat);
  const askSeq = useRef(0);

  useEffect(() => {
    if (!voice.onMessage) return;
    return voice.onMessage((m) => {
      if (typeof m.type === "string") dispatch(m);
    });
  }, [voice.onMessage]); // eslint-disable-line react-hooks/exhaustive-deps

  const ask = useCallback(async (text: string) => {
    const q = text.trim();
    if (!q) return;
    const id = `ask${++askSeq.current}`;
    dispatch({ type: "local.ask", text: q, id });
    try {
      const r = await cardFromExplain(q, () => request<unknown>("/api/explain", { method: "POST", body: { question: q } }));
      dispatch({ type: "local.card", id, card: r.card, refusal: r.refusal });
    } catch (err) {
      dispatch({ type: "local.cardError", id, error: describeError(err).en });
    }
  }, []);

  const simpler = useCallback(async (id: string) => {
    const msg = state.messages.find((m) => m.id === id);
    const question = msg && msg.role === "thunai" && msg.kind === "card" ? msg.question : "";
    dispatch({ type: "local.cardPending", id });
    try {
      // A voice card has no ladder yet: ask the explain API about its title (that starts one).
      const fromVoice = !!(msg && msg.role === "thunai" && msg.kind === "card" && msg.fromVoice);
      const r = await cardFromExplain(question, () =>
        fromVoice ? request<unknown>("/api/explain", { method: "POST", body: { question } }) : request<unknown>("/api/explain/simpler", { method: "POST", body: {} }),
      );
      dispatch({ type: "local.card", id, card: r.card, refusal: r.refusal });
    } catch (err) {
      dispatch({ type: "local.cardError", id, error: describeError(err).en });
    }
  }, [state.messages]);

  // Undo takes back what the voice just added.
  const undo = useCallback(async (id: string) => {
    const msg = state.messages.find((m) => m.id === id);
    if (!msg || msg.role !== "thunai" || msg.kind !== "added" || msg.undone) return;
    try {
      await (msg.item.kind === "todo" ? pagesApi.deleteTodo(msg.item.id) : pagesApi.deleteNote(msg.item.id));
    } catch (err) {
      if (!(err instanceof ApiError && err.kind === "not_found")) return void toast.error(describeError(err).en);
    }
    dispatch({ type: "local.undone", id });
    dataChanged();
  }, [state.messages]);

  const value = useMemo<ChatValue>(() => ({ state, ask, simpler, undo, clear: () => dispatch({ type: "local.clear" }) }), [state, ask, simpler, undo]);
  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
}
