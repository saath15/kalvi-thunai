"""Evaluation prototype routes. All answer 404 unless KT_EVALUATION=1 (robots.txt too)."""

from __future__ import annotations

import sqlite3
import time

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ..auth import security
from ..auth.context import get_db
from ..auth.errors import ApiError
from ..auth.hashing import new_token, token_hash
from . import ADULT_COOKIE, ADULT_SECONDS, BANNER_TEXT, GATE_TEXT, adult_confirmed, enabled

router = APIRouter(dependencies=[Depends(security.check_origin)])


def _on() -> None:
    if not enabled():
        raise ApiError(404, "not_found", "Not found.")


class AdultIn(BaseModel):
    confirm: bool = False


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


@router.get("/robots.txt", include_in_schema=False)
def robots() -> PlainTextResponse:
    if not enabled():
        raise ApiError(404, "not_found", "Not found.")
    return PlainTextResponse("User-agent: *\nDisallow: /\n")
