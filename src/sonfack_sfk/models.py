"""Modèles partagés : bougies, verdicts d'agents, positions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class Candle:
    open_time: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    close_time: int
    quote_volume: float = 0.0
    closed: bool = True

    @property
    def is_green(self) -> bool:
        return self.close > self.open


@dataclass(frozen=True)
class AgentVerdict:
    agent: str
    yes: bool
    reason: str
    setup: str = ""
    rule: str = ""
    value: str = ""
    threshold: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "decision": "OUI" if self.yes else "NON",
            "reason": self.reason,
            "setup": self.setup,
            "rule": self.rule,
            "value": self.value,
            "threshold": self.threshold,
        }


@dataclass
class BookTop:
    bid: float
    ask: float
    bid_qty: float = 0.0
    ask_qty: float = 0.0
    ts_ms: int = 0

    @property
    def mid(self) -> float:
        if self.bid <= 0 or self.ask <= 0:
            return 0.0
        return (self.bid + self.ask) / 2.0

    @property
    def spread_pct(self) -> float:
        mid = self.mid
        if mid <= 0:
            return 999.0
        return (self.ask - self.bid) / mid * 100.0


@dataclass
class Signal:
    symbol: str
    candle: Candle
    volume_ratio: float
    created_ms: int
    breakout_level: Optional[float] = None
    candles_waited: int = 0
    retest_seen: bool = False
    ema_touch_seen: bool = False
    setup: str = ""
    bought: bool = False
    entry_close: Optional[float] = None


@dataclass
class Position:
    symbol: str
    qty: float
    entry_price: float
    entry_quote: float
    entry_fee: float
    opened_ms: int
    order_id: Optional[int] = None
    client_order_id: str = ""
    oco_list_id: Optional[int] = None
    tp_price: float = 0.0
    sl_price: float = 0.0
    sl_moved: bool = False
    remaining_qty: float = 0.0
    proof: bool = False
    status: str = "OPEN"
    setup: str = ""
    tp_pct: float = 2.7
    sl_pct: float = 1.5
    max_hold_seconds: int = 15 * 60

    def __post_init__(self) -> None:
        if self.remaining_qty <= 0:
            self.remaining_qty = self.qty


@dataclass
class ClosedTrade:
    symbol: str
    qty: float
    entry_price: float
    exit_price: float
    entry_quote: float
    exit_quote: float
    fees: float
    pnl_net: float
    opened_ms: int
    closed_ms: int
    reason: str
    proof: bool = False
    buy_order_id: Optional[int] = None
    sell_order_id: Optional[int] = None


@dataclass
class MarketSnapshot:
    symbol: str
    last_price: float
    last_event_ms: int
    candles_m1: list[Candle] = field(default_factory=list)
    candles_m5: list[Candle] = field(default_factory=list)
    candles_m15: list[Candle] = field(default_factory=list)
    candles_h1: list[Candle] = field(default_factory=list)
    book: Optional[BookTop] = None
    asks: list[tuple[float, float]] = field(default_factory=list)
    quote_volume_24h: float = 0.0
    status: str = "TRADING"
    price_15m_ago: Optional[float] = None
