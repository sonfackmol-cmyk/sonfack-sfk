from sonfack_sfk.models import Candle


def candle(i, o, h, l, c, v, closed=True):
    open_time = 1_700_000_000_000 + i * 60_000
    return Candle(
        open_time=open_time,
        open=o,
        high=h,
        low=l,
        close=c,
        volume=v,
        close_time=open_time + 59_999,
        quote_volume=v * c,
        closed=closed,
    )


def flat_series(n, price=1.0, volume=100.0, green=False):
    out = []
    for i in range(n):
        if green:
            out.append(candle(i, price, price * 1.01, price * 0.99, price * 1.005, volume))
        else:
            out.append(candle(i, price, price * 1.001, price * 0.999, price, volume))
    return out
