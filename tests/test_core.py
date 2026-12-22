import json
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from zstock import danh_muc, data, db, indicators, notify, theo_doi


def test_rsi_tang_deu_la_100_va_giam_deu_la_0():
    assert indicators.rsi([float(i) for i in range(1, 40)]) == 100.0
    assert indicators.rsi([float(i) for i in range(40, 1, -1)]) == pytest.approx(0.0)


def test_ma_va_atr_gia_tri_biet_truoc():
    assert indicators.sma([1, 2, 3, 4], 2) == 3.5
    assert indicators.sma([1], 2) is None
    n = 20
    assert indicators.atr([11] * n, [9] * n, [10] * n) == pytest.approx(2.0)


def test_chi_bao_du_lieu_gia_on_dinh():
    prov = data.get_provider()
    tu, den = date(2025, 1, 1), date(2025, 12, 31)
    a = indicators.tat_ca(prov.lich_su("FPT", tu, den))
    assert a == indicators.tat_ca(prov.lich_su(data.chuan_hoa_ma("fpt"), tu, den))
    assert a["ma200"] is not None and 0 <= a["rsi14"] <= 100
    assert "khong phai gia that" in prov.nguon


def test_gia_va_lich_su():
    assert danh_muc._gia("HPG") > 0
    bars = data.get_provider().lich_su("HPG", date(2025, 1, 1), date(2025, 1, 31))
    assert 15 <= len(bars) <= 23
    with pytest.raises(ValueError):
        data.chuan_hoa_ma("../x")


def test_import_toan_bo_goi_khi_chan_mcp():
    # Dùng tiến trình sạch để các module đã nạp khi thu thập test không che mất import.
    code = """
import importlib, pkgutil, sys
class Chan:
    def find_spec(self, fullname, *args):
        if fullname.split(".")[0] == "mcp":
            raise AssertionError(fullname)
sys.meta_path.insert(0, Chan())
import zstock
for m in pkgutil.walk_packages(zstock.__path__, "zstock."):
    importlib.import_module(m.name)
"""
    subprocess.run([sys.executable, "-c", code], check=True, timeout=15)


def test_src_khong_con_kenh_cu():
    src = Path(__file__).resolve().parents[1] / "src"
    for p in src.rglob("*.py"):
        text = p.read_text(encoding="utf-8").lower()
        assert "zdesk" not in text and "z desk" not in text, p


def test_gia_danh_muc_uu_tien_gia_hien_tai(monkeypatch):
    prov = SimpleNamespace(lich_su=lambda ma, tu, den: [{"dong": 85_000}, {"dong": 90_000}])
    monkeypatch.setattr(danh_muc, "get_provider", lambda: prov)
    assert danh_muc._gia("FPT") == 90_000
    prov.gia_hien_tai = lambda ma: {"gia": 92_000}
    assert danh_muc._gia("FPT") == 92_000


@pytest.mark.parametrize("phan_hoi", [None, {}, {"gia": None}, {"gia": 0}, {"gia": -1}])
def test_gia_danh_muc_tu_choi_gia_hien_tai_loi(monkeypatch, phan_hoi):
    prov = SimpleNamespace(
        gia_hien_tai=lambda ma: phan_hoi,
        lich_su=lambda ma, tu, den: [{"dong": 90_000}],
    )
    monkeypatch.setattr(danh_muc, "get_provider", lambda: prov)
    with pytest.raises(ValueError, match="Không có giá cho FPT"):
        danh_muc._gia("FPT")


def test_gia_von_binh_quan_va_lai_lo_da_chot():
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 120_000, "2026-01-03")
    danh_muc.ghi_giao_dich("FPT", "ban", 50, 130_000, "2026-01-04")
    p = danh_muc.xem_danh_muc()["vi_the"][0]
    assert p["so_luong"] == 150 and p["gia_von_tb"] == 110_000
    assert danh_muc.lai_lo()["tong_da_chot"] == 50 * 20_000


def test_khong_ban_qua_so_dang_giu_va_khong_ghi_gi():
    danh_muc.ghi_giao_dich("VNM", "mua", 10, 70_000, "2026-01-02")
    with pytest.raises(ValueError):
        danh_muc.ghi_giao_dich("VNM", "ban", 11, 70_000, "2026-01-03")
    with pytest.raises(ValueError):  # ngày bán trước ngày mua
        danh_muc.ghi_giao_dich("VNM", "ban", 5, 70_000, "2026-01-01")
    assert danh_muc.xem_danh_muc()["vi_the"][0]["so_luong"] == 10


@pytest.mark.parametrize("args", [("FPT", "x", 1, 1), ("FPT", "mua", 0, 1), ("FPT", "mua", 1, -1), ("F P", "mua", 1, 1)])
def test_ghi_giao_dich_tu_choi_dau_vao_xau(args):
    with pytest.raises(ValueError):
        danh_muc.ghi_giao_dich(*args)


def test_canh_bao_them_xem_xoa():
    r = danh_muc.dat_canh_bao("hpg", "duoi", 25_000)
    assert danh_muc.xem_canh_bao()["canh_bao"][0]["ma"] == "HPG"
    danh_muc.xoa_canh_bao(r["id"])
    assert danh_muc.xem_canh_bao()["canh_bao"] == []
    with pytest.raises(ValueError):
        danh_muc.xoa_canh_bao(999)
    with pytest.raises(ValueError):
        danh_muc.dat_canh_bao("HPG", "ngang", 1)


def test_theo_doi_ngoai_gio_khong_lam_gi():
    danh_muc.dat_canh_bao("FPT", "tren", 1)
    assert theo_doi.chay(datetime(2026, 12, 19, 10, 0))["da_chay"] is False  # thứ Bảy
    assert theo_doi.chay(datetime(2026, 12, 21, 15, 0))["da_chay"] is False  # 15:00 hết giờ


def test_theo_doi_bao_mot_lan_roi_len_dan_lai(tmp_path):
    cb = danh_muc.dat_canh_bao("FPT", "tren", 1)  # chắc chắn chạm
    now = datetime(2026, 12, 21, 10, 0)
    assert theo_doi.chay(now)["da_bao"] == 1
    assert theo_doi.chay(now)["da_bao"] == 0
    tin = [json.loads(l) for l in notify.discord_outbox_path().read_text(encoding="utf-8").splitlines()]
    assert len(tin) == 1 and tin[0]["tieu_de"].startswith("FPT") and tin[0]["gap"] is False
    with db.connect() as c:  # giá quay về phía kia ngưỡng → lên đạn lại
        c.execute("UPDATE canh_bao SET gia = 1000000000 WHERE id = ?", (cb["id"],))
    theo_doi.chay(now)
    with db.connect() as c:
        assert c.execute("SELECT da_bao FROM canh_bao").fetchone()[0] == 0
