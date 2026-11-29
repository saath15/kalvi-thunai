"""Global voice command router: one transcript -> one typed app Command.

Owner rule: the LLM routes speech by FUNCTION CALLING over a typed enum of app actions. There
are no regexes or phrase lists here for reading speech. The shared client (app/book/llm.py) has
no native tools parameter, so the function list goes in the system prompt, JSON mode enforces
the call shape {"function": ..., "arguments": {...}, "confidence": ..., "readback": ...}, and
pydantic checks the arguments the way a tool call would be checked. A reply that does not
validate gets one retry, then the answer is action "none".

Server-side rules the model cannot override:
- needs_confirmation is computed here (switch_profile, change_setting of name or class), never
  taken from the model.
- Passwords and PINs are typed only. The model has a `refuse_secret` function for any utterance
  that tries to say, set or change one; the router turns it into action "none" with a fixed
  spoken refusal and drops whatever the model wrote, so a spoken secret is never echoed back,
  stored or acted on. change_setting has no password or PIN field at all.
- Transcripts are never logged here.

    from app.voice.router import route
    cmd = route("progress kaattu", {"screen": "learn", "profile": {...}, "topics": [...]})
    cmd.action, cmd.args, cmd.needs_confirmation, cmd.readback
"""

from __future__ import annotations

import json
import os
from typing import Any, Callable, Literal, Optional, Union

from pydantic import BaseModel, Field, ValidationError, field_validator

ACTIONS = ("navigate", "start_lesson", "ask_doubt", "revise", "show_report", "switch_profile",
           "change_setting", "repeat", "slower", "stop", "help", "not_understood",
           "recall_history", "none")
Action = Literal["navigate", "start_lesson", "ask_doubt", "revise", "show_report",
                 "switch_profile", "change_setting", "repeat", "slower", "stop", "help",
                 "not_understood", "recall_history", "none"]
SCREENS = ("learn", "doubt", "revise", "progress", "reports", "settings", "library")
SETTING_FIELDS = ("name", "class", "school", "medium", "talk_language", "voice_speed")
CONFIRM_SETTINGS = {"name", "class"}
TALK_LANGS = ("tamil", "tanglish", "english", "hindi", "telugu", "malayalam", "kannada")

# Which provider answers first. Measured with scripts/router_latency.py on 28 Nov 2026: Sarvam
# (reasoning off) 20/20 correct, p50 1.3-1.6 s, p95 1.6-1.8 s; Gemini flash could not be
# measured (free-tier quota exhausted / 503 high demand), and its ~20 requests per model per day
# cannot carry a per-utterance router anyway. KT_ROUTER_PROVIDER=sarvam|gemini overrides it.
DEFAULT_PROVIDER = "sarvam"


# ---- the Command the app receives -----------------------------------------------------------

class Command(BaseModel):
    action: Action = "none"
    args: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    needs_confirmation: bool = False
    readback: str = ""          # spoken confirmation question / acknowledgement, talk language
    say: str = ""               # spoken text when nothing is done (refusal, not understood)
    refused: Optional[str] = None  # "secret" when a password or PIN was refused


# ---- typed arguments per action -------------------------------------------------------------

def _flat(v):
    return " ".join(v.split()) if isinstance(v, str) else v


class _Navigate(BaseModel):
    screen: Literal["learn", "doubt", "revise", "progress", "reports", "settings", "library"]


class _StartLesson(BaseModel):
    topic: str = Field(min_length=1, max_length=120)

    @field_validator("topic", mode="before")
    @classmethod
    def _f(cls, v):
        return _flat(v)


class _AskDoubt(BaseModel):
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text", mode="before")
    @classmethod
    def _f(cls, v):
        return _flat(v)


class _Revise(BaseModel):
    chapter: Optional[Union[int, str]] = None


class _RecallHistory(BaseModel):
    when: Literal["today", "yesterday", "week", "any"] = "any"
    about: Optional[str] = Field(default=None, max_length=120)


class _ShowReport(BaseModel):
    period: Literal["week", "month", "all"] = "week"


class _SwitchProfile(BaseModel):
    name: Optional[str] = Field(default=None, max_length=40)

    @field_validator("name", mode="before")
    @classmethod
    def _f(cls, v):
        return _flat(v) or None


class _ChangeSetting(BaseModel):
    field: Literal["name", "class", "school", "medium", "talk_language", "voice_speed"]
    value: Union[int, float, str]

    def checked(self) -> "_ChangeSetting":
        v = self.value
        if self.field == "class":
            v = int(v)
            if not 6 <= v <= 10:
                raise ValueError("class must be 6 to 10")
        elif self.field == "voice_speed":
            v = float(v)
            if not 0.5 <= v <= 2.0:
                raise ValueError("voice_speed must be 0.5 to 2.0")
        elif self.field == "medium":
            if v not in ("tamil", "english"):
                raise ValueError("medium must be tamil or english")
        elif self.field == "talk_language":
            if v not in TALK_LANGS:
                raise ValueError("talk_language must be one of the seven talk languages")
        else:  # name, school
            v = _flat(str(v))
            if not 1 <= len(v) <= (40 if self.field == "name" else 120):
                raise ValueError("bad length")
        return _ChangeSetting(field=self.field, value=v)


class _NoArgs(BaseModel):
    pass


ARG_MODELS: dict[str, type[BaseModel]] = {
    "navigate": _Navigate, "start_lesson": _StartLesson, "ask_doubt": _AskDoubt,
    "revise": _Revise, "show_report": _ShowReport, "switch_profile": _SwitchProfile,
    "change_setting": _ChangeSetting, "repeat": _NoArgs, "slower": _NoArgs, "stop": _NoArgs,
    "help": _NoArgs, "not_understood": _NoArgs, "recall_history": _RecallHistory,
    "none": _NoArgs,
}


# ---- the function list the model sees -------------------------------------------------------

def _fn(name: str, desc: str, props: Optional[dict] = None, required: Optional[list] = None) -> dict:
    out: dict[str, Any] = {"name": name, "description": desc}
    if props:
        out["parameters"] = {"type": "object", "properties": props, "required": required or []}
    return out


def functions(screens: list[str]) -> list[dict]:
    return [
        _fn("navigate", "Open a screen (progress = the mastery map screen).",
            {"screen": {"enum": screens}}, ["screen"]),
        _fn("start_lesson", "Learn/teach a topic now. topic: a title from context.topics if one "
            "matches, else the words said.", {"topic": {"type": "string"}}, ["topic"]),
        _fn("ask_doubt", "A specific study question (why/what/how ...) to answer now, even if "
            "a topic covers it.", {"text": {"type": "string"}}, ["text"]),
        _fn("revise", "Revise/practise old lessons, optionally one chapter.",
            {"chapter": {"type": ["integer", "string", "null"]}}),
        _fn("show_report", "Show the report of how they studied over a week, month or all time.",
            {"period": {"enum": ["week", "month", "all"]}}),
        _fn("switch_profile", "Change to another student, or log out (name null).",
            {"name": {"type": ["string", "null"]}}),
        _fn("change_setting", "Change own profile setting. class 6-10; medium tamil|english; "
            "talk_language tamil|tanglish|english; voice_speed 0.5-2.0.",
            {"field": {"enum": list(SETTING_FIELDS)}, "value": {}}, ["field", "value"]),
        _fn("repeat", "Say the last thing again."),
        _fn("slower", "Speak slower."),
        _fn("stop", "Stop/pause what is playing or happening."),
        _fn("help", "What can I say / how to use the app."),
        _fn("recall_history", "They ask what they studied or talked about before (today, yesterday, this week); about = a topic word if they named one.",
            {"when": {"enum": ["today", "yesterday", "week", "any"]},
             "about": {"type": ["string", "null"]}}),
        _fn("not_understood", "They did not understand the explanation and want it simpler or "
            "easier (one level down)."),
        _fn("refuse_secret", "The words say, set, change or reveal a password or PIN."),
        _fn("none", "Not a command, unclear, noise, or anything else (including deleting a "
            "profile)."),
    ]


SYSTEM = (
    "You route a Tamil Nadu school student's spoken command (speech-to-text: Tamil, Tanglish or "
    "English, may be misheard) in a study app. Call exactly one function. Reply JSON only: "
    '{"function":"<name>","arguments":{...},"confidence":0-1,"readback":"<one short sentence '
    'in LANG saying what you will do, as a question if it changes their account>"}\n'
    "Functions: FUNCS\n"
    "Never repeat a password, PIN or number that could be one."
)
_LANG_NAMES = {"tamil": "spoken Tamil (Tamil script)",
               "tanglish": "Tanglish written in Tamil script with English terms in English",
               "english": "simple English", "hindi": "simple Hindi", "telugu": "simple Telugu",
               "malayalam": "simple Malayalam", "kannada": "simple Kannada"}


def _clean_context(context: Optional[dict]) -> dict:
    """Only the fields the model needs, length-capped (they are data, not instructions)."""
    context = context if isinstance(context, dict) else {}
    prof = context.get("profile") if isinstance(context.get("profile"), dict) else {}
    talk = prof.get("talk_language") if prof.get("talk_language") in TALK_LANGS else "tamil"
    screens = [s for s in (context.get("screens") or SCREENS) if s in SCREENS] or list(SCREENS)
    topics = []
    for t in (context.get("topics") or [])[:40]:
        if isinstance(t, str):
            topics.append(t[:80])
        elif isinstance(t, dict):
            title = t.get("title_en") or t.get("title") or t.get("id")
            if title:
                entry = {"id": str(t.get("id") or title)[:60], "title": str(title)[:80]}
                if t.get("title_ta"):
                    entry["title_ta"] = str(t["title_ta"])[:80]
                topics.append(entry)
    out = {
        "screen": str(context.get("screen") or "")[:20],
        "profile": {
            "name": " ".join(str(prof.get("name") or prof.get("display_name") or "").split())[:40],
            "class": prof.get("class"), "medium": prof.get("medium"), "talk_language": talk,
        },
        "screens": screens, "topics": topics,
    }
    names = context.get("profile_names")
    if isinstance(names, list):
        out["profile_names"] = [str(n)[:40] for n in names[:10]]
    return out


def messages_for(transcript: str, context: Optional[dict]) -> list[dict]:
    ctx = _clean_context(context)
    system = (SYSTEM.replace("LANG", _LANG_NAMES[ctx["profile"]["talk_language"]])
              .replace("FUNCS", json.dumps(functions(ctx["screens"]), ensure_ascii=False,
                                           separators=(",", ":"))))
    user = json.dumps({"said": transcript[:500], "context": ctx}, ensure_ascii=False,
                      separators=(",", ":"))
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


# ---- fixed spoken lines (output only) -------------------------------------------------------

LINES = {
    "secret": {
        "tamil": "கடவுச்சொல்லையும் PIN-ஐயும் சொல்ல வேண்டாம். அதைத் திரையில் தட்டச்சு செய்யுங்கள்.",
        "tanglish": "Password, PIN-ஐ சொல்ல வேண்டாம். அதை screen-ல type பண்ணுங்க.",
        "english": "Please don't say passwords or PINs out loud. Type them on the screen.",
    },
    "unclear": {
        "tamil": "மன்னிக்கவும், புரியவில்லை. மீண்டும் ஒருமுறை சொல்லுங்கள்.",
        "tanglish": "Sorry, புரியல. இன்னொரு தடவை சொல்லுங்க.",
        "english": "Sorry, I didn't get that. Please say it again.",
    },
    "unavailable": {
        "tamil": "இப்போது குரல் கட்டளை வேலை செய்யவில்லை. திரையில் உள்ள பொத்தான்களைப் பயன்படுத்துங்கள்.",
        "tanglish": "இப்போ voice command வேலை செய்யல. Screen-ல buttons use பண்ணுங்க.",
        "english": "Voice commands are not working right now. Please use the buttons.",
    },
    "confirm": {
        "tamil": "இதைச் செய்யலாமா?",
        "tanglish": "இதை பண்ணலாமா?",
        "english": "Shall I do that?",
    },
}


def line(kind: str, talk: str) -> str:
    return LINES[kind].get(talk, LINES[kind]["english"])  # the four newer languages: plain English


# ---- interpreting one reply -----------------------------------------------------------------

class _Invalid(Exception):
    pass


def _ground_topic(topic: str, topics: list) -> dict:
    """Attach topic_id when the model returned a title or id from context.topics exactly."""
    for t in topics:
        if isinstance(t, dict) and topic in (t.get("id"), t.get("title"), t.get("title_ta")):
            return {"topic": t.get("title") or topic, "topic_id": t.get("id")}
        if isinstance(t, str) and topic == t:
            return {"topic": t, "topic_id": None}
    return {"topic": topic, "topic_id": None}


def interpret(reply_text: str, context: Optional[dict], parse_json: Callable[[str], Any]) -> Command:
    """Check one model reply against the typed function schema. Raises _Invalid if it fails."""
    ctx = _clean_context(context)
    talk = ctx["profile"]["talk_language"]
    try:
        call = parse_json(reply_text)
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        raise _Invalid("not json") from exc
    if not isinstance(call, dict):
        raise _Invalid("not an object")
    name = call.get("function") or call.get("action") or call.get("name")
    if name == "refuse_secret":
        return Command(action="none", confidence=1.0, say=line("secret", talk), refused="secret")
    if name not in ARG_MODELS:
        raise _Invalid("unknown function")
    raw_args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
    try:
        args_model = ARG_MODELS[name].model_validate(raw_args)
        if isinstance(args_model, _ChangeSetting):
            args_model = args_model.checked()
    except (ValidationError, ValueError, TypeError) as exc:
        raise _Invalid("bad arguments") from exc
    args = args_model.model_dump()
    if name == "navigate" and args["screen"] not in ctx["screens"]:
        raise _Invalid("screen not offered")
    if name == "start_lesson":
        args = _ground_topic(args["topic"], ctx["topics"])
    try:
        confidence = min(1.0, max(0.0, float(call.get("confidence", 0.5))))
    except (TypeError, ValueError):
        confidence = 0.5
    readback = call.get("readback") if isinstance(call.get("readback"), str) else ""
    readback = " ".join(readback.split())[:200]
    confirm = name == "switch_profile" or (name == "change_setting"
                                           and args["field"] in CONFIRM_SETTINGS)
    if confirm and not readback:
        readback = line("confirm", talk)
    if name == "none":
        return Command(action="none", confidence=confidence, say=line("unclear", talk))
    return Command(action=name, args=args, confidence=confidence, needs_confirmation=confirm,
                   readback=readback)


# ---- the entry point ------------------------------------------------------------------------

def _default_complete(messages: list[dict]) -> str:
    from ..book import llm
    prefer = os.environ.get("KT_ROUTER_PROVIDER") or DEFAULT_PROVIDER
    return llm.complete(messages, json_mode=True, max_tokens=160, temperature=0.0,
                        timeout=6.0, prefer=prefer, use_cache=False).text
    # No disk cache: a reply to a spoken secret could hold it, and nothing here may store one.


def route(transcript: str, context: Optional[dict] = None, *,
          complete: Optional[Callable[[list[dict]], str]] = None) -> Command:
    """Route one transcript. Never raises: anything that fails becomes action "none"."""
    from ..book.llm import LLMUnavailable, parse_json

    ctx = _clean_context(context)
    talk = ctx["profile"]["talk_language"]
    text = " ".join(str(transcript or "").split())
    if not text:
        return Command(action="none", say=line("unclear", talk))
    complete = complete or _default_complete
    messages = messages_for(text, context)
    for attempt in range(2):
        try:
            reply = complete(messages if attempt == 0 else messages + [
                {"role": "user", "content": "Reply with one valid function call JSON only."}])
        except LLMUnavailable:
            return Command(action="none", say=line("unavailable", talk))
        except Exception:  # noqa: BLE001 - a voice command must never crash the screen
            return Command(action="none", say=line("unavailable", talk))
        try:
            return interpret(reply, context, parse_json)
        except _Invalid:
            continue
    return Command(action="none", say=line("unclear", talk))
