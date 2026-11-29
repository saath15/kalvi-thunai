"""Generate the Hindi, Telugu, Malayalam and Kannada UI string tables from the English one, once.

    KT_GEMINI_ADULT_TEST=1 python scripts/gen_i18n.py [hi te ml kn]

The model translates frontend/src/i18n/en.ts key by key; the result is committed as data
(frontend/src/i18n/<code>.ts), never hand-typed. Re-running only translates keys a table is missing,
so new English keys can be added later without touching the lines already there. Every translation keeps
the {placeholders} of its English line, and a table is written only when it has exactly the English keys.
"""
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
os.environ["KT_NO_WARMUP"] = "1"
if os.environ.get("KT_GEMINI_ADULT_TEST") != "1":
    raise SystemExit("owner testing only: set KT_GEMINI_ADULT_TEST=1")
from app import provider  # noqa: E402
from app.book import llm  # noqa: E402

provider.use_gemini(True)
DIR = ROOT / "frontend" / "src" / "i18n"
LANGS = {"hi": ("Hindi", "Devanagari"), "te": ("Telugu", "Telugu"), "ml": ("Malayalam", "Malayalam"),
         "kn": ("Kannada", "Kannada")}
LINE = re.compile(r'^\s*"([\w.\-]+)":\s*("(?:[^"\\]|\\.)*"),?\s*$')
HOLE = re.compile(r"\{\w+\}")
BATCH = 40


def read_table(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = LINE.match(line)
        if m:
            out[m.group(1)] = json.loads(m.group(2))
    return out


def translate(english: dict[str, str], name: str, script: str) -> dict[str, str]:
    prompt = (
        f"Translate these user-interface strings of a study app for school students (Classes 6 to 10, Tamil Nadu) "
        f"from English into {name}, written in {script} script. Rules: keep every {{placeholder}} exactly as it is; "
        f"keep brand and subject names that students read in English (Thunai, Kalvi Thunai, Class numbers) where natural; "
        f"keep strings short, friendly, and in everyday spoken style, not formal; quotes around spoken examples stay as quotes. "
        f"Reply with ONE JSON object mapping each key to its translation, nothing else.\n\n"
        + json.dumps(english, ensure_ascii=False, indent=1))
    res = llm.complete([{"role": "user", "content": prompt}], json_mode=True, max_tokens=8000,
                       temperature=0.2, timeout=120.0, use_cache=False)
    obj = llm.parse_json(res.text)
    if not isinstance(obj, dict):
        raise SystemExit("the model did not return an object")
    return {k: v for k, v in obj.items() if isinstance(v, str) and v.strip()}


def write(code: str, en_keys: list[str], table: dict[str, str]) -> None:
    lines = [f"// {LANGS[code][0]} UI strings, generated from en.ts by scripts/gen_i18n.py (not hand-typed).",
             'import type { StringKey } from "./en";', "",
             f"export const {code}: Record<StringKey, string> = {{"]
    for k in en_keys:
        lines.append(f"  {json.dumps(k)}: {json.dumps(table[k], ensure_ascii=False)},")
    lines.append("};")
    (DIR / f"{code}.ts").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def lines_main(wanted: list[str]) -> int:
    """The explanation ladder's fixed lines (app/explain/ladder.py LINES) in the four newer languages."""
    from app.explain.ladder import LINES

    english = {k: v["english"] for k, v in LINES.items()}
    target = ROOT / "app" / "explain" / "lines_extra.json"
    data = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    for code in wanted:
        name, script = LANGS[{"hi": "hi", "te": "te", "ml": "ml", "kn": "kn"}[code]]
        have = data.get(NAME_OF[code], {})
        todo = {k: v for k, v in english.items() if k not in have}
        if todo:
            got = translate(todo, name, script)
            for k, v in got.items():
                if k in todo and sorted(HOLE.findall(v)) == sorted(HOLE.findall(todo[k])):
                    have[k] = v
        missing = [k for k in english if k not in have]
        print(f"{code}: lines {len(english) - len(missing)} of {len(english)}", "MISSING " + str(missing) if missing else "")
        if not missing:
            data[NAME_OF[code]] = have
    target.write_text(json.dumps(data, ensure_ascii=False, indent=1) + chr(10), encoding="utf-8", newline=chr(10))
    return 0


NAME_OF = {"hi": "hindi", "te": "telugu", "ml": "malayalam", "kn": "kannada"}


def clips_main(wanted: list[str]) -> int:
    """The opening clips' words (app/voice/clips_api.py LINES) in the four newer languages."""
    from app.voice.clips_api import LINES as CLIPS

    target = ROOT / "app" / "voice" / "clips_extra.json"
    data = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    for code in wanted:
        name, script = LANGS[code]
        english = {k: v["english"] for k, v in CLIPS.items()}
        got = translate(english, name, script)
        ok = {k: v for k, v in got.items() if k in english and sorted(HOLE.findall(v)) == sorted(HOLE.findall(english[k]))}
        print(f"{code}: clips {len(ok)} of {len(english)}")
        if len(ok) == len(english):
            data[NAME_OF[code]] = ok
    target.write_text(json.dumps(data, ensure_ascii=False, indent=1) + chr(10), encoding="utf-8", newline=chr(10))
    return 0


def phrases_main(wanted: list[str]) -> int:
    """data/phrases.json's fixed spoken lines in Tanglish, Hindi, Telugu, Malayalam and Kannada."""
    items = json.loads((ROOT / "data" / "phrases.json").read_text(encoding="utf-8"))
    items = items["phrases"] if isinstance(items, dict) else items
    english = {p["id"]: p["en"] for p in items if p.get("en")}
    target = ROOT / "data" / "phrases_extra.json"
    data = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    styles = {"tanglish": ("Tanglish, the way Chennai students talk: mostly Tamil words with English school words, "
                           "ALL in Latin letters, with 'nee' for you", "Latin")}
    for code, pair in LANGS.items():
        styles[NAME_OF[code]] = pair
    for talk, (name, script) in styles.items():
        if wanted and talk not in wanted:
            continue
        have = data.get(talk, {})
        todo = {k: v for k, v in english.items() if k not in have}
        keys = list(todo)
        for size in (20, 8, 3):  # a reply that is not valid JSON is asked again in smaller pieces
            keys = [k for k in english if k not in have]
            for i in range(0, len(keys), size):
                part = {k: todo[k] for k in keys[i:i + size]}
                try:
                    got = translate(part, name, script)
                except ValueError:
                    continue
                for k, v in got.items():
                    if k in part and sorted(HOLE.findall(v)) == sorted(HOLE.findall(part[k])):
                        have[k] = v
        missing = [k for k in english if k not in have]
        print(f"{talk}: phrases {len(english) - len(missing)} of {len(english)}", "MISSING " + str(missing) if missing else "")
        data[talk] = have
    target.write_text(json.dumps(data, ensure_ascii=False, indent=1) + chr(10), encoding="utf-8", newline=chr(10))
    return 0


def main() -> int:
    if "--phrases" in sys.argv:
        return phrases_main([a for a in sys.argv[1:] if not a.startswith("--")])
    if "--clips" in sys.argv:
        return clips_main([a for a in sys.argv[1:] if a in LANGS] or list(LANGS))
    if "--lines" in sys.argv:
        return lines_main([a for a in sys.argv[1:] if a in LANGS] or list(LANGS))
    english = read_table(DIR / "en.ts")
    keys = list(english)
    wanted = sys.argv[1:] or list(LANGS)
    for code in wanted:
        name, script = LANGS[code]
        path = DIR / f"{code}.ts"
        have = read_table(path) if path.exists() else {}
        todo = [k for k in keys if k not in have]
        for i in range(0, len(todo), BATCH):
            part = {k: english[k] for k in todo[i:i + BATCH]}
            got = translate(part, name, script)
            for k, v in got.items():
                if k in part and sorted(HOLE.findall(v)) == sorted(HOLE.findall(part[k])):
                    have[k] = v
            print(f"{code}: {len(got)} of {len(part)} translated")
        missing = [k for k in keys if k not in have]
        if missing:
            print(f"{code}: NOT written, missing {len(missing)} keys: {missing[:5]}")
            continue
        write(code, keys, have)
        print(f"{code}: wrote {len(keys)} keys")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
