"""Notifications Web Push pour la PWA iPhone (iOS 16.4+)."""

from __future__ import annotations

import json
import logging
from typing import Any

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid, b64urlencode

from sonfack_sfk.journal import Journal

log = logging.getLogger("sonfack.push")


def ensure_vapid(journal: Journal) -> dict[str, str]:
    stored = journal.get_kv("vapid")
    if isinstance(stored, dict) and stored.get("public") and stored.get("private"):
        return stored
    vapid = Vapid()
    vapid.generate_keys()
    raw_pub = vapid.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    data = {
        "public": b64urlencode(raw_pub),
        "private": vapid.private_pem().decode("utf-8"),
    }
    journal.set_kv("vapid", data)
    return data


def public_key(journal: Journal) -> str:
    return ensure_vapid(journal)["public"]


def save_subscription(journal: Journal, sub: dict[str, Any]) -> None:
    endpoint = sub.get("endpoint")
    if not endpoint:
        raise ValueError("abonnement push sans endpoint")
    subs = journal.get_kv("push_subs", []) or []
    subs = [item for item in subs if item.get("endpoint") != endpoint]
    subs.append(sub)
    journal.set_kv("push_subs", subs[-20:])


def broadcast(journal: Journal, title: str, body: str) -> None:
    subs = journal.get_kv("push_subs", []) or []
    if not subs:
        return
    keys = ensure_vapid(journal)
    try:
        from pywebpush import WebPushException, webpush
    except Exception as exc:  # noqa: BLE001
        log.warning("pywebpush indisponible: %s", exc)
        return
    payload = json.dumps({"title": title, "body": body}, ensure_ascii=False)
    kept: list[dict[str, Any]] = []
    for sub in subs:
        try:
            webpush(
                subscription_info=sub,
                data=payload,
                vapid_private_key=keys["private"],
                vapid_claims={"sub": "mailto:sonfack@local"},
            )
            kept.append(sub)
        except WebPushException as exc:
            log.warning("push refusé: %s", exc)
        except Exception as exc:  # noqa: BLE001
            log.warning("push erreur: %s", exc)
            kept.append(sub)
    journal.set_kv("push_subs", kept)
