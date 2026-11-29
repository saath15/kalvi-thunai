"""Spoken onboarding answers -> typed fields, by LLM function calling.

Owner rule: the LLM routes speech into typed fields. There are no regexes or phrase lists here
for reading speech. Each step has one function with a typed parameter schema; the model must
answer with {"function": <name>, "arguments": {...}} (or the shared `unclear` function), and the
arguments are then validated against the step's pydantic type. The shared client in
app/book/llm.py has no native tools parameter, so the function list is given in the system
prompt and JSON mode enforces the call shape; the result is checked like a tool call would be.

Passwords and PINs are typed only: steps named password, pin, parent_pin (or anything holding a
secret) are refused before any model sees them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, Literal, Protocol

from pydantic import BaseModel, Field, ValidationError, field_validator

from . import usernames

REFUSED_STEPS = {"password", "pin", "parent_pin", "secret", "credential", "current_secret"}


class _Name(BaseModel):
    value: str = Field(min_length=1, max_length=40)

    @field_validator("value", mode="before")
    @classmethod
    def _flat(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v


class _Class(BaseModel):
    value: int = Field(ge=6, le=10)


class _School(BaseModel):
    value: str = Field(min_length=1, max_length=120)

    @field_validator("value", mode="before")
    @classmethod
    def _flat(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v


class _Board(BaseModel):
    value: Literal["TN_STATE_BOARD", "CBSE", "OTHER"]


class _Medium(BaseModel):
    value: Literal["tamil", "english"]


class _Talk(BaseModel):
    value: Literal["tamil", "tanglish", "english", "hindi", "telugu", "malayalam", "kannada"]


class _YesNo(BaseModel):
    value: bool


class _Username(BaseModel):
    value: str

    @field_validator("value")
    @classmethod
    def _valid(cls, v: str) -> str:
        v = usernames.normalise(v)
        if not usernames.is_valid(v):
            raise ValueError("not a valid username")
        return v


@dataclass(frozen=True)
class Step:
    function: str
    model: type[BaseModel]
    value_schema: dict
    description: str


STEPS: dict[str, Step] = {
    "name": Step("set_name", _Name, {"type": "string", "maxLength": 40},
                 "The student's name as they want to be called. Keep the script they used "
                 "(Tamil script stays Tamil script). Drop filler like 'my name is'."),
    "class": Step("set_class", _Class, {"type": "integer", "minimum": 6, "maximum": 10},
                  "The school class (standard) the student is in now, 6 to 10. Tamil number "
                  "words and ordinals count (for example ஒன்பதாம் வகுப்பு is 9)."),
    "school": Step("set_school", _School, {"type": "string", "maxLength": 120},
                   "The school's name, as said, tidied (proper capitalisation)."),
    "board": Step("set_board", _Board,
                  {"type": "string", "enum": ["TN_STATE_BOARD", "CBSE", "OTHER"]},
                  "Which board. Tamil Nadu state board / samacheer kalvi / state syllabus is "
                  "TN_STATE_BOARD. CBSE / central board is CBSE. Anything else is OTHER."),
    "medium": Step("set_medium", _Medium, {"type": "string", "enum": ["tamil", "english"]},
                   "The language the student's textbooks and classes are in."),
    "talk_language": Step("set_talk_language", _Talk,
                          {"type": "string", "enum": ["tamil", "tanglish", "english", "hindi", "telugu",
                                                      "malayalam", "kannada"]},
                          "How the student wants to talk with the app: pure Tamil, Tanglish "
                          "(Tamil mixed with English), English, Hindi, Telugu, Malayalam or Kannada."),
    "yes_no": Step("answer_yes_no", _YesNo, {"type": "boolean"},
                   "Whether the student agreed (true) or disagreed / wants to change (false) "
                   "after the app read their answer back to them."),
    "username": Step("choose_username", _Username,
                     {"type": "string", "pattern": usernames.USERNAME_RE.pattern},
                     "The username the student picked. If context.options lists suggestions and "
                     "the student picks one (by saying it, or 'the first one', 'second'), return "
                     "that option exactly. If they spell their own, return it in lowercase Latin "
                     "letters and digits."),
}


class LLMClient(Protocol):
    def available(self) -> bool: ...
    def complete_json(self, messages: list[dict]) -> str: ...


class SharedLLM:
    """The shared client (Sarvam first, Gemini fallback, disk cache)."""

    def available(self) -> bool:
        from ..book import llm
        return bool(llm.providers())

    def complete_json(self, messages: list[dict]) -> str:
        from ..book import llm
        return llm.complete(messages, json_mode=True, max_tokens=300, temperature=0.0,
                            timeout=20.0).text


def get_llm_client() -> LLMClient:
    """FastAPI dependency; tests swap it with app.dependency_overrides."""
    return SharedLLM()


def _functions(step: Step) -> list[dict]:
    return [
        {
            "name": step.function,
            "description": step.description,
            "parameters": {
                "type": "object",
                "properties": {
                    "value": step.value_schema,
                    "readback_ta": {"type": "string",
                                    "description": "One short, warm Tamil sentence that reads the "
                                                   "value back and asks if it is right."},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
                "required": ["value", "readback_ta", "confidence"],
            },
        },
        {
            "name": "unclear",
            "description": "Use when the answer does not give this field (silence, noise, an "
                           "unrelated reply, or a value outside the allowed range).",
            "parameters": {
                "type": "object",
                "properties": {"readback_ta": {"type": "string",
                                               "description": "One short Tamil sentence asking "
                                                              "again, kindly."}},
                "required": ["readback_ta"],
            },
        },
    ]


def messages_for(step_name: str, transcript: str, context: dict) -> list[dict]:
    step = STEPS[step_name]
    system = (
        "You fill one field of a Tamil Nadu school student's sign-up from what they SAID "
        "(speech-to-text, may be Tamil, English or Tanglish, may have recognition errors). "
        "Call exactly one of these functions and reply with JSON only, shaped "
        '{"function": "<name>", "arguments": {...}} matching its parameters:\n'
        + json.dumps(_functions(step), ensure_ascii=False)
        + "\nNever invent a value that was not said. Never ask for passwords or PINs."
    )
    user = json.dumps({"field": step_name, "transcript": transcript,
                       "context": context}, ensure_ascii=False)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


_RETRY_TA = "மன்னிக்கவும், சரியாகப் புரியவில்லை. மீண்டும் ஒருமுறை சொல்லுங்கள்."


def interpret(step_name: str, reply_text: str, parse_json: Callable[[str], Any]) -> dict:
    """Check the model's function call against the step's typed schema."""
    step = STEPS[step_name]
    try:
        call = parse_json(reply_text)
    except (json.JSONDecodeError, ValueError):
        call = None
    if not isinstance(call, dict):
        return {"value": None, "readback_ta": _RETRY_TA, "confidence": 0.0, "needs_retry": True}
    args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
    readback = args.get("readback_ta") if isinstance(args.get("readback_ta"), str) else ""
    readback = readback.strip()[:300] or _RETRY_TA
    if call.get("function") != step.function:
        return {"value": None, "readback_ta": readback, "confidence": 0.0, "needs_retry": True}
    try:
        value = step.model.model_validate({"value": args.get("value")}).value
    except ValidationError:
        return {"value": None, "readback_ta": _RETRY_TA, "confidence": 0.0, "needs_retry": True}
    try:
        confidence = min(1.0, max(0.0, float(args.get("confidence", 0.5))))
    except (TypeError, ValueError):
        confidence = 0.5
    return {"value": value, "readback_ta": readback, "confidence": confidence,
            "needs_retry": False}


def is_refused(step: str) -> bool:
    s = step.strip().lower()
    return s in REFUSED_STEPS or "password" in s or "pin" in s.split("_")

