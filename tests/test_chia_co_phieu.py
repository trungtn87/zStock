"""Chia cổ phiếu: dữ liệu mẫu, không gọi nguồn thật."""
from datetime import date, datetime, timedelta

import pytest

from zstock import danh_muc, db, vong_doi
from zstock.data_ssi import ProviderError, SsiProvider

NGAY = "2026-05-25"
NOW = datetime(2026, 6, 1, 10)


def gd(i, sl, ngay="2026-01-01", gia=100_000):
    return dict(id=i, ma="FPT", mua_ban="mua" if sl > 0 else "ban",
                so_luong=abs(sl), gia=gia, ngay=ngay)


def dot(ty_le="0.1", ngay=NGAY):
    return dict(ma="FPT", ngay=ngay, ty_le=ty_le)


@pytest.mark.parametrize("rows,chia,sl", [
    ([gd(1, 100)], [dot()], 110),
    ([gd(1, 100)], [dot("0.15")], 115),
    ([gd(1, 19)], [dot(), dot("0.15")], 23),
    ([gd(1, 100)], [dot(), dot("0.15", "2026-06-01")], 126),
    ([gd(1, 100, NGAY)], [dot()], 100),
    ([gd(1, 100), gd(2, -30, "2026-04-01"), gd(3, -77, NGAY)], [dot()], 0),
    ([gd(1, 100), gd(2, -100, "2026-04-01"), gd(3, 55, NGAY)], [dot()], 55),
    ([gd(1, 100), gd(2, -110, NGAY), gd(3, 11, "2026-06-01")], [dot()], 11),
])
def test_phat_lai(rows, chia, sl):
    p = db.replay(rows, chia)["FPT"]
    v = vong_doi.suy_ra_vong_doi(rows, chia)["FPT"]
    assert p == {k: v[k] for k in p}
    assert sl == p["so_luong"] == sum(l["so_luong"] for l in v["lots"])
    if sl == 110:
        assert round(v["gv_bq"]) == 90_909
        assert (p["von"], p["da_chot"]) == (10_000_000, 0)
    assert db.replay([], chia) == vong_doi.suy_ra_vong_doi([], chia) == {}


def test_phan_du_lon_nhat():
    rows = [gd(1, 14), gd(2, 16, "2026-02-01"), gd(3, 11, "2026-03-01"),
            gd(4, -3, "2026-04-01")]
    cu = vong_doi.suy_ra_vong_doi(rows)["FPT"]
    moi = vong_doi.suy_ra_vong_doi(rows, [dot()])["FPT"]
    assert [l["so_luong"] for l in moi["lots"]] == [15, 17, 9]
    for k in ("so_phan", "so_lan_mua_them", "von", "da_chot"):
        assert cu[k] == moi[k]
    for a, b in zip(cu["lots"], moi["lots"]):
        for k in ("gd_id", "ngay", "von_goc"):
            assert a[k] == b[k]
        assert b["gia_mua"] == pytest.approx(a["gia_mua"] * a["so_luong"] / b["so_luong"])
        assert b["von"] == pytest.approx(moi["gv_bq"] * b["so_luong"])


def viet(tieu_de="Cổ phiếu thưởng tỉ lệ 10.0%", ngay=NGAY, ty_le=0.1):
    return dict(ticker="FPT", eventCode="ISS", eventTitleVi="Phát hành cổ phiếu - " + tieu_de,
                exrightDate=ngay and ngay + "T00:00:00", exerciseRatio=ty_le)


def vnd(loai="KINDDIV", ngay=NGAY, ty_le=10.0):
    return dict(code="FPT", type=loai, effectiveDate=ngay, ratio=ty_le,
                note="Trả cổ tức năm 2025, tỷ lệ 100:10")


def tra(vc, vn, urls=None):
    def fetch(url, *_):
        if urls is not None:
            urls.append(url)
        if "vietcap" in url:
            if vc is None:
                raise TimeoutError()
            if isinstance(vc, list):
                return {"successful": True, "data": {"content": vc}}
            return vc(url)
        return {"data": vn}
    prov = SsiProvider(fetch_fn=fetch, vietcap_min_interval=0, max_retries=0)
    return prov.su_kien_chia("FPT", date(2024, 1, 1), date(2027, 3, 31))


def test_doi_chieu():
    urls = []
    vc = [viet(), viet("Trả Cổ tức bằng Cổ phiếu tỉ lệ 26.04104%", ty_le=0.2604104),
          viet("Phát hành cho CBCNV"), viet("Quyền mua CP cho Cổ đông hiện hữu"),
          viet("Phát hành riêng lẻ"), viet(ngay=None)]
    kq = tra(vc, [vnd(), vnd("STOCKDIV", ty_le=26.04)], urls)
    assert not kq["loi"] and len(kq["su_kien"]) == 2
    assert "fromDate=20240101&toDate=20270331&eventCode=ISS" in urls[0]
    assert "type:STOCKDIV,KINDDIV" in urls[1]
    ds = {d["loai"]: d for d in kq["su_kien"]}
    assert ds["co_tuc"]["ty_le"] == "0.2604104"
    assert ds["thuong"]["ty_le"] == "0.1"
    assert all(d["doi_chieu"] == "khop" for d in ds.values())


@pytest.mark.parametrize("vn", [vnd(ty_le=12), vnd(ngay="2026-06-04")])
def test_lech(vn):
    d, = tra([viet()], [vn])["su_kien"]
    assert d["doi_chieu"] == "lech"
    assert d["vietcap"] != d["vndirect"]


def test_phan_trang_va_loi():
    def trang(url):
        ds = [viet()] if "page=0" in url else [viet(ngay="2025-01-01")]
        return {"successful": True, "data": {"totalPages": 2, "content": ds}}
    kq = tra(trang, None)
    assert "VNDirect" in kq["loi"] and len(kq["su_kien"]) == 2
    kq = tra(None, [vnd()])
    assert "Vietcap" in kq["loi"] and kq["su_kien"][0]["doi_chieu"] == "vndirect"
    with pytest.raises(ProviderError, match="cấu trúc"):
        tra(lambda _: {"data": []}, [{"type": "STOCKDIV"}])
    with pytest.raises(ProviderError):
        tra([viet(ty_le="NaN")], [vnd(ty_le=-1)])


class Nguon:
    nguon = "mẫu"

    def __init__(self, kq):
        self.kq = kq
        self.goi = []
        self.goi_lich_su = []

    def su_kien_chia(self, ma, tu, den):
        self.goi.append((ma, tu, den))
        # Không khoá ghi khi gọi nguồn.
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
        if isinstance(self.kq, Exception):
            raise self.kq
        return self.kq

    def gia_hien_tai(self, ma):
        return {"gia": 80_000, "nguon": self.nguon}

    def lich_su(self, ma, tu, den):
        self.goi_lich_su.append(ma)
        # Giá giảm xuống 80.000 ở phiên hiện tại, đủ dữ liệu cho BB và RSI.
        return [{"ngay": (den - timedelta(days=i)).isoformat(), "dong": 84_000}
                for i in range(30, 0, -1) if (den - timedelta(days=i)).weekday() < 5]


def mua(ma="FPT", ngay="2026-01-01", sl=100):
    return danh_muc.ghi_giao_dich(ma, "mua", sl, 100_000, ngay)["id"]


def test_migrate_va_quyet_dinh(tmp_path):
    import sqlite3
    from zstock import chia_co_phieu as cp

    path = tmp_path / "t.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE giao_dich(id INTEGER PRIMARY KEY, ma, mua_ban, so_luong, gia, ngay)")
    c.close()
    ma_gd = mua()
    nguon = Nguon(tra([viet()], [vnd()]))
    for _ in range(2):
        cp.kiem_tra(nguon, NOW)
    assert len(nguon.goi) == 2
    with db.connect() as c:
        d, = cp.cho_xac_nhan(c)
        goc = tuple(c.execute("SELECT * FROM giao_dich").fetchone())
    for doc in (danh_muc.xem_danh_muc, danh_muc.lai_lo):
        assert doc()["chia_cho_xac_nhan"][0]["ma"] == "FPT"
    with pytest.raises(ValueError, match="xác nhận"):
        danh_muc.ghi_giao_dich("FPT", "ban", 110, 95_000, NGAY)
    cp.quyet_dinh(d["id"], "bo_qua")
    cp.kiem_tra(nguon, NOW)
    assert not danh_muc.lai_lo()["chia_cho_xac_nhan"]
    cp.quyet_dinh(d["id"], "hoan_tac")
    cp.quyet_dinh(d["id"], "ap_dung")
    cp.quyet_dinh(d["id"], "ap_dung")
    assert danh_muc.xem_danh_muc()["vi_the"][0]["so_luong"] == 110
    with db.connect() as c:
        assert tuple(c.execute("SELECT * FROM giao_dich").fetchone()) == goc
        assert c.execute("SELECT so_luong FROM vong_doi").fetchone()[0] == 110
    assert len(list((tmp_path / "backups").glob("*.db"))) >= 2
    cp.quyet_dinh(d["id"], "hoan_tac")
    assert danh_muc.xem_danh_muc()["vi_the"][0]["so_luong"] == 100
    cp.quyet_dinh(d["id"], "ap_dung")
    ban = danh_muc.ghi_giao_dich("FPT", "ban", 105, 95_000, NGAY)["id"]
    db.sua_giao_dich(ban, "FPT", "ban", 106, 95_000, NGAY)
    sao_luu = set((tmp_path / "backups").glob("*.db"))
    with pytest.raises(ValueError, match="bán quá"):
        cp.quyet_dinh(d["id"], "hoan_tac")
    assert sao_luu == set((tmp_path / "backups").glob("*.db"))
    with pytest.raises(ValueError):
        db.xoa_giao_dich(ma_gd)
    assert danh_muc.xem_danh_muc()["vi_the"][0]["so_luong"] == 4
    nguon.kq = tra([viet(ngay="2026-05-27", ty_le=0.2)], [])
    cp.kiem_tra(nguon, NOW)
    with db.connect() as c:
        x, = c.execute("SELECT * FROM chia_co_phieu")
        assert x["ngay"] == NGAY and x["ty_le"] == "0.1" and x["canh_bao"]
        assert x["trang_thai"] == "da_ap_dung"


def test_vong_hien_tai_va_lech(canh):
    from zstock import chia_co_phieu as cp, theo_doi

    prov, tin = canh
    prov.kq = tra([viet()], [vnd(ty_le=15)])
    mua()
    cp.kiem_tra(prov, NOW)
    with db.connect() as c:
        assert not cp.cho_xac_nhan(c, date(2026, 5, 24))
        d, = cp.cho_xac_nhan(c)
    with pytest.raises(ValueError, match="nguồn"):
        cp.quyet_dinh(d["id"], "ap_dung")
    cp.quyet_dinh(d["id"], "ap_dung", "vndirect")
    assert danh_muc.xem_danh_muc()["vi_the"][0]["so_luong"] == 115
    cp.quyet_dinh(d["id"], "hoan_tac")
    danh_muc.ghi_giao_dich("FPT", "ban", 100, 90_000, NGAY)
    mua(ngay=NGAY)
    with db.connect() as c:
        assert not cp.cho_xac_nhan(c)
    assert not danh_muc.lai_lo()["chia_cho_xac_nhan"]
    assert theo_doi.chay(NOW)["da_bao_vong_doi"] == 1
    assert len(tin) == 1 and "MUA THÊM" in str(tin)
    assert cp.quyet_dinh(d["id"], "ap_dung", "vietcap")
    assert danh_muc.xem_danh_muc()["vi_the"][0]["so_luong"] == 110


@pytest.mark.parametrize("da_ap_dung", [False, True])
def test_xac_nhan_khi_da_ban_het_so_goc(da_ap_dung):
    from zstock import chia_co_phieu as cp

    mua()
    cp.kiem_tra(Nguon(tra([viet(ty_le=0.5)], [])), NOW)
    if da_ap_dung:
        cp.quyet_dinh(1, "ap_dung")
    danh_muc.ghi_giao_dich("FPT", "ban", 100, 90_000, NGAY)
    if da_ap_dung:
        cp.quyet_dinh(1, "hoan_tac")
    dm = danh_muc.xem_danh_muc()
    assert not dm["vi_the"] and not dm["chia_cho_xac_nhan"]
    with db.connect() as c:
        d, = cp.du_lieu_web(c)["cac_dot"]
        assert d["hop_le"] == ["vietcap"]
        assert [sl for sl, _ in d["xem_truoc"][""]] == [100, 150]
    assert cp.quyet_dinh(1, "bo_qua")
    assert cp.quyet_dinh(1, "hoan_tac")
    assert cp.quyet_dinh(1, "ap_dung")
    assert danh_muc.xem_danh_muc()["vi_the"][0]["so_luong"] == 50


def test_ap_dung_kiem_tra_ca_lenh_ban_sau_gdkhq(tmp_path):
    from zstock import chia_co_phieu as cp

    mua()
    cp.kiem_tra(Nguon(tra([viet()], [])), NOW)
    # Mô phỏng lịch sử không hợp lệ, ngay cả khi cộng thêm 10 cổ phiếu.
    with db.connect() as c:
        c.execute("""INSERT INTO giao_dich(ma,mua_ban,so_luong,gia,ngay)
                     VALUES ('FPT','ban',111,90000,'2026-05-26')""")
    with pytest.raises(ValueError, match="bán quá"):
        cp.quyet_dinh(1, "ap_dung")
    with db.connect() as c:
        assert not db.da_ap_dung(c)
    assert not list((tmp_path / "backups").glob("*.db"))


def test_lech_ngay_mua_va_tuong_lai(monkeypatch):
    from zstock import chia_co_phieu as cp, web_ui

    class Ngay(date):
        @classmethod
        def today(cls):
            return NOW.date()

    monkeypatch.setattr(cp, "date", Ngay)
    mua(ngay=NGAY)
    cp.kiem_tra(Nguon(tra([viet()], [vnd(ngay="2026-06-02")])), NOW)
    with db.connect() as c:
        data = cp.du_lieu_web(c)
        d, = data["cac_dot"]
        assert not d["hop_le"] and not cp.cho_xac_nhan(c)
        html = web_ui.render_chia_co_phieu({**data, "co_tra": True}, "token")
        assert "Sắp tới" in html and 'value="ap_dung"' not in html
    for thao_tac in ("bo_qua", "ap_dung"):
        with pytest.raises(ValueError):
            cp.quyet_dinh(1, thao_tac, "vndirect")


@pytest.mark.parametrize("thao_tac,hoan_tac,co", [
    ("bo_qua", False, True), ("bo_qua", True, True),
    ("ap_dung", False, False), ("ap_dung", True, False),
])
def test_co_chong_lap_khi_quyet_dinh(thao_tac, hoan_tac, co):
    from zstock import chia_co_phieu as cp, quy_tac

    mua()
    cp.kiem_tra(Nguon(tra([viet()], [])), NOW)
    if hoan_tac:
        cp.quyet_dinh(1, thao_tac)
    with db.connect() as c:
        quy_tac.ghi_trang_thai_tin_hieu(c, "FPT", vong_doi.LOAI_CHOT_HET, True, NOW)
    cp.quyet_dinh(1, "hoan_tac" if hoan_tac else thao_tac)
    with db.connect() as c:
        assert quy_tac.doc_trang_thai_tin_hieu(c, "FPT", vong_doi.LOAI_CHOT_HET) is co


@pytest.fixture
def canh(monkeypatch):
    from pathlib import Path
    from zstock import config, notify, theo_doi

    config.quy_tac_config_path().write_text('{"quy_tac_bat":["chien_luoc_vong_doi"]}')
    config.chien_luoc_config_path().write_bytes(Path("chien_luoc.example.json").read_bytes())
    tin = []
    prov = Nguon(tra([], []))
    monkeypatch.setattr(theo_doi, "get_provider", lambda: prov)
    monkeypatch.setattr(notify, "gui_lai", lambda **kw: 0)
    monkeypatch.setattr(notify, "gui", lambda td, nd, **kw: tin.append((td, nd, kw)))
    return prov, tin


def test_khong_mua_them_do_chia(canh):
    from zstock import chia_co_phieu as cp, theo_doi

    prov, tin = canh
    prov.kq = tra([viet(ty_le=0.25)], [vnd(ty_le=25)])
    mua(sl=1234)
    with db.connect() as c:
        c.execute("INSERT INTO trang_thai_quy_tac VALUES ('FPT',?,1,'cu')", (vong_doi.LOAI_CHOT_HET,))
    for i in (0, 1, 7):
        assert theo_doi.chay(NOW + timedelta(hours=i), True)["da_bao_vong_doi"] == 0
    assert len(tin) == 1 and "25%" in str(tin) and "1234" not in str(tin)
    assert "MUA THÊM" not in str(tin) and "100,000" not in str(tin)
    with db.connect() as c:
        assert c.execute("SELECT dang_bat FROM trang_thai_quy_tac").fetchall()[0][0] == 1
        d, = cp.cho_xac_nhan(c)
    cp.quyet_dinh(d["id"], "ap_dung")
    assert theo_doi.chay(NOW + timedelta(hours=8), True)["da_bao_vong_doi"] == 0
    assert len(tin) == 1


def test_bb_rsi30_cho_chia_roi_tinh_theo_von_da_dieu_chinh(canh):
    from zstock import chia_co_phieu as cp, theo_doi

    prov, tin = canh
    prov.kq = tra([viet()], [vnd()])
    mua()
    cfg = vong_doi.doc_cau_hinh_chien_luoc()
    assert cfg.che_do_tin_hieu == "bb_rsi30"
    for phut in (0, 5):
        assert theo_doi.chay(NOW + timedelta(minutes=phut))["da_bao_vong_doi"] == 0
    assert prov.goi_lich_su == []
    assert len(tin) == 1 and "xác nhận" in tin[0][1]
    with db.connect() as c:
        dot_cho, = cp.cho_xac_nhan(c)
    assert cp.quyet_dinh(dot_cho["id"], "ap_dung")
    gv = 10_000_000 / 110
    with db.connect() as c:
        vd = c.execute("SELECT * FROM vong_doi").fetchone()
        assert vd["so_luong"] == 110 and vd["gv_bq"] == pytest.approx(gv)
        assert vd["moc_chot"] == pytest.approx(gv * 1.0015 * 1.25 / 0.9975)
    assert theo_doi.chay(NOW + timedelta(minutes=10))["da_bao_vong_doi"] == 1
    assert prov.goi_lich_su == ["FPT"]
    assert len(tin) == 2 and "MUA THÊM" in tin[-1][0]
    assert "vốn BQ 90,909" in tin[-1][1] and "RSI 0.0" in tin[-1][1]
    with db.connect() as c:
        moc = c.execute("SELECT moc_chot FROM vong_doi").fetchone()[0]
        assert moc == pytest.approx(gv * 1.0015 * 1.03 / 0.9975)


def test_gioi_han_tra_va_hoan_tin(canh):
    from zstock import theo_doi

    prov, tin = canh
    for ma in ("FPT", "HPG", "VNM", "VCB"):
        mua(ma)
    assert theo_doi.chay(NOW)["da_bao_vong_doi"] == 3
    assert len(prov.goi) == 3 and "VNM" not in str(tin)
    assert prov.goi_lich_su == ["FPT", "HPG", "VCB"]
    assert theo_doi.chay(NOW + timedelta(minutes=5))["da_bao_vong_doi"] == 1
    assert len(prov.goi) == 4 and prov.goi[-1][0] == "VNM"
    mua(ngay="2025-01-01")
    theo_doi.chay(NOW + timedelta(minutes=10))
    assert len(prov.goi) == 5 and prov.goi[-1][1] == date(2025, 1, 1)
    theo_doi.chay(NOW + timedelta(hours=7), True)
    assert [x[0] for x in prov.goi[-3:]] == ["HPG", "VCB", "VNM"]


@pytest.mark.parametrize("so_ngay,nhac", [(None, True), (2, False), (4, True)])
def test_mat_nguon_chia_khong_mat_gia(canh, so_ngay, nhac):
    from zstock import chia_co_phieu as cp, theo_doi

    prov, tin = canh
    mua()
    if so_ngay:
        cp.kiem_tra(prov, NOW - timedelta(days=so_ngay))
    prov.kq = ProviderError("Cả hai nguồn lỗi")
    danh_muc.dat_canh_bao("FPT", "duoi", 90_000)
    kq = theo_doi.chay(NOW)
    assert kq["loi_ma"] == kq["loi_lien_tiep"] == 0
    assert kq["da_bao_vong_doi"] == 1 and len(tin) == 2
    for nd in (tin[-1][1], tin[-1][2]["noi_dung_discord"]):
        assert ("chưa kiểm tra được chia cổ phiếu" in nd) == nhac


def test_khong_tra_khi_tat_va_khong_chan_tuong_lai(canh):
    from zstock import config, theo_doi

    prov, tin = canh
    mua()
    prov.kq = tra([viet(ngay="2026-06-02")], [])
    theo_doi.chay(NOW)
    assert len(tin) == 1 and "MUA THÊM" in str(tin)
    config.quy_tac_config_path().write_text("{}")
    theo_doi.chay(NOW + timedelta(days=1))
    assert len(prov.goi) == 1 and len(tin) == 1


def test_doi_ngay_xa_sau_quyet_dinh():
    from zstock import chia_co_phieu as cp

    mua()
    prov = Nguon(tra([viet()], []))
    cp.kiem_tra(prov, NOW)
    cp.quyet_dinh(1, "ap_dung")
    prov.kq = tra([viet(ngay="2026-04-25")], [])
    cp.kiem_tra(prov, NOW)
    with db.connect() as c:
        assert not cp.cho_xac_nhan(c)
        d, = cp.du_lieu_web(c)["cac_dot"]
        assert d["ngay"] == NGAY and d["canh_bao"]
        assert d["nguon"]["vietcap"]["ngay"] == "2026-04-25"


def test_doi_ngay_xa_va_huy_dot_cho():
    from zstock import chia_co_phieu as cp

    mua()
    moi = "2026-04-25"
    prov = Nguon(tra([viet()], [vnd()]))
    cp.kiem_tra(prov, NOW)
    prov.kq = tra(None, [vnd(ngay=moi)])
    cp.kiem_tra(prov, NOW)
    with db.connect() as c:
        assert {d["ngay"] for d in cp.cho_xac_nhan(c)} == {NGAY, moi}
    prov.kq = tra([], [vnd(ngay=moi)])
    cp.kiem_tra(prov, NOW)
    with db.connect() as c:
        assert [d["ngay"] for d in cp.cho_xac_nhan(c)] == [moi]
    prov.kq = tra([], [])
    cp.kiem_tra(prov, NOW)
    with db.connect() as c:
        assert not cp.du_lieu_web(c)["cac_dot"]


@pytest.mark.parametrize("quyet_dinh", ["bo_qua", "ap_dung"])
def test_khong_xoa_dot_da_quyet_dinh_va_ngoai_khoang_tra(quyet_dinh):
    from zstock import chia_co_phieu as cp

    mua()
    cp.kiem_tra(Nguon(tra([viet(), viet(ngay="2026-08-01")], [])), NOW)
    cp.quyet_dinh(1, quyet_dinh)
    cp.kiem_tra(Nguon(tra([], [])), datetime(2026, 4, 1))
    with db.connect() as c:
        assert [r[0] for r in c.execute("SELECT ngay FROM chia_co_phieu ORDER BY ngay")] == [
            NGAY, "2026-08-01"]


def test_nguon_lech_tam_loi_khong_tu_chon_thay_chu():
    from zstock import chia_co_phieu as cp

    mua()
    prov = Nguon(tra([viet()], [vnd(ty_le=15)]))
    cp.kiem_tra(prov, NOW)
    prov.kq = tra(None, [vnd(ty_le=15)])
    cp.kiem_tra(prov, NOW + timedelta(hours=7))
    with pytest.raises(ValueError, match="nguồn"):
        cp.quyet_dinh(1, "ap_dung")


def test_dung_nguong_va_hai_dot_gan_nhau():
    ds = tra([viet(ty_le=0.1005), viet(ngay="2026-05-26")],
             [vnd(), vnd(ngay="2026-06-05")])["su_kien"]
    assert [d["doi_chieu"] for d in ds] == ["khop", "lech"]
    assert ds[0]["ty_le"] == "0.1005"
    assert len(tra([viet()], [vnd(ngay="2026-06-05")])["su_kien"]) == 2


def test_khong_ghi_de_khi_gui_form_cu():
    from zstock import chia_co_phieu as cp

    mua()
    prov = Nguon(tra([viet()], []))
    cp.kiem_tra(prov, NOW)
    with db.connect() as c:
        d, = cp.cho_xac_nhan(c)
    prov.kq = tra([viet(ty_le=0.2)], [])
    cp.kiem_tra(prov, NOW + timedelta(minutes=1))
    with pytest.raises(ValueError, match="thay đổi"):
        cp.quyet_dinh(d["id"], "ap_dung", phien_ban=d["cap_nhat_luc"])
    with db.connect() as c:
        assert not db.da_ap_dung(c)


def test_nguon_loi_cau_truc_phan_trang():
    with pytest.raises(ProviderError, match="cấu trúc"):
        tra(lambda _: {"successful": True, "data": {"last": "false", "content": []}}, None)


def test_canh_gia_khi_du_lieu_dot_chia_khong_hop_le(canh):
    from zstock import theo_doi

    prov, tin = canh
    prov.kq = {"su_kien": [{"ma": "FPT"}], "loi": ""}
    mua()
    danh_muc.dat_canh_bao("FPT", "duoi", 90_000)
    kq = theo_doi.chay(NOW)
    assert kq["loi_ma"] == 0 and kq["da_bao_vong_doi"] == 1
    assert len(tin) == 2 and "chưa kiểm tra được chia cổ phiếu" in str(tin)


def test_giao_dich_ban_sau_chia_co_the_xoa_lenh_mua_thua():
    from zstock import chia_co_phieu as cp, theo_doi

    mua()
    thua = mua(ngay=NGAY, sl=2)
    cp.kiem_tra(Nguon(tra([viet()], [])), NOW)
    cp.quyet_dinh(1, "ap_dung")
    danh_muc.ghi_giao_dich("FPT", "ban", 107, 95_000, NGAY)
    db.xoa_giao_dich(thua)
    with db.connect() as c:
        muc, = theo_doi._lay_danh_sach_muc_tieu(c)
        assert muc[3] == 3 and round(muc[2]) == 90_909
        assert c.execute("SELECT so_luong FROM vong_doi").fetchone()[0] == 3
