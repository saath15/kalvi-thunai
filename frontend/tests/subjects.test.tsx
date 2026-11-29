import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { firstStart, latestRecent, type SubjectProgress } from "../src/lib/subjects";

vi.mock("@/state/voice", () => ({ useVoiceState: () => ({}) }));
const { SubjectsCard } = await import("../src/components/SubjectsCard");

afterEach(cleanup);

const unit = (unit_no: number, title: string, last_opened: number | null = null, topic_id: string | null = `t${unit_no}`) => ({ unit_no, title, page: unit_no * 10, topic_id, progress: 0.2, last_opened });
const subject = (id: string, recent: ReturnType<typeof unit>[], start: ReturnType<typeof unit>[] = [], available = true): SubjectProgress => ({
  subject: id, available, class: 8, units_total: 10, units_touched: recent.length, recent, start_here: recent.length ? [] : start,
});

describe("Continue and the subject cards share one source", () => {
  const data = [
    subject("science", [unit(3, "Fluids", 300), unit(1, "Measurement", 100)]),
    subject("maths", [unit(2, "Algebra", 500)]),
    subject("social", [], [unit(1, "History begins")]),
    subject("english", [], [], false),
  ];
  it("Continue is the newest recent unit across subjects", () => {
    expect(latestRecent(data)).toEqual({ subject: "maths", unit: data[1].recent[0] });
  });
  it("the same unit is the first Continue row on that subject's card", () => {
    const cont = latestRecent(data)!;
    render(<MemoryRouter><SubjectsCard subs={{ state: "ok", data: { subjects: data } }} /></MemoryRouter>);
    const card = document.querySelector(`[data-subject="${cont.subject}"]`) as HTMLElement;
    const first = within(card).getAllByRole("button")[0];
    expect(first.textContent).toContain(`${cont.unit.unit_no}. ${cont.unit.title}`);
    expect(first.textContent).toContain("Talk again");
  });
  it("the start prompt shows only when no subject has a recent unit", () => {
    const fresh = [subject("science", [], [unit(1, "Measurement"), unit(2, "Motion")]), subject("maths", [], [], false)];
    expect(latestRecent(fresh)).toBeNull();
    expect(firstStart(fresh)).toEqual({ subject: "science", unit: fresh[0].start_here[0] });
    expect(firstStart(data)).toEqual({ subject: "social", unit: data[2].start_here[0] });
    expect(latestRecent([])).toBeNull();
    expect(latestRecent(null)).toBeNull();
  });
});

describe("subject tiles", () => {
  it("a subject without a book is a real action, never a stub", () => {
    render(<MemoryRouter><SubjectsCard subs={{ state: "ok", data: { subjects: [subject("science", [unit(1, "Measurement", 5)]), subject("tamil", [], [], false)] } }} /></MemoryRouter>);
    const tile = screen.getByRole("link", { name: "Ask Thunai about Tamil" });
    expect(tile.getAttribute("href")).toBe("/app/doubt?subject=tamil");
    expect(document.body.textContent).not.toMatch(/\bsoon\b|coming soon|not yet|not available yet|to be added/i);
  });
  it("a subject whose units arrive becomes a full card", () => {
    render(<MemoryRouter><SubjectsCard subs={{ state: "ok", data: { subjects: [subject("tamil", [], [unit(1, "Iyal 1")])] } }} /></MemoryRouter>);
    expect(document.querySelector('[data-subject="tamil"]')?.getAttribute("data-available")).toBe("true");
    expect(screen.getByRole("button", { name: /1\. Iyal 1.*Explore/ })).toBeTruthy();
  });
  it("all five subjects with a book are small tiles: one line each, the tile continues its unit", () => {
    const long = "History 1: Evolution of Humans and Society - Prehistoric Period";
    const five = ["science", "maths", "social", "english", "tamil"].map((id, i) => subject(id, [unit(1, id === "social" ? long : `${id} one`, i + 1), unit(2, `${id} two`, i)]));
    render(<MemoryRouter><SubjectsCard subs={{ state: "ok", data: { subjects: five } }} /></MemoryRouter>);
    const cards = [...document.querySelectorAll('[data-subject][data-available="true"]')];
    expect(cards.length).toBe(5);
    for (const c of cards) expect(c.querySelectorAll("[data-unit]").length).toBe(1);
    const social = document.querySelector('[data-subject="social"] [data-unit]')!;
    expect(social.getAttribute("aria-label")).toBe(`Social Science: Last asked 1. ${long}`);
    expect(social.querySelector(".truncate")).toBeTruthy();
    expect(screen.queryByText(/two$/)).toBeNull();
  });
  it("three or more subjects with a book show one unit each", () => {
    const many = ["science", "maths", "social"].map((id, i) => subject(id, [unit(1, `${id} one`, i + 1), unit(2, `${id} two`, i)]));
    render(<MemoryRouter><SubjectsCard subs={{ state: "ok", data: { subjects: many } }} /></MemoryRouter>);
    expect(screen.queryByText(/two$/)).toBeNull();
    expect(screen.getAllByRole("button").length).toBe(3);
  });
});
