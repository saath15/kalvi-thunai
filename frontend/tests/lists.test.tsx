import { describe, expect, it } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { chatReducer, initialChat, type ChatAction } from "../src/chat/reducer";
import { named } from "../src/i18n";
import { dataChanged } from "../src/lib/dataBus";
import { useLoad } from "../src/lib/hooks";

describe("what the voice adds while talking", () => {
  it("shows one chip with the item, and marks it removed after Undo", () => {
    let s = [
      { type: "data.added", item: { kind: "todo", id: 4, title: "Maths test", due: "2026-12-04", todo_kind: "exam" } },
      { type: "data.added", item: { kind: "other", id: 5, title: "x" } },
      { type: "data.changed", kinds: ["todos"] },
    ].reduce((acc, a) => chatReducer(acc, a as ChatAction), initialChat);
    expect(s.messages).toHaveLength(1);
    expect(s.messages[0]).toMatchObject({ kind: "added", undone: false, item: { id: 4, title: "Maths test", todo_kind: "exam" } });
    s = chatReducer(s, { type: "local.undone", id: s.messages[0].id });
    expect(s.messages[0]).toMatchObject({ undone: true });
  });

  it("lists refetch quietly when data changes, except the ones that must hold still", async () => {
    let n = 0;
    const live = renderHook(() => useLoad(async () => ++n, []));
    let m = 0;
    const still = renderHook(() => useLoad(async () => ++m, [], { live: false }));
    await waitFor(() => expect(live.result.current).toMatchObject({ state: "ok", data: 1 }));
    act(() => dataChanged());
    expect(live.result.current.state).toBe("ok"); // what is on screen stays while it refetches
    await waitFor(() => expect(live.result.current).toMatchObject({ data: 2 }));
    expect(still.result.current).toMatchObject({ state: "ok", data: 1 });
  });

  it("the study friend's chosen name is used, and the app keeps its own", () => {
    expect(named("Talk to Thunai in Kalvi Thunai", "Chitti")).toBe("Talk to Chitti in Kalvi Thunai");
    expect(named("கல்வித் துணை: துணை கேட்கிறது", "Chitti")).toBe("கல்வித் துணை: Chitti கேட்கிறது");
    expect(named("Talk to Thunai", "Thunai")).toBe("Talk to Thunai");
    expect(named("Talk to Thunai")).toBe("Talk to Thunai");
  });
});
