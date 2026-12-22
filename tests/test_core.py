import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from zstock import danh_muc, db, indicators, notify, theo_doi, thi_truong


def test_rsi_tang_deu_la_100_va_giam_deu_la_0():
    assert indicators.rsi([float(i) for i in range(1, 40)]) == 100.0
    assert indicators.rsi([float(i) for i in range(40, 1, -1)]) == pytest.approx(0.0)


def test_ma_va_atr_gia_tri_biet_truoc():
    assert indicators.sma([1, 2, 3, 4], 2) == 3.5
    assert indicators.sma([1], 2) is None
    n = 20
    assert indicators.atr([11] * n, [9] * n, [10] * n) == pytest.approx(2.0)


def test_chi_bao_du_lieu_gia_on_dinh():
    a = thi_truong.chi_bao("FPT")
    assert a == thi_truong.chi_bao("fpt")
    assert a["ma200"] is not None and 0 <= a["rsi14"] <= 100
    assert "khong phai gia that" in a["nguon"]


def test_gia_va_lich_su():
    g = thi_truong.gia_hien_tai("HPG")
    assert g["gia"] > 0
    h = thi_truong.lich_su_gia("HPG", "2025-01-01", "2025-01-31")
    assert 15 <= len(h["phien"]) <= 23
    with pytest.raises(ValueError):
        thi_truong.lich_su_gia("HPG", "2025-02-01", "2025-01-01")
    with pytest.raises(ValueError):
        thi_truong.gia_hien_tai("../x")


def test_mau_zdesk_dung_ssi_cho_ca_hai_server():
    mau = Path(__file__).resolve().parent.parent / "zdesk.servers.example.json"
    servers = json.loads(mau.read_text(encoding="utf-8"))["servers"]
    for ten in ("z-stock-thi-truong", "z-stock-danh-muc"):
        assert servers[ten]["env"]["ZSTOCK_PROVIDER"] == "ssi"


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


def test_loc_vn100():
    r = thi_truong.loc_vn100({"pe_max": 12})
    assert all(x["pe"] <= 12 for x in r["ket_qua"])
    assert thi_truong.loc_vn100({"pe_max": 12, "rsi_max": 100})["so_ma"] == r["so_ma"]
    with pytest.raises(ValueError):
        thi_truong.loc_vn100({"bay": 1})


@pytest.mark.parametrize("truong", ["pe", "pb"])
def test_loc_vn100_chi_nhan_dinh_gia_duong_van_nhan_rsi_bang_0(monkeypatch, truong):
    gia_tri = {"AAA": -1, "BBB": 0, "CCC": 2, "DDD": 3, "EEE": None}
    prov = SimpleNamespace(
        nguon="giả", danh_sach=lambda: list(gia_tri),
        chi_so_tai_chinh=lambda ma: {truong: gia_tri[ma]},
        lich_su=lambda ma, tu, den: [],
    )
    monkeypatch.setattr(thi_truong, "get_provider", lambda: prov)
    monkeypatch.setattr(indicators, "tat_ca", lambda bars: {"rsi14": 0})
    r = thi_truong.loc_vn100({f"{truong}_max": 2, "rsi_max": 0})
    assert r["ket_qua"] == [{"ma": "CCC", truong: 2, "rsi14": 0}]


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


def test_cong_cu_ghi_khong_duoc_danh_dau_chi_doc():
    tools = {t.name: t for t in __import__("asyncio").run(danh_muc.build().list_tools())}
    assert tools["xem_danh_muc"].annotations.readOnlyHint is True
    for ten in ("ghi_giao_dich", "dat_canh_bao", "xoa_canh_bao"):
        assert tools[ten].annotations.readOnlyHint is False
    assert set(tools) == {
        "xem_danh_muc", "lai_lo", "xem_canh_bao", "xem_theo_doi",
        "ghi_giao_dich", "dat_canh_bao", "xoa_canh_bao",
        "them_theo_doi", "xoa_theo_doi",
    }
    tt = {t.name for t in __import__("asyncio").run(thi_truong.build().list_tools())}
    assert tt == {"gia_hien_tai", "lich_su_gia", "chi_bao", "chi_so_tai_chinh", "loc_vn100"}


def test_theo_doi_ngoai_gio_khong_lam_gi():
    danh_muc.dat_canh_bao("FPT", "tren", 1)
    assert theo_doi.chay(datetime(2026, 12, 19, 10, 0))["da_chay"] is False  # thứ Bảy
    assert theo_doi.chay(datetime(2026, 12, 21, 15, 0))["da_chay"] is False  # 15:00 hết giờ


def test_theo_doi_bao_mot_lan_roi_len_dan_lai(tmp_path):
    cb = danh_muc.dat_canh_bao("FPT", "tren", 1)  # chắc chắn chạm
    now = datetime(2026, 12, 21, 10, 0)
    assert theo_doi.chay(now)["da_bao"] == 1
    assert theo_doi.chay(now)["da_bao"] == 0
    tin = [json.loads(l) for l in notify.outbox_path().read_text(encoding="utf-8").splitlines()]
    assert len(tin) == 1 and tin[0]["tieu_de"].startswith("FPT") and tin[0]["gap"] is False
    with db.connect() as c:  # giá quay về phía kia ngưỡng → lên đạn lại
        c.execute("UPDATE canh_bao SET gia = 1000000000 WHERE id = ?", (cb["id"],))
    theo_doi.chay(now)
    with db.connect() as c:
        assert c.execute("SELECT da_bao FROM canh_bao").fetchone()[0] == 0


def test_notify_cat_do_dai_va_gui_lai(monkeypatch, tmp_path):
    notify.gui("x" * 100, "y" * 500)
    t = json.loads(notify.outbox_path().read_text(encoding="utf-8"))
    assert len(t["tieu_de"]) == 60 and len(t["noi_dung"]) == 300
    assert notify.DISCLAIMER in t["noi_dung"]
    monkeypatch.setattr(notify, "_goi", lambda tin: True)
    assert notify.gui_lai() == 1 and not notify.outbox_path().exists()
