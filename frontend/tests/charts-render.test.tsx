import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { GrowthLine, IdeasChart, MasteryDonut, WeekChart } from "../src/components/charts";

afterEach(cleanup);

const days = (mins: number[]) => mins.map((m, i) => ({ date: `2026-11-${23 + i}`, day: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][i], minutes: m, is_today: i === 6 }));

describe("charts with empty data", () => {
  it("show the friendly empty state, no marks and no numbers toggle", () => {
    const { container } = render(
      <MemoryRouter>
        <WeekChart c={{ week: days([0, 0, 0, 0, 0, 0, 0]), week_minutes_total: 0, last_week_minutes: 0, streak: 0 }} lang="tanglish" />
        <IdeasChart subjects={[]} lang="english" />
        <MasteryDonut m={{ strong: 0, getting_there: 0, needs_practice: 0 }} lang="english" />
        <GrowthLine weekly={[]} lang="english" />
      </MemoryRouter>,
    );
    expect(screen.getByText("Innum padikkala, first topic start pannalaama?")).toBeTruthy();
    expect(container.querySelectorAll("[data-chart-empty]").length).toBe(4);
    expect(container.querySelectorAll("rect, polyline, path[d^='M ']").length).toBe(0);
    expect(screen.queryByRole("button", { name: "Show as numbers" })).toBeNull();
    expect(container.querySelector("[style]")).toBeNull();
  });
});

describe("charts with data", () => {
  it("draw the week with the sentence as aria-label and a numbers table", () => {
    const { container } = render(
      <MemoryRouter>
        <WeekChart c={{ week: days([5, 0, 10, 0, 0, 0, 10]), week_minutes_total: 25, last_week_minutes: 15, streak: 2 }} lang="tanglish" />
      </MemoryRouter>,
    );
    const sentence = "Indha vaaram 25 nimisham padicha, pona vaaratha vida 10 adhigam!";
    expect(screen.getByRole("img", { name: sentence })).toBeTruthy();
    expect(container.querySelectorAll("rect").length).toBe(7);
    expect(screen.getByText("Today")).toBeTruthy();
    expect(screen.getByTitle("2 days in a row").textContent).toMatch(/^2 day streak/);
    fireEvent.click(screen.getByRole("button", { name: "Show as numbers" }));
    expect(screen.getByRole("button", { name: "Show as chart" }).getAttribute("aria-pressed")).toBe("true");
    expect(container.querySelector("table")).toBeTruthy();
    expect(screen.getByTitle("Sun (today)")).toBeTruthy();
    expect(container.querySelectorAll("tbody td").length).toBe(7);
  });
  it("donut slices link to Revise for their bucket", () => {
    const { container } = render(
      <MemoryRouter>
        <MasteryDonut m={{ strong: 3, getting_there: 1, needs_practice: 2 }} lang="english" />
      </MemoryRouter>,
    );
    const hrefs = [...container.querySelectorAll("svg a")].map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(["/app/revise?bucket=strong", "/app/revise?bucket=getting_there", "/app/revise?bucket=needs_practice"]);
    expect(screen.getByText("6")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Shall we revise them?" }).getAttribute("href")).toBe("/app/revise?bucket=needs_practice");
    expect(screen.getByRole("group", { name: "3 ideas strong, 1 getting there, 2 need practice. Shall we revise them?" })).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Need practice: 2 ideas. Revise them" }).length).toBe(2); // slice and legend row
  });
  it("says 1 idea, not 1 ideas, in the donut", () => {
    render(
      <MemoryRouter>
        <MasteryDonut m={{ strong: 0, getting_there: 1, needs_practice: 0 }} lang="tanglish" />
      </MemoryRouter>,
    );
    expect(screen.getByText("idea")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Getting there: 1 idea. Revise them" }).length).toBe(2);
    expect(screen.getByRole("link", { name: "Revise pannalaama?" }).getAttribute("href")).toBe("/app/revise?bucket=getting_there");
  });
});
