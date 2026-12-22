import pytest

from sonfack_sfk.coin_state import (
    ANNULE,
    ATTENTE_H,
    ATTENTE_REPLI,
    EN_POSITION,
    ENTREE,
    SIGNAL,
    TERMINE,
    CoinBook,
    CoinStateError,
)


def test_coin_follows_the_only_allowed_order():
    book = CoinBook()
    assert book.get("PEPEUSDT") == ""
    assert book.move("PEPEUSDT", SIGNAL) == SIGNAL
    assert book.move("PEPEUSDT", ATTENTE_H) == ATTENTE_H
    assert book.move("PEPEUSDT", ATTENTE_REPLI) == ATTENTE_REPLI
    assert book.move("PEPEUSDT", ENTREE) == ENTREE
    assert book.move("PEPEUSDT", EN_POSITION) == EN_POSITION
    assert book.move("PEPEUSDT", TERMINE) == TERMINE
    assert book.rows() == [{"symbol": "PEPEUSDT", "etat": TERMINE}]
    assert book.move("PEPEUSDT", SIGNAL) == SIGNAL


def test_coin_can_cancel_before_the_position():
    book = CoinBook()
    book.move("WIFUSDT", SIGNAL)
    book.move("WIFUSDT", ATTENTE_H)
    book.move("WIFUSDT", ATTENTE_REPLI)
    assert book.move("WIFUSDT", ANNULE) == ANNULE
    assert book.move("WIFUSDT", SIGNAL) == SIGNAL


def test_entry_can_return_to_waiting_if_the_candle_is_no_longer_an_entry():
    book = CoinBook()
    book.move("BONKUSDT", SIGNAL)
    book.move("BONKUSDT", ATTENTE_H)
    book.move("BONKUSDT", ATTENTE_REPLI)
    book.move("BONKUSDT", ENTREE)
    assert book.move("BONKUSDT", ATTENTE_REPLI) == ATTENTE_REPLI


def test_one_state_and_illegal_jump_is_refused():
    book = CoinBook()
    book.move("PEPEUSDT", SIGNAL)
    with pytest.raises(CoinStateError):
        book.move("PEPEUSDT", EN_POSITION)
    with pytest.raises(CoinStateError):
        book.move("PEPEUSDT", ATTENTE_REPLI)
    assert book.get("PEPEUSDT") == SIGNAL
    book.move("DOGEUSDT", SIGNAL)
    assert book.get("PEPEUSDT") == SIGNAL
    assert book.get("DOGEUSDT") == SIGNAL


def test_position_cannot_be_cancelled():
    book = CoinBook()
    book.restore("PEPEUSDT", EN_POSITION)
    with pytest.raises(CoinStateError):
        book.move("PEPEUSDT", ANNULE)
    assert book.get("PEPEUSDT") == EN_POSITION


def test_cancelled_coin_is_immediately_available():
    book = CoinBook()
    book.move("PEPEUSDT", SIGNAL)
    book.move("PEPEUSDT", ATTENTE_H)
    book.move("PEPEUSDT", ANNULE)
    assert book.move("PEPEUSDT", SIGNAL) == SIGNAL
