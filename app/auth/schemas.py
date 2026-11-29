"""Request bodies. Secrets are SecretStr so a repr or traceback shows '**********'.

Length and format rules for secrets are checked in code (rules.py) with fixed messages, never by
pydantic constraints, so no error text can carry the value.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

Medium = Literal["tamil", "english"]
TalkLanguage = Literal["tamil", "tanglish", "english", "hindi", "telugu", "malayalam", "kannada"]
CredentialType = Literal["pin", "password"]

_AVATAR = r"^[a-z0-9_-]{1,32}$"


def _strip_name(v):
    if isinstance(v, str):
        v = " ".join(v.split())  # also removes newlines, which matter in prompt context
    return v


class _Body(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


def talk_for_medium(medium: str) -> str:
    """How the study friend talks until the student picks something else."""
    return "tamil" if medium == "tamil" else "english"


class SignUp(_Body):
    display_name: str = Field(min_length=1, max_length=40)
    class_: int = Field(alias="class", ge=6, le=10)
    # sign-up asks only name, class, username, password and consent: the rest has a default here
    # and is changed later in Settings
    school: str = Field(default="", max_length=120)
    board: str = Field(default="TN_STATE_BOARD", max_length=40)
    medium: Medium = "english"
    talk_language: Optional[TalkLanguage] = None  # unset: from the book medium (talk_for_medium)
    avatar: str = Field(default="", pattern=r"^[a-z0-9_-]{0,32}$")
    username: str = Field(min_length=1, max_length=40)
    credential_type: CredentialType
    secret: SecretStr
    parent_pin: Optional[SecretStr] = None
    parent_consent: bool
    voice_speed: float = Field(default=1.0, ge=0.5, le=2.0)

    _n = field_validator("display_name", "school", mode="before")(_strip_name)


class Login(_Body):
    profile_id: Optional[int] = None
    username: Optional[str] = Field(default=None, max_length=40)
    secret: SecretStr


class ParentLogin(_Body):
    """A parent on a new device: the family's parent PIN plus any one child's username."""
    username: str = Field(min_length=1, max_length=40)
    pin: SecretStr


class ProfilePatch(_Body):
    display_name: Optional[str] = Field(default=None, min_length=1, max_length=40)
    class_: Optional[int] = Field(default=None, alias="class", ge=6, le=10)
    school: Optional[str] = Field(default=None, min_length=1, max_length=120)
    medium: Optional[Medium] = None
    talk_language: Optional[TalkLanguage] = None
    voice_speed: Optional[float] = Field(default=None, ge=0.5, le=2.0)
    avatar: Optional[str] = Field(default=None, pattern=_AVATAR)
    talk_style: Optional[Literal["friend", "teacher"]] = None
    start_language: Optional[Literal["auto", "tamil", "english"]] = None
    captions: Optional[bool] = None
    text_size: Optional[Literal["normal", "large", "larger"]] = None
    theme: Optional[Literal["light", "dark", "system"]] = None
    voice_name: Optional[Literal["Charon", "Aoede"]] = None
    # the study friend's name; empty goes back to Thunai
    assistant_name: Optional[str] = Field(default=None, max_length=20, pattern=r"^[\p{L}\p{M} .'-]*$")

    _n = field_validator("display_name", "school", mode="before")(_strip_name)


class CredentialChange(_Body):
    current_secret: SecretStr
    credential_type: CredentialType
    secret: SecretStr


class ParentPinSet(_Body):
    pin: SecretStr
    current_pin: Optional[SecretStr] = None


class PasswordReset(_Body):
    """A forgotten password: the parent PIN sets a new one for that child."""
    username: str = Field(min_length=1, max_length=40)
    pin: SecretStr
    credential_type: CredentialType = "password"
    secret: SecretStr


class ParentPinVerify(_Body):
    pin: SecretStr


class DeleteProfile(_Body):
    confirm: bool = False
    parent_pin: Optional[SecretStr] = None


class ParseIn(_Body):
    step: str = Field(min_length=1, max_length=40)
    transcript: str = Field(default="", max_length=600)
    context: dict = Field(default_factory=dict)


class AdminLogin(_Body):
    username: str = Field(min_length=1, max_length=40)
    password: SecretStr


class Reindex(_Body):
    book_id: Optional[str] = Field(default=None, max_length=80)
