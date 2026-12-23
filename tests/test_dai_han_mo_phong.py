"""Dữ liệu giả theo đúng đơn vị và tên cột của gia.pkl."""
import math
from dataclasses import replace
from datetime import date, timedelta

import pytest

np = pytest.importorskip("numpy")

from zstock.dai_han.mo_phong import VON, ChiPhi, chuan_bi, mo_phong, xep_hang
from zstock.dai_han.quet_luoi import lam_tron, main, ngau_nhien, vnindex
from zstock.dai_han.quy_tac_dh import (BB, DUOI_200, MA20, MA50, MA200, QUA_BAN,
                                      RA, RSI35, THEM, VAO, CauHinh, luoi, tin_hieu)

NGAY = [(date(2015, 6, 30) + timedelta(days=i)).isoformat() for i in range(400)
        if (date(2015, 6, 30) + timedelta(days=i)).weekday() < 5]
MIEN = ChiPhi(0., 0., 0., 0.)


def gia(dong, mo=None, he_so=None):
    n = len(dong)
    he_so = he_so or [1.] * n
    mo = mo or dong
    return dict(date=NGAY[:n], close=list(dong), open=list(mo),
                adClose=[g*h for g, h in zip(dong, he_so)],
                adOpen=[g*h for g, h in zip(mo, he_so)],
                adHigh=[max(g, x)*h for g, x, h in zip(dong, mo, he_so)],
                nmVolume=[1000]*n, ceilingPrice=[2000]*n, floorPrice=[.01]*n)


def chay(bang, ds, ch=CauHinh(), phi=MIEN, lich=None):
    tt = chuan_bi(bang, lich)
    hang = xep_hang(tt, {NGAY[i]: ma for i, ma in ds.items()})
    return mo_phong(tt, hang, ch, phi=phi, chi_tiet=True)


def test_mua_them_ban_phi_thue_tinh_tay():
    a = gia([40, 40, 36, 37, 39, 41, 44, 44], [40, 40, 40, 35, 39, 41, 45, 44])
    kq = chay({"A": a}, {0: ["A"], 5: []}, CauHinh(them="T1"), ChiPhi())
    chi = (40+35) * 100_000 * 1.001 * 1.0015
    thu = 45 * 200_000 * .999 * .9975
    assert [d["ngay"] for d in kq["so_lenh_khop"]] == [NGAY[i] for i in (1, 3, 6)]
    assert kq["so_vong"] == kq["ty_le_thang"] == 1
    assert kq["tong_lai"] == pytest.approx(thu-chi)
    assert kq["dong_gop"] == pytest.approx({"A": thu-chi})
    assert kq["lai_nam"]["2015"] == pytest.approx(thu-chi)
    assert kq["nav_ngay"][2]["nav"] == pytest.approx(VON-chi + 37*200_000*.9975)
    assert kq["nav_ngay"][-1]["cho_ve"] == pytest.approx(thu)


def test_khong_nhin_truoc_va_chot_xong_moi_doi_ma():
    def chay_den(sau):
        a = gia([50, 50, 44, sau, sau, sau], [50, 50, 44, 43, sau, sau])
        return chay({"A": a}, {0: ["A"], 4: []}, CauHinh(them="T1", ra="R7"))
    x, y = chay_den(60), chay_den(20)
    assert x["nav_ngay"][:2] == y["nav_ngay"][:2]
    assert x["so_lenh_khop"][:2] == y["so_lenh_khop"][:2]
    assert x["so_lenh_khop"][1]["ngay"] == NGAY[3]
    assert x["so_lenh_khop"][2]["ngay"] == NGAY[5]
    b = gia([50]*7)
    kq = chay({"A": b, "B": b}, {0: ["A"], 3: ["B"]}, CauHinh(so_ma=1))
    assert [(d["ngay"], d["ma"]) for d in kq["so_lenh_khop"]] == [
        (NGAY[1], "A"), (NGAY[4], "A"), (NGAY[4], "B")]


@pytest.mark.parametrize("sau", [50, 95])
def test_chia_co_phieu_va_tai_dau_tu_co_tuc(sau):
    a = gia([100]*3+[sau]*4, he_so=[sau/100]*3+[1]*4)
    kq = chay({"A": a}, {0: ["A"], 4: []}, CauHinh(them="T1"))
    assert kq["so_lenh"] == 2
    assert kq["so_lenh_khop"][0]["tien_rong"] == -10_000_000
    assert kq["so_lenh_khop"][0]["don_vi"] == pytest.approx(10000/sau)
    assert all(d["nav"] == pytest.approx(VON) for d in kq["nav_ngay"])


def test_t_cong_ba_ca_co_va_tien_khong_vay():
    a = gia([900]*9)
    kq = chay({"A": a, "B": a}, {0: ["A"], 1: ["B"]}, CauHinh(tran=1))
    assert [(d["ngay"], d["loai"]) for d in kq["so_lenh_khop"]] == [
        (NGAY[1], "mua"), (NGAY[4], "ban"), (NGAY[7], "mua")]
    assert [d["cho_ve"] for d in kq["nav_ngay"]] == [0]*3+[90e6]*3+[0]*2
    assert min(d["tien"] for d in kq["nav_ngay"]) == 10e6


def test_ban_phan_da_ve_khi_lo_moi_chua_ve():
    a = gia([50, 50, 44, 44, 44, 44, 44])
    kq = chay({"A": a}, {0: ["A"], 3: []}, CauHinh(them="T1"))
    assert [(d["ngay"], d["don_vi"]) for d in kq["so_lenh_khop"][2:]] == [
        (NGAY[4], 100), (NGAY[6], 100)]
    assert kq["so_vong"] == 1


def test_tran_san_khong_khoi_luong_va_huy_mua():
    a = gia([50]*10)
    a["ceilingPrice"][1] = 50
    a["floorPrice"][5] = 50
    a["nmVolume"][6] = 0
    b = gia([50]*10)
    b["nmVolume"][1] = 0
    kq = chay({"A": a, "B": b}, {0: ["A", "B"], 1: ["A"], 4: []})
    assert [(d["ngay"], d["ma"]) for d in kq["so_lenh_khop"]] == [
        (NGAY[2], "A"), (NGAY[7], "A")]
    assert kq["so_lenh_khop"][-1]["bao"] == NGAY[4]


def test_tran_von_tinh_ca_phi_va_thu_hang():
    bang = {"A": gia([120]*12), "B": gia([65]*12), "C": gia([20]*12)}
    ds = {0: ["A", "B", "C", "B"]}
    ch = CauHinh(them="T4", so_ma=1)
    kq = chay(bang, ds, ch, ChiPhi())
    assert [d["ma"] for d in kq["so_lenh_khop"]] == ["B"]
    assert chay(bang, ds, ch)["so_lenh_khop"][0]["ma"] == "A"
    kq = chay(bang, {0: ["B"]}, replace(ch, tran=.2))
    assert [d["ngay"] for d in kq["so_lenh_khop"]] == [NGAY[1], NGAY[11]]


def test_tich_luy_lo_ky_khong_mua_bu_va_khong_mua_ngay_vua_ban():
    a = gia([30]*22)
    a["nmVolume"][11] = 0
    kq = chay({"A": a}, {0: ["A"]}, CauHinh(them="T4"))
    assert [d["ngay"] for d in kq["so_lenh_khop"]] == [NGAY[1], NGAY[21]]
    a = gia([30, 30, 40, 40, 40, 40])
    kq = chay({"A": a}, {0: ["A"]}, CauHinh(ra="R4"))
    assert [d["ngay"] for d in kq["so_lenh_khop"]] == [NGAY[1], NGAY[4], NGAY[5]]


@pytest.mark.parametrize("thieu", [True, False])
def test_huy_niem_yet_phien_thu_60(thieu):
    a = gia([100]*(2 if thieu else 62))
    if not thieu:
        a["nmVolume"][2:] = [0]*60
    kq = chay({"A": a}, {0: ["A"]}, lich=NGAY[:62])
    assert kq["nav_ngay"][-2]["nav"] == VON
    assert kq["nav_ngay"][-1]["nav"] == VON-10e6
    assert kq["dong_gop"] == {"A": -10e6}
    assert kq["mdd"] == pytest.approx(-.1)


def test_chot_nua_mot_lan_va_khong_mua_lai_trong_20_phien():
    a = gia([50, 50, 65, 66, 70, 70, 55]+[55]*24)
    kq = chay({"A": a}, {0: ["A"]}, CauHinh(ra="R8"))
    assert [(d["ngay"], d["ly_do"], d["don_vi"]) for d in kq["so_lenh_khop"]] == [
        (NGAY[1], "V1", 100), (NGAY[4], "R8", 50), (NGAY[7], "R3", 50),
        (NGAY[28], "V1", 100)]
    assert kq["so_vong"] == 1
    assert kq["tong_lai"] == 1_250_000


def test_lai_tien_mat_va_khoa_kiem_dinh():
    kq = chay({"A": gia([10]*6)}, {}, phi=replace(MIEN, lai_nam=.08))
    lai = VON * (1.08**(6/365.25)-1)
    assert kq["dong_gop"]["TIEN_MAT"] == pytest.approx(lai)
    with pytest.raises(ValueError, match="khoá"):
        chuan_bi({}, den="2022-01-01")
    tt = chuan_bi({"A": gia([10]*3)}, [*NGAY[:3], "2022-01-01"])
    assert tt.ngay == NGAY[:3]
    with pytest.raises(ValueError, match="khoá"):
        mo_phong(tt, [], tu="2022-01-01")
    with pytest.raises(SystemExit) as loi:
        main(["--giai-doan", "kiem-dinh"])
    assert loi.value.code == 2


def test_v1_khong_can_nen_hom_truoc_va_chot_cuoi_tuan():
    a = gia([30]*7)
    a["nmVolume"][3] = 0
    tt = chuan_bi({"A": a})
    lich = xep_hang(tt, {"2015-07-05": ["A"]})
    kq = mo_phong(tt, lich, chi_tiet=True)
    assert kq["so_lenh_khop"][0]["ngay"] == "2015-07-06"
    assert kq["so_lenh_khop"][0]["so_co"] == 100


def test_thieu_diem_chi_so_khong_lam_mat_phien_chot_va_t_cong_ba():
    tt = chuan_bi({"A": gia([30]*6)})
    diem = {NGAY[1]: 100, NGAY[3]: 80, NGAY[5]: 110}
    kq = vnindex(tt, diem, NGAY[1])
    assert kq["mdd"] == pytest.approx(-.2)
    assert kq["tong_lai"] == pytest.approx(10e6)
    lich = xep_hang(tt, {NGAY[0]: ["A"], NGAY[2]: []})
    ket_qua = mo_phong(tt, lich, chi_tiet=True)
    ban = ket_qua["so_lenh_khop"][-1]
    assert (ban["bao"], ban["ngay"]) == (NGAY[2], NGAY[4])


def test_chi_bao_dung_55_phien_truoc_va_khong_doi_qua_khu():
    dong = np.arange(10., 230.)
    cao = dong.copy()
    cao[55] = 1000
    co = tin_hieu(dong, cao)
    assert not co[54] & VAO["V3"] and co[55] & VAO["V3"]
    assert not co[110] & VAO["V3"] and co[111] & VAO["V3"]
    assert not co[198] & VAO["V5"] and co[199] & VAO["V5"]
    dong[207:] = 1.
    sau = tin_hieu(dong, cao)
    assert np.array_equal(co[:207], sau[:207])
    assert sau[-1] & VAO["V4"] and sau[-1] & DUOI_200


def test_dieu_kien_mua_them_va_ra():
    from zstock.dai_han.mo_phong import ViThe
    v = ViThe(gia_cuoi=100, dinh=120, lan_cuoi=1, so_mua=2)
    assert THEM["T2"](v, 90, MA20, True, 10, 0)
    assert not THEM["T2"](v, 90, MA20, False, 10, 0)
    assert THEM["T3"](v, 108, MA50, False, 10, 0)
    assert THEM["T5"](v, 95, MA200, True, 10, 0)
    assert THEM["T6"](v, 93, RSI35, False, 10, 0)
    assert THEM["BB"](v, 93, QUA_BAN, False, 10, -.05)
    v.so_mua += 1
    assert not THEM["BB"](v, 93, QUA_BAN, False, 10, -.05)
    assert RA["R4"](v, 103, BB, True, .03) == "R4"
    assert RA["R4"](v, 125, 0, True, .25) == "R4"
    assert not RA["R4"](v, 50, BB, False, -.5)
    assert RA["R6"](v, 95, DUOI_200, True, 0) == "R2"


def test_luoi_va_trung_binh_dung_hang_xom():
    bo = luoi()
    assert len(set(bo)) == 1120
    diem = lam_tron({ch: float(ch == bo[0]) for ch in bo})
    assert sum(d > 0 for d in diem.values()) == 20
    assert math.isclose(diem[bo[0]], 1/20)
    assert diem[bo[-1]] == 0.
    ro = {"a": list("ABC"), "b": list("DE")}
    ds = {"a": ["A", "C"], "b": ["E"]}
    mau = ngau_nhien(ds, ro, 9)
    assert mau == ngau_nhien(ds, ro, 9)
    for d in ds:
        assert len(set(mau[d])) == len(ds[d]) and set(mau[d]) <= set(ro[d])
