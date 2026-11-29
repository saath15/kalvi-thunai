import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import SignIn from "../src/screens/SignIn";
import Signup from "../src/screens/Signup";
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
          <Route path="/signup" element={<Signup />} />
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

describe("forgot password", () => {
  it("a parent's PIN sets a new password and signs the student in", async () => {
    const calls: [string, RequestInit | undefined][] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      calls.push([url, init]);
      if (url === "/api/family/reset-password") return json(200, { ok: true });
      if (url === "/api/login") return json(200, { id: 2, display_name: "Placeholder", class: 9 });
      return base(url);
    }));
    renderAt("/signin");
    fireEvent.change(screen.getByLabelText("Your username"), { target: { value: "placeholder9" } });
    fireEvent.click(screen.getByRole("button", { name: /marandhucha|forgot/i }));
    fireEvent.change(screen.getByLabelText("Parent PIN (4 numbers)"), { target: { value: "4821" } });
    fireEvent.change(screen.getByLabelText(/new password|pudhu password/i), { target: { value: "fresh-pass-1" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(screen.getByText("home")).toBeTruthy());
    const reset = calls.find(([u]) => u === "/api/family/reset-password");
    expect(JSON.parse(String(reset?.[1]?.body))).toEqual({ username: "placeholder9", pin: "4821", credential_type: "password", secret: "fresh-pass-1" });
  });
});

describe("no microphone before sign-in", () => {
  it("sign in, forgot password, parent sign-in and sign-up are typing and tapping only", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => base(url)));
    renderAt("/signin");
    expect(screen.queryByRole("button", { name: /say it|mic|sollu/i })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /marandhucha|forgot/i }));
    expect(document.querySelector(".lucide-mic")).toBeNull();
    cleanup();
    renderAt("/signup");
    expect(document.querySelector(".lucide-mic")).toBeNull();
    fireEvent.change(screen.getByLabelText(/Un peru|Your name/), { target: { value: "Meena Test" } });
    expect((screen.getByLabelText("Username") as HTMLInputElement).value).toBe("meena"); // there at once
    fireEvent.click(screen.getByRole("button", { name: /create account|account create pannu/i }));
    await waitFor(() => expect(screen.getAllByText("Pick your class (6 to 10).").length).toBeGreaterThan(1));
  });
});
