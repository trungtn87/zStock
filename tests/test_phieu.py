import http.client
import json
import threading
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

import pytest

pytest.importorskip("numpy")
from zstock.phieu import chay, nguon, so, tao, web

VN = nguon.VN


def lich(n, dau="2026-01-05"):
    d, ra = date.fromisoformat(dau), []
    while len(ra) < n:
        if d.weekday() < 5:
            ra.append(d.isoformat())
        d += timedelta(1)
    return ra


def nen(ngay, gia=20., kl=1000):
    return dict(date=ngay, open=gia, close=gia, adOpen=gia, adClose=gia, nmVolume=kl, nmValue=2e10)


def ho_so(**k):
    b = dict(quy="2026-09-30", roe=.2, quy_lai=8, lnst=1e12, tang_truong=.1, tai_chinh=False, no_tai_san=.4, dong_tien_lai=1.2, quy_cung_ky=.3)
    return dict(dict(gia=20000, so_phien=250, ma200=.1, dinh=-.1, lai20=.02, bien_dong=.01, gt20=3e10, tong20=6e11, pe=8., pe_ngay="2026-12-22",
                     pe_tv=10., bctc=b, ten="Công ty A", nganh=None, diem=90, mau_hinh=[], ngoai20=1e9, su_kien=[], tin=[], loi_tin=False), **k)


def phieu(ma="AAA", ngay="2026-12-23", **k):
    return tao.dung(ma, ngay, "Công ty", ho_so(**k), "Trung tính", .02)


def luc(s):
    return datetime.fromisoformat(s).replace(tzinfo=VN)


@pytest.fixture
def tep(tmp_path):
    return tmp_path / "p.db"


def them(tep, **k):
    with so.mo(tep) as c:
        assert so.them_phieu(c, phieu(**k), luc("2026-12-23T16:00"))
        return so.danh_sach(c)[0]["id"]


@pytest.mark.parametrize("ngay,kq", [("2026-12-01", "2026-12-17"), ("2026-12-17", "2026-12-17"), ("2026-12-18", "2027-01-21")])
def test_dao_han_thu_nam_tuan_ba(ngay, kq):
    assert tao.dao_han(ngay) == kq


def test_so_gia_khong_nhin_tuong_lai_va_can_dung_ngay():
    ds = lich(210)
    truoc = [nen(d) for d in ds[:200]]
    assert tao.so_gia(truoc + [nen(d, 99) for d in ds[200:]], ds[199]) == tao.so_gia(truoc, ds[199])
    assert tao.so_gia(truoc, ds[200]) is None


def test_pe_qua_cu_coi_nhu_thieu():
    assert tao.dinh_gia({"2026-12-10": 8.}, "2026-12-23")["pe"] is None
    assert tao.dinh_gia({"2026-12-22": 8., "2026-12-24": 5.}, "2026-12-23")["pe"] == 8


def test_chon_cong_ty_loai_ma_khong_dat():
    b = ho_so()["bctc"]
    hs = dict(TOT=ho_so(pe=5.), LO=ho_so(pe=5., bctc=dict(b, quy_lai=7)), DAT=ho_so(pe=30.), DAO=ho_so(pe=5., bien_dong=.05),
              TO=ho_so(pe=5., gia=100_000), THIEU=ho_so(pe=5., bctc=None), AM=ho_so(pe=-3.))
    assert tao.chon_cong_ty(hs) == ["TOT"]


def test_ly_do_hai_chieu_su_kien_va_tin():
    p = phieu(bctc=None, pe=25., pe_tv=10., ma200=-.2, su_kien=[dict(ngay="2026-12-28", ten="Cổ tức bằng tiền"), dict(ngay="2027-01-30", ten="Họp")],
              tin=[dict(luc="2026-12-20T08:00+07:00", tieu_de="Xác minh vụ việc trốn thuế", link="https://cafef.vn/a.chn"),
                   dict(luc="2026-12-20T08:00+07:00", tieu_de="AAA mở nhà máy", link="https://cafef.vn/b.chn")])
    k = " ".join(p["khong"])
    assert "Thiếu báo cáo" in k and "vượt mức 20" in k and "dưới trung bình 200" in k and "28/12" in k and "tính lại các mốc" in k and "1 tin cần đọc" in k
    assert "Họp" not in k
    assert "18.000 đồng" in p["sai_khi"][0]


def test_doc_tin_chi_nhan_lien_ket_cafef_va_dung_khoang():
    ms = lambda s: f"/Date({int(luc(s).timestamp() * 1000)})/"
    d = [dict(Title="Đúng", DeployDate=ms("2026-12-20T08:00"), LinkDetail="/a-1.chn?x=1"), dict(Title="Sau", DeployDate=ms("2026-12-25T08:00"), LinkDetail="/b.chn"),
         dict(Title="Lạ", DeployDate=ms("2026-12-20T08:00"), LinkDetail="//evil.example/a"), dict(Title="Js", DeployDate=ms("2026-12-20T08:00"), LinkDetail="javascript:alert(1)")]
    ra = nguon.doc_tin(json.dumps({"Data": d}).encode(), luc("2026-12-01T00:00"), luc("2026-12-23T16:00"))
    assert [(t["tieu_de"], t["link"]) for t in ra] == [("Đúng", "https://cafef.vn/a-1.chn")]


def test_lua_chon_chi_them_va_khoa_truoc_phien_sau(tep):
    i = them(tep)
    with so.mo(tep) as c:
        so.chon(c, i, "cho", "chờ tin", luc("2026-12-23T17:00"))
        so.chon(c, i, "mua", "lãi đều", luc("2026-12-25T18:00"))  # thứ Sáu
        so.chon(c, i, "bo_qua", "nghĩ lại", luc("2026-12-28T08:59"))
        with pytest.raises(ValueError, match="khóa"):
            so.chon(c, i, "mua", "đổi", luc("2026-12-28T09:00"))
        p, = so.danh_sach(c)
    assert len(p["lua_chon"]) == 3 and so.nhom(p) == "bo_qua" and so.ngay_neo(p) == "2026-12-25"


def test_can_ly_do_va_con_han(tep):
    i = them(tep)
    with so.mo(tep) as c:
        for lua, ly, t in (("mua", "  ", "2026-12-23T17:00"), ("ban", "x", "2026-12-23T17:00"), ("mua", "x", "2027-01-07T08:00")):
            with pytest.raises(ValueError):
                so.chon(c, i, lua, ly, luc(t))


def test_cham_vao_phien_sau_va_so_voi_chi_so():
    ds = lich(25)
    vni = [dict(ngay=d, mo=1000. + i, dong=1000. + i) for i, d in enumerate(ds)]
    n = [nen(d, 10 + i) for i, d in enumerate(ds)]
    k = so.cham(n, vni, ds[0], 20, ds[-1])
    assert (k["vao"], k["ra"]) == (ds[1], ds[20])
    assert k["lai"] == pytest.approx(30 / 11 - 1) and k["lai_vni"] == pytest.approx(1020 / 1001 - 1) and k["giam_nhat"] == 0
    assert so.cham(n, vni, ds[0], 20, ds[19]) is None
    # Nghỉ giao dịch 3 phiên: cả mã và chỉ số cùng tính từ phiên giao dịch lại.
    assert so.cham([x for x in n if x["date"] not in ds[1:4]], vni, ds[0], 20, ds[-1])["vao"] == ds[4]
    assert so.cham([x for x in n if x["date"] > ds[11]], vni, ds[0], 5, ds[-1]) is None


def test_chi_hien_ty_le_khi_du_mau():
    k = {20: dict(lai=.1, lai_vni=.05)}
    ds = [dict(cuoi=dict(chon="mua"), ket_qua=k)] * 29
    r = lambda ds: next(x for x in so.thong_ke(ds) if x["nhom"] == "Mua" and x["moc"] == 20)
    assert not r(ds)["du"] and "tb" not in r(ds)
    assert r(ds + ds[:1])["tb"] == pytest.approx(.05)


def test_khong_cham_khi_con_co_the_chon(tep):
    them(tep)
    with so.mo(tep) as c:
        assert so.con_thieu(c, "2027-01-05") == []
        assert [m for _, m in so.con_thieu(c, "2027-02-01")] == [20]


def test_ban_quet_cu_bi_tu_choi(tmp_path, monkeypatch):
    (tmp_path / "2026-12-10.json").write_text('{"day":"2026-12-10"}')
    monkeypatch.setenv("ZSTOCK_QUET", str(tmp_path))
    with pytest.raises(ValueError, match="quá cũ"):
        chay.lay_ban(luc("2026-12-23T16:00"))


@pytest.fixture
def may(tep):
    m = web.MayChu(0, tep)
    threading.Thread(target=m.serve_forever, daemon=True).start()
    yield m
    m.shutdown()
    m.server_close()


def goi(m, cach, duong, form=None, **dau):
    c = http.client.HTTPConnection("127.0.0.1", m.server_port, timeout=5)
    c.request(cach, duong, urlencode(form) if form else None, dau)
    r = c.getresponse()
    return r.status, r.read().decode(), r.getheader("Location")


def test_web_ghi_lua_chon_va_chan_yeu_cau_la(may, tep, monkeypatch):
    nay = datetime.now(VN).date().isoformat()
    i = them(tep, ngay=nay, ten="<script>x</script>")
    ma, html, _ = goi(may, "GET", "/")
    assert ma == 200 and "<script>" not in html and "&lt;script&gt;" in html
    f = dict(id=i, chon="mua", ly_do="<b>lãi đều</b>", csrf=may.csrf)
    assert goi(may, "POST", "/chon", dict(f, csrf="sai"))[0] == 403
    assert goi(may, "POST", "/chon", f, Origin="http://evil.example")[0] == 403
    assert goi(may, "GET", "/", Host="evil.example")[0] == 403
    with so.mo(tep) as c:
        assert not so.danh_sach(c)[0]["lua_chon"]
    assert goi(may, "POST", "/chon", f)[0] == 303
    assert "&lt;b&gt;lãi đều" in goi(may, "GET", "/")[1] and "<b>lãi" not in goi(may, "GET", "/ket-qua")[1]


def test_tao_ngay_khong_lap_ma_con_han(tep, monkeypatch):
    ban = dict(day="2026-12-23", pool=dict(AAA=dict(sector="X", score=90, patterns=[]), BBB=dict(sector="X", score=20, patterns=[])),
               picks=["AAA"], market=dict(state="Tiêu cực"))
    monkeypatch.setattr(chay, "lay_ban", lambda luc: ban)
    monkeypatch.setattr(chay, "ho_so", lambda tai, ma, ngay: {m: dict(ho_so(pe=5. if m == "BBB" else 9.), phien20=[]) for m in ma})
    for t, v in (("khoi_ngoai", lambda t, ma, a, b: {m: {} for m in ma}), ("su_kien", lambda t, ma, a, b: {m: [] for m in ma}),
                 ("ten", lambda t, ma: {}), ("tin", lambda t, m, l: (_ for _ in ()).throw(OSError()))):
        monkeypatch.setattr(nguon, t, v)
    assert chay.tao_ngay(tep, luc("2026-12-23T16:00"), object()) == 2
    assert chay.tao_ngay(tep, luc("2026-12-23T17:00"), object()) == 0
    with so.mo(tep) as c:
        ds = {p["ma"]: p for p in so.danh_sach(c)}
    assert ds["AAA"]["nguon"] == "Quét kỹ thuật" and ds["BBB"]["nguon"] == "Công ty" and ds["AAA"]["loi_tin"] and ds["AAA"]["ngoai20"] is None


def test_khong_mo_hai_trang_cung_cong(may, tep):
    with pytest.raises(OSError):
        web.MayChu(may.server_port, tep)
