"""Configuration verrouillée : Binance Spot DEMO uniquement.

Le passage en réel est impossible sans modification du code ET accord explicite
du propriétaire. Les endpoints de production sont refusés au démarrage.
"""

from __future__ import annotations

import os
from pathlib import Path

# --- Verrou démo (ne pas modifier sans accord écrit du propriétaire) ---
TRADING_MODE = "DEMO"
LIVE_TRADING_HARD_LOCK = True
ALLOW_LIVE_TRADING = False

DEMO_REST_BASE = "https://demo-api.binance.com"
DEMO_REST_API = "https://demo-api.binance.com/api"
DEMO_WS_API = "wss://demo-ws-api.binance.com/ws-api/v3"
DEMO_STREAM = "wss://demo-stream.binance.com/ws"
DEMO_STREAM_COMBINED = "wss://demo-stream.binance.com/stream"

# Hôtes de production interdits pour les ordres et les flux de compte.
# Les données de marché publiques (sans clé, sans ordre) sont autorisées en mode papier.
FORBIDDEN_LIVE_HOSTS = (
    "api.binance.com",
    "api-gcp.binance.com",
    "api1.binance.com",
    "api2.binance.com",
    "api3.binance.com",
    "api4.binance.com",
    "ws-api.binance.com",
    "stream.binance.com",
)

# Données de marché publiques, sans clé API. Jamais utilisées pour un ordre.
PUBLIC_REST_BASES = (
    "https://api.binance.com/api",
    "https://data-api.binance.vision/api",
)
PUBLIC_STREAM_BASES = (
    "wss://stream.binance.com:9443/ws",
    "wss://data-stream.binance.vision/ws",
)
PUBLIC_MARKET_PATHS = (
    "/v3/ping",
    "/v3/exchangeInfo",
    "/v3/klines",
    "/v3/depth",
    "/v3/ticker/bookTicker",
    "/v3/ticker/24hr",
    "/v3/ticker/price",
)

# --- Capital et règles (seuils exacts du cahier des charges) ---
BOT_CAPITAL_USDT = 100.0
POSITION_SIZE_USDT = 20.0
MAX_POSITIONS = 2
MAX_POSITIONS_PER_PAIR = 1
FEE_RATE = 0.001  # 0,1 % par ordre

SCOUT_VOLUME_MULT = 3.0
SCOUT_VOLUME_LOOKBACK = 20

FILTER_MIN_QUOTE_VOLUME_24H = 5_000_000.0
FILTER_MAX_SPREAD_PCT = 0.15
FILTER_MIN_ASK_USDT_WITHIN_PCT = 0.5
FILTER_MIN_ASK_USDT = 2_000.0
FILTER_MAX_RISE_15M_PCT = 8.0

MARKET_MEME_DROP_15M_PCT = 2.0
BACKTEST_SLIPPAGE = 0.0005  # 0,05 %

TREND_EMA_FAST = 9
TREND_EMA_SLOW = 21
TREND_EMA_M15 = 50

# Stratégie unique : repli Fibonacci V3. Zone 38,2–61,8 %.
FIB_LOOKBACK = 20
FIB_MIN_IMPULSE_PCT = 2.0
FIB_LEVEL_382 = 0.382
FIB_LEVEL_500 = 0.500
FIB_LEVEL_618 = 0.618
FIB_LEVEL_786 = 0.786
FIB_CONFIRM_CANDLES = 2
FIB_H_WINDOW = 20
FIB_ENTRY_WINDOW = 20
KLINE_BOOTSTRAP = 200
MASTER_MAX_ABOVE_ENTRY_PCT = 0.3

EXIT_TP_PCT = 2.7
EXIT_SL_PCT = 1.5
EXIT_TRAIL_TRIGGER_PCT = 1.5
EXIT_TRAIL_SL_PCT = 0.3
EXIT_MAX_HOLD_SECONDS = 15 * 60
GROK_MAX_HOLD_SECONDS = 24 * 60 * 60
GROK_SLIPPAGE = 0.0005  # 0,05 %
GROK_MAX_USDT = 20.0
GROK_TP_PCT = 3.0
GROK_SL_PCT = 1.5
BTC_CONTEXT_SYMBOL = "BTCUSDT"

RISK_CONSECUTIVE_LOSSES = 2
RISK_CONSECUTIVE_PAUSE_SECONDS = 15 * 60
RISK_DAILY_LOSS_PAUSE_USDT = 5.0
RISK_DAILY_LOSS_PAUSE_SECONDS = 60 * 60
RISK_DAILY_LOSS_STOP_USDT = 10.0

DAILY_TARGET_USDT = 30.0
KUWAIT_TZ = "Asia/Kuwait"

DATA_MAX_AGE_SECONDS = 3.0
DECISION_LATENCY_BUDGET_MS = 200.0

MEME_LIST_PATH = Path(__file__).resolve().parents[2] / "data" / "meme_coins.json"
RUNTIME_DIR = Path(os.environ.get("RUNTIME_DIR", "data/runtime"))
DATABASE_PATH = Path(os.environ.get("DATABASE_PATH", str(RUNTIME_DIR / "sonfack.sqlite")))

PROOF_TRADE_QUOTE_USDT = 20.0  # preuve papier : 20 USDT sur le carnet réel
DEMO_PROOF_TRADE_QUOTE_USDT = 6.0  # preuve compte démo, secondaire


class LiveTradingLockedError(RuntimeError):
    """Levée si une tentative de passage en réel est détectée."""


def assert_demo_only() -> None:
    """Refuse tout endpoint de production. Appelé au démarrage et avant chaque ordre."""
    if TRADING_MODE != "DEMO" or not LIVE_TRADING_HARD_LOCK or ALLOW_LIVE_TRADING:
        raise LiveTradingLockedError(
            "Passage en réel impossible sans l'accord explicite du propriétaire."
        )
    mode_env = os.environ.get("TRADING_MODE", "DEMO").strip().upper()
    if mode_env not in ("", "DEMO"):
        raise LiveTradingLockedError(
            "TRADING_MODE doit rester DEMO. Le réel est verrouillé."
        )
    live_flag = os.environ.get("ALLOW_LIVE_TRADING", "").strip().lower()
    if live_flag in ("1", "true", "yes", "oui"):
        raise LiveTradingLockedError(
            "ALLOW_LIVE_TRADING est refusé. Le réel est verrouillé."
        )
    for url in (DEMO_REST_BASE, DEMO_REST_API, DEMO_WS_API, DEMO_STREAM, DEMO_STREAM_COMBINED):
        lowered = url.lower()
        if "demo-" not in lowered and "demo." not in lowered:
            raise LiveTradingLockedError(f"Endpoint non démo refusé : {url}")
        for host in FORBIDDEN_LIVE_HOSTS:
            if host in lowered and "demo" not in lowered:
                raise LiveTradingLockedError(f"Hôte de production refusé : {url}")


def load_secret(name: str, default: str = "") -> str:
    """Lit un secret depuis l'environnement ou un fichier protégé."""
    value = os.environ.get(name, "").strip()
    if value:
        return value
    secrets_file = os.environ.get("SECRETS_FILE", "").strip()
    candidates = []
    if secrets_file:
        candidates.append(Path(secrets_file))
    candidates.extend(
        [
            Path("/etc/secrets/sonfack.env"),
            Path("secrets/sonfack.env"),
            RUNTIME_DIR / "secrets.env",
        ]
    )
    for path in candidates:
        if path.is_file():
            try:
                mode = path.stat().st_mode & 0o777
                if mode & 0o077:
                    # Fichier trop ouvert : on refuse de le lire.
                    continue
                for line in path.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, val = line.split("=", 1)
                    if key.strip() == name:
                        return val.strip().strip('"').strip("'")
            except OSError:
                continue
    return default


def execution_mode() -> str:
    """Défaut : PAPER, fills virtuels sur le carnet réel.

    DEMO_ACCOUNT n'est actif que si EXECUTION_MODE le demande ET si les deux clés démo sont présentes.
    Les clés seules ne quittent pas le papier. Le réel reste verrouillé.
    """
    assert_demo_only()
    raw = os.environ.get("EXECUTION_MODE", "PAPER").strip().upper()
    if raw in ("", "PAPER", "PAPER_TRADING", "VIRTUAL"):
        return "PAPER"
    if raw in ("DEMO_ACCOUNT", "DEMO"):
        key, secret = binance_credentials()
        if key and secret:
            return "DEMO_ACCOUNT"
        return "PAPER"
    raise LiveTradingLockedError(
        "EXECUTION_MODE doit être PAPER ou DEMO_ACCOUNT. Le réel est verrouillé."
    )


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "").strip()


def strategy_mode() -> str:
    """V3 = entrées Fibonacci automatiques. GROK = décisions discrétionnaires via l'API.

    Défaut : GROK. L'exécution reste PAPER. Le réel reste verrouillé.
    """
    raw = os.environ.get("STRATEGY_MODE", "GROK").strip().upper()
    if raw in ("", "GROK"):
        return "GROK"
    if raw == "V3":
        return "V3"
    raise LiveTradingLockedError("STRATEGY_MODE doit être V3 ou GROK.")


def strategy_label() -> str:
    """Libellé dashboard du mode actif."""
    if strategy_mode() == "GROK":
        return "Mode GROK : décisions discrétionnaires, exécution papier"
    return "Stratégie unique : repli Fibonacci V3"


def zone_label() -> str:
    return "ZONE : 38,2 % – 61,8 %"


def assert_public_market_url(url: str) -> None:
    """Autorise uniquement une lecture de marché publique, jamais un ordre."""
    lowered = url.lower()
    if "ws-api" in lowered or "/order" in lowered or "userdata" in lowered:
        raise LiveTradingLockedError(f"Ordre ou flux de compte refusé sur données publiques : {url}")
    allowed = False
    for base in PUBLIC_REST_BASES + PUBLIC_STREAM_BASES:
        if lowered.startswith(base.lower()):
            allowed = True
            break
    if not allowed:
        raise LiveTradingLockedError(f"Hôte de marché public refusé : {url}")
    if lowered.startswith("http"):
        path = "/" + lowered.split("/api/", 1)[-1].split("?", 1)[0] if "/api/" in lowered else ""
        allowed_paths = {item.lower() for item in PUBLIC_MARKET_PATHS}
        if path and path.lower() not in allowed_paths:
            raise LiveTradingLockedError(f"Chemin de marché public refusé : {url}")


def dashboard_password() -> str:
    return load_secret("DASHBOARD_PASSWORD")


def binance_credentials() -> tuple[str, str]:
    return load_secret("BINANCE_API_KEY"), load_secret("BINANCE_API_SECRET")


def telegram_credentials() -> tuple[str, str]:
    return load_secret("TELEGRAM_BOT_TOKEN"), load_secret("TELEGRAM_CHAT_ID")
