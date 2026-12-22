"""Signature HMAC SHA256 pour REST et WebSocket API."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any
from urllib.parse import urlencode


def sign_params(params: dict[str, Any], secret: str) -> str:
    query = urlencode([(k, params[k]) for k in sorted(params) if k != "signature"])
    return hmac.new(secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()


def signed_query(params: dict[str, Any], secret: str) -> str:
    payload = dict(params)
    payload["signature"] = sign_params(payload, secret)
    return urlencode(payload)
