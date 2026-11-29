import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { EvaluationGate } from "../src/components/Evaluation";
import { loadEvaluation } from "../src/lib/evaluation";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function show() {
  return render(
    <MemoryRouter>
      <EvaluationGate>
        <p>the app</p>
      </EvaluationGate>
    </MemoryRouter>,
  );
}

describe("evaluation prototype gate", () => {
  it("off: the app shows as usual, with no banner", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { enabled: false })));
    await loadEvaluation(true);
    show();
    await waitFor(() => expect(screen.getByText("the app")).toBeTruthy());
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("on: needs the 18+ tick before anything, then shows the app and the banner", async () => {
    let confirmed = false;
    const posts: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        posts.push(url);
        confirmed = true;
        return json(200, { ok: true });
      }
      return json(200, { enabled: true, adult_confirmed: confirmed, gate: "GATE TEXT 18+", banner: "BANNER TEXT" });
    }));
    await loadEvaluation(true);
    show();
    await waitFor(() => expect(screen.getByText("GATE TEXT 18+")).toBeTruthy());
    expect(screen.queryByText("the app")).toBeNull();
    const go = screen.getByRole("button", { name: "Continue" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("I am 18 or older"));
    fireEvent.click(go);
    await waitFor(() => expect(screen.getByText("the app")).toBeTruthy());
    expect(posts).toEqual(["/api/evaluation/adult"]);
    expect(screen.queryByRole("note")).toBeNull(); // no strip across the pages
  });
});
