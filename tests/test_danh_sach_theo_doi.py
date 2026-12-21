"""Test danh sách theo dõi, migration DB, khung quy tắc cắm-rút, và các bản sửa nhỏ."""
from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime

import pytest

from zstock import danh_muc, data, db, notify, quy_tac, theo_doi


def test_theo_doi_them_xem_xoa_va_chuan_hoa():
    r = danh_muc.them_theo_doi("fpt", "quan sat ho tro")
    assert r["ma"] == "FPT" and r["ghi_chu"] == "quan sat ho tro"
    ds = danh_muc.xem_theo_doi()
    assert ds["so_ma"] == 1 and ds["theo_doi"][0]["ma"] == "FPT"

    with pytest.raises(ValueError):
        danh_muc.them_theo_doi("FPT")  # trùng mã

    kq = danh_muc.xoa_theo_doi("fpt")
    assert kq == {"da_xoa": "FPT"}
    assert danh_muc.xem_theo_doi()["theo_doi"] == []
    with pytest.raises(ValueError):
        danh_muc.xoa_theo_doi("FPT")


def test_theo_doi_tu_choi_ma_sai_khong_them(monkeypatch):
    class ProvFail:
        nguon = "test-prov"

        def gia_hien_tai(self, ma):
            raise RuntimeError(f"Không tìm thấy {ma}")

        def lich_su(self, ma, tu, den):
            return []

    monkeypatch.setattr(danh_muc, "get_provider", lambda: ProvFail())
    with pytest.raises(ValueError, match="XYZ99"):
        danh_muc.them_theo_doi("XYZ99")
    assert danh_muc.xem_theo_doi()["so_ma"] == 0

    with pytest.raises(ValueError):
        danh_muc.them_theo_doi("../bad")


def test_migration_an_toan_cho_db_cu(tmp_path):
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
        INSERT INTO giao_dich (ma, mua_ban, so_luong, gia, ngay) VALUES ('HPG', 'mua', 100, 25000, '2026-01-02');
        """
    )
    c.commit()
    c.close()

    with db.connect(old_db) as conn:
        # Dữ liệu cũ giữ nguyên
        assert conn.execute("SELECT COUNT(*) FROM giao_dich").fetchone()[0] == 1
        # Bảng mới đã được tạo
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "theo_doi" in tables and "trang_thai_quy_tac" in tables


def test_khung_quy_tac_mac_dinh_tat_va_khong_quet_vn100(monkeypatch):
    assert quy_tac.DANG_KY == {}
    assert quy_tac.doc_cau_hinh_quy_tac() == []

    called_vn100 = {"n": 0}
    orig_ds = data.FakeProvider.danh_sach

    def spy_ds(self):
        called_vn100["n"] += 1
        return orig_ds(self)

    monkeypatch.setattr(data.FakeProvider, "danh_sach", spy_ds)
    kq = theo_doi.chay_quy_tac(datetime(2026, 12, 21, 15, 10))
    assert kq["da_chay"] is True and kq["so_quy_tac"] == 0 and kq["da_bao"] == 0
    assert called_vn100["n"] == 0
    assert "canh_bao_nguon" in kq  # đang dùng fake -> phải cảnh báo rõ


def test_quy_tac_gia_bao_mot_lan_xuat_hien_lai_va_cach_ly_loi(monkeypatch):
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 90_000, "2026-01-02")
    danh_muc.them_theo_doi("HPG")

    state_on = {"FPT": True, "HPG": False}

    class QuyTacGia:
        ten = "gia_test"
        ap_dung_cho = ("nam_giu", "theo_doi")

        def danh_gia(self, dl: quy_tac.DuLieuMa):
            if state_on.get(dl.ma):
                return quy_tac.TinHieu(
                    loai="gia_test",
                    tieu_de=f"{dl.ma} tin hieu gia",
                    noi_dung=f"{dl.ma} gia {dl.gia_hien_tai}",
                )
            return None

    class QuyTacLoi:
        ten = "quy_tac_loi"
        ap_dung_cho = ("nam_giu", "theo_doi")

        def danh_gia(self, dl: quy_tac.DuLieuMa):
            raise RuntimeError("loi gia lap")

    rules = [QuyTacLoi(), QuyTacGia()]
    now_close = datetime(2026, 12, 21, 15, 10)
    now_morning = datetime(2026, 12, 21, 11, 0)

    # 11:00 (nến chưa đóng): báo nhãn tạm thời nhưng KHÔNG khoá DB
    r1 = theo_doi.chay_quy_tac(now_morning, cac_quy_tac=rules)
    assert r1["da_bao"] == 1 and r1["nen_chua_dong"] is True
    assert len(r1["loi"]) == 2  # QuyTacLoi lỗi trên cả 2 mã nhưng QuyTacGia vẫn chạy
    with db.connect() as conn:
        assert quy_tac.doc_trang_thai_tin_hieu(conn, "FPT", "gia_test") is False

    # 15:10 (nến đã đóng): vẫn bật -> báo chính thức và khoá DB
    r2 = theo_doi.chay_quy_tac(now_close, cac_quy_tac=rules)
    assert r2["da_bao"] == 1 and r2["nen_chua_dong"] is False
    # 15:10 lặp lại khi vẫn đang bật -> KHÔNG báo lại
    r3 = theo_doi.chay_quy_tac(now_close, cac_quy_tac=rules)
    assert r3["da_bao"] == 0

    # Tắt điều kiện ở nến đóng -> hạ trạng thái
    state_on["FPT"] = False
    theo_doi.chay_quy_tac(now_close, cac_quy_tac=rules)
    with db.connect() as conn:
        assert quy_tac.doc_trang_thai_tin_hieu(conn, "FPT", "gia_test") is False

    # Bật lại (xuất hiện lại) -> báo lại đúng 1 lần
    state_on["FPT"] = True
    r4 = theo_doi.chay_quy_tac(now_close, cac_quy_tac=rules)
    assert r4["da_bao"] == 1

    # Kiểm tra nhãn tạm thời & disclaimer trong outbox Z Desk
    tins = [json.loads(l) for l in notify.outbox_path().read_text(encoding="utf-8").splitlines()]
    assert len(tins) == 3
    assert quy_tac.NHAN_TAM_THOI in tins[0]["tieu_de"]
    for t in tins:
        assert notify.DISCLAIMER in t["noi_dung"]


def test_tin_tam_thoi_11h_tat_luc_15h10_khong_khoa():
    danh_muc.them_theo_doi("VNM")
    bat = {"v": True}

    class QT:
        ten = "tam_thoi"
        ap_dung_cho = ("theo_doi",)

        def danh_gia(self, dl):
            return quy_tac.TinHieu("tam_thoi", "VNM", "test") if bat["v"] else None

    r1 = theo_doi.chay_quy_tac(datetime(2026, 12, 21, 11, 0), cac_quy_tac=[QT()])
    assert r1["da_bao"] == 1
    bat["v"] = False
    r2 = theo_doi.chay_quy_tac(datetime(2026, 12, 21, 15, 10), cac_quy_tac=[QT()])
    assert r2["da_bao"] == 0
    with db.connect() as conn:
        assert quy_tac.doc_trang_thai_tin_hieu(conn, "VNM", "tam_thoi") is False


def test_mcp_annotations_cho_theo_doi():
    tools = {t.name: t for t in asyncio.run(danh_muc.build().list_tools())}
    assert tools["xem_theo_doi"].annotations.readOnlyHint is True
    assert tools["them_theo_doi"].annotations.readOnlyHint is False
    assert tools["xoa_theo_doi"].annotations.readOnlyHint is False
    assert tools["xoa_theo_doi"].annotations.destructiveHint is True


def test_notify_in_an_toan_cp1252(monkeypatch, capsys):
    class FakeStdout:
        encoding = "cp1252"

        def __init__(self):
            self.buf = []

        def write(self, s):
            s.encode("cp1252")  # mô phỏng crash cp1252 nếu chưa được làm an toàn
            self.buf.append(s)

        def flush(self):
            pass

    fake_out = FakeStdout()
    monkeypatch.setattr(notify.sys, "stdout", fake_out)
    monkeypatch.setattr(notify, "_doc_discord_webhook", lambda: "https://example.invalid/hook")
    monkeypatch.setattr(notify, "_gui_discord_mot", lambda tin, url: True)
    assert notify.main(["--thu-discord"]) == 0
    assert "".join(fake_out.buf).strip() != ""
