"""Kiểm thử Phần A (theo dõi từng phần/lot) và Phần C (quy tắc ChienLuocVongDoi chạy live)."""
from __future__ import annotations

import json
import logging
import sqlite3
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from zstock import config, danh_muc, db, notify, quy_tac, theo_doi, vong_doi
from zstock.backtest.vong_doi import VongDoiConfig, mo_phong_mot_vong_doi
from zstock.data_ssi import NGUON_SSI, ProviderError

FAKE_WEBHOOK = "https://discord.example.invalid/api/webhooks/000000000000000000/FAKE_TOKEN_VONG_DOI_123456"

OWNER_PARAMS = {
    "chua_xac_nhan": False,
    "kieu_gia_von_sau_ban": "binh_quan",
    "muc_chot_loi_pct": 10.0,
    "muc_mua_them_pct": 10.0,
    "dung_sai_hoa_von_pct": 0.0,
    "so_lan_mua_them_toi_da": 3,
    "so_luong_moi_phan": 100,
    "phi_mua": 0.0015,
    "phi_ban": 0.0015,
    "thue_ban": 0.0010,
}


class _FakeResp:
    status = 204

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _bat_quy_tac(params: dict | None = None, ghi_quy_tac_json: bool = True) -> None:
    if ghi_quy_tac_json:
        config.quy_tac_config_path().write_text(
            json.dumps({"quy_tac_bat": [vong_doi.TEN_QUY_TAC]}),
            encoding="utf-8",
        )
    if params is not None:
        config.chien_luoc_config_path().write_text(
            json.dumps(params, ensure_ascii=False),
            encoding="utf-8",
        )


def _doc_outbox() -> list[dict]:
    p = notify.outbox_path()
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def _doc_discord_outbox() -> list[dict]:
    p = config.discord_outbox_path()
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


class _PriceProv:
    nguon = NGUON_SSI

    def __init__(self, prices: dict[str, float | Exception]):
        self.prices = prices

    def gia_hien_tai(self, ma: str) -> dict:
        v = self.prices[ma]
        if isinstance(v, Exception):
            raise v
        return {"ma": ma, "ngay": "2026-12-22", "gia": v, "nguon": NGUON_SSI}


def test_file_mau_chien_luoc_dung_tham_so_owner_chot():
    sample = Path(__file__).resolve().parent.parent / "chien_luoc.example.json"
    cfg = vong_doi.doc_cau_hinh_chien_luoc(sample)
    assert cfg is not None
    assert cfg.kieu_gia_von_sau_ban == "binh_quan"
    assert cfg.muc_chot_loi_pct == 10.0
    assert cfg.muc_mua_them_pct == 10.0
    assert cfg.dung_sai_hoa_von_pct == 0.0
    assert cfg.so_lan_mua_them_toi_da == 3
    assert cfg.so_luong_moi_phan == 100
    assert cfg.phi_mua == 0.0015
    assert cfg.phi_ban == 0.0015
    assert cfg.thue_ban == 0.0010


def test_migration_an_toan_tao_bang_vong_doi_cho_db_cu(tmp_path):
    old_db = tmp_path / "old.db"
    c = sqlite3.connect(str(old_db))
    c.executescript(
        """
        CREATE TABLE giao_dich (
          id INTEGER PRIMARY KEY AUTOINCREMENT, ma TEXT NOT NULL,
          mua_ban TEXT NOT NULL, so_luong INTEGER NOT NULL, gia REAL NOT NULL,
          ngay TEXT NOT NULL, tao_luc TEXT NOT NULL DEFAULT (datetime('now','localtime')));
        CREATE TABLE canh_bao (
          id INTEGER PRIMARY KEY AUTOINCREMENT, ma TEXT NOT NULL,
          huong TEXT NOT NULL, gia REAL NOT NULL,
          dang_bat INTEGER NOT NULL DEFAULT 1, da_bao INTEGER NOT NULL DEFAULT 0,
          tao_luc TEXT NOT NULL DEFAULT (datetime('now','localtime')));
        CREATE TABLE theo_doi (
          ma TEXT PRIMARY KEY, ngay_them TEXT NOT NULL DEFAULT (date('now','localtime')),
          ghi_chu TEXT NOT NULL DEFAULT '');
        CREATE TABLE trang_thai_quy_tac (
          ma TEXT NOT NULL, loai_tin_hieu TEXT NOT NULL,
          dang_bat INTEGER NOT NULL DEFAULT 0, cap_nhat_luc TEXT NOT NULL,
          PRIMARY KEY (ma, loai_tin_hieu));
        INSERT INTO giao_dich (ma, mua_ban, so_luong, gia, ngay) VALUES ('FPT', 'mua', 100, 100000, '2026-01-02');
        INSERT INTO giao_dich (ma, mua_ban, so_luong, gia, ngay) VALUES ('FPT', 'mua', 100, 90000, '2026-01-10');
        """
    )
    c.commit()
    c.close()

    with db.connect(old_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM giao_dich").fetchone()[0] == 2
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "vong_doi" in tables
        res = vong_doi.dong_bo_vong_doi(conn, now=datetime(2026, 12, 22, 10, 0))
        assert res["FPT"]["so_phan"] == 2
        assert res["FPT"]["gv_bq"] == pytest.approx(95_000.0)
        row = conn.execute("SELECT * FROM vong_doi WHERE ma = 'FPT'").fetchone()
        assert row["buoc"] == "mua_them_1_lan"
        assert row["so_phan"] == 2 and row["so_lan_mua_them"] == 1
        assert row["gv_bq"] == pytest.approx(95_000.0)


def test_suy_ra_lot_khop_replay_bao_gom_ban_phan_va_mo_lai_vong():
    rows = [
        {"id": 1, "ma": "HPG", "mua_ban": "mua", "so_luong": 100, "gia": 100_000.0, "ngay": "2026-01-02"},
        {"id": 2, "ma": "HPG", "mua_ban": "mua", "so_luong": 100, "gia": 90_000.0, "ngay": "2026-01-05"},
        {"id": 3, "ma": "HPG", "mua_ban": "mua", "so_luong": 100, "gia": 80_000.0, "ngay": "2026-01-08"},
        # Bán phần mới nhất (lot 3 = 100 cp): binh_quan giữ nguyên GV BQ = 90,000
        {"id": 4, "ma": "HPG", "mua_ban": "ban", "so_luong": 100, "gia": 91_000.0, "ngay": "2026-01-12"},
        # Bán lẻ một nửa lot 2 (50 cp): vẫn còn 2 phần, GV BQ vẫn = 90,000
        {"id": 5, "ma": "HPG", "mua_ban": "ban", "so_luong": 50, "gia": 92_000.0, "ngay": "2026-01-15"},
    ]
    rep = db.replay(rows)["HPG"]
    vd = vong_doi.suy_ra_vong_doi(rows)["HPG"]
    assert vd["so_luong"] == rep["so_luong"] == 150
    assert vd["von"] == pytest.approx(rep["von"])
    assert vd["gv_bq"] == pytest.approx(90_000.0)
    assert vd["da_chot"] == pytest.approx(rep["da_chot"])
    assert vd["so_phan"] == 2
    assert vd["lots"][-1]["so_luong"] == 50

    # Bán hết rồi mở vòng mới
    rows.append({"id": 6, "ma": "HPG", "mua_ban": "ban", "so_luong": 150, "gia": 100_000.0, "ngay": "2026-01-20"})
    vd_closed = vong_doi.suy_ra_vong_doi(rows)["HPG"]
    assert vd_closed["so_luong"] == 0 and vd_closed["buoc"] == "da_ket_thuc" and vd_closed["so_vong_da_dong"] == 1

    rows.append({"id": 7, "ma": "HPG", "mua_ban": "mua", "so_luong": 200, "gia": 30_000.0, "ngay": "2026-02-01"})
    vd_new = vong_doi.suy_ra_vong_doi(rows)["HPG"]
    assert vd_new["so_phan"] == 1 and vd_new["buoc"] == "giu_1_phan" and vd_new["gv_bq"] == pytest.approx(30_000.0)

    # Bán quá số đang giữ -> ValueError như replay()
    with pytest.raises(ValueError):
        vong_doi.suy_ra_vong_doi(
            rows + [{"id": 8, "ma": "HPG", "mua_ban": "ban", "so_luong": 201, "gia": 31_000.0, "ngay": "2026-02-02"}]
        )


def _suy_ra_khop_replay(rows):
    vd = vong_doi.suy_ra_vong_doi(rows)
    for ma, vi_the in db.replay(rows).items():
        assert {k: vd[ma][k] for k in vi_the} == vi_the
    return vd


def test_bon_lan_khop_cung_ngay_chi_mot_phan():
    rows = [
        {"id": i, "ma": "FPT", "mua_ban": "mua", "so_luong": 25, "gia": gia, "ngay": "2026-01-02"}
        for i, gia in enumerate([100_000, 99_000, 98_000, 97_000], start=1)
    ]
    vd = _suy_ra_khop_replay(rows[::-1])["FPT"]
    assert vd["so_phan"] == 1 and vd["buoc"] == "giu_1_phan"
    assert vd["so_lan_mua_them"] == vd["tong_lan_mua_them"] == 0
    assert vd["gv_bq"] == 98_500 and vd["von_phan_1"] == 9_850_000
    assert vd["lots"] == [{
        "phan": 1, "so_luong": 100, "gia_mua": 98_500, "von_goc": 9_850_000,
        "von": 9_850_000, "ngay": "2026-01-02", "gd_id": 1,
    }]


def test_mua_them_khop_nhieu_lan_ngay_thu_hai():
    rows = [
        {"id": 1, "ma": "FPT", "mua_ban": "mua", "so_luong": 100, "gia": 100_000, "ngay": "2026-01-02"},
        {"id": 2, "ma": "FPT", "mua_ban": "mua", "so_luong": 25, "gia": 90_000, "ngay": "2026-01-05"},
        {"id": 3, "ma": "FPT", "mua_ban": "mua", "so_luong": 75, "gia": 88_000, "ngay": "2026-01-05"},
    ]
    vd = _suy_ra_khop_replay(rows)["FPT"]
    assert vd["so_phan"] == 2
    assert vd["so_lan_mua_them"] == vd["tong_lan_mua_them"] == 1
    assert vd["gv_bq"] == 94_250
    assert vd["lots"][1] == {
        "phan": 2, "so_luong": 100, "gia_mua": 88_500, "von_goc": 8_850_000,
        "von": 9_425_000, "ngay": "2026-01-05", "gd_id": 2,
    }


@pytest.mark.parametrize("sl_ban, sl_cac_phan, so_vong_dong", [(20, [25, 10], 0), (45, [10], 1)])
def test_mua_lai_cung_ngay_sau_ban(sl_ban, sl_cac_phan, so_vong_dong):
    # Giá vốn 4.115.000 / 45 không tròn, kiểm tra cả sai số khi bán hết rồi mua lại.
    rows = [
        {"id": i, "ma": "FPT", "mua_ban": loai, "so_luong": sl, "gia": gia, "ngay": "2026-01-02"}
        for i, (loai, sl, gia) in enumerate([
            ("mua", 10, 100_000), ("mua", 35, 89_000), ("ban", sl_ban, 105_000),
            ("mua", 4, 98_000), ("mua", 6, 97_000),
        ], start=1)
    ]
    _suy_ra_khop_replay(rows[:3])
    vd = _suy_ra_khop_replay(rows[::-1])["FPT"]
    assert [lt["so_luong"] for lt in vd["lots"]] == sl_cac_phan
    assert vd["lots"][-1]["gd_id"] == 4 and vd["lots"][-1]["gia_mua"] == 97_400
    assert vd["so_vong_da_dong"] == so_vong_dong
    assert vd["tong_lan_mua_them"] == len(sl_cac_phan) - 1


def test_khop_cung_ngay_xen_ke_hai_ma():
    rows = [
        {"id": 1, "ma": "FPT", "mua_ban": "mua", "so_luong": 25, "gia": 100_000, "ngay": "2026-01-02"},
        {"id": 2, "ma": "HPG", "mua_ban": "mua", "so_luong": 50, "gia": 25_000, "ngay": "2026-01-02"},
        {"id": 3, "ma": "HPG", "mua_ban": "ban", "so_luong": 10, "gia": 26_000, "ngay": "2026-01-02"},
        {"id": 4, "ma": "FPT", "mua_ban": "mua", "so_luong": 75, "gia": 98_000, "ngay": "2026-01-02"},
        {"id": 5, "ma": "HPG", "mua_ban": "mua", "so_luong": 20, "gia": 24_000, "ngay": "2026-01-02"},
    ]
    vd = _suy_ra_khop_replay(rows)
    assert vd["FPT"]["so_phan"] == 1 and vd["FPT"]["lots"][0]["gia_mua"] == 98_500
    assert [lt["so_luong"] for lt in vd["HPG"]["lots"]] == [40, 20]


def test_sua_ngay_gia_va_xoa_mot_lan_khop():
    g1 = danh_muc.ghi_giao_dich("FPT", "mua", 25, 100_000, "2026-01-02")
    g2 = danh_muc.ghi_giao_dich("FPT", "mua", 75, 98_000, "2026-01-02")

    def doc_lai():
        with db.connect() as conn:
            vd = _suy_ra_khop_replay(conn.execute("SELECT * FROM giao_dich").fetchall())["FPT"]
            row = conn.execute("SELECT * FROM vong_doi WHERE ma = 'FPT'").fetchone()
            for k in ("so_phan", "so_lan_mua_them", "so_luong", "gv_bq", "von_da_dung", "buoc"):
                assert row[k] == vd[k]
            return vd

    db.sua_giao_dich(g2["id"], "FPT", "mua", 75, 98_000, "2026-01-05")
    assert doc_lai()["so_phan"] == 2
    db.sua_giao_dich(g2["id"], "FPT", "mua", 75, 96_000, "2026-01-02")
    vd = doc_lai()
    assert vd["so_phan"] == 1 and vd["lots"][0]["gia_mua"] == 97_000
    db.xoa_giao_dich(g1["id"])
    vd = doc_lai()
    assert vd["so_phan"] == 1 and vd["lots"][0]["gd_id"] == g2["id"]
    assert vd["so_luong"] == 75 and vd["gv_bq"] == 96_000


def test_them_lan_khop_cung_ngay_giu_co_khong_bao_lap(monkeypatch):
    _bat_quy_tac(params=OWNER_PARAMS)
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 85_000.0}))
    now = datetime(2026, 12, 22, 10, 0)
    danh_muc.ghi_giao_dich("FPT", "mua", 25, 100_000, "2026-01-02")
    assert theo_doi.chay(now)["da_bao_vong_doi"] == 1
    danh_muc.ghi_giao_dich("FPT", "mua", 75, 98_000, "2026-01-02")
    with db.connect() as conn:
        assert quy_tac.doc_trang_thai_tin_hieu(conn, "FPT", vong_doi.LOAI_MUA_THEM)
    assert theo_doi.chay(now + timedelta(minutes=5))["da_bao_vong_doi"] == 0
    assert len(_doc_outbox()) == 1


def test_mac_dinh_tat_va_thieu_cau_hinh_khong_chay(monkeypatch, caplog):
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 120_000.0}))
    now = datetime(2026, 12, 22, 10, 0)

    # 1. Chưa bật trong quy_tac.json
    r0 = theo_doi.chay(now)
    assert r0["vong_doi_bat"] is False and r0["da_bao"] == 0
    assert _doc_outbox() == []

    # 2. Đã bật trong quy_tac.json nhưng THIẾU chien_luoc.json
    _bat_quy_tac(params=None, ghi_quy_tac_json=True)
    with caplog.at_level(logging.WARNING):
        r1 = theo_doi.chay(now)
    assert r1["vong_doi_bat"] is False and r1["da_bao"] == 0
    assert "chien_luoc.json" in caplog.text
    assert _doc_outbox() == []

    # 3. chua_xac_nhan=true -> không chạy
    caplog.clear()
    _bat_quy_tac(params={**OWNER_PARAMS, "chua_xac_nhan": True})
    with caplog.at_level(logging.WARNING):
        r2 = theo_doi.chay(now)
    assert r2["vong_doi_bat"] is False and r2["da_bao"] == 0
    assert "chua_xac_nhan" in caplog.text

    # 4. Lần 11:00/14:15/15:10 (chay_quy_tac) KHÔNG chạy ChienLuocVongDoi
    _bat_quy_tac(params=OWNER_PARAMS)
    r_eod = theo_doi.chay_quy_tac(datetime(2026, 12, 22, 15, 10))
    assert r_eod["so_quy_tac"] == 0 and r_eod["da_bao"] == 0


def test_mua_them_khong_gioi_han_von_voi_100_co_phieu(monkeypatch):
    # Giá cao bất kỳ (ví dụ 500,000/cp = 50tr/phần, 4 phần = 200tr): vẫn báo MUA THÊM vì không giới hạn vốn
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 500_000, "2026-01-02")
    _bat_quy_tac(params=OWNER_PARAMS)
    now = datetime(2026, 12, 22, 10, 0)

    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 440_000.0}))
    r = theo_doi.chay(now)
    assert r["vong_doi_bat"] is True
    assert r["da_bao_vong_doi"] == 1
    assert "MUA THÊM" in _doc_outbox()[0]["tieu_de"]


@pytest.mark.parametrize(
    "dang_giu, mua_them, hoa_von, chot",
    [(100, 100, "95,381", "104,919"), (150, 100, "96,385", "106,023"), (150, 50, "97,891", "107,680")],
)
def test_moc_neu_mua_them_tinh_theo_von_binh_quan_moi(dang_giu, mua_them, hoa_von, chot):
    _bat_quy_tac(params={**OWNER_PARAMS, "so_luong_moi_phan": mua_them})
    qt = vong_doi.nap_quy_tac_vong_doi()
    tin = qt.danh_gia(quy_tac.DuLieuMa(
        ma="FPT", loai_danh_sach="nam_giu", bars=[], gia_hien_tai=90_000,
        gia_von_tb=100_000, so_luong=dang_giu, nen_chua_dong=False, so_phan=1,
    ))
    assert tin.loai == vong_doi.LOAI_MUA_THEM
    for msg in (tin.noi_dung, tin.noi_dung_discord):
        assert "vốn BQ 100,000 (-10.36% sau phí/thuế)" in msg
        assert f"Hoà vốn: {hoa_von}" in msg and f"Chốt +10%: {chot}" in msg
        assert "nếu mua thêm ở giá 90,000" in msg.lower()
        assert " cp" not in msg.lower() and "cổ phiếu" not in msg.lower()
        assert f"{dang_giu * 100_000:,}" not in msg
        assert f"{dang_giu * 100_000 + mua_them * 90_000:,}" not in msg


def test_so_luong_moi_phan_khong_hop_le_thi_khong_chay(monkeypatch, caplog):
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    _bat_quy_tac(params={**OWNER_PARAMS, "so_luong_moi_phan": 0})
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 85_000.0}))
    with caplog.at_level(logging.WARNING):
        r = theo_doi.chay(datetime(2026, 12, 22, 10, 0))
    assert r["vong_doi_bat"] is False and r["da_bao_vong_doi"] == 0
    assert "so_luong_moi_phan" in caplog.text


def test_chot_ngay_khi_tang_du_10_pct_sau_phi_thue(monkeypatch):
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    _bat_quy_tac(params=OWNER_PARAMS)
    now = datetime(2026, 12, 22, 10, 0)

    # Giá 110,000 chỉ lãi ~9.56% sau phí/thuế 0.4% -> CHƯA chốt!
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 110_000.0}))
    r1 = theo_doi.chay(now)
    assert r1["da_bao_vong_doi"] == 0

    # Giá 110,500 lãi ~10.06% sau phí/thuế -> CHỐT HẾT!
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 110_500.0}))
    r2 = theo_doi.chay(now)
    assert r2["da_bao_vong_doi"] == 1
    tins = _doc_outbox()
    assert len(tins) == 1
    assert "CHỐT HẾT" in tins[0]["tieu_de"]
    assert notify.DISCLAIMER in tins[0]["noi_dung"]


def test_mua_them_roi_hoa_von_roi_chot(monkeypatch):
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    _bat_quy_tac(params=OWNER_PARAMS)
    now = datetime(2026, 12, 22, 10, 0)

    # 1. Giá rơi về 89,000 (~-11.36% sau phí/thuế) -> MUA THÊM
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 89_000.0}))
    r1 = theo_doi.chay(now)
    assert r1["da_bao_vong_doi"] == 1
    assert "MUA THÊM" in _doc_outbox()[-1]["tieu_de"]

    # Owner nhập giao dịch mua thêm phần 2 @ 89,000 (GV BQ = 94,500)
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 89_000, "2026-01-05")

    # 2. Giá 94,500 đúng bằng GV BQ thô nhưng chưa bù phí/thuế (-0.4%) -> CHƯA bán hoà vốn
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 94_500.0}))
    assert theo_doi.chay(now)["da_bao_vong_doi"] == 0

    # 3. Giá 94,900 (~+0.02% sau phí/thuế) -> BÁN PHẦN MỚI NHẤT (HOÀ VỐN)
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 94_900.0}))
    r3 = theo_doi.chay(now)
    assert r3["da_bao_vong_doi"] == 1
    assert "BÁN PHẦN MỚI NHẤT" in _doc_outbox()[-1]["tieu_de"]

    # Owner bán phần 2 @ 94,900 -> còn 1 phần, GV BQ vẫn giữ 94,500 (binh_quan)
    danh_muc.ghi_giao_dich("FPT", "ban", 100, 94_900, "2026-01-08")
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM vong_doi WHERE ma = 'FPT'").fetchone()
        assert row["so_phan"] == 1 and row["gv_bq"] == pytest.approx(94_500.0)

    # 4. Giá tăng lên 104,500 (~+10.14% sau phí/thuế so với 94,500) -> CHỐT HẾT
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 104_500.0}))
    r4 = theo_doi.chay(now)
    assert r4["da_bao_vong_doi"] == 1
    assert "CHỐT HẾT" in _doc_outbox()[-1]["tieu_de"]


def test_mua_them_3_lan_va_het_muc_mua_them_chong_lap(monkeypatch):
    # Phần 1: 100 cp @ 100,000 (vốn 10tr, hạn mức 40tr = 4 phần)
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    _bat_quy_tac(params=OWNER_PARAMS)
    now = datetime(2026, 12, 22, 10, 0)

    # Mua thêm lần 1 (phần 2)
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 89_000.0}))
    assert theo_doi.chay(now)["da_bao_vong_doi"] == 1
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 89_000, "2026-01-05")  # BQ 94,500

    # Mua thêm lần 2 (phần 3)
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 84_000.0}))
    assert theo_doi.chay(now)["da_bao_vong_doi"] == 1
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 84_000, "2026-01-08")  # BQ 91,000

    # Mua thêm lần 3 (phần 4 - tối đa!)
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 81_000.0}))
    assert theo_doi.chay(now)["da_bao_vong_doi"] == 1
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 81_000, "2026-01-12")  # BQ 88,500, tổng vốn 35.4tr

    # Giá giảm tiếp -12% dưới BQ 88,500 (77,000) -> HẾT MỨC MUA THÊM (báo tình trạng, không đề xuất GD)
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 77_000.0}))
    r_max = theo_doi.chay(now)
    assert r_max["da_bao_vong_doi"] == 1
    last = _doc_outbox()[-1]
    assert "HẾT MỨC MUA THÊM" in last["tieu_de"]
    assert "đã hết mức mua thêm" in last["noi_dung"].lower()
    assert "không đề xuất mua thêm" in last["noi_dung"].lower()
    assert last["gap"] is True

    # Chống lặp: vẫn ở 77,000 -> KHÔNG báo lại
    assert theo_doi.chay(now)["da_bao_vong_doi"] == 0

    # Hồi lên 82,000 (> -10%) -> tắt tín hiệu
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 82_000.0}))
    assert theo_doi.chay(now)["da_bao_vong_doi"] == 0

    # Giảm lại xuống 77,000 -> xuất hiện lại -> báo lại đúng 1 lần
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 77_000.0}))
    assert theo_doi.chay(now)["da_bao_vong_doi"] == 1


def test_gia_gap_qua_nhieu_moc_uu_tien_chot_het(monkeypatch):
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 88_000, "2026-01-05")  # 2 phần, BQ = 94,000
    _bat_quy_tac(params=OWNER_PARAMS)
    now = datetime(2026, 12, 22, 10, 0)

    # Nhảy gap từ lỗ sâu thẳng qua cả hoà vốn lẫn +10% (106,000) -> CHỐT HẾT luôn!
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 106_000.0}))
    r = theo_doi.chay(now)
    assert r["da_bao_vong_doi"] == 1
    tin = _doc_outbox()[-1]
    assert "CHỐT HẾT" in tin["tieu_de"]
    assert "BÁN PHẦN MỚI NHẤT" not in tin["tieu_de"]
    assert "Kết thúc vòng đời" in tin["noi_dung"]


def test_gap_tu_mua_them_len_chot_het_reset_trang_thai_cu(monkeypatch):
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    _bat_quy_tac(params=OWNER_PARAMS)
    now = datetime(2026, 12, 22, 10, 0)

    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 88_000.0}))
    assert theo_doi.chay(now)["da_bao_vong_doi"] == 1
    with db.connect() as conn:
        assert quy_tac.doc_trang_thai_tin_hieu(conn, "FPT", vong_doi.LOAI_MUA_THEM) is True

    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 115_000.0}))
    assert theo_doi.chay(now)["da_bao_vong_doi"] == 1
    with db.connect() as conn:
        assert quy_tac.doc_trang_thai_tin_hieu(conn, "FPT", vong_doi.LOAI_MUA_THEM) is False
        assert quy_tac.doc_trang_thai_tin_hieu(conn, "FPT", vong_doi.LOAI_CHOT_HET) is True


def test_loi_nguon_khong_doi_trang_thai_va_khoi_phuc(monkeypatch):
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    _bat_quy_tac(params=OWNER_PARAMS)
    now = datetime(2026, 12, 22, 10, 0)

    # Khởi tạo trạng thái ban đầu với giá bình thường
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 100_000.0}))
    theo_doi.chay(now)
    with db.connect() as conn:
        truoc = dict(conn.execute("SELECT * FROM vong_doi WHERE ma = 'FPT'").fetchone())

    # Lỗi nguồn liên tiếp 3 lượt (kể cả khi bảng canh_bao RỖNG!)
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": ProviderError("SSI & VNDirect lỗi")}))
    r1 = theo_doi.chay(now)
    r2 = theo_doi.chay(now)
    r3 = theo_doi.chay(now)
    assert r1["da_bao_vong_doi"] == 0 and r2["da_bao_vong_doi"] == 0 and r3["da_bao_vong_doi"] == 0
    assert r3["loi_lien_tiep"] == 3 and r3["da_bao_mat_nguon"] is True
    with db.connect() as conn:
        sau = dict(conn.execute("SELECT * FROM vong_doi WHERE ma = 'FPT'").fetchone())
    assert sau == truoc  # trạng thái vòng đời KHÔNG thay đổi

    tins = _doc_outbox()
    assert len(tins) == 1 and "mất nguồn giá" in tins[0]["tieu_de"] and tins[0]["gap"] is True

    # Phục hồi về giá bình thường -> 1 thông báo phục hồi, không báo nhầm vòng đời
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": 100_000.0}))
    r4 = theo_doi.chay(now)
    assert r4["da_bao_mat_nguon"] is False and r4["da_bao_vong_doi"] == 0
    tins = _doc_outbox()
    assert len(tins) == 2 and "lấy lại được giá" in tins[1]["tieu_de"]


@pytest.mark.parametrize("gia_fpt", [115_000, 90_000])
def test_gop_tin_tom_tat_va_an_so_luong_von_tren_discord(monkeypatch, gia_fpt):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    danh_muc.ghi_giao_dich("FPT", "mua", 345, 100_000, "2026-01-02")
    danh_muc.ghi_giao_dich("HPG", "mua", 789, 25_000, "2026-01-02")
    _bat_quy_tac(params=OWNER_PARAMS)

    sent_discord: list[str] = []

    def fake_urlopen(req, timeout=None):
        sent_discord.append(json.loads(req.data.decode("utf-8"))["content"])
        return _FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(theo_doi, "get_provider", lambda: _PriceProv({"FPT": gia_fpt, "HPG": 29_000.0}))

    r = theo_doi.chay(datetime(2026, 12, 22, 10, 0))
    assert r["da_bao_vong_doi"] == 2
    assert r["da_bao"] == 1  # GỘP thành MỘT tin tóm tắt duy nhất

    # Z Desk có 1 tin gộp kèm disclaimer
    zd = _doc_outbox()
    assert len(zd) == 1
    assert "2 mã" in zd[0]["tieu_de"]
    assert notify.DISCLAIMER in zd[0]["noi_dung"]

    # Discord có 1 tin gộp, KHÔNG chứa số lượng cp hay tổng vốn, CÓ disclaimer
    assert len(sent_discord) == 1
    msg = sent_discord[0]
    assert "FPT" in msg and "HPG" in msg
    assert "345" not in msg and "789" not in msg
    assert "34,500,000" not in msg and "19,725,000" not in msg
    if gia_fpt == 90_000:
        assert "BQ 100,000 (-10.36%)" in msg
        assert "nếu mua thêm ở giá 90,000" in msg.lower()
        assert "Hoà vốn: 98,145" in msg and "Chốt +10%: 107,959" in msg
        assert "43,500,000" not in msg and "100 cp" not in msg.lower()
    assert "200,000,000" not in msg
    assert notify.DISCLAIMER in msg


def test_tran_6_tin_moi_gio_tinh_rieng_tung_kenh(monkeypatch):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    zd_sent = 0
    dc_sent = 0

    def fake_zdesk(tin):
        nonlocal zd_sent
        zd_sent += 1
        return True

    def fake_urlopen(req, timeout=None):
        nonlocal dc_sent
        dc_sent += 1
        return _FakeResp()

    monkeypatch.setattr(notify, "_goi", fake_zdesk)
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    t0 = datetime(2026, 12, 22, 10, 0, 0)
    # Gửi 6 tin trong vòng 10 phút -> cả 2 kênh đều gửi đủ 6
    for i in range(6):
        res = notify.gui(f"Tin {i}", f"Nội dung {i}", now=t0 + timedelta(minutes=i))
        assert res == {"zdesk": True, "discord": True}
    assert zd_sent == 6 and dc_sent == 6

    # Tin thứ 7 trong cùng giờ -> cả 2 kênh đều bị trần chặn, xếp vào outbox
    res7 = notify.gui("Tin 7", "Nội dung 7", now=t0 + timedelta(minutes=20))
    assert res7 == {"zdesk": False, "discord": False}
    assert zd_sent == 6 and dc_sent == 6
    assert len(_doc_outbox()) == 1 and len(_doc_discord_outbox()) == 1

    # Kênh độc lập: nếu Discord chưa chạm trần (giả lập xoá lịch sử Discord) thì Discord vẫn gửi!
    rl = json.loads(config.rate_limit_path().read_text(encoding="utf-8"))
    rl["discord"] = []
    config.rate_limit_path().write_text(json.dumps(rl), encoding="utf-8")
    res8 = notify.gui("Tin 8", "Nội dung 8", now=t0 + timedelta(minutes=21))
    assert res8 == {"zdesk": False, "discord": True}
    assert zd_sent == 6 and dc_sent == 7

    # Sau hơn 1 giờ -> gui_lai() xả được outbox
    assert notify.gui_lai(now=t0 + timedelta(minutes=61)) >= 2


def test_khop_live_va_backtest_tren_kich_ban_gia_co_dinh():
    """Chứng minh live ChienLuocVongDoi và backtest.vong_doi cho CÙNG chuỗi quyết định và giá vốn."""
    closes = [100_000, 88_000, 88_000, 95_000, 95_000, 105_000, 105_000]
    bars = []
    d = date(2026, 1, 2)
    for c in closes:
        bars.append({"ngay": d.isoformat(), "mo": c, "cao": c, "thap": c, "dong": c, "khoi_luong": 100_000})
        d += timedelta(days=1)

    bt_cfg = VongDoiConfig(
        muc_chot_loi_pct=10.0,
        muc_mua_them_pct=10.0,
        dung_sai_hoa_von_pct=0.0,
        so_lan_mua_them_toi_da=3,
        ty_le_von_moi_phan=1.0,
        kieu_gia_von_sau_ban="binh_quan",
        phi_mua=0.0015,
        phi_ban=0.0015,
        thue_ban=0.0010,
        von_mot_phan=10_000_000.0,
    )
    bt_res = mo_phong_mot_vong_doi(bars, 0, bt_cfg)

    live_cfg = vong_doi.CauHinhVongDoi(
        muc_chot_loi_pct=10.0,
        muc_mua_them_pct=10.0,
        dung_sai_hoa_von_pct=0.0,
        so_lan_mua_them_toi_da=3,
        so_luong_moi_phan=100,
        kieu_gia_von_sau_ban="binh_quan",
        phi_mua=0.0015,
        phi_ban=0.0015,
        thue_ban=0.0010,
    )
    qt = vong_doi.ChienLuocVongDoi(live_cfg)

    giao_dich = [{"id": 1, "ma": "AAA", "mua_ban": "mua", "so_luong": 100, "gia": 100_000.0, "ngay": bars[0]["ngay"]}]
    next_id = 2
    hanh_dong: list[str] = []

    for i in range(len(bars)):
        info = vong_doi.suy_ra_vong_doi(giao_dich)["AAA"]
        if info["so_luong"] == 0:
            break
        dl = quy_tac.DuLieuMa(
            ma="AAA",
            loai_danh_sach="nam_giu",
            bars=[],
            gia_hien_tai=bars[i]["dong"],
            gia_von_tb=info["gv_bq"],
            so_luong=info["so_luong"],
            nen_chua_dong=False,
            lots=info["lots"],
            so_phan=info["so_phan"],
            so_lan_mua_them=info["so_lan_mua_them"],
            von_da_dung=info["von_da_dung"],
            von_phan_1=info["von_phan_1"],
            von_doi_buoc=info["buoc"],
        )
        tin = qt.danh_gia(dl)
        if tin is not None and i + 1 < len(bars):
            exec_p = bars[i + 1]["mo"]
            if tin.loai == vong_doi.LOAI_MUA_THEM and (not hanh_dong or hanh_dong[-1] != "mua_them"):
                hanh_dong.append("mua_them")
                giao_dich.append({"id": next_id, "ma": "AAA", "mua_ban": "mua", "so_luong": 100, "gia": exec_p, "ngay": bars[i + 1]["ngay"]})
                next_id += 1
            elif tin.loai == vong_doi.LOAI_BAN_PHAN_CUOI and (not hanh_dong or hanh_dong[-1] != "ban_phan_cuoi"):
                hanh_dong.append("ban_phan_cuoi")
                giao_dich.append({"id": next_id, "ma": "AAA", "mua_ban": "ban", "so_luong": 100, "gia": exec_p, "ngay": bars[i + 1]["ngay"]})
                next_id += 1
            elif tin.loai == vong_doi.LOAI_CHOT_HET:
                hanh_dong.append("chot_het")
                giao_dich.append({"id": next_id, "ma": "AAA", "mua_ban": "ban", "so_luong": info["so_luong"], "gia": exec_p, "ngay": bars[i + 1]["ngay"]})
                next_id += 1
                break

    assert hanh_dong == ["mua_them", "ban_phan_cuoi", "chot_het"]
    assert bt_res["ket_thuc"] is True and bt_res["co_lai"] is True
    assert bt_res["so_phan_max"] == 2 and bt_res["so_lan_mua_them_tong"] == 1
    assert bt_res["ly_do"] == "chot_loi"
