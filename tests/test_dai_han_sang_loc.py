"""Dữ liệu giả, ngoại tuyến. Không mở giai đoạn kiểm định."""
import json
import pickle
from datetime import date, timedelta

import pytest

np = pytest.importorskip("numpy")

from zstock.dai_han import sang_loc as sl

CHOT = "2019-05-31"


def bao_cao(mau=1, ngay=CHOT):
    return {n: {"mau": mau, 23000: 10 + i, 14000: 100 + i, 14110: 1e9,
                12700: 200, 13000: 80, 32000: 12}
            for i, n in enumerate(sl.tam_quy(ngay))}


def gia_gia(lich):
    n = len(lich)
    return dict(date=lich, floor=["HOSE"] * n, nmValue=np.full(n, 10e9), nmVolume=np.full(n, 1e6),
                close=np.full(n, 20.), adClose=np.full(n, 10.),
                open=np.full(n, 20.), adOpen=np.full(n, 10.))


def lich_gia(dau="2018-01-01", cuoi=CHOT):
    ngay = np.arange(np.datetime64(dau), np.datetime64(cuoi) + np.timedelta64(1, "D"))
    return ngay[np.is_busday(ngay)].astype(str).tolist()


def test_dung_60_ngay_ke_ca_thang_hai():
    quy = date(2019, 3, 31)
    som, du = [(quy + timedelta(days=i)).isoformat() for i in (59, 60)]
    bang = bao_cao(ngay=som)
    bang["2019-03-31"] = {**bang["2018-12-31"], 23000: 777}
    assert sl.chi_so_bctc(bang, som)["lnst"] == 14 + 15 + 16 + 17
    assert sl.chi_so_bctc(bang, du)["lnst"] == 15 + 16 + 17 + 777
    assert sl.tam_quy("2019-02-28")[-1] == "2018-09-30"
    assert sl.tam_quy("2020-02-29")[-1] == "2019-12-31"


def test_quy_lien_tiep_va_nganh():
    bc = bao_cao()
    hs = sl.chi_so_bctc(bc, CHOT)
    assert hs["roe"] == pytest.approx(62 / 105)
    assert hs["tang_truong"] == pytest.approx(16 / 46)
    assert hs["dong_tien_lai"] == pytest.approx(48 / 62)
    assert hs["no_tai_san"] == .4
    del bc["2018-12-31"][32000]
    assert sl.chi_so_bctc(bc, CHOT) is None
    for q in bc.values():
        q["mau"] = 101
    assert "dong_tien_lai" not in sl.chi_so_bctc(bc, CHOT)
    bc["2017-03-31"] = bc.pop("2018-03-31")
    assert sl.chi_so_bctc(bc, CHOT) is None


@pytest.mark.parametrize("cot", ["nmValue", "nmVolume", "close", "adClose"])
def test_thieu_du_lieu_loai_ma(cot):
    gia = gia_gia(lich_gia())
    i = len(gia["date"]) - 1
    assert sl.ho_so(CHOT, i, gia, bao_cao())
    gia[cot][-10] = np.nan
    assert sl.ho_so(CHOT, i, gia, bao_cao()) is None


def test_nguong_va_chia_co_phieu():
    gia = gia_gia(lich_gia())
    i = len(gia["date"]) - 1
    gia["close"][-21:] = 10
    gia["nmVolume"][-7:-1] = 0
    hs = sl.ho_so(CHOT, i, gia, bao_cao())
    assert hs["so_co"] == 200_000
    assert hs["von_hoa"] == 2e9
    assert hs["da_12_1"] == 0
    gia["nmVolume"][-8] = 0
    assert sl.ho_so(CHOT, i, gia, bao_cao()) is None
    gia["nmVolume"][-8] = 10
    gia["close"][-1] = 120.01
    assert sl.ho_so(CHOT, i, gia, bao_cao()) is None
    gia["close"][-1] = 120
    assert sl.ho_so(CHOT, i, gia, bao_cao())


def test_dung_huong_tach_nhom_va_loc_lo():
    def tao(x, tc=False):
        return dict(roe=x, quy_lai=8, tang_truong=x, lai_von_hoa=x,
                    so_sach_von_hoa=x, da_12_1=x, bien_dong=10-x, sut_giam=10-x,
                    lnst=x, XH=x > 1, tai_chinh=tc, **({} if tc else
                    dict(no_tai_san=10-x, dong_tien_lai=x)))
    ro = {"A": tao(2), "B": tao(1), "C": tao(-1), "D": tao(3, True)}
    ds = sl.lap_danh_sach({CHOT: ro})
    assert sl.xep(ro, "OD") == ["D", "A", "B", "C"]
    assert sl.xep(ro, "DG") == ["A", "B", "D", "C"]
    assert ro["D"]["diem"]["CL"] == .5
    assert ro["A"]["diem"]["CL"] == .9
    assert ro["A"]["diem"]["loc_CL_DA"] == pytest.approx((.9 + 2/3) / 2)
    assert set(ds["CL_DA_OD_XH"][CHOT]) == {"A", "D"}
    for c in sl.CAC_CACH:
        assert ("C" in ds[c][CHOT]) == (not c.startswith("CL"))
    assert sl.rank_ic([3, 3, 1], [1, 1, 5]) == pytest.approx(-1)
    assert sl.rank_ic([1, 1], [1, 2]) is None


def test_tre_hang_van_sap_theo_diem():
    hang = list(range(1, 25))
    assert sl.giu_hang(hang, [21, 20, 16]) == [*range(1, 14), 16, 20]


def test_mo_cua_phien_sau_dinh_gia_va_ngung():
    lich = lich_gia()[:70]
    gia = gia_gia(lich[:4])
    gia["open"][1], gia["adOpen"][1] = 16, 8
    gia["adClose"][2:4] = 8, 12
    loi, sut, tinh_trang = sl.tuong_lai(gia, lich, 1, 62)
    assert loi == pytest.approx(.5)
    assert sut == pytest.approx(.2)
    assert tinh_trang == "mua"
    assert sl.tuong_lai(gia, lich, 1, 63) == (-1, 1, "ngung")
    gia["nmVolume"][1] = 0
    assert sl.tuong_lai(gia, lich, 1, 63) == (0, 0, "khong_mua")


def test_khoa_danh_gia_va_cua_so(tmp_path, monkeypatch):
    monkeypatch.setattr(sl, "KET_QUA", tmp_path)
    with pytest.raises(SystemExit):
        sl.main(["--giai-doan", "kiem-dinh"])
    with pytest.raises(ValueError, match="khoá"):
        sl.danh_gia({}, [], {}, {}, sl.KIEM_DINH)
    assert not list(tmp_path.iterdir())
    lich = lich_gia("2014-07-01", sl.HIEN_TAI)
    moc = list(sl.cac_moc(lich, sl.THIET_KE))
    assert len(sl.ky_chot(lich)) == 48
    assert [sum(h == han for _, h, _, _ in moc) for han in (6, 12)] == [24, 22]
    assert all(sl.THIET_KE[0] <= n < lich[i] < lich[j] <= sl.THIET_KE[1]
               for n, _, i, j in moc)


def test_tron_luong_co_ma_huy_niem_yet(tmp_path, monkeypatch):
    monkeypatch.setattr(sl, "THU_MUC", tmp_path)
    monkeypatch.setattr(sl, "KET_QUA", tmp_path / "ket_qua")
    lich = lich_gia("2014-07-01", sl.HIEN_TAI)
    gia = {"CU": gia_gia([n for n in lich if n <= "2019-06-07"]), "MOI": gia_gia(lich)}
    with (tmp_path / "gia.pkl").open("wb") as tep:
        pickle.dump(gia, tep)
    for k in ("gia", "bctc"):
        sl.ghi_json(tmp_path / f"loi_{k}.json", {})
    quy = sorted({q for n in sl.ky_chot(lich) for q in sl.tam_quy(n)})
    for ma in gia:
        dong = [dict(code=ma, fiscalDate=n, modelType=k // 10000, itemCode=str(k), numericValue=v,
                     createdDate="2010-01-01") for n in quy
                for k, v in next(iter(bao_cao().values())).items() if k != "mau"]
        sl.ghi_json(tmp_path / "bctc" / f"{ma}.json.gz", dong)
    sl.main(["--tien-trinh", "2"])
    ds = json.loads((tmp_path / "danh_sach.json").read_bytes())
    assert len(ds) == 11 and all(len(d) == 48 for d in ds.values())
    assert ds["CL"][CHOT] == ["CU", "MOI"]
    assert ds["CL"][sl.HIEN_TAI] == ["MOI"]
    assert set(json.loads((tmp_path / "ho_so_hien_tai.json").read_bytes())) == {"MOI"}
    bc = json.loads((sl.KET_QUA / "sang_loc_thiet_ke.json").read_bytes())
    assert len(bc["xep_hang"]) == 11
    assert any(k["ngung"] for k in bc["tung_ky"]["12"])
    assert max(k["cuoi"] for k in bc["tung_ky"]["6"]) <= sl.THIET_KE[1]
    assert (sl.KET_QUA / "sang_loc_thiet_ke.md").is_file()
    assert not (sl.KET_QUA / "nhat_ky_mo_kiem_dinh.txt").exists()


def test_nghi_ca_san_khac_thieu_mot_ma(tmp_path):
    lich = lich_gia()
    nghi = lich[-30]
    gia = {"ABC": gia_gia([n for n in lich if n != nghi])}
    tep = tmp_path / "ABC.json.gz"
    sl.ghi_json(tep, [dict(code="ABC", fiscalDate=n, modelType=k // 10000,
                           itemCode=k, numericValue=v)
                       for n, d in bao_cao().items() for k, v in d.items() if k != "mau"])
    viec = (tep, gia, lich, {CHOT: len(lich) - 1})
    assert sl.loc_lo((*viec, {"HOSE": set()})) == {}
    assert "ABC" in sl.loc_lo((*viec, {"HOSE": {nghi}}))[CHOT]


def test_phan_vi_va_bootstrap_dung_khoi():
    assert sl.phan_vi([4, 9, 1, 4]).tolist() == [.5, 1., 0., .5]
    chi_so = sl.khoi(12, 4).reshape(-1, 4)
    assert np.all(np.diff(chi_so, axis=1) % 12 == 1)
    kq = sl.tong_hop([{"x": .125}] * 10, 4)["x"]
    assert kq == {"so_ky": 10, "tb": .125, "ktc95": [.125, .125]}


def test_loi_vuot_dung_ro_va_top_10_sau_giu_hang():
    ro = {i: {"diem": {"DA": i}} for i in range(20)}
    loi = {i: (i/100, .2, "mua") for i in ro}
    kq = sl.thong_ke_ky(ro, loi, "DA", list(range(14, -1, -1)))
    assert kq["rank_ic"] == pytest.approx(1)
    assert kq["top10_vuot"] == 0 and kq["top10_thang"] == 0
    assert kq["top20pct_vuot"] == pytest.approx(.08)
    assert kq["day20pct_vuot"] == pytest.approx(-.08)
