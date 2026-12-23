"""Kiểm thử ngoại tuyến, chỉ ghi trong thư mục tạm."""
import gzip
import io
import json
import pickle
from datetime import date
from urllib.error import HTTPError

import pytest

pytest.importorskip("numpy")

from zstock.dai_han import tai_du_lieu as dl


@pytest.fixture(autouse=True)
def ngoai_tuyen(monkeypatch):
    def cam_mang(*args, **kwargs):
        raise AssertionError("Không được gọi mạng")
    monkeypatch.setattr(dl, "urlopen", cam_mang)
    monkeypatch.setattr(dl, "TU", date(2024, 1, 1))
    monkeypatch.setattr(dl, "DEN", date(2024, 1, 5))


def gia(ngay, dong=10, dc=10):
    return dict(code="AAA", date=f"2024-01-0{ngay}", floor="HOSE", close=dong, adClose=dc)


def gia_lap(monkeypatch, *goi):
    phan_hoi = iter(goi)
    da_goi = []

    def lay(self, url):
        da_goi.append(url)
        return json.dumps(next(phan_hoi)).encode()
    monkeypatch.setattr(dl.BoTai, "lay", lay)
    return da_goi


def chay(tmp_path, lenh="gia"):
    return dl.main([lenh, "--thu-muc", str(tmp_path)])


def test_phan_trang_va_chay_lai(tmp_path, monkeypatch):
    goi = gia_lap(monkeypatch, *[dict(totalElements=2, data=[gia(i)]) for i in (2, 1)])
    assert chay(tmp_path) == chay(tmp_path) == 0
    assert len(goi) == 2 and goi[1].endswith("size=9500&page=2")
    assert [d["date"] for d in dl.doc_gia(tmp_path)] == ["2024-01-01", "2024-01-02"]


@pytest.mark.parametrize("cuoi", [[], [gia(1)]])
def test_thieu_hoac_trung(tmp_path, monkeypatch, cuoi):
    gia_lap(monkeypatch, dict(totalElements=2, data=[gia(1)]), dict(totalElements=2, data=cuoi))
    assert chay(tmp_path) == 1
    assert json.loads((tmp_path / "loi_gia.json").read_bytes())
    assert not list(tmp_path.rglob("*.gz"))


def test_ngay_nghi(tmp_path, monkeypatch):
    gia_lap(monkeypatch, dict(totalElements=0, data=[]))
    assert chay(tmp_path) == 0
    assert list(dl.doc_gia(tmp_path)) == []


def test_thu_lai_429(monkeypatch):
    cho = []
    def mo(*args, **kwargs):
        if not cho:
            raise HTTPError("https://example.invalid", 429, "", {}, None)
        return io.BytesIO(b"ok")
    monkeypatch.setattr(dl, "urlopen", mo)
    monkeypatch.setattr(dl.time, "sleep", cho.append)
    assert dl.BoTai().lay("https://example.invalid") == b"ok"
    assert cho[0] == 1


def test_gop_va_chi_so_du_phong(tmp_path, monkeypatch):
    dong = [gia(1), gia(2, 10, 14), gia(4, 10, 9), gia(5, 0, 0)]
    gia_lap(monkeypatch, dict(totalElements=4, data=dong), {"code": "ERROR"},
            dict(s="ok", t=[1704067200 + i * 86400 for i in range(5)], c=[1100.5] * 5))
    for lenh in ("gia", "chi-so", "gop"):
        assert chay(tmp_path, lenh) == 0
    with gzip.open(tmp_path / "chi-so/2024.json.gz") as tep:
        assert json.load(tep)[0]["close"] == 1100.5
    with (tmp_path / "gia.pkl").open("rb") as tep:
        assert list(pickle.load(tep)["AAA"]["adClose"]) == [10, 14, 9, 0]
    bc = json.loads((tmp_path / "chat_luong.json").read_bytes())
    assert bc["ngay_thieu"] == ["2024-01-03"]
    assert bc["theo_nam"]["2024"] == {"so_ngay": 4, "so_ma": 1}
    assert bc["so_dong_close_hoac_adClose_bang_0"] == 1
    assert bc["so_ma_nhay_he_so_tren_5_pct"] == 1
    assert [d["date"] for d in bc["hose_tren_25_pct"]] == ["2024-01-02"]


def test_bctc_trung_vi_va_chia_nhom(tmp_path, monkeypatch):
    def du_lieu(goc):
        for i in range(21):
            for j in range(17):
                yield dict(code=f"M{j:02}", nmValue=(2 if i < 11 or j == 16 else 4) * 10**9)
    monkeypatch.setattr(dl, "doc_gia", du_lieu)
    viec = list(dl.cong_viec("bctc", tmp_path))
    nhom = [doi_so[0].split(",") for _, ham, doi_so in viec if ham == dl.tai_bctc]
    assert list(map(len, nhom)) == [7, 7, 2]
    assert nhom[-1] == ["M14", "M15"]


def test_bctc_thieu_tong_trang_hai(tmp_path, monkeypatch):
    loi = {"message": "x" * 250}
    gia_lap(monkeypatch, dict(totalElements=2, data=[{}]), loi)
    with pytest.raises(ValueError, match="Trang 2 thiếu totalElements") as exc:
        dl.tai_bctc(dl.BoTai(), tmp_path / "lo.json.gz", "AAA")
    assert str(exc.value).endswith(json.dumps(loi)[:200])
    assert json.dumps(loi)[:201] not in str(exc.value)


def test_bctc_trung_khoa_qua_hai_trang(tmp_path, monkeypatch):
    d = dict(code="AAA", itemCode=23000, modelType=1, fiscalDate="2024-03-31")
    gia_lap(monkeypatch, *[dict(totalElements=2, data=[dict(d, numericValue=i)]) for i in (1, 2)])
    dich = tmp_path / "lo.json.gz"
    with pytest.raises(ValueError, match="BCTC trùng"):
        dl.tai_bctc(dl.BoTai(), dich, "AAA")
    assert not dich.exists()


@pytest.mark.parametrize("gia_sau", [1000, 1000.09])
def test_chi_so_trung_giu_nen_dau(tmp_path, monkeypatch, capsys, gia_sau):
    ngay = date(2022, 8, 24)
    goi = gia_lap(monkeypatch, dict(code="SUCCESS", data=dict(t=[1661299200] * 2, c=[1000, gia_sau])))
    dich = tmp_path / "chi-so.json.gz"
    dl.tai_chi_so(dl.BoTai(), dich, ngay, ngay)
    assert len(goi) == 1
    assert "Cảnh báo: SSI trùng VNINDEX 2022-08-24" in capsys.readouterr().out
    with gzip.open(dich) as tep:
        assert json.load(tep) == [dict(date="2022-08-24", close=1000, nguon="SSI")]


@pytest.mark.parametrize("gia_sau", [1000.1, 999.8])
def test_chi_so_trung_khac_gia(tmp_path, monkeypatch, gia_sau):
    data = dict(t=[1704067200] * 2, c=[1000, gia_sau])
    gia_lap(monkeypatch, dict(code="SUCCESS", data=data), dict(s="ok", **data))
    dich = tmp_path / "chi-so.json.gz"
    with pytest.raises(ValueError, match="SSI VNINDEX trùng .* khác giá"):
        dl.tai_chi_so(dl.BoTai(), dich, dl.TU, dl.DEN)
    assert not dich.exists()
