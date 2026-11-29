import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ExercisePractice, type PracticeQuestion } from "../src/components/ExercisePractice";
import { bodyFor, dots, initialPractice, matchSpoken, mergeIdeas, practiceReducer, type CheckResult, type PracticeAction, type PracticeState } from "../src/lib/exercise";
import { PlaceholderVoiceProvider } from "../src/state/voice";

const Q = { unit_no: 1, part_no: 1, q_no: 1 };
afterEach(cleanup);
const run = (a: PracticeAction[], s: PracticeState = initialPractice) => a.reduce(practiceReducer, s);
const res = (over: Partial<CheckResult>): CheckResult => ({
  verdict: "wrong", kind: "judged", celebrate_line: "", kind_line: "", why: "", hint: "", explanation: "", retry: false,
  teach_back_prompt: "", figure: [], page: 2, language: "tanglish", ...over,
});
const WRONG1 = res({ kind_line: "Paravaillai, kitta vandhutta!", hint: "British kadaila yosi.", retry: true });
const WRONG2 = res({ kind_line: "Serndhu paakalaam.", why: "Book solludhu.", explanation: "England-la foot use pannuvaanga.", teach_back_prompt: "Ippo nee sollu." });
const RIGHT = res({ verdict: "right", celebrate_line: "Semma! Correct-aa sonna.", why: "FPS is British." });

describe("exercise practice state", () => {
  it("selects an option and sends its letter on the first try", () => {
    const s = run([{ type: "select", index: 1 }, { type: "submit" }]);
    expect(s.phase).toBe("checking");
    expect(bodyFor(s, Q)).toEqual({ ...Q, answer: "b", try_no: 1, asked_help: false });
  });

  it("does not submit with nothing chosen", () => {
    expect(run([{ type: "submit" }]).phase).toBe("answering");
  });

  it("right: celebrates and locks the answer", () => {
    const s = run([{ type: "select", index: 2 }, { type: "submit" }, { type: "result", result: RIGHT }]);
    expect(s.phase).toBe("right");
    expect(run([{ type: "select", index: 0 }], s).selected).toBe(2);
  });

  it("wrong: a hint and a retry, then the explanation and teach-back on try 2", () => {
    let s = run([{ type: "select", index: 0 }, { type: "submit" }, { type: "result", result: WRONG1 }]);
    expect(s.phase).toBe("wrong");
    expect(s.tryNo).toBe(2);
    expect(s.tried).toEqual([0]);
    expect(s.hintShown).toBe(false);
    expect(run([{ type: "select", index: 2 }], s).selected).toBe(0); // locked until Try again
    s = run([{ type: "hint" }], s);
    expect(s.hintShown).toBe(true);
    expect(s.phase).toBe("wrong"); // the hint was already here: no new request
    s = run([{ type: "try_again" }], s);
    expect(s.phase).toBe("retry");
    expect(s.selected).toBeNull();
    s = run([{ type: "select", index: 3 }, { type: "submit" }], s);
    expect(bodyFor(s, Q)).toEqual({ ...Q, answer: "d", try_no: 2, asked_help: false });
    s = run([{ type: "result", result: WRONG2 }, { type: "teach_back", text: "foot pound second" }], s);
    expect(s.phase).toBe("explained");
    expect(s.tried).toEqual([0, 3]);
    expect(s.teachBack).toBe("foot pound second");
  });

  it("help: a hint first, then the explanation", () => {
    let s = run([{ type: "help" }]);
    expect(bodyFor(s, Q)).toEqual({ ...Q, answer: "", try_no: 1, asked_help: true });
    s = run([{ type: "result", result: res({ verdict: "unsure", kind: "help", hint: "Page 2 paaru.", retry: true }) }], s);
    expect(s.phase).toBe("retry");
    expect(s.askedHelp).toBe(true);
    const again = run([{ type: "help" }], s);
    expect(bodyFor(again, Q)).toEqual({ ...Q, answer: "", try_no: 2, asked_help: true });
    // answering after the hint still says help was asked
    const answered = run([{ type: "select", index: 2 }, { type: "submit" }], s);
    expect(bodyFor(answered, Q)).toMatchObject({ answer: "c", asked_help: true, try_no: 1 });
    expect(run([{ type: "result", result: res({ verdict: "unsure", kind: "help", explanation: "x", teach_back_prompt: "y" }) }], again).phase).toBe("explained");
  });

  it("tapping only highlights; changing the choice is fine; nothing submits by itself", () => {
    const s = run([{ type: "select", index: 0 }, { type: "select", index: 2 }]);
    expect(s.phase).toBe("answering");
    expect(s.selected).toBe(2);
  });

  it("Explain asks for the explanation at once; Hint with nothing yet asks for a hint", () => {
    const e = run([{ type: "explain" }]);
    expect(bodyFor(e, Q)).toEqual({ ...Q, answer: "", try_no: 2, asked_help: true });
    const h = run([{ type: "hint" }]);
    expect(bodyFor(h, Q)).toEqual({ ...Q, answer: "", try_no: 1, asked_help: true });
    const failed = run([{ type: "failed", message: "x" }], h);
    expect(failed.phase).toBe("answering");
  });

  it("no basis in the book: no verdict, just how to think", () => {
    const s = run([{ type: "type", text: "steradian" }, { type: "submit" }, { type: "result", result: res({ verdict: "unsure", explanation: "Yosikkalaam." }) }]);
    expect(s.phase).toBe("unsure");
  });

  it("a failed call goes back to answering with a message", () => {
    const s = run([{ type: "select", index: 1 }, { type: "submit" }, { type: "failed", message: "offline" }]);
    expect(s.phase).toBe("answering");
    expect(s.error).toBe("offline");
    expect(s.selected).toBe(1);
  });

  it("understands spoken choices", () => {
    const o = ["CGS", "MKS", "FPS", "SI"];
    expect(matchSpoken("b", o)).toEqual({ kind: "option", index: 1 });
    expect(matchSpoken("option C", o)).toEqual({ kind: "option", index: 2 });
    expect(matchSpoken("second one", o)).toEqual({ kind: "option", index: 1 });
    expect(matchSpoken("moonu", o)).toEqual({ kind: "option", index: 2 });
    expect(matchSpoken("I think FPS", o)).toEqual({ kind: "option", index: 2 });
    expect(matchSpoken("enakku theriyala", o)).toEqual({ kind: "help" });
    expect(matchSpoken("hmm", o)).toBeNull();
    expect(matchSpoken("check", o)).toEqual({ kind: "check" });
  });

  it("dots and today's ideas", () => {
    expect(dots(4, 1, { 0: "right", 2: "tried" })).toEqual(["right", "current", "tried", "todo"]);
    const a = { topic_id: "t", idea_id: "i1", text: "x", status: "missing" as const };
    expect(mergeIdeas([a], [{ ...a, status: "covered" }])).toEqual([{ ...a, status: "covered" }]);
  });
});

const PQ: PracticeQuestion = { ...Q, part_title: "Choose the best answer.", kind: "mcq", question: "Which system is British?", options: ["CGS", "MKS", "FPS", "SI"], page: 9 };

describe("exercise practice card", () => {
  it("option cards are tappable; wrong -> hint -> retry -> explanation -> teach-back", async () => {
    const replies = [WRONG1, WRONG2];
    const check = vi.fn(async () => replies.shift()!);
    const outcome = vi.fn();
    render(
      <PlaceholderVoiceProvider>
        <ExercisePractice q={PQ} index={0} count={6} outcomes={{}} onOutcome={outcome} onJump={() => {}} onIdeas={() => {}} onDoubt={() => {}} check={check} />
      </PlaceholderVoiceProvider>,
    );
    expect(screen.getByTestId("q-of").textContent).toBe("Question 1 of 6");
    expect(screen.queryByText(/timer|score/i)).toBeNull();
    const a = screen.getByRole("radio", { name: /CGS/ });
    fireEvent.click(a);
    expect(a.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(screen.getByRole("radio", { name: /MKS/ }));
    expect(a.getAttribute("aria-checked")).toBe("false"); // a tap only highlights, and can change
    fireEvent.click(a);
    expect(check).not.toHaveBeenCalled();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /Check answer/ })));
    await screen.findByText("Paravaillai, kitta vandhutta!");
    expect(check).toHaveBeenLastCalledWith({ ...Q, answer: "a", try_no: 1, asked_help: false });
    expect(screen.queryByText("British kadaila yosi.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Hint$/ }));
    expect(screen.getByText("British kadaila yosi.")).toBeTruthy();
    expect(check).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: /Try again/ }));
    expect(screen.getByText("tried")).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: /SI/ }));
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /Check answer/ })));
    await screen.findByText("England-la foot use pannuvaanga.");
    expect(check).toHaveBeenLastCalledWith({ ...Q, answer: "d", try_no: 2, asked_help: false });
    expect(screen.getByText("Ippo nee sollu.")).toBeTruthy();
    await waitFor(() => expect(outcome).toHaveBeenCalledWith(0, "tried"));
  });

  it("right shows the celebration and the reason", async () => {
    const check = vi.fn(async () => RIGHT);
    render(
      <PlaceholderVoiceProvider>
        <ExercisePractice q={PQ} index={2} count={6} outcomes={{ 0: "right" }} onOutcome={() => {}} onJump={() => {}} onIdeas={() => {}} onDoubt={() => {}} check={check} />
      </PlaceholderVoiceProvider>,
    );
    fireEvent.click(screen.getByRole("radio", { name: /FPS/ }));
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /Check answer/ })));
    await screen.findByText("Semma! Correct-aa sonna.");
    expect(screen.getByRole("button", { name: /Next/ })).toBeTruthy();
    expect(screen.getByText(/FPS is British/)).toBeTruthy();
    expect(screen.getByRole("button", { name: /Question 1, done/ })).toBeTruthy();
  });

  it("I don't know asks for a hint without an answer", async () => {
    const check = vi.fn(async () => res({ verdict: "unsure", kind: "help", kind_line: "Sari, oru hint.", hint: "Page 2 paaru.", retry: true }));
    render(
      <PlaceholderVoiceProvider>
        <ExercisePractice q={PQ} index={0} count={1} outcomes={{}} onOutcome={() => {}} onJump={() => {}} onIdeas={() => {}} onDoubt={() => {}} check={check} />
      </PlaceholderVoiceProvider>,
    );
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /I don't know/ })));
    await screen.findByText("Page 2 paaru.");
    expect(check).toHaveBeenCalledWith({ ...Q, answer: "", try_no: 1, asked_help: true });
  });
});
