// Ask a doubt: type or speak a doubt and get the answer card from POST /api/explain, with
// "Simpler please" and "Save to notes" (the same conversation as Talk, so a doubt asked here is
// still there in Talk). Quick chips ask about real topics of the student's own class book.
import { CircleHelp } from "lucide-react";
import { useSuggestions } from "@/app/Shell";
import { ChatPanel } from "@/chat/ChatPanel";
import { useChat } from "@/chat/ChatProvider";
import { useSession } from "@/state/session";

export function DoubtPage() {
  const { me } = useSession();
  const { ask, state } = useChat();
  const topics = useSuggestions();
  return (
    <>
      <div className="flex shrink-0 items-start gap-3">
        <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-primary-container text-on-primary-container" aria-hidden>
          <CircleHelp className="size-6" />
        </span>
        <div className="min-w-0">
          <h1 className="text-2xl font-bold">Ask a doubt</h1>
          <p className="m-0 mt-0.5 text-sm text-ink-2">
            Type it or tap the mic. Answers come from {me ? `your Class ${me.class} book` : "your book"}, with the page, and you can ask for it simpler.
          </p>
        </div>
      </div>
      {topics.length > 0 && state.messages.length === 0 && (
        <div className="flex shrink-0 flex-wrap gap-2" aria-label="Ask about a topic">
          {topics.map((t) => (
            <button key={t.id} type="button" onClick={() => void ask(`Explain ${t.title_en}`)} className="min-h-10 max-w-full truncate rounded-full border border-outline-variant bg-white px-3.5 text-[14px] font-semibold hover:bg-surface-low">
              Explain {t.title_en}
            </button>
          ))}
        </div>
      )}
      <ChatPanel className="h-[min(680px,calc(100dvh-250px))] min-h-[380px]" floatingDock />
    </>
  );
}
