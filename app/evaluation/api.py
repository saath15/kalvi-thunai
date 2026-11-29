"""Evaluation prototype routes. All answer 404 unless KT_EVALUATION=1 (robots.txt too)."""

from __future__ import annotations

import sqlite3
import time

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ..auth import families, security, store
from ..auth.context import get_db
from ..auth.errors import ApiError
from ..auth.hashing import new_token, token_hash
from ..security.ratelimit import default_limiter
from . import ADULT_COOKIE, ADULT_SECONDS, BANNER_TEXT, GATE_TEXT, adult_confirmed, enabled, require_adult
from .sample import create_demo_family

router = APIRouter(dependencies=[Depends(security.check_origin)])


def _on() -> None:
    if not enabled():
        raise ApiError(404, "not_found", "Not found.")


class AdultIn(BaseModel):
    confirm: bool = False


class DemoLoginIn(BaseModel):
    profile_id: int


@router.get("/api/evaluation")
def evaluation_status(request: Request, db: sqlite3.Connection = Depends(get_db)) -> dict:
    if not enabled():
        return {"enabled": False}
    return {"enabled": True, "adult_confirmed": adult_confirmed(request, db), "gate": GATE_TEXT,
            "banner": BANNER_TEXT}


@router.post("/api/evaluation/adult")
def confirm_adult(body: AdultIn, request: Request, response: Response,
                  db: sqlite3.Connection = Depends(get_db)) -> dict:
    """Store only the confirmation: a hashed cookie token and the time. No birth date."""
    _on()
    if body.confirm is not True:
        raise ApiError(422, "confirm_required", "Tick 'I am 18 or older' to continue.",
                       "'எனக்கு 18 வயது அல்லது அதற்கு மேல்' என்பதைத் தேர்ந்தெடுக்கவும்.")
    token = new_token()
    db.execute("INSERT INTO adult_confirmations (token_hash, confirmed_at) VALUES (?, ?)",
               (token_hash(token), time.time()))
    db.commit()
    response.set_cookie(ADULT_COOKIE, token, max_age=ADULT_SECONDS, path="/", httponly=True,
                        samesite="lax", secure=security.is_https(request))
    return {"ok": True}


@router.post("/api/evaluation/demo-family", status_code=201, dependencies=[Depends(require_adult)])
def demo_family(request: Request, response: Response, db: sqlite3.Connection = Depends(get_db)) -> dict:
    """A fresh copy of the fictional demo family for this browser (sets its family cookie)."""
    _on()
    ok, retry = default_limiter.hit(f"demo-family:{security.client_ip(request)}", 10, 3600.0)
    if not ok:
        raise ApiError(429, "rate_limited", "Too many demo families from here. Try again later.",
                       "சிறிது நேரம் கழித்து முயற்சிக்கவும்.", headers={"Retry-After": str(int(retry) + 1)})
    made = create_demo_family(db, request.app.state.settings.data_dir)
    families.set_cookie(response, request, db, made["family_id"])
    profiles = [store.get_profile(db, pid).public() for pid in made["profile_ids"]]
    return {"profiles": profiles, "parent_pin": made["parent_pin"], "sample_data": True}


@router.post("/api/evaluation/demo-login", dependencies=[Depends(require_adult)])
def demo_login(body: DemoLoginIn, request: Request, response: Response,
               db: sqlite3.Connection = Depends(get_db)) -> dict:
    """One tap into a sample student of THIS browser's demo family (no password: fictional)."""
    _on()
    fam = families.cookie_family(request, db)
    prof = store.get_profile(db, body.profile_id)
    if fam is None or prof is None or not prof.sample or prof.family_id != fam["id"]:
        raise ApiError(404, "not_found", "No such sample student.", "இந்த மாதிரி மாணவர் இல்லை.")
    old = request.cookies.get(security.SESSION_COOKIE)
    if old:
        store.delete_session(db, old)
    token = store.create_session(db, prof.id)
    db.commit()
    security.set_session_cookie(response, request, token)
    return prof.me()


@router.get("/robots.txt", include_in_schema=False)
def robots() -> PlainTextResponse:
    if not enabled():
        raise ApiError(404, "not_found", "Not found.")
    return PlainTextResponse("User-agent: *\nDisallow: /\n")
