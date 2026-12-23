"""Point d'entrée : dashboard + moteur. Bind 0.0.0.0:$PORT."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Form, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from sonfack_sfk.config import assert_demo_only, dashboard_password, database_url
from sonfack_sfk.engine import Engine
from sonfack_sfk.push import public_key, save_subscription

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("sonfack")

STATIC_DIR = Path(__file__).resolve().parent / "static"
SESSION_COOKIE = "sfk_session"
engine: Optional[Engine] = None
_session_secret = os.environ.get("SESSION_SECRET") or secrets.token_hex(32)


def _password() -> str:
    return dashboard_password() or os.environ.get("DASHBOARD_PASSWORD", "")


def _sign(value: str) -> str:
    return hmac.new(_session_secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def _make_session() -> str:
    nonce = secrets.token_hex(16)
    return f"{nonce}.{_sign(nonce)}"


def _valid_session(token: Optional[str]) -> bool:
    if not token or "." not in token:
        return False
    nonce, sig = token.split(".", 1)
    return hmac.compare_digest(sig, _sign(nonce))


def _authed(request: Request) -> bool:
    if not _password():
        return False
    return _valid_session(request.cookies.get(SESSION_COOKIE))


def _grok_authed(request: Request) -> bool:
    """Session dashboard, ou en-tête X-SFK-Key égal au mot de passe."""
    expected = _password()
    if not expected:
        return False
    header = request.headers.get("x-sfk-key", "")
    if header and len(header) == len(expected) and hmac.compare_digest(header, expected):
        return True
    return _valid_session(request.cookies.get(SESSION_COOKIE))


@asynccontextmanager
async def lifespan(app: FastAPI):
    global engine
    assert_demo_only()
    if os.environ.get("RENDER") and not database_url():
        raise RuntimeError("DATABASE_URL est obligatoire sur Render : le disque est éphémère.")
    engine = Engine()

    async def _boot():
        try:
            await engine.start()
        except Exception as exc:  # noqa: BLE001
            log.exception("Démarrage moteur: %s", exc)
            if engine:
                engine.last_error = str(exc)

    boot_task = None
    if os.environ.get("SFK_SKIP_ENGINE") != "1":
        boot_task = asyncio.create_task(_boot())
    keep_task = asyncio.create_task(_keep_alive())
    yield
    if boot_task is not None:
        boot_task.cancel()
    keep_task.cancel()
    if engine:
        await engine.stop_engine()


async def _keep_alive() -> None:
    """Render free s'endort sans trafic entrant. Ping public toutes les 5 minutes."""
    url = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if not url:
        return
    import aiohttp

    target = f"{url}/healthz"
    # Premier ping rapide, puis toutes les 5 minutes, avant la veille Render à 15 minutes.
    delay = 20
    while True:
        await asyncio.sleep(delay)
        delay = 300
        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(target) as resp:
                    if resp.status >= 500:
                        log.warning("keep-alive HTTP %s", resp.status)
        except Exception as exc:  # noqa: BLE001
            log.warning("keep-alive: %s", exc)


app = FastAPI(title="SONFACK SFK", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/healthz")
async def healthz():
    if engine is None:
        return JSONResponse({"ok": False, "mode": "DEMO", "name": "SONFACK SFK"}, status_code=503)
    body = engine.health()
    # Render exige un 2xx dès que le processus écoute. La fraîcheur marché reste dans "ok".
    alive = bool(engine.started and body.get("db_ok", True))
    if database_url() and not body.get("db_ok", False):
        alive = False
    return JSONResponse(body, status_code=200 if alive else 503)


@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
async def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript", headers={"Service-Worker-Allowed": "/"})


@app.get("/api/push/key")
async def push_key(request: Request):
    if not _authed(request):
        return JSONResponse({"error": "auth"}, status_code=401)
    assert engine is not None
    return {"publicKey": public_key(engine.journal)}


@app.post("/api/push/subscribe")
async def push_subscribe(request: Request):
    if not _authed(request):
        return JSONResponse({"error": "auth"}, status_code=401)
    assert engine is not None
    payload = await request.json()
    save_subscription(engine.journal, payload)
    return {"ok": True}


@app.get("/login", response_class=HTMLResponse)
async def login_page():
    return (STATIC_DIR / "login.html").read_text(encoding="utf-8")


@app.post("/login")
async def login(password: str = Form(...)):
    expected = _password()
    if not expected or not hmac.compare_digest(password, expected):
        return HTMLResponse(
            (STATIC_DIR / "login.html").read_text(encoding="utf-8").replace(
                "<!--ERR-->", "<p class='err'>Mot de passe incorrect.</p>"
            ),
            status_code=401,
        )
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie(SESSION_COOKIE, _make_session(), httponly=True, samesite="lax", max_age=60 * 60 * 24 * 14)
    return resp


@app.get("/logout")
async def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    if not _authed(request):
        return RedirectResponse("/login", status_code=303)
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/api/state")
async def api_state(request: Request):
    if not _authed(request):
        return JSONResponse({"error": "auth"}, status_code=401)
    assert engine is not None
    return engine.snapshot()


@app.post("/api/stop")
async def api_stop(request: Request):
    if not _authed(request):
        return JSONResponse({"error": "auth"}, status_code=401)
    assert engine is not None
    engine.journal.set_kv("manual_stop", True)
    await engine.halt_and_flatten()
    return {"ok": True, "buys_halted": True}


@app.post("/api/resume")
async def api_resume(request: Request):
    if not _authed(request):
        return JSONResponse({"error": "auth"}, status_code=401)
    assert engine is not None
    engine.journal.set_kv("manual_stop", False)
    await engine.resume_buying()
    return {"ok": True, "buys_halted": engine.buys_halted}


@app.get("/api/grok/market")
async def api_grok_market(request: Request):
    if not _grok_authed(request):
        return JSONResponse({"ok": False, "error": "auth"}, status_code=401)
    assert engine is not None
    return engine.grok_market()


@app.post("/api/grok/buy")
async def api_grok_buy(request: Request):
    if not _grok_authed(request):
        return JSONResponse({"ok": False, "error": "auth"}, status_code=401)
    assert engine is not None
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "JSON invalide"}, status_code=400)
    result = await engine.grok_buy(
        str(payload.get("symbol") or ""),
        payload.get("usdt"),
        payload.get("tp_pct"),
        payload.get("sl_pct"),
        str(payload.get("reason") or ""),
    )
    return JSONResponse(result, status_code=200 if result.get("ok") else 409)


@app.post("/api/grok/sell")
async def api_grok_sell(request: Request):
    if not _grok_authed(request):
        return JSONResponse({"ok": False, "error": "auth"}, status_code=401)
    assert engine is not None
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "JSON invalide"}, status_code=400)
    result = await engine.grok_sell(str(payload.get("symbol") or ""), str(payload.get("reason") or ""))
    return JSONResponse(result, status_code=200 if result.get("ok") else 409)


@app.post("/api/grok/note")
async def api_grok_note(request: Request):
    if not _grok_authed(request):
        return JSONResponse({"ok": False, "error": "auth"}, status_code=401)
    assert engine is not None
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "JSON invalide"}, status_code=400)
    result = engine.grok_note(str(payload.get("text") or ""))
    return JSONResponse(result, status_code=200 if result.get("ok") else 409)


@app.post("/api/proof-trade")
async def api_proof_trade(request: Request):
    if not _authed(request):
        return JSONResponse({"error": "auth"}, status_code=401)
    assert engine is not None
    if (not engine.paper) and (not engine.keys_present):
        return JSONResponse(
            {
                "ok": False,
                "error": "Clés API démo absentes : preuve démo refusée, aucun ordre envoyé",
            },
            status_code=409,
        )
    try:
        proof = await engine.proof_trade()
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=502)
    return proof


@app.websocket("/ws")
async def ws_state(ws: WebSocket):
    token = ws.cookies.get(SESSION_COOKIE)
    if not _valid_session(token):
        await ws.close(code=4401)
        return
    await ws.accept()
    try:
        while True:
            assert engine is not None
            await ws.send_json(engine.snapshot())
            await ws.receive_text()
    except WebSocketDisconnect:
        return
    except Exception:
        return


def run() -> None:
    import uvicorn

    port = int(os.environ.get("PORT", "10000"))
    uvicorn.run("sonfack_sfk.main:app", host="0.0.0.0", port=port, reload=False)


if __name__ == "__main__":
    run()
