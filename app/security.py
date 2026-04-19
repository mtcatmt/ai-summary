from __future__ import annotations

import secrets
from base64 import b64decode

from flask import Response, request

from .config import AppConfig


def check_basic_auth(config: AppConfig) -> Response | None:
    if not config.basic_auth_enabled:
        return None

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Basic "):
        return _unauthorized_response()

    try:
        encoded = auth_header.split(" ", 1)[1]
        decoded = b64decode(encoded).decode("utf-8")
        username, password = decoded.split(":", 1)
    except Exception:
        return _unauthorized_response()

    if not (
        secrets.compare_digest(username, config.basic_auth_username)
        and secrets.compare_digest(password, config.basic_auth_password)
    ):
        return _unauthorized_response()

    return None


def _unauthorized_response() -> Response:
    return Response(
        "Authentication required.",
        401,
        {"WWW-Authenticate": 'Basic realm="AI Summary MVP"'},
    )
