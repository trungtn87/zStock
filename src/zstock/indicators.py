"""Chỉ báo kỹ thuật thuần Python: RSI, MACD, MA, ATR, Bollinger Bands."""
from __future__ import annotations

import math


def sma(values: list[float], n: int) -> float | None:
    if len(values) < n:
        return None
    return sum(values[-n:]) / n


def ema_series(values: list[float], n: int) -> list[float]:
    if not values:
        return []
    k = 2 / (n + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi(closes: list[float], n: int = 14) -> float | None:
    if len(closes) <= n:
        return None
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    avg_g, avg_l = gains / n, losses / n
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (n - 1) + max(d, 0)) / n
        avg_l = (avg_l * (n - 1) + max(-d, 0)) / n
    if avg_l == 0:
        return 100.0
    return 100 - 100 / (1 + avg_g / avg_l)


def macd(closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9):
    if len(closes) < slow + signal:
        return None
    line = [a - b for a, b in zip(ema_series(closes, fast), ema_series(closes, slow))]
    sig = ema_series(line, signal)
    return {"macd": line[-1], "signal": sig[-1], "histogram": line[-1] - sig[-1]}


def atr(highs: list[float], lows: list[float], closes: list[float], n: int = 14) -> float | None:
    if len(closes) <= n:
        return None
    trs = [
        max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        for i in range(1, len(closes))
    ]
    a = sum(trs[:n]) / n
    for tr in trs[n:]:
        a = (a * (n - 1) + tr) / n
    return a


def bollinger(closes: list[float], n: int = 20, k: float = 2.0) -> dict | None:
    if len(closes) < n or n <= 0:
        return None
    win = closes[-n:]
    mid = sum(win) / n
    var = sum((c - mid) ** 2 for c in win) / n
    sd = math.sqrt(max(0.0, var))
    return {"middle": mid, "upper": mid + k * sd, "lower": mid - k * sd, "std": sd}


def tat_ca(bars: list[dict]) -> dict:
    closes = [b["dong"] for b in bars]
    highs = [b["cao"] for b in bars]
    lows = [b["thap"] for b in bars]

    def r(x):
        return None if x is None else round(x, 2)

    m = macd(closes)
    bb = bollinger(closes)
    return {
        "rsi14": r(rsi(closes)),
        "macd": None if m is None else {k: r(v) for k, v in m.items()},
        "bb20": None if bb is None else {k: r(v) for k, v in bb.items()},
        "ma20": r(sma(closes, 20)),
        "ma50": r(sma(closes, 50)),
        "ma200": r(sma(closes, 200)),
        "atr14": r(atr(highs, lows, closes)),
        "so_phien": len(closes),
    }
