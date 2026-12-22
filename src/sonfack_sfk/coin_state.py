"""État d'un coin. Un coin a un seul état à la fois.

Ordre : SIGNAL > ATTENTE H > ATTENTE REPLI > ENTRÉE > EN POSITION > TERMINÉ, ou ANNULÉ.
Après ANNULÉ ou TERMINÉ, le coin redevient immédiatement disponible pour un nouveau SIGNAL.
"""

from __future__ import annotations

SIGNAL = "SIGNAL"
ATTENTE_H = "ATTENTE H"
ATTENTE_REPLI = "ATTENTE REPLI"
ENTREE = "ENTRÉE"
EN_POSITION = "EN POSITION"
TERMINE = "TERMINÉ"
ANNULE = "ANNULÉ"

STATES = (SIGNAL, ATTENTE_H, ATTENTE_REPLI, ENTREE, EN_POSITION, TERMINE, ANNULE)

# Transitions autorisées. Rester dans le même état est permis.
ALLOWED: dict[str, frozenset[str]] = {
    "": frozenset({SIGNAL}),
    TERMINE: frozenset({SIGNAL}),
    ANNULE: frozenset({SIGNAL}),
    SIGNAL: frozenset({SIGNAL, ATTENTE_H, ANNULE}),
    ATTENTE_H: frozenset({ATTENTE_H, ATTENTE_REPLI, ANNULE}),
    ATTENTE_REPLI: frozenset({ATTENTE_REPLI, ENTREE, ANNULE}),
    ENTREE: frozenset({ENTREE, ATTENTE_REPLI, EN_POSITION, ANNULE}),
    EN_POSITION: frozenset({EN_POSITION, TERMINE}),
}

ACTIVE = frozenset({SIGNAL, ATTENTE_H, ATTENTE_REPLI, ENTREE, EN_POSITION})


class CoinStateError(ValueError):
    """Transition interdite, ou état inconnu."""


class CoinBook:
    """Un état par symbole. Refuse toute transition hors de l'ordre."""

    def __init__(self) -> None:
        self._states: dict[str, str] = {}

    def get(self, symbol: str) -> str:
        return self._states.get(symbol, "")

    def restore(self, symbol: str, state: str) -> str:
        """Reprise après coupure. Pose l'état sans rejouer le cycle."""
        if state not in STATES:
            raise CoinStateError(f"{symbol}: état inconnu {state}")
        self._states[symbol] = state
        return state

    def move(self, symbol: str, state: str) -> str:
        if state not in STATES:
            raise CoinStateError(f"{symbol}: état inconnu {state}")
        current = self._states.get(symbol, "")
        if state == current:
            return current
        allowed = ALLOWED.get(current, frozenset())
        if state not in allowed:
            raise CoinStateError(f"{symbol}: transition interdite {current or 'aucun'} -> {state}")
        self._states[symbol] = state
        return state

    def rows(self) -> list[dict[str, str]]:
        return [{"symbol": symbol, "etat": state} for symbol, state in sorted(self._states.items())]
