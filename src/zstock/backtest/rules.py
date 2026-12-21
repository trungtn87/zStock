"""Các chỉ báo và quy tắc ứng viên đúng theo công thức trong `docs/quy-tac-canh-bao.md`.

Tất cả hàm tín hiệu chỉ sử dụng dữ liệu `<= i` (tuyệt đối không nhìn trước tương lai).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable


def sma_series(vals: list[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(vals)
    if len(vals) < n or n <= 0:
        return out
    s = sum(vals[:n])
    out[n - 1] = s / n
    for i in range(n, len(vals)):
        s += vals[i] - vals[i - n]
        out[i] = s / n
    return out


def bb_series(
    vals: list[float],
    n: int = 20,
    k: float = 2.0,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    mid = sma_series(vals, n)
    upper: list[float | None] = [None] * len(vals)
    lower: list[float | None] = [None] * len(vals)
    for i in range(n - 1, len(vals)):
        m = mid[i]
        if m is None:
            continue
        win = vals[i - n + 1 : i + 1]
        var = sum((x - m) ** 2 for x in win) / n
        sd = math.sqrt(var)
        upper[i] = m + k * sd
        lower[i] = m - k * sd
    return upper, mid, lower


def rsi_series(closes: list[float], n: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    avg_g, avg_l = gains / n, losses / n
    out[n] = 100.0 if avg_l == 0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l)
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (n - 1) + max(d, 0.0)) / n
        avg_l = (avg_l * (n - 1) + max(-d, 0.0)) / n
        out[i] = 100.0 if avg_l == 0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l)
    return out


def swing_highs(highs: list[float], left: int = 5, right: int = 5) -> list[tuple[int, float]]:
    pivots: list[tuple[int, float]] = []
    n = len(highs)
    for i in range(left, n - right):
        val = highs[i]
        if all(val >= highs[j] for j in range(i - left, i)) and all(
            val > highs[j] for j in range(i + 1, i + right + 1)
        ):
            pivots.append((i, val))
    return pivots


def is_rejection_candle(bar: dict) -> bool:
    o, h, l, c = bar["mo"], bar["cao"], bar["thap"], bar["dong"]
    rng = h - l
    if rng <= 0:
        return False
    upper_wick = h - max(o, c)
    body = abs(c - o)
    if upper_wick >= max(1.5 * body, 0.35 * rng):
        return True
    if c < o and (c - l) / rng <= 0.4:
        return True
    return False


@dataclass
class IndicatorContext:
    bars: list[dict]
    closes: list[float]
    highs: list[float]
    lows: list[float]
    ma50: list[float | None]
    ma200: list[float | None]
    rsi14: list[float | None]
    bb_upper: list[float | None]
    bb_lower: list[float | None]
    sw_highs: list[tuple[int, float]]


def build_context(bars: list[dict]) -> IndicatorContext:
    closes = [b["dong"] for b in bars]
    highs = [b["cao"] for b in bars]
    lows = [b["thap"] for b in bars]
    bb_u, _, bb_l = bb_series(closes, 20, 2.0)
    return IndicatorContext(
        bars=bars,
        closes=closes,
        highs=highs,
        lows=lows,
        ma50=sma_series(closes, 50),
        ma200=sma_series(closes, 200),
        rsi14=rsi_series(closes, 14),
        bb_upper=bb_u,
        bb_lower=bb_l,
        sw_highs=swing_highs(highs, 5, 5),
    )


def _nearest_confirmed_swing_high(
    sh: list[tuple[int, float]],
    i: int,
    price: float,
    lookback: int = 120,
    right: int = 5,
) -> float | None:
    """Chỉ dùng swing high ĐÃ XÁC NHẬN tại hoặc trước phiên i (`idx + right <= i`)."""
    cands = [val for idx, val in sh if idx + right <= i and i - idx <= lookback and val >= price * 0.97]
    if not cands:
        return None
    return min(cands, key=lambda v: abs(v - price))


# --- Quy tắc BÁN ứng viên (tính trên nến đóng cửa t) ---
def sig_s1c(ctx: IndicatorContext, i: int) -> bool:
    """S1c: Swing High (L=5, R=5, lookback=120) tiệm cận 2% + nến từ chối."""
    r = _nearest_confirmed_swing_high(ctx.sw_highs, i, ctx.closes[i], lookback=120, right=5)
    if r is None:
        return False
    return ctx.highs[i] >= r * 0.98 and ctx.closes[i] < r and is_rejection_candle(ctx.bars[i])


def sig_s2b(ctx: IndicatorContext, i: int) -> bool:
    """S2b: Đóng cửa >= BB Upper(20,2) và RSI(14) >= 70."""
    u = ctx.bb_upper[i]
    rsi = ctx.rsi14[i]
    return u is not None and rsi is not None and ctx.closes[i] >= u and rsi >= 70.0


def sig_s2c(ctx: IndicatorContext, i: int) -> bool:
    """S2c: BB Upper(20,2) + nến từ chối (đóng dưới dải trên)."""
    u = ctx.bb_upper[i]
    return u is not None and ctx.highs[i] >= u and ctx.closes[i] < u and is_rejection_candle(ctx.bars[i])


def sig_s3(ctx: IndicatorContext, i: int) -> bool:
    """S3: Giá hồi từ dưới lên tiệm cận MA200."""
    m200 = ctx.ma200[i]
    if m200 is None or i < 5:
        return False
    return ctx.closes[i - 5] < m200 * 0.97 and ctx.highs[i] >= m200 * 0.98 and ctx.closes[i] <= m200 * 1.01


# --- Quy tắc MUA THÊM ứng viên (tính trên nến đóng cửa t) ---
def make_sig_b2b(drop_pct: float) -> Callable[[IndicatorContext, int], bool]:
    """B2b(X%): Giảm >= X% từ đỉnh 60 phiên + RSI quay lên từ <40 + nến xanh đóng tăng."""

    def _fn(ctx: IndicatorContext, i: int) -> bool:
        if i < 60:
            return False
        peak = max(ctx.highs[i - 60 : i])
        if peak <= 0 or (ctx.closes[i] / peak - 1.0) > -drop_pct:
            return False
        r0, r1 = ctx.rsi14[i - 1], ctx.rsi14[i]
        if r0 is None or r1 is None:
            return False
        return (
            ctx.closes[i] > ctx.closes[i - 1]
            and ctx.closes[i] >= ctx.bars[i]["mo"]
            and r1 > r0
            and r0 < 40.0
        )

    return _fn


def sig_b3b(ctx: IndicatorContext, i: int) -> bool:
    """B3b: RSI(14) cắt lên từ dưới 30 lên >= 30 và đóng cửa tăng."""
    if i < 1:
        return False
    r0, r1 = ctx.rsi14[i - 1], ctx.rsi14[i]
    if r0 is None or r1 is None:
        return False
    return r0 < 30.0 and r1 >= 30.0 and ctx.closes[i] > ctx.closes[i - 1]


QUY_TAC_BAN: dict[str, Callable[[IndicatorContext, int], bool]] = {
    "S1c": sig_s1c,
    "S2b": sig_s2b,
    "S2c": sig_s2c,
    "S3": sig_s3,
}

QUY_TAC_MUA: dict[str, Callable[[IndicatorContext, int], bool]] = {
    "B2b_8": make_sig_b2b(0.08),
    "B2b_10": make_sig_b2b(0.10),
    "B2b_15": make_sig_b2b(0.15),
    "B3b": sig_b3b,
}
