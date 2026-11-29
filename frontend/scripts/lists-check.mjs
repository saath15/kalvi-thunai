// The student's lists by tap in a real browser: a to-do, a test date and a note are created, edited,
// removed and brought back with Undo; the study friend's name set in Settings shows on Talk.
//   KT_URL=http://127.0.0.1:PORT node scripts/lists-check.mjs      (fresh data dir; test values only)
import { chromium } from "playwright-core";

const BASE = process.env.KT_URL || "http://127.0.0.1:8791";
let bad = 0;
const note = (ok, text) => {
  console.log((ok ? "ok   " : "FAIL ") + text);
  if (!ok) bad += 1;
};
const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await (await browser.newContext({ viewport: { width: 1366, height: 860 } })).newPage();
await page.goto(`${BASE}/profiles`);
const status = await page.evaluate(async () => {
  const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
  await post("/api/evaluation/adult", { confirm: true });
  return (await post("/api/profiles", { display_name: "Kavya", class: 9, medium: "english", talk_language: "english", username: "lists" + (Date.now() % 100000), credential_type: "password", secret: "lists-pass-99", parent_consent: true })).status;
});
if (status !== 201) throw new Error(`sign-up failed with ${status}`);
const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
const seen = (text) => page.getByText(text, { exact: true }).first().waitFor({ timeout: 8000 }).then(() => true, () => false);
const gone = (text) => page.getByText(text, { exact: true }).first().waitFor({ state: "detached", timeout: 8000 }).then(() => true, () => false);

await page.goto(`${BASE}/app/todos`);
await page.getByRole("textbox", { name: "New to-do" }).fill("Science homework");
await page.getByRole("combobox", { name: "Subject" }).first().selectOption("science");
await page.getByRole("button", { name: "Add", exact: true }).click();
note(await seen("Science homework"), "to-do: added");
await page.getByRole("button", { name: "Edit" }).first().click();
const edit = page.getByRole("form", { name: "Edit to-do" });
await edit.getByRole("textbox", { name: "Title" }).fill("Science record work");
await edit.getByRole("combobox", { name: "Subject" }).selectOption("maths");
await edit.getByRole("textbox", { name: "Title" }).press("Enter");
note((await seen("Science record work")) && (await page.getByText(/Homework · Maths/).first().isVisible()), "to-do: title and subject edited");
await page.getByRole("button", { name: "Mark done" }).first().click();
note(await page.getByRole("button", { name: "Mark not done" }).first().waitFor({ timeout: 8000 }).then(() => true, () => false), "to-do: marked done");
await page.getByRole("button", { name: "Mark not done" }).first().click();
await page.getByRole("button", { name: "Mark done" }).first().waitFor();
await page.getByRole("button", { name: "Delete" }).first().click();
note(await seen("Nothing for today."), "to-do: deleted");
await page.getByRole("button", { name: "Undo" }).click();
note(await seen("Science record work"), "to-do: Undo brings it back");

await page.goto(`${BASE}/app/coach`);
const add = page.getByRole("form", { name: "Add a test date" });
await add.getByRole("textbox", { name: "Test name" }).fill("Unit test one");
await add.getByLabel("Test date").fill(day(5));
await add.getByRole("button", { name: "Add test" }).click();
note((await seen("Unit test one")) && (await page.getByText(/in [45] days/).first().waitFor({ timeout: 8000 }).then(() => true, () => false)), "test date: added, and the next test shows it at once");
await page.getByRole("button", { name: "Edit" }).first().click();
await page.getByRole("form", { name: "Edit to-do" }).getByLabel("Due date").fill(day(9));
await page.getByRole("form", { name: "Edit to-do" }).getByRole("button", { name: "Save" }).click();
note(await page.getByText(/in [89] days/).first().waitFor({ timeout: 8000 }).then(() => true, () => false), "test date: moved");
await page.getByRole("button", { name: "Delete" }).first().click();
note(await page.getByText("No test dates in the next two months.").waitFor({ timeout: 8000 }).then(() => true, () => false), "test date: removed");

await page.goto(`${BASE}/app/notes`);
await page.getByRole("textbox", { name: "Note title" }).fill("Pressure");
await page.getByRole("textbox", { name: "New note text" }).fill("Force on one unit of area.");
await page.getByRole("button", { name: "Add note" }).click();
note(await seen("Force on one unit of area."), "note: written");
await page.getByRole("button", { name: "Edit" }).first().click();
await page.getByRole("textbox", { name: "Note text", exact: true }).fill("Force divided by area.");
await page.getByRole("button", { name: "Save" }).click();
note(await seen("Force divided by area."), "note: edited");
await page.getByRole("button", { name: "Delete" }).first().click();
note(await gone("Force divided by area."), "note: deleted");
await page.getByRole("button", { name: "Undo" }).last().click();
note(await seen("Force divided by area."), "note: Undo brings it back");

await page.goto(`${BASE}/app/settings`);
await page.getByRole("textbox", { name: "Study friend's name" }).fill("Chitti");
await page.getByRole("button", { name: "Save changes" }).click();
note(await page.getByText("Saved", { exact: true }).waitFor({ timeout: 8000 }).then(() => true, () => false), "name: saved in Settings");
await page.goto(`${BASE}/app/talk`);
note(await page.locator("header b").getByText("Chitti").waitFor({ timeout: 8000 }).then(() => true, () => false), "name: the Talk page is titled with it");
note((await page.getByRole("region", { name: "Conversation with Chitti" }).count()) === 1, "name: the conversation is with it");

await browser.close();
console.log(bad ? `FAIL: ${bad}` : "PASS: Lists");
process.exit(bad ? 1 : 0);
