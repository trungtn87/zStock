"""Test máy backtest dài hạn: phí/thuế, giá vốn thật, khớp phiên sau, không nhìn trước, tách đoạn."""
from __future__ import annotations

import math
from datetime import date, timedelta

import pytest

from zstock.backtest.chart import ve_duong_von_png
from zstock.backtest.engine import (
    BacktestConfig,
    chay_backtest_ban,
    chay_backtest_mua,
    lai_rong_sau_phi,
    mo_phong_ban_mot_ma,
    tinh_max_drawdown,
)
from zstock.backtest.rules import (
    build_context,
    make_sig_b2b,
    sig_s1c,
    sig_s2b,
    sig_s2c,
    sig_s3,
)


def _make_bars(closes: list[float], start: date = date(2020, 1, 2)) -> list[dict]:
    bars = []
    d = start
    for c in closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        bars.append({
            "ngay": d.isoformat(),
            "mo": c,
            "cao": c * 1.01,
            "thap": c * 0.99,
            "dong": c,
            "khoi_luong": 1_000_000,
        })
        d += timedelta(days=1)
    return bars


def test_phi_thue_va_lai_rong():
    cfg = BacktestConfig(phi_mua=0.0015, phi_ban=0.0015, thue_ban=0.0010)
    # Mua 100 bán 100 -> phải lỗ đúng ~0,40% phí/thuế
    r = lai_rong_sau_phi(100_000, 100_000, cfg)
    assert math.isclose(r, -0.3994, abs_tol=0.002)
    # Mua 100 bán 110 -> lãi ~9,56%
    r2 = lai_rong_sau_phi(100_000, 110_000, cfg)
    assert 9.5 < r2 < 9.6


def test_max_drawdown():
    assert tinh_max_drawdown([100, 120, 90, 110]) == pytest.approx(-25.0)
    assert tinh_max_drawdown([100, 105, 110]) == 0.0
    assert tinh_max_drawdown([]) == 0.0


def test_lenh_ban_khop_o_phien_sau_t_cong_1_va_chi_ban_khi_lai_that():
    # Tạo 300 phiên tăng đều để chắc chắn có lãi, rồi đặt giá mở cửa phiên t+1 khác giá đóng cửa phiên t
    closes = [100.0 + i * 0.5 for i in range(60)]
    bars = _make_bars(closes)
    # Phiên t=25 có tín hiệu bán, giá đóng cửa 112.5; phiên t+1=26 giá mở cửa nhảy lên 200.0
    bars[26]["mo"] = 200.0
    bars[26]["dong"] = 200.0
    ctx = build_context(bars)

    def sell_at_25(c, i):
        return i == 25

    cfg = BacktestConfig(phi_mua=0.0015, phi_ban=0.0015, thue_ban=0.001, gia_khop="mo", min_bars=5, ty_le_dca_thang=1.0)
    res = mo_phong_ban_mot_ma(bars, ctx, sell_at_25, cfg)
    assert res["so_tin_hieu"] == 1 and res["so_giao_dich"] == 1
    # Lãi giao dịch phải xấp xỉ từ giá mua đầu kỳ (~100.5) tới giá MỞ CỬA phiên 26 (200.0), không phải đóng cửa 25
    assert res["trades"][0] > 80.0

    # Nếu đang LỖ (giảm đều) -> tuyệt đối KHÔNG được báo bán
    down_bars = _make_bars([100.0 - i * 0.5 for i in range(60)])
    down_ctx = build_context(down_bars)
    res_loss = mo_phong_ban_mot_ma(down_bars, down_ctx, lambda c, i: True, cfg)
    assert res_loss["so_tin_hieu"] == 0 and res_loss["so_giao_dich"] == 0


def test_khong_nhin_truoc_tuong_lai_swing_high():
    # Nếu thay đổi tương lai sau phiên i -> tín hiệu tại phiên i phải GIỐNG HỆT
    closes_a = [100.0 + math.sin(i / 4.0) * 10.0 for i in range(160)]
    closes_b = closes_a[:130] + [c * 2.5 for c in closes_a[130:]]
    ba = _make_bars(closes_a)
    bb = _make_bars(closes_b)
    ca = build_context(ba)
    cb = build_context(bb)
    for fn in (sig_s1c, sig_s2b, sig_s2c, sig_s3, make_sig_b2b(0.08)):
        for i in range(130):
            assert fn(ca, i) == fn(cb, i)


def test_tach_doan_train_test_va_mo_phong_mua():
    bars = _make_bars([100.0 + math.sin(i / 3.0) * 12.0 for i in range(400)], start=date(2021, 1, 4))
    hist = {"AAA": bars}
    ctxs = {"AAA": build_context(bars)}
    cfg = BacktestConfig(min_bars=50)

    train = chay_backtest_ban(hist, ctxs, "S2b", sig_s2b, cfg, den_ngay="2021-12-31", tinh_ngau_nhien=True)
    test = chay_backtest_ban(hist, ctxs, "S2b", sig_s2b, cfg, tu_ngay="2022-01-01", tinh_ngau_nhien=True)
    assert train["dates"] and all(d <= "2021-12-31" for d in train["dates"])
    assert test["dates"] and all(d >= "2022-01-01" for d in test["dates"])

    bm = chay_backtest_mua(hist, ctxs, "Base", None, cfg, hold_days=10)
    assert bm["so_tin_hieu"] > 0 and bm["giao_dich"]["so_lenh"] == bm["so_tin_hieu"]


def test_ve_duong_von_png(tmp_path):
    p = tmp_path / "eq.png"
    ve_duong_von_png(
        ["2020-01-01", "2020-06-01", "2021-01-01"],
        [("BH", [100.0, 110.0, 125.0], (40, 50, 65)), ("S2B", [100.0, 108.0, 118.0], (35, 130, 210))],
        p,
    )
    data = p.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) > 500
