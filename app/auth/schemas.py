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


class SignUp(_Body):
    display_name: str = Field(min_length=1, max_length=40)
    class_: int = Field(alias="class", ge=6, le=10)
    school: str = Field(min_length=1, max_length=120)
    board: str = Field(min_length=1, max_length=40)
    medium: Medium
    talk_language: TalkLanguage
    avatar: str = Field(pattern=_AVATAR)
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

    _n = field_validator("display_name", "school", mode="before")(_strip_name)


class CredentialChange(_Body):
    current_secret: SecretStr
    credential_type: CredentialType
    secret: SecretStr


class ParentPinSet(_Body):
    pin: SecretStr
    current_pin: Optional[SecretStr] = None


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
