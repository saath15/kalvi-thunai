"""One error shape for every auth endpoint: {"error": code, "message": English, "message_ta": Tamil}.

Validation errors list fields as {"loc", "msg", "type"} only. Pydantic's "input" and "ctx" are
dropped on purpose, so a rejected password or PIN is never echoed back.
"""

from __future__ import annotations

import json
from typing import Any, Optional, Type, TypeVar

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

M = TypeVar("M", bound=BaseModel)


class ApiError(Exception):
    def __init__(self, status: int, error: str, message: str, message_ta: str = "",
                 headers: Optional[dict] = None, **extra: Any) -> None:
        super().__init__(error)
        self.status = status
        self.body = {"error": error, "message": message}
        if message_ta:
            self.body["message_ta"] = message_ta
        self.body.update(extra)
        self.headers = headers or {}

    def __repr__(self) -> str:
        return f"ApiError({self.status}, {self.body['error']!r})"


async def api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(exc.body, status_code=exc.status, headers=exc.headers)


def clean_errors(exc: ValidationError) -> list[dict]:
    return [
        {"loc": [str(x) for x in e.get("loc", ())], "msg": e.get("msg", ""), "type": e.get("type", "")}
        for e in exc.errors(include_url=False, include_input=False, include_context=False)
    ]


def invalid(fields: list[dict], message: str = "Some fields are not valid.") -> ApiError:
    return ApiError(422, "invalid", message, "சில விவரங்கள் சரியாக இல்லை.", fields=fields)


def field_error(field: str, msg: str, type_: str = "value_error") -> ApiError:
    return invalid([{"loc": [field], "msg": msg, "type": type_}], msg)


def json_body(model: Type[M]):
    """Dependency factory: read the JSON body into `model`, with secret-safe 422s."""

    async def parse(request: Request) -> M:
        raw = await request.body()
        try:
            data = json.loads(raw or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ApiError(400, "bad_json", "The request body must be JSON.") from None
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "The request body must be a JSON object.")
        try:
            return model.model_validate(data)
        except ValidationError as exc:
            # `from None` keeps the original error (which holds the input) out of the traceback.
            raise invalid(clean_errors(exc)) from None

    return parse
