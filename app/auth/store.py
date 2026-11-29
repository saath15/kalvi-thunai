"""SQL for profiles, family, sessions and admins. No secrets leave this module except hashes
going into the database; Profile and Admin objects never carry a hash."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from . import security
from .hashing import hash_secret, new_token, token_hash, verify_secret

PIN_RE = re.compile(r"^[0-9]{4}$")
PIN_CLASSES = (6, 7)
MIN_PASSWORD, MAX_PASSWORD = 6, 128


def iso_now() -> str:
    return datetime.fromtimestamp(security.now(), tz=timezone.utc).isoformat(timespec="seconds")


# --- Secret rules (fixed messages: a value never appears in an error) ------------------------

def secret_problem(credential_type: str, secret: str, klass: int) -> Optional[str]:
    if credential_type == "pin":
        if klass not in PIN_CLASSES:
            return "A PIN is only for Class 6 and 7. Please choose a password of at least 6 characters."
        if not PIN_RE.match(secret):
            return "The PIN must be exactly 4 digits."
        return None
    if len(secret) < MIN_PASSWORD:
        return f"The password must have at least {MIN_PASSWORD} characters."
    if len(secret) > MAX_PASSWORD:
        return f"The password can have at most {MAX_PASSWORD} characters."
    if not secret.strip():
        return "The password cannot be only spaces."
    return None


def parent_pin_problem(pin: str) -> Optional[str]:
    return None if PIN_RE.match(pin) else "The parent PIN must be exactly 4 digits."


# --- Profiles -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Profile:
    id: int
    family_id: int
    display_name: str
    username: str
    credential_type: str
    klass: int
    school: str
    board: str
    medium: str
    talk_language: str
    avatar: str
    voice_speed: float
    parent_consent: bool
    consent_at: str
    created_at: str
    updated_at: str
    talk_style: str = "friend"
    start_language: str = "auto"
    captions: bool = True
    text_size: str = "normal"
    theme: str = "system"
    voice_name: str = "Charon"
    sample: bool = False  # kept for older databases; new students are never sample data
    assistant_nickname: str = ""  # what this student calls the study friend; empty means Thunai

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Profile":
        return cls(
            id=row["id"], family_id=row["family_id"], display_name=row["display_name"],
            username=row["username"], credential_type=row["credential_type"], klass=row["class"],
            school=row["school"], board=row["board"], medium=row["medium"],
            talk_language=(row["talk_extra"] if "talk_extra" in row.keys() and row["talk_extra"]
                           else row["talk_language"]), avatar=row["avatar"],
            voice_speed=float(row["voice_speed"]), parent_consent=bool(row["parent_consent"]),
            consent_at=row["consent_at"], created_at=row["created_at"], updated_at=row["updated_at"],
            **{k: (bool(row[k]) if k == "captions" else row[k])
               for k in ("talk_style", "start_language", "captions", "text_size", "theme", "voice_name")
               if k in row.keys()},
            sample=bool(row["sample"]) if "sample" in row.keys() else False,
            assistant_nickname=row["assistant_nickname"] if "assistant_nickname" in row.keys() else "",
        )

    def public(self) -> dict:
        """What the 'Who's studying?' picker may show to anyone holding the device."""
        out = {"id": self.id, "display_name": self.display_name, "avatar": self.avatar,
               "class": self.klass, "credential_type": self.credential_type}
        if self.sample:
            out["sample"] = True
        return out

    def me(self) -> dict:
        return {
            "id": self.id, "display_name": self.display_name, "username": self.username,
            "avatar": self.avatar, "class": self.klass, "school": self.school, "board": self.board,
            "medium": self.medium, "talk_language": self.talk_language,
            "voice_speed": self.voice_speed, "credential_type": self.credential_type,
            "pin_allowed": self.klass in PIN_CLASSES, "parent_consent": self.parent_consent,
            "consent_at": self.consent_at, "created_at": self.created_at,
            "updated_at": self.updated_at, "talk_style": self.talk_style,
            "start_language": self.start_language, "captions": self.captions,
            "text_size": self.text_size, "theme": self.theme, "voice_name": self.voice_name,
            "sample": self.sample,
            "assistant_name": self.assistant_nickname or "Thunai",
        }


_COLS = ("id, family_id, display_name, username, credential_type, class, school, board, medium, "
         "talk_language, avatar, voice_speed, parent_consent, consent_at, created_at, updated_at, "
         "talk_style, start_language, captions, text_size, sample, assistant_nickname, talk_extra, theme, voice_name")


def list_profiles(db: sqlite3.Connection) -> list[Profile]:
    rows = db.execute(f"SELECT {_COLS} FROM profiles ORDER BY created_at, id").fetchall()
    return [Profile.from_row(r) for r in rows]


def get_profile(db: sqlite3.Connection, profile_id: int) -> Optional[Profile]:
    row = db.execute(f"SELECT {_COLS} FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    return Profile.from_row(row) if row else None


def find_by_username(db: sqlite3.Connection, username: str) -> Optional[Profile]:
    row = db.execute(f"SELECT {_COLS} FROM profiles WHERE username = ? COLLATE NOCASE",
                     (username.strip().lower(),)).fetchone()
    return Profile.from_row(row) if row else None


def credential_hash(db: sqlite3.Connection, profile_id: int) -> Optional[str]:
    row = db.execute("SELECT password_hash FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    return row["password_hash"] if row else None


def create_profile(db: sqlite3.Connection, *, family_id: int, display_name: str, username: str,
                   credential_type: str, secret: str, klass: int, school: str, board: str,
                   medium: str, talk_language: str, avatar: str, voice_speed: float) -> int:
    t = iso_now()
    cur = db.execute(
        "INSERT INTO profiles (family_id, display_name, username, credential_type, password_hash, "
        "class, school, board, medium, talk_language, avatar, voice_speed, parent_consent, "
        "consent_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)",
        (family_id, display_name, username.strip().lower(), credential_type, hash_secret(secret),
         klass, school, board, medium, split_talk(talk_language)[0], avatar, voice_speed, t, t, t),
    )
    if split_talk(talk_language)[1]:
        db.execute("UPDATE profiles SET talk_extra = ? WHERE id = ?", (split_talk(talk_language)[1], cur.lastrowid))
    return int(cur.lastrowid)


_PATCHABLE = {"display_name", "class", "school", "medium", "talk_language", "voice_speed", "avatar",
              "talk_style", "start_language", "captions", "text_size", "theme", "voice_name", "assistant_nickname"}


EXTRA_TALK = ("hindi", "telugu", "malayalam", "kannada")


def split_talk(value: str) -> tuple[str, str]:
    """(the CHECKed base column, the extra column) for any of the seven talk languages."""
    return ("english", value) if value in EXTRA_TALK else (value, "")


def set_talk_language(db: sqlite3.Connection, profile_id: int, value: str) -> None:
    base, extra = split_talk(value)
    db.execute("UPDATE profiles SET talk_language = ?, talk_extra = ?, updated_at = ? WHERE id = ?",
               (base, extra, iso_now(), profile_id))


def update_profile(db: sqlite3.Connection, profile_id: int, changes: dict) -> None:
    if "assistant_name" in changes:  # "Thunai" (or nothing) is the default, stored as empty
        name = " ".join(str(changes.pop("assistant_name") or "").split())
        changes["assistant_nickname"] = "" if name.casefold() == "thunai" else name
    changes = {k: v for k, v in changes.items() if k in _PATCHABLE}
    if "talk_language" in changes:
        base, extra = split_talk(changes.pop("talk_language"))
        changes["talk_language"], changes["talk_extra"] = base, extra
    if not changes:
        return
    sets = ", ".join(f'"{k}" = ?' for k in changes)
    db.execute(f"UPDATE profiles SET {sets}, updated_at = ? WHERE id = ?",
               (*changes.values(), iso_now(), profile_id))


def set_credential(db: sqlite3.Connection, profile_id: int, credential_type: str,
                   secret: str) -> None:
    db.execute("UPDATE profiles SET credential_type = ?, password_hash = ?, updated_at = ? "
               "WHERE id = ?", (credential_type, hash_secret(secret), iso_now(), profile_id))


def delete_profile(db: sqlite3.Connection, profile_id: int) -> bool:
    return db.execute("DELETE FROM profiles WHERE id = ?", (profile_id,)).rowcount > 0


# --- Family ---------------------------------------------------------------------------------

def get_family(db: sqlite3.Connection) -> Optional[sqlite3.Row]:
    """The device's one family (the first non-demo row; single-family mode)."""
    return db.execute("SELECT id, parent_pin_hash, demo FROM family WHERE demo = 0"
                      " ORDER BY id LIMIT 1").fetchone()


def list_family_profiles(db: sqlite3.Connection, family_id: int) -> list[Profile]:
    rows = db.execute(f"SELECT {_COLS} FROM profiles WHERE family_id = ? ORDER BY created_at, id",
                      (family_id,)).fetchall()
    return [Profile.from_row(r) for r in rows]


def create_family(db: sqlite3.Connection, pin: str) -> int:
    cur = db.execute("INSERT INTO family (parent_pin_hash, created_at) VALUES (?, ?)",
                     (hash_secret(pin) if pin else "", iso_now()))
    return int(cur.lastrowid)


def set_parent_pin(db: sqlite3.Connection, family_id: int, pin: str) -> None:
    db.execute("UPDATE family SET parent_pin_hash = ? WHERE id = ?", (hash_secret(pin), family_id))


def check_parent_pin(family: sqlite3.Row, pin: str) -> bool:
    return verify_secret(pin, family["parent_pin_hash"])


# --- Sessions (student, parent, admin: three tables, three cookies) ---------------------------

def create_session(db: sqlite3.Connection, profile_id: int) -> str:
    token = new_token()
    db.execute("INSERT INTO sessions (token_hash, profile_id, expires_at, created_at) "
               "VALUES (?, ?, ?, ?)",
               (token_hash(token), profile_id, int(security.now()) + security.SESSION_SECONDS,
                iso_now()))
    return token


def session_profile(db: sqlite3.Connection, token: str) -> Optional[tuple[Profile, int]]:
    """(profile, expires_at) for a live token, else None. Expired rows are removed."""
    th = token_hash(token)
    row = db.execute("SELECT profile_id, expires_at FROM sessions WHERE token_hash = ?",
                     (th,)).fetchone()
    if not row:
        return None
    if row["expires_at"] <= security.now():
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (th,))
        db.commit()
        return None
    profile = get_profile(db, row["profile_id"])
    return (profile, row["expires_at"]) if profile else None


def extend_session(db: sqlite3.Connection, token: str) -> None:
    db.execute("UPDATE sessions SET expires_at = ? WHERE token_hash = ?",
               (int(security.now()) + security.SESSION_SECONDS, token_hash(token)))
    db.commit()


def delete_session(db: sqlite3.Connection, token: str) -> None:
    db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))


def delete_other_sessions(db: sqlite3.Connection, profile_id: int, keep_token: str) -> None:
    db.execute("DELETE FROM sessions WHERE profile_id = ? AND token_hash != ?",
               (profile_id, token_hash(keep_token)))


def create_parent_session(db: sqlite3.Connection, family_id: int) -> str:
    token = new_token()
    t = int(security.now())
    db.execute("DELETE FROM parent_sessions WHERE expires_at <= ?", (t,))
    db.execute("INSERT INTO parent_sessions (token_hash, family_id, expires_at, created_at) "
               "VALUES (?, ?, ?, ?)",
               (token_hash(token), family_id, t + security.PARENT_SECONDS, iso_now()))
    return token


def parent_session_valid(db: sqlite3.Connection, token: str) -> bool:
    row = db.execute("SELECT expires_at FROM parent_sessions WHERE token_hash = ?",
                     (token_hash(token),)).fetchone()
    return bool(row and row["expires_at"] > security.now())


def delete_parent_session(db: sqlite3.Connection, token: str) -> None:
    db.execute("DELETE FROM parent_sessions WHERE token_hash = ?", (token_hash(token),))


# --- Admins ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Admin:
    id: int
    username: str
    created_at: str

    def me(self) -> dict:
        return {"id": self.id, "username": self.username, "role": "admin",
                "created_at": self.created_at}


def create_admin(db: sqlite3.Connection, username: str, password: str) -> int:
    t = iso_now()
    cur = db.execute("INSERT INTO admins (username, password_hash, created_at, updated_at) "
                     "VALUES (?, ?, ?, ?)", (username.strip().lower(), hash_secret(password), t, t))
    return int(cur.lastrowid)


def set_admin_password(db: sqlite3.Connection, username: str, password: str) -> bool:
    return db.execute("UPDATE admins SET password_hash = ?, updated_at = ? "
                      "WHERE username = ? COLLATE NOCASE",
                      (hash_secret(password), iso_now(), username.strip().lower())).rowcount > 0


def find_admin(db: sqlite3.Connection, username: str) -> Optional[tuple[Admin, str]]:
    row = db.execute("SELECT id, username, created_at, password_hash FROM admins "
                     "WHERE username = ? COLLATE NOCASE", (username.strip().lower(),)).fetchone()
    if not row:
        return None
    return Admin(row["id"], row["username"], row["created_at"]), row["password_hash"]


def create_admin_session(db: sqlite3.Connection, admin_id: int) -> str:
    token = new_token()
    t = int(security.now())
    db.execute("DELETE FROM admin_sessions WHERE expires_at <= ?", (t,))
    db.execute("INSERT INTO admin_sessions (token_hash, admin_id, expires_at, created_at) "
               "VALUES (?, ?, ?, ?)",
               (token_hash(token), admin_id, t + security.ADMIN_SECONDS, iso_now()))
    return token


def admin_session(db: sqlite3.Connection, token: str) -> Optional[Admin]:
    row = db.execute(
        "SELECT a.id, a.username, a.created_at, s.expires_at FROM admin_sessions s "
        "JOIN admins a ON a.id = s.admin_id WHERE s.token_hash = ?", (token_hash(token),)
    ).fetchone()
    if not row or row["expires_at"] <= security.now():
        return None
    return Admin(row["id"], row["username"], row["created_at"])


def delete_admin_session(db: sqlite3.Connection, token: str) -> None:
    db.execute("DELETE FROM admin_sessions WHERE token_hash = ?", (token_hash(token),))
