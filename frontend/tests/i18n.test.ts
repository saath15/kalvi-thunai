import { describe, expect, it } from "vitest";
import { displayOf, format, pickText, talkOf, TABLES, translate } from "../src/i18n";
import { en } from "../src/i18n/en";
import { TALK_LANGUAGES } from "../src/lib/languages";

const TA = /[஀-௿]/;
const vars = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

describe("string tables", () => {
  it("every key exists in all three tables, with the same placeholders", () => {
    const keys = Object.keys(en).sort();
    for (const d of ["en", "ta", "tanglish", "hi", "te", "ml", "kn"] as const) {
      expect(Object.keys(TABLES[d]).sort()).toEqual(keys);
      for (const k of keys) {
        const v = TABLES[d][k as keyof typeof en];
        expect(typeof v === "string" && v.length > 0, `${d} ${k}`).toBe(true);
        // A translation may say a count as {n} where English says "{ideas}" (a pluralised phrase).
        const allowed = new Set([...vars(en[k as keyof typeof en]), ...(vars(en[k as keyof typeof en]).includes("ideas") ? ["n"] : [])]);
        for (const x of vars(v)) expect(allowed.has(x), `${d} ${k} {${x}}`).toBe(true);
      }
    }
  });
  it("English and Tanglish strings are in Latin letters only; Tamil ones carry Tamil script", () => {
    for (const [k, v] of Object.entries(TABLES.en)) expect(TA.test(v), `en ${k}`).toBe(false);
    for (const [k, v] of Object.entries(TABLES.tanglish)) expect(TA.test(v), `tanglish ${k}`).toBe(false);
    // the four newer tables are written in their own script and never in Tamil (the Tamil switch label aside)
    const OWN = { hi: /[\u0900-\u097f]/, te: /[\u0c00-\u0c7f]/, ml: /[\u0d00-\u0d7f]/, kn: /[\u0c80-\u0cff]/ };
    for (const d of ["hi", "te", "ml", "kn"] as const) {
      for (const [k, v] of Object.entries(TABLES[d])) expect(TA.test(v), `${d} ${k}`).toBe(false);
      expect(Object.values(TABLES[d]).filter((v) => OWN[d].test(v)).length).toBeGreaterThan(Object.keys(en).length / 2);
    }
    expect(Object.values(TABLES.ta).filter((v) => TA.test(v)).length).toBeGreaterThan(Object.keys(en).length / 2);
  });
});

describe("display language", () => {
  it("follows the talk language", () => {
    expect(displayOf("tamil")).toBe("ta");
    expect(displayOf("tanglish")).toBe("tanglish");
    expect(displayOf(undefined)).toBe("tanglish");
    expect(["english", "hindi", "telugu", "malayalam", "kannada"].map((l) => displayOf(l))).toEqual(["en", "hi", "te", "ml", "kn"]);
    for (const l of ["hindi", "kannada"]) expect(talkOf(displayOf(l))).toBe(l);
    expect(talkOf("ta")).toBe("tamil");
    expect(talkOf("en")).toBe("english");
    expect(talkOf("tanglish")).toBe("tanglish");
  });
  it("seven talk languages, four of them with no book of their own", () => {
    expect(TALK_LANGUAGES.map((l) => l.id)).toEqual(["tanglish", "tamil", "english", "hindi", "telugu", "malayalam", "kannada"]);
    expect(TALK_LANGUAGES.filter((l) => l.talkOnly).map((l) => l.id)).toEqual(["hindi", "telugu", "malayalam", "kannada"]);
    for (const l of TALK_LANGUAGES) expect(TA.test(l.sub)).toBe(false);
  });
  it("fills placeholders and picks server text pairs", () => {
    expect(format("Hello{name}!", { name: " Kavya" })).toBe("Hello Kavya!");
    expect(translate("en", "home.level", { level: 2, n: 12, ideas: "12 ideas" })).toBe("Level 2 · 12 ideas explained");
    expect(pickText("en", "Motion", "இயக்கம்")).toBe("Motion");
    expect(pickText("tanglish", "Motion", "இயக்கம்")).toBe("Motion");
    expect(pickText("ta", "Motion", "இயக்கம்")).toBe("இயக்கம்");
    expect(pickText("ta", "Motion", "")).toBe("Motion");
  });
});
