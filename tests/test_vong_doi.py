"""Test mô phỏng chiến lược vòng đời (theo từng phần/lot)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from zstock.backtest.vong_doi import (
    VongDoiConfig,
    chay_backtest_vong_doi,
    mo_phong_danh_muc_tuan_tu,
    mo_phong_mot_vong_doi,
)


def _bars_from_closes(closes: list[float], start: date = date(2020, 1, 2)) -> list[dict]:
    out = []
    d = start
    for c in closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append({"ngay": d.isoformat(), "mo": c, "cao": c, "thap": c, "dong": c, "khoi_luong": 1_000_000})
        d += timedelta(days=1)
    return out


def test_chot_ngay_khi_tang_10_pct():
    bars = _bars_from_closes([100, 105, 111, 111, 111])
    cfg = VongDoiConfig(muc_chot_loi_pct=10.0, muc_mua_them_pct=10.0, so_lan_mua_them_toi_da=2, phi_mua=0, phi_ban=0, thue_ban=0)
    r = mo_phong_mot_vong_doi(bars, 0, cfg)
    assert r["ket_thuc"] is True and r["co_lai"] is True
    assert r["so_phan_max"] == 1 and r["so_lan_mua_them_tong"] == 0
    assert r["ly_do"] == "chot_loi"
    # Tín hiệu ở phiên 2 (111) -> khớp phiên 3 (111) -> +11% trên phần 1, +3.67% trên vốn max 3 phần
    assert r["roi_tren_tong_chi_pct"] == pytest.approx(11.0, abs=0.05)


def test_mua_them_roi_hoa_von_roi_chot():
    # Phiên 0: mua 1 @ 100
    # Phiên 1: 89 (<= -10%) -> lệnh mua thêm treo -> Phiên 2: mua 2 @ 89 (GV BQ = 94.18)
    # Phiên 3: 95 (>= hoà vốn) -> lệnh bán phần 2 -> Phiên 4: bán phần 2 @ 95
    # Phiên 5: 105 (>= +10% so với GV BQ 94.18) -> lệnh chốt hết -> Phiên 6: bán hết @ 105
    bars = _bars_from_closes([100, 89, 89, 95, 95, 105, 105])
    cfg = VongDoiConfig(
        muc_chot_loi_pct=10.0,
        muc_mua_them_pct=10.0,
        dung_sai_hoa_von_pct=0.0,
        so_lan_mua_them_toi_da=2,
        kieu_gia_von_sau_ban="binh_quan",
        phi_mua=0, phi_ban=0, thue_ban=0,
    )
    r = mo_phong_mot_vong_doi(bars, 0, cfg)
    assert r["ket_thuc"] is True and r["co_lai"] is True
    assert r["so_phan_max"] == 2 and r["so_lan_mua_them_tong"] == 1
    assert r["ket_xe"] is False


def test_mua_them_toi_da_va_danh_dau_ket_xe():
    # Mua 1 @ 100 -> 88 (mua 2 @ 88, GV BQ ~93.6) -> 80 (mua 3 @ 80, GV BQ ~88.6) -> 70 (vẫn giảm, hết trần!)
    bars = _bars_from_closes([100, 88, 88, 80, 80, 70, 65, 60])
    cfg = VongDoiConfig(
        muc_chot_loi_pct=10.0,
        muc_mua_them_pct=10.0,
        so_lan_mua_them_toi_da=2,
        phi_mua=0, phi_ban=0, thue_ban=0,
    )
    r = mo_phong_mot_vong_doi(bars, 0, cfg)
    assert r["ket_thuc"] is False and r["ket_xe"] is True
    assert r["so_phan_max"] == 3 and r["so_lan_mua_them_tong"] == 2
    assert r["ly_do"] == "ket_max_phan"
    assert r["co_lai"] is False


def test_gia_nhay_gap_tu_mua_them_len_chot_loi():
    # Mua 1 @ 100 -> 88 (mua 2 @ 88, GV BQ ~93.6) -> nhảy vọt 110 (>= +10% GV BQ) -> chốt hết luôn!
    bars = _bars_from_closes([100, 88, 88, 110, 110])
    cfg = VongDoiConfig(
        muc_chot_loi_pct=10.0,
        muc_mua_them_pct=10.0,
        so_lan_mua_them_toi_da=2,
        phi_mua=0, phi_ban=0, thue_ban=0,
    )
    r = mo_phong_mot_vong_doi(bars, 0, cfg)
    assert r["ket_thuc"] is True and r["co_lai"] is True
    assert r["so_phan_max"] == 2


def test_so_sanh_binh_quan_vs_lifo_3_phan():
    # Kịch bản 3 phần: mua 100 -> 90 (mua 2) -> 80 (mua 3) -> hồi 92 (bán phần 3) -> đứng yên 92
    # Với binh_quan: GV BQ sau khi bán phần 3 vẫn ~89.2 -> 92 đủ hoà vốn bán tiếp phần 2!
    # Với lifo: phần 1 (100) + phần 2 (90) có GV BQ = 94.7 -> 92 CHƯA đủ hoà vốn nên vẫn giữ 2 phần!
    bars = _bars_from_closes([100, 90, 90, 80, 80, 92, 92, 92, 92])
    c_avg = VongDoiConfig(muc_chot_loi_pct=15, muc_mua_them_pct=10, so_lan_mua_them_toi_da=2, kieu_gia_von_sau_ban="binh_quan", phi_mua=0, phi_ban=0, thue_ban=0)
    c_lifo = VongDoiConfig(muc_chot_loi_pct=15, muc_mua_them_pct=10, so_lan_mua_them_toi_da=2, kieu_gia_von_sau_ban="lifo", phi_mua=0, phi_ban=0, thue_ban=0)
    r_avg = mo_phong_mot_vong_doi(bars, 0, c_avg)
    r_lifo = mo_phong_mot_vong_doi(bars, 0, c_lifo)
    assert r_avg["so_phan_cuoi"] == 1
    assert r_lifo["so_phan_cuoi"] == 2


def test_chay_backtest_va_danh_muc_tuan_tu():
    bars = _bars_from_closes([100 + (i % 20) - 8 for i in range(120)])
    cfg = VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=10, so_lan_mua_them_toi_da=2)
    b = chay_backtest_vong_doi({"AAA": bars}, cfg, kieu_vao="dau_thang")
    assert b["so_vong_doi"] >= 4
    s = mo_phong_danh_muc_tuan_tu({"AAA": bars}, cfg)
    assert s["tong_vong"] >= 1 and 0 < s["von_chiem_dung_max_pct"] <= 100.1
