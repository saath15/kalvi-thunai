import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import SignIn from "../src/screens/SignIn";
import { SessionProvider } from "../src/state/session";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** What the session provider asks for on start. */
function base(url: string): Response {
  if (url === "/api/features") return json(200, { status: "ok", keys: {}, demo_mode: false });
  return json(200, { authenticated: false });
}

function renderAt(path: string) {
  return render(
    <SessionProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/signin" element={<SignIn />} />
          <Route path="/profiles" element={<p>picker</p>} />
          <Route path="/app/home" element={<p>home</p>} />
        </Routes>
      </MemoryRouter>
    </SessionProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("sign in on a new device", () => {
  it("a student signs in with their username and lands at home", async () => {
    const calls: [string, RequestInit | undefined][] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      calls.push([url, init]);
      if (url === "/api/login") return json(200, { id: 2, display_name: "Placeholder", class: 9 });
      return base(url);
    }));
    renderAt("/signin");
    fireEvent.change(screen.getByLabelText("Your username"), { target: { value: "placeholder9" } });
    fireEvent.change(screen.getByLabelText("Password or PIN"), { target: { value: "pass-word-1" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => expect(screen.getByText("home")).toBeTruthy());
    const login = calls.find(([u]) => u === "/api/login");
    expect(JSON.parse(String(login?.[1]?.body))).toEqual({ username: "placeholder9", secret: "pass-word-1" });
  });

  it("a parent signs in with a child's username and the PIN, then sees the picker", async () => {
    const calls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      calls.push(url);
      if (url === "/api/family/parent-login") return json(200, { ok: true, expires_in: 600, profile_count: 2 });
      return base(url);
    }));
    renderAt("/signin?as=parent");
    fireEvent.change(screen.getByLabelText("One of your children's usernames"), { target: { value: "placeholder9" } });
    fireEvent.change(screen.getByLabelText("Parent PIN (4 numbers)"), { target: { value: "12a34" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => expect(screen.getByText("picker")).toBeTruthy());
    expect(calls).toContain("/api/family/parent-login");
  });

  it("an unknown name and a wrong secret get the same message", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) =>
      url === "/api/login" ? json(401, { error: "wrong_secret", message: "x", attempts_left: 4 }) : base(url)));
    renderAt("/signin");
    fireEvent.change(screen.getByLabelText("Your username"), { target: { value: "nobody" } });
    fireEvent.change(screen.getByLabelText("Password or PIN"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => expect(screen.getByText("That username or password is not right.")).toBeTruthy());
  });
});
