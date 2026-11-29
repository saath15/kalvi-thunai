"""Family profiles, sign-up, login, settings, parent PIN, spoken onboarding and admin routes.

The contract is documented in docs/api-auth.md. Every error is {"error", "message", ...}.
"""

from __future__ import annotations

import logging
import secrets
import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse

from ..book.llm import LLMUnavailable, parse_json
from ..evaluation import require_adult
from ..security.limits import anonymous_ai_guard
from .. import language_audit
from . import audit, books, families, onboarding, security, store, usernames
from .context import (get_current_admin, get_current_profile, get_db, optional_profile,
                      parent_verified)
from .errors import ApiError, field_error, invalid, json_body
from .hashing import burn_time, verify_secret
from .schemas import (AdminLogin, CredentialChange, DeleteProfile, Login, ParentLogin, ParentPinSet,
                      ParentPinVerify, PasswordReset, ParseIn, ProfilePatch, Reindex, SignUp, talk_for_medium)
from .store import Admin, Profile

AVATAR_IDS = ("leaf", "parrot", "cat", "dog", "fish", "rabbit", "squirrel", "turtle", "flower")
log = logging.getLogger("kalvi.auth")

router = APIRouter(prefix="/api", dependencies=[Depends(security.check_origin)])

DB = Depends(get_db)


def _user_keys(request: Request, key: str) -> list[tuple[str, str]]:
    return [("user", key), ("ip", security.client_ip(request))]


def _wrong(attempts_left: int, lock_for: int, error: str = "wrong_secret",
           message: str = "That password or PIN is not right.",
           message_ta: str = "கடவுச்சொல் அல்லது PIN தவறு.") -> ApiError:
    if lock_for:
        return security.locked_error(lock_for)
    return ApiError(401 if error == "wrong_secret" else 403, error, message, message_ta,
                    attempts_left=attempts_left)


def _attached_profile_id(request: Request, db: sqlite3.Connection) -> Optional[int]:
    """The student whose session cookie came with this request, for the audit log."""
    token = request.cookies.get(security.SESSION_COOKIE)
    found = store.session_profile(db, token) if token else None
    return found[0].id if found else None


def _check_parent_pin(db: sqlite3.Connection, request: Request, family, pin: str) -> None:
    """Every parent PIN check goes through here: rate limit, audit, then compare."""
    ip = security.client_ip(request)
    keys = [("parent", f"family:{family['id']}"), ("ip", ip)]
    who = {"ip": ip, "profile_id": _attached_profile_id(request, db)}
    try:
        security.check_not_locked(db, keys)
    except ApiError:
        audit.record(db, "parent_pin_locked", **who)
        raise
    if not store.check_parent_pin(family, pin):
        left, lock = security.record_failure(db, keys)
        audit.record(db, "parent_pin_failed", **who)
        if lock:
            audit.record(db, "parent_pin_locked", **who)
        raise _wrong(left, lock, "wrong_parent_pin", "The parent PIN is not right.",
                     "பெற்றோர் PIN தவறு.")
    security.clear_failures(db, [("parent", f"family:{family['id']}")])
    audit.record(db, "parent_pin_ok", **who)


def _login_response(request: Request, response: Response, db: sqlite3.Connection,
                    profile_id: int) -> None:
    old = request.cookies.get(security.SESSION_COOKIE)
    if old:
        store.delete_session(db, old)
    token = store.create_session(db, profile_id)
    security.set_session_cookie(response, request, token)


# --- Public ---------------------------------------------------------------------------------

def _picker_family(request: Request, response: Response, db: sqlite3.Connection):
    """(family to list, whether a parent PIN exists for the sign-up screen)."""
    if families.demo_enabled():
        fam = families.ensure_demo_family(request, response, db)
        return fam, families.has_pin(fam)
    return families.visible_family(request, db), families.has_pin(store.get_family(db))


@router.get("/profiles")
def list_profiles(request: Request, response: Response, db: sqlite3.Connection = DB) -> dict:
    """Only the profiles of this browser's family (its kt_family cookie or session)."""
    fam, pin = _picker_family(request, response, db)
    profiles = store.list_family_profiles(db, fam["id"]) if fam is not None else []
    return {"profiles": [p.public() for p in profiles], "family_has_parent_pin": pin}


@router.get("/family")
def family_status(request: Request, response: Response, db: sqlite3.Connection = DB) -> dict:
    fam, pin = _picker_family(request, response, db)
    count = len(store.list_family_profiles(db, fam["id"])) if fam is not None else 0
    return {"has_parent_pin": pin, "profile_count": count}


@router.get("/username-suggest")
def username_suggest(name: str = Query(min_length=1, max_length=60),
                     db: sqlite3.Connection = DB) -> dict:
    return {"suggestions": usernames.suggest(db, name)}


# --- Sign-up and login ----------------------------------------------------------------------

@router.post("/profiles", status_code=201, dependencies=[Depends(require_adult)])
def sign_up(request: Request, response: Response, body: SignUp = Depends(json_body(SignUp)),
            db: sqlite3.Connection = DB) -> dict:
    board = body.board.strip().upper().replace(" ", "_")
    if board == "CBSE":
        raise ApiError(422, "board_coming_soon", "Right now Kalvi Thunai "
                       "follows the Tamil Nadu State Board books.",
                       "இப்போது தமிழ்நாடு மாநில பாடத்திட்டப் புத்தகங்கள் மட்டும்.")
    if board != "TN_STATE_BOARD":
        raise field_error("board", "Board must be TN_STATE_BOARD.")
    if body.parent_consent is not True:
        raise ApiError(422, "consent_required", "A parent must agree before a profile is made.",
                       "சுயவிவரம் உருவாக்க பெற்றோர் ஒப்புதல் தேவை.")
    username = usernames.normalise(body.username)
    if not usernames.is_valid(username):
        raise field_error("username", "Username must be 3 to 20 letters, digits, '_' or '.', "
                                      "starting with a letter or digit.")
    secret = body.secret.get_secret_value()
    problem = store.secret_problem(body.credential_type, secret, body.class_)
    if problem:
        raise field_error("secret", problem)

    parent_pin = body.parent_pin.get_secret_value() if body.parent_pin else None
    demo_family = families.ensure_demo_family(request, response, db) if families.demo_enabled() else None
    family = demo_family if demo_family is not None else store.get_family(db)
    if not families.has_pin(family):
        # the parent PIN is optional at sign-up: a parent sets it the first time they open their area
        problem = store.parent_pin_problem(parent_pin) if parent_pin else None
        if problem:
            raise field_error("parent_pin", problem)
        if not parent_pin:
            parent_pin = None
    elif parent_pin:
        _check_parent_pin(db, request, family, parent_pin)
    elif not families.parent_family_ok(request, db, family["id"]):
        raise ApiError(403, "parent_pin_required", "A parent needs to enter the parent PIN.",
                       "பெற்றோர் PIN தேவை.")

    if usernames.taken(db, username):
        raise ApiError(409, "username_taken", "That username is taken.",
                       "இந்தப் பயனர்பெயர் ஏற்கனவே உள்ளது.",
                       suggestions=usernames.suggest(db, body.display_name))
    if family is None:
        family_id = store.create_family(db, parent_pin)
    else:
        family_id = family["id"]
        if parent_pin and not families.has_pin(family):
            store.set_parent_pin(db, family_id, parent_pin)
    try:
        profile_id = store.create_profile(
            db, family_id=family_id, display_name=body.display_name, username=username,
            credential_type=body.credential_type, secret=secret, klass=body.class_,
            school=body.school, board=board, medium=body.medium,
            talk_language=body.talk_language or talk_for_medium(body.medium), avatar=body.avatar or secrets.choice(AVATAR_IDS),
            voice_speed=body.voice_speed)
    except sqlite3.IntegrityError:
        raise ApiError(409, "username_taken", "That username is taken.",
                       "இந்தப் பயனர்பெயர் ஏற்கனவே உள்ளது.",
                       suggestions=usernames.suggest(db, body.display_name)) from None
    _login_response(request, response, db, profile_id)
    db.commit()
    families.set_cookie(response, request, db, family_id)
    log.info("profile created id=%s class=%s", profile_id, body.class_)
    return store.get_profile(db, profile_id).me()


@router.post("/login")
def login(request: Request, response: Response, body: Login = Depends(json_body(Login)),
          db: sqlite3.Connection = DB) -> dict:
    secret = body.secret.get_secret_value()
    if body.profile_id is not None:
        profile = store.get_profile(db, body.profile_id)
        key = f"p:{body.profile_id}"
    elif body.username:
        profile = store.find_by_username(db, body.username)
        key = f"p:{profile.id}" if profile else f"u:{usernames.normalise(body.username)}"
    else:
        raise field_error("username", "Send profile_id or username.")
    keys = _user_keys(request, key)
    security.check_not_locked(db, keys)
    stored = store.credential_hash(db, profile.id) if profile else None
    if stored is None:
        burn_time(secret)
        ok = False
    else:
        ok = verify_secret(secret, stored)
    if not ok:
        left, lock = security.record_failure(db, keys)
        raise _wrong(left, lock)
    security.clear_failures(db, [("user", key)])
    _login_response(request, response, db, profile.id)
    db.commit()
    families.set_cookie(response, request, db, profile.family_id)
    return profile.me()


@router.post("/logout")
def logout(request: Request, response: Response, db: sqlite3.Connection = DB) -> dict:
    token = request.cookies.get(security.SESSION_COOKIE)
    if token:
        store.delete_session(db, token)
    ptoken = request.cookies.get(security.PARENT_COOKIE)
    if ptoken:
        store.delete_parent_session(db, ptoken)
    db.commit()
    security.clear_cookie(response, request, security.SESSION_COOKIE)
    security.clear_cookie(response, request, security.PARENT_COOKIE)
    return {"ok": True}


# --- Me -------------------------------------------------------------------------------------

@router.get("/me")
def me(profile: Profile = Depends(get_current_profile)) -> dict:
    return profile.me()


@router.get("/session")
def session_check(profile: Optional[Profile] = Depends(optional_profile)) -> dict:
    """Boot check for the frontend: always 200, so a signed-out start logs no 401."""
    if profile is None:
        return {"authenticated": False}
    return {"authenticated": True, "profile": profile.me()}


@router.patch("/me")
def patch_me(request: Request, body: ProfilePatch = Depends(json_body(ProfilePatch)),
             profile: Profile = Depends(get_current_profile),
             db: sqlite3.Connection = DB) -> dict:
    changes = body.model_dump(exclude_unset=True, by_alias=True)
    nulls = [k for k, v in changes.items() if v is None]
    if nulls:
        raise invalid([{"loc": [k], "msg": "Cannot be empty.", "type": "missing"} for k in nulls])
    new_medium = changes.get("medium")
    if new_medium and new_medium != profile.medium and "talk_language" not in changes             and profile.talk_language == talk_for_medium(profile.medium):
        # still on the old medium's own language (nothing else was chosen): follow the new medium
        changes["talk_language"] = talk_for_medium(new_medium)
    store.update_profile(db, profile.id, changes)
    if "talk_language" in changes:
        language_audit.changed(request.app.state.settings.log_dir, profile.id, profile.talk_language,
                               changes["talk_language"], "settings")
    db.commit()
    return store.get_profile(db, profile.id).me()


@router.post("/me/credential")
def change_credential(request: Request,
                      profile: Profile = Depends(get_current_profile),
                      body: CredentialChange = Depends(json_body(CredentialChange)),
                      db: sqlite3.Connection = DB) -> dict:
    keys = _user_keys(request, f"p:{profile.id}")
    security.check_not_locked(db, keys)
    if not verify_secret(body.current_secret.get_secret_value(),
                         store.credential_hash(db, profile.id) or ""):
        left, lock = security.record_failure(db, keys)
        raise _wrong(left, lock, message="The current password or PIN is not right.")
    secret = body.secret.get_secret_value()
    problem = store.secret_problem(body.credential_type, secret, profile.klass)
    if problem:
        raise field_error("secret", problem)
    security.clear_failures(db, [("user", f"p:{profile.id}")])
    store.set_credential(db, profile.id, body.credential_type, secret)
    store.delete_other_sessions(db, profile.id, request.cookies.get(security.SESSION_COOKIE, ""))
    db.commit()
    return store.get_profile(db, profile.id).me()


# --- Family / parent ------------------------------------------------------------------------

@router.post("/family/parent-pin")
def set_parent_pin(request: Request, body: ParentPinSet = Depends(json_body(ParentPinSet)),
                   db: sqlite3.Connection = DB) -> dict:
    pin = body.pin.get_secret_value()
    problem = store.parent_pin_problem(pin)
    if problem:
        raise field_error("pin", problem)
    family = families.current_family(request, db)
    if not families.has_pin(family):
        # Only someone signed in as a student of this family may set it the first time: a passer-by
        # who can merely reach the server must not claim the parent PIN.
        if family is None or families.session_family_id(request, db) != family["id"]:
            raise ApiError(403, "sign_up_first", "Sign in as a student first to set the parent PIN.",
                           "பெற்றோர் PIN அமைக்க முதலில் உள்நுழையுங்கள்.")
        store.set_parent_pin(db, family["id"], pin)
        db.commit()
        log.info("parent pin set family=%s", family["id"])
        return {"ok": True, "has_parent_pin": True}
    if body.current_pin is None:
        raise ApiError(409, "parent_pin_exists", "The parent PIN is already set. Send current_pin "
                       "to change it.", "பெற்றோர் PIN ஏற்கனவே அமைக்கப்பட்டுள்ளது.")
    _check_parent_pin(db, request, family, body.current_pin.get_secret_value())
    store.set_parent_pin(db, family["id"], pin)
    db.commit()
    return {"ok": True, "has_parent_pin": True}


@router.post("/family/verify-pin")
def verify_parent_pin(request: Request, response: Response,
                      body: ParentPinVerify = Depends(json_body(ParentPinVerify)),
                      db: sqlite3.Connection = DB) -> dict:
    family = families.current_family(request, db)
    if not families.has_pin(family):
        raise ApiError(404, "no_parent_pin", "No parent PIN is set yet.",
                       "பெற்றோர் PIN இன்னும் அமைக்கப்படவில்லை.")
    _check_parent_pin(db, request, family, body.pin.get_secret_value())
    token = store.create_parent_session(db, family["id"])
    db.commit()
    security.set_parent_cookie(response, request, token)
    return {"ok": True, "expires_in": security.PARENT_SECONDS}


@router.post("/family/parent-login")
def parent_login(request: Request, response: Response,
                 body: ParentLogin = Depends(json_body(ParentLogin)),
                 db: sqlite3.Connection = DB) -> dict:
    """Parent sign-in on a device that lost its family cookie: one child's username plus the
    family's parent PIN. An unknown username gets exactly the same answer as a wrong PIN, and both
    count toward the address lockout (the PIN also toward that family's lockout)."""
    child = store.find_by_username(db, body.username)
    pin = body.pin.get_secret_value()
    family = families._family(db, child.family_id) if child else None
    if not families.has_pin(family):
        # same keys shape as a real family (a per-name "parent" key plus the address), so the
        # attempts-left count and lockout look exactly like a wrong PIN
        keys = [("parent", "u:" + usernames.normalise(body.username)), ("ip", security.client_ip(request))]
        security.check_not_locked(db, keys)
        burn_time(pin)
        left, lock = security.record_failure(db, keys)
        audit.record(db, "parent_pin_failed", ip=security.client_ip(request),
                     profile_id=_attached_profile_id(request, db))
        raise _wrong(left, lock, "wrong_parent_pin", "The parent PIN is not right.",
                     "பெற்றோர் PIN தவறு.")
    _check_parent_pin(db, request, family, pin)
    token = store.create_parent_session(db, family["id"])
    db.commit()
    security.set_parent_cookie(response, request, token)
    families.set_cookie(response, request, db, family["id"])
    return {"ok": True, "expires_in": security.PARENT_SECONDS,
            "profile_count": len(store.list_family_profiles(db, family["id"]))}


@router.post("/family/reset-password")
def reset_password(request: Request, body: PasswordReset = Depends(json_body(PasswordReset)),
                   db: sqlite3.Connection = DB) -> dict:
    """Forgot password: the parent PIN sets a new password (or PIN for Class 6 and 7) for one child.
    An unknown username and a wrong PIN get the same answer and count toward the same lockouts."""
    child = store.find_by_username(db, body.username)
    pin = body.pin.get_secret_value()
    family = families._family(db, child.family_id) if child else None
    if child is None or not families.has_pin(family):
        keys = [("parent", "u:" + usernames.normalise(body.username)), ("ip", security.client_ip(request))]
        security.check_not_locked(db, keys)
        burn_time(pin)
        left, lock = security.record_failure(db, keys)
        audit.record(db, "parent_pin_failed", ip=security.client_ip(request),
                     profile_id=_attached_profile_id(request, db))
        raise _wrong(left, lock, "wrong_parent_pin", "The parent PIN is not right.",
                     "பெற்றோர் PIN தவறு.")
    _check_parent_pin(db, request, family, pin)
    secret = body.secret.get_secret_value()
    problem = store.secret_problem(body.credential_type, secret, child.klass)
    if problem:
        raise field_error("secret", problem)
    store.set_credential(db, child.id, body.credential_type, secret)
    store.delete_other_sessions(db, child.id, "")  # signed out everywhere: the new one signs in
    security.clear_failures(db, [("user", f"p:{child.id}")])
    db.commit()
    log.info("password reset with the parent pin profile=%s", child.id)  # the PIN check is in the audit log
    return {"ok": True}


@router.get("/family/audit")
def family_audit(request: Request, limit: int = Query(50, ge=1, le=200),
                 db: sqlite3.Connection = DB) -> dict:
    """Parent-only: a fresh kt_parent cookie, or the PIN in an X-Parent-Pin header."""
    pin = request.headers.get("x-parent-pin")
    family = families.current_family(request, db)
    if pin and families.has_pin(family):
        _check_parent_pin(db, request, family, pin)
    elif family is None or not families.parent_family_ok(request, db, family["id"]):
        raise ApiError(403, "parent_pin_required", "A parent needs to enter the parent PIN.",
                       "பெற்றோர் PIN தேவை.")
    return {"events": audit.events(db, limit)}


@router.delete("/profiles/{profile_id}")
def delete_profile(profile_id: int, request: Request, response: Response,
                   body: DeleteProfile = Depends(json_body(DeleteProfile)),
                   current: Optional[Profile] = Depends(optional_profile),
                   db: sqlite3.Connection = DB) -> dict:
    if body.confirm is not True:
        raise ApiError(422, "confirm_required", 'Send "confirm": true to delete a profile.',
                       "நீக்க உறுதிப்படுத்தல் தேவை.")
    family = families.current_family(request, db)
    if body.parent_pin is not None and families.has_pin(family):
        _check_parent_pin(db, request, family, body.parent_pin.get_secret_value())
    elif family is None or not families.parent_family_ok(request, db, family["id"]):
        raise ApiError(403, "parent_pin_required", "A parent needs to enter the parent PIN.",
                       "பெற்றோர் PIN தேவை.")
    target = store.get_profile(db, profile_id)
    if target is None or target.family_id != family["id"] or not store.delete_profile(db, profile_id):
        raise ApiError(404, "not_found", "No such profile.", "அந்தச் சுயவிவரம் இல்லை.")
    db.commit()
    if current is not None and current.id == profile_id:
        security.clear_cookie(response, request, security.SESSION_COOKIE)
    log.info("profile deleted id=%s", profile_id)
    return {"deleted": profile_id}


# --- Spoken onboarding ----------------------------------------------------------------------

@router.post("/onboarding/parse",
             dependencies=[Depends(require_adult), Depends(anonymous_ai_guard("onboarding", 12))])
def onboarding_parse(body: ParseIn = Depends(json_body(ParseIn)),
                     llm: onboarding.LLMClient = Depends(onboarding.get_llm_client)):
    step = body.step.strip().lower()
    if onboarding.is_refused(step):
        raise ApiError(400, "typed_only", "Passwords and PINs are typed, never spoken.",
                       "கடவுச்சொல் மற்றும் PIN-ஐ தட்டச்சு செய்யுங்கள், சொல்ல வேண்டாம்.")
    if step not in onboarding.STEPS:
        raise field_error("step", "Unknown step. Use one of: " + ", ".join(onboarding.STEPS))
    if not body.transcript.strip():
        raise field_error("transcript", "The transcript is empty.")
    if not llm.available():
        return JSONResponse({"error": "key not set",
                             "message": "No LLM key is set. Type the answer instead."},
                            status_code=503)
    try:
        reply = llm.complete_json(onboarding.messages_for(step, body.transcript, body.context))
    except LLMUnavailable:
        return JSONResponse({"error": "llm_unavailable",
                             "message": "The language model did not answer. Type the answer "
                                        "instead."}, status_code=503)
    return {"step": step, **onboarding.interpret(step, reply, parse_json)}


# --- Admin (separate identity, cookie and table) --------------------------------------------

@router.post("/admin/login")
def admin_login(request: Request, response: Response,
                body: AdminLogin = Depends(json_body(AdminLogin)),
                db: sqlite3.Connection = DB) -> dict:
    name = usernames.normalise(body.username)
    ip = security.client_ip(request)
    keys = [("admin", name), ("ip", "admin:" + ip)]
    who = {"ip": ip, "subject": name[:40], "profile_id": _attached_profile_id(request, db)}
    try:
        security.check_not_locked(db, keys)
    except ApiError:
        audit.record(db, "admin_login_locked", **who)
        raise
    found = store.find_admin(db, name)
    password = body.password.get_secret_value()
    if found is None:
        burn_time(password)
        ok = False
    else:
        ok = verify_secret(password, found[1])
    if not ok:
        left, lock = security.record_failure(db, keys)
        audit.record(db, "admin_login_failed", **who)
        if lock:
            audit.record(db, "admin_login_locked", **who)
        raise _wrong(left, lock, message="Wrong admin username or password.", message_ta="")
    admin = found[0]
    audit.record(db, "admin_login_ok", **who)
    security.clear_failures(db, [("admin", name)])
    old = request.cookies.get(security.ADMIN_COOKIE)
    if old:
        store.delete_admin_session(db, old)
    token = store.create_admin_session(db, admin.id)
    db.commit()
    security.set_admin_cookie(response, request, token)
    log.info("admin signed in id=%s", admin.id)
    return admin.me()


@router.post("/admin/logout")
def admin_logout(request: Request, response: Response, db: sqlite3.Connection = DB) -> dict:
    token = request.cookies.get(security.ADMIN_COOKIE)
    if token:
        store.delete_admin_session(db, token)
        db.commit()
    security.clear_cookie(response, request, security.ADMIN_COOKIE)
    return {"ok": True}


@router.get("/admin/me")
def admin_me(admin: Admin = Depends(get_current_admin)) -> dict:
    return admin.me()


@router.get("/admin/books")
def admin_books(request: Request, admin: Admin = Depends(get_current_admin)) -> dict:
    items, note = books.list_books(request.app.state.settings.data_dir)
    body: dict = {"books": items, "count": len(items)}
    if note:
        body["note"] = note
    return body


@router.post("/admin/reindex")
def admin_reindex(request: Request, body: Reindex = Depends(json_body(Reindex)),
                  admin: Admin = Depends(get_current_admin)):
    try:
        result = books.reindex(request.app.state.settings.data_dir, body.book_id)
    except Exception as exc:  # the helper's own message, shortened
        log.warning("reindex failed: %s: %s", type(exc).__name__, str(exc)[:200])
        raise ApiError(500, "reindex_failed", "Reindex failed. See the server log.") from None
    if result is None:
        raise ApiError(501, "not_available", books.NOT_AVAILABLE)
    log.info("reindex requested by admin id=%s", admin.id)
    return {"ok": True, **result}
