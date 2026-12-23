"""Kiểm tra ngoại tuyến bằng giá giả, không mở giai đoạn kiểm định."""

import pytest

np = pytest.importorskip("numpy")

from zstock.dai_han import kiem_dinh as kd
from zstock.dai_han.mo_phong import ViThe, chuan_bi, mo_phong
from zstock.dai_han.quy_tac_dh import MA50, RA, THEM, CauHinh


def test_spearman_dong_hang_va_hang_so():
    dong = [{"chon": {"diem": i}, "cham": {"cagr": -i, "cagr_mdd": 2*i, "mdd": -.1}}
            for i in [2, 1, 1, 5, 3, 3, 6, 7, 8, 9]]
    kq = kd.tong_luoi(dong)
    assert kq["spearman"] == pytest.approx({"cagr": -1, "cagr_mdd": 1})
    assert kq["dau_10"]["cagr"] == -9
    assert kd.loc.rank_ic([2, 2, 1], [3, 2, 1]) == pytest.approx(3**.5/2)
    assert kd.loc.rank_ic([3, 3], [2, 1]) is None
    assert kd.phan_vi(2, [1, 2, 2, 3]) == .5


@pytest.mark.parametrize("san,gia,nghiem,duoi,tren", [
    ("HOSE", 9998, False, 9990, 10000),
    ("HOSE", 10000, True, 9990, 10050),
    ("HSX", 50000, True, 49950, 50100),
    ("HOSE", 50000, False, 50000, 50000),
    ("HOSE", 28734.5, False, 28700, 28750),
    ("HNX", 12345, False, 12300, 12400),
    ("UPCOM", 9000, True, 8900, 9100),
])
def test_lam_tron_dung_phia(san, gia, nghiem, duoi, tren):
    assert kd.lam_tron_gia(gia, san, False, nghiem) == duoi
    assert kd.lam_tron_gia(gia, san, True, nghiem) == tren


def test_muc_kich_hoat_khop_quy_tac():
    dong = np.full(200, 10.)
    d = kd.kich_hoat(CauHinh(them="T3", ra="R5"), 20000, "HOSE", dong)
    v = ViThe(gia_cuoi=20000*1.001, dinh=20000)
    assert THEM["T3"](v, d["gia_them"], MA50, True, 1, 0)
    assert not THEM["T3"](v, d["gia_them"]-50, MA50, True, 1, 0)
    assert d["gia_ban"] == 16000
    d = kd.kich_hoat(CauHinh(them="T4", ra="R7"), 20000, "HOSE", dong)
    assert d["gia_them"] is None
    assert d["tien_lo_gom_phi"] == 2_003_000
    assert d["tien_lo"] == 2_005_003
    for buoc, ly_do in [(0, "R7"), (50, None)]:
        lai = (d["gia_ban"] + buoc) * 100 * .9975 / d["tien_lo"] - 1
        assert RA["R7"](v, 0, 0, True, lai) == ly_do
    d = kd.kich_hoat(CauHinh(them="T5", ra="R6"), 20000, "HOSE", dong)
    assert d["gia_them"] == 20050
    for buoc, dat in [(0, True), (50, False)]:
        gia = d["gia_ban"] + buoc
        assert (gia < .97 * (199*20000 + gia)/200) == dat


@pytest.mark.parametrize("lenh", kd.LENH)
def test_khoa_truoc_doc_du_lieu(monkeypatch, lenh, capsys):
    monkeypatch.setattr(kd, "doc_chot", lambda: pytest.fail("Đã qua khoá"))
    with pytest.raises(SystemExit) as loi:
        kd.main([lenh])
    assert loi.value.code == 2
    assert "bị khoá" in capsys.readouterr().err


def test_thu_tach_hai_cua_so(monkeypatch, tmp_path):
    monkeypatch.setattr(kd, "DICH", tmp_path)
    monkeypatch.setattr(kd, "doc_chot", lambda: {})

    def kiem_tra(args, argv, dich, cuoi, tu, den, chot):
        assert args.thu and not args.mo_kiem_dinh
        assert dich == tmp_path / "thu"
        assert (cuoi, tu, den) == ("2018-12-31", "2019-01-01", "2021-12-31")
        return {"ung_vien": {}}

    monkeypatch.setattr(kd, "thuc_hien", kiem_tra)
    kd.main(["hien-tai", "--thu"])
    assert (tmp_path / "thu/hien_tai.json").exists()
    assert "THỬ" in (tmp_path / "thu/hien_tai.md").read_text(encoding="utf-8")


def test_mot_ma_khong_roi_danh_sach():
    cot = dict(date=[f"2015-07-0{i}" for i in range(1, 8)], close=[30]*7, open=[30]*7,
               adClose=[15]*7, adHigh=[16]*7, adOpen=[15]*7, ceilingPrice=[35]*7,
               floorPrice=[25]*7, nmVolume=[1000]*7)
    tt = chuan_bi({"AAA": cot, "BBB": cot})
    ch = CauHinh(so_ma=1, tran=.2)
    kq = mo_phong(tt, kd.mot_ma(tt, "BBB"), ch, chi_tiet=True)
    assert kq["so_lenh"] == 1 and kq["so_vong"] == 0
    assert kq["so_lenh_khop"][0]["ngay"] == "2015-07-01"
    assert kq["so_lenh_khop"][0]["don_vi"] == 200
    assert list(kq["dong_gop"]) == ["BBB"]
    assert mo_phong(tt, kd.mot_ma(tt, "CCC"), ch)["so_lenh"] == 0
    assert len(set(kd.RIENG)) == 280


def test_dem_ky_khong_dem_doi_khong_nhin_sau():
    ds = {"OD": {"2018-11-30": ["A"], "2019-02-28": ["C"]},
          "CL_OD": {"2018-11-30": ["A", "B"], "2019-02-28": ["C"]}}
    assert kd.dem_ky(ds, "2018-12-31") == {"A": 1, "B": 1}


def test_bootstrap_dung_cung_ngay_va_quy_nam():
    nav = [dict(ngay=f"2019-{i:02}-01", nav=kd.VON * 1.01**i) for i in range(1, 7)]
    diem = {d["ngay"]: 100. for d in nav}
    nav.append(dict(ngay="2019-06-02", nav=2*kd.VON))
    d = kd.chenhlech_thang(nav, diem)
    assert d["quy_nam"] == pytest.approx(.12)
    assert d["ktc95"] == pytest.approx([.12, .12])
