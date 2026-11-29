import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LaunchGate, resetLaunch, SPLASH_MIN_MS } from "../src/screens/Splash";

describe("launch splash", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    resetLaunch();
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("shows the splash for at least the minimum time even when the session is already known", () => {
    render(<LaunchGate loading={false}><p>the app</p></LaunchGate>);
    expect(screen.getByRole("status", { name: /starting/i })).toBeTruthy();
    expect(screen.getByText("Kalvi Thunai")).toBeTruthy();
    expect(screen.getByText("Your study friend that listens")).toBeTruthy();
    act(() => { vi.advanceTimersByTime(SPLASH_MIN_MS - 50); });
    expect(screen.queryByText("the app")).toBeNull();
    act(() => { vi.advanceTimersByTime(100); });
    expect(screen.getByText("the app")).toBeTruthy();
  });

  it("keeps waiting while the session loads, then goes on", () => {
    const view = render(<LaunchGate loading><p>the app</p></LaunchGate>);
    act(() => { vi.advanceTimersByTime(SPLASH_MIN_MS * 3); });
    expect(screen.queryByText("the app")).toBeNull();
    view.rerender(<LaunchGate loading={false}><p>the app</p></LaunchGate>);
    expect(screen.getByText("the app")).toBeTruthy();
  });

  it("does not come back during the same page load", () => {
    const first = render(<LaunchGate loading={false}><p>the app</p></LaunchGate>);
    act(() => { vi.advanceTimersByTime(SPLASH_MIN_MS + 10); });
    first.unmount();
    render(<LaunchGate loading={false}><p>the app</p></LaunchGate>);
    expect(screen.getByText("the app")).toBeTruthy();  // in-app navigation or a remount: no second splash
  });
});
