"""Kiểm thử SsiProvider dựa trên phản hồi thật đã lưu trong tests/fixtures/."""
from __future__ import annotations

import json
import os
import urllib.error
from datetime import date, datetime
from pathlib import Path

import pytest

from zstock import data, thi_truong
from zstock.data_ssi import (
    NGUON_SSI,
    NGUON_VNDIRECT_DU_PHONG,
    TTL_GIA_HIEN_TAI,
    TTL_LICH_SU,
    TTL_TAI_CHINH,
    USER_AGENT,
    VIETCAP_MIN_INTERVAL,
    ProviderError,
    SsiProvider,
    phan_tich_gia_hien_tai_ssi,
    phan_tich_gia_tu_nen,
    phan_tich_lich_su_ssi,
    phan_tich_lich_su_vndirect,
    phan_tich_tai_chinh_vietcap,
    phan_tich_vn100_ssi,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _doc_fixture(ten: str) -> dict:
    return json.loads((FIXTURES / ten).read_text(encoding="utf-8"))


# --- 1. Kiểm thử parser trên fixture thật ---


def test_parse_vn100_fixture_that():
    syms = phan_tich_vn100_ssi(_doc_fixture("ssi_vn100.json"))
    assert len(syms) == 100
    assert {"FPT", "HPG", "VCB"}.issubset(set(syms))
    assert syms == sorted(set(syms))


@pytest.mark.parametrize(
    ("ma", "gia_mong_doi", "thay_doi_mong_doi", "kl_mong_doi"),
    [
        ("FPT", 47_050.0, 0.0, 6_372_000),
        ("HPG", 19_350.0, -2.27, 18_798_700),
        ("VCB", 45_300.0, -3.0, 7_839_900),
    ],
)
def test_parse_gia_hien_tai_fixture_that(ma, gia_mong_doi, thay_doi_mong_doi, kl_mong_doi):
    r = phan_tich_gia_hien_tai_ssi(_doc_fixture(f"ssi_stock_{ma}.json"), ma)
    assert r["ma"] == ma
    assert r["gia"] == gia_mong_doi
    assert r["thay_doi_pct"] == thay_doi_mong_doi
    assert r["khoi_luong"] == kl_mong_doi
    assert r["nguon"] == NGUON_SSI


@pytest.mark.parametrize(
    ("ma", "dong_cuoi_vnd", "kl_cuoi"),
    [
        ("FPT", 47_050.0, 6_372_000),
        ("HPG", 19_350.0, 18_798_700),
        ("VCB", 45_300.0, 7_839_900),
    ],
)
def test_parse_lich_su_quy_doi_nghin_dong_sang_vnd(ma, dong_cuoi_vnd, kl_cuoi):
    bars = phan_tich_lich_su_ssi(_doc_fixture(f"ssi_history_{ma}.json"))
    assert len(bars) >= 15
    assert [b["ngay"] for b in bars] == sorted(b["ngay"] for b in bars)
    cuoi = bars[-1]
    assert cuoi["ngay"] == "2026-12-21"
    assert cuoi["dong"] == dong_cuoi_vnd
    assert cuoi["khoi_luong"] == kl_cuoi
    # Lọc theo khoảng ngày
    loc = phan_tich_lich_su_ssi(
        _doc_fixture(f"ssi_history_{ma}.json"),
        tu=date(2026, 12, 21),
        den=date(2026, 12, 21),
    )
    assert len(loc) == 1 and loc[0]["dong"] == dong_cuoi_vnd


@pytest.mark.parametrize(
    ("ma", "pe", "pb", "roe_pct", "roa_pct"),
    [
        ("FPT", 8.59, 2.07, 26.02, 13.46),
        ("HPG", 6.09, 1.12, 19.69, 10.17),
        ("VCB", 9.36, 1.54, 17.36, 1.61),
    ],
)
def test_parse_tai_chinh_vietcap_fixture_that(ma, pe, pb, roe_pct, roa_pct):
    r = phan_tich_tai_chinh_vietcap(_doc_fixture(f"vietcap_fin_{ma}.json"))
    assert r["pe"] == pe
    assert r["pb"] == pb
    assert r["roe_pct"] == roe_pct
    assert r["roa_pct"] == roa_pct
    assert r["von_hoa"] is not None and r["von_hoa"] > 0
    assert r["ky_bao_cao"] == "2026 Q3"
    # Nguồn chưa có tăng trưởng DT/LN → phải trả None kèm ghi chú, không bịa số
    assert r["tang_truong_doanh_thu_pct"] is None
    assert r["tang_truong_loi_nhuan_pct"] is None
    assert "nguồn chưa có" in r["ghi_chu"]


def test_vietcap_uu_tien_ttm_moi_nhat_truoc_dong_nam():
    rows = [
        {"ratioType": "RATIO_YEAR", "year": "2026", "quarter": 5, "pe": 20},
        {"ratioType": "RATIO_TTM", "year": "2026", "quarter": 4, "pe": 12},
        {"ratioType": "RATIO_TTM", "year": "2026", "quarter": 3, "pe": 11},
        {"ratioType": "RATIO_YEAR", "year": "2027", "quarter": 5, "pe": 21},
    ]
    r = phan_tich_tai_chinh_vietcap({"data": rows})
    assert r["pe"] == 12 and r["ky_bao_cao"] == "2026 Q4"


def test_vietcap_dung_nam_moi_nhat_khi_khong_co_ttm():
    rows = [
        {"ratioType": "RATIO_YEAR", "year": "2026", "quarter": 5, "pe": 20},
        {"ratioType": "RATIO_YEAR", "year": "2025", "quarter": 5, "pe": 18},
    ]
    assert phan_tich_tai_chinh_vietcap({"data": rows})["pe"] == 20


# --- 2. Trường thiếu & đổi cấu trúc ---


def test_truong_thieu_tra_none_va_fallback_ref_price():
    snap = phan_tich_gia_hien_tai_ssi(
        {"code": "SUCCESS", "data": {"matchedPrice": 0, "refPrice": 25_000}},
        "AAA",
    )
    assert snap["gia"] == 25_000.0
    assert snap["thay_doi_pct"] is None
    assert snap["khoi_luong"] == 0

    fin = phan_tich_tai_chinh_vietcap(
        {"successful": True, "data": [{"year": "2026", "quarter": 3, "ratioType": "RATIO_TTM"}]}
    )
    assert fin["pe"] is None and fin["pb"] is None
    assert fin["roe_pct"] is None and fin["roa_pct"] is None
    assert fin["von_hoa"] is None
    assert fin["tang_truong_doanh_thu_pct"] is None
    assert fin["tang_truong_loi_nhuan_pct"] is None


@pytest.mark.parametrize(
    "fn,payload",
    [
        (phan_tich_vn100_ssi, {"code": "ERROR", "data": []}),
        (phan_tich_lich_su_ssi, {"code": "SUCCESS", "data": {"t": [1], "o": [], "h": [], "l": [], "c": [], "v": []}}),
        (lambda p: phan_tich_gia_hien_tai_ssi(p, "FPT"), {"code": "SUCCESS", "data": {}}),
        (phan_tich_tai_chinh_vietcap, {"successful": False, "msg": "bad"}),
    ],
)
def test_doi_cau_truc_nem_loi_ro(fn, payload):
    with pytest.raises(ProviderError):
        fn(payload)


# --- 3. Lỗi mạng, retry, User-Agent trung thực ---


def test_loi_mang_retry_toi_da_2_lan_va_khong_quay_ve_gia(tmp_path):
    calls = []
    sleeps = []

    def bad_fetch(url, timeout, headers):
        calls.append((url, timeout, headers))
        raise urllib.error.URLError("mất kết nối")

    prov = SsiProvider(cache_dir=tmp_path, fetch_fn=bad_fetch, sleep_fn=sleeps.append)
    with pytest.raises(ProviderError, match="Cả hai nguồn giá đều lỗi"):
        prov.gia_hien_tai("FPT")
    # 3 lần SSI + 3 lần VNDirect = 6 lần gọi, 4 lần sleep retry
    assert len(calls) == 6
    assert any("ssi.com.vn" in c[0] for c in calls)
    assert any("vndirect.com.vn" in c[0] for c in calls)
    assert len(sleeps) == 4
    ua = calls[0][2]["User-Agent"]
    assert ua == USER_AGENT and "Mozilla" not in ua


# --- 2b. Dự phòng VNDirect trên fixture thật ---


@pytest.mark.parametrize(
    ("ma", "dong_cuoi_vnd", "kl_cuoi"),
    [
        ("FPT", 47_050.0, 6_372_000),
        ("HPG", 19_350.0, 18_798_700),
        ("VCB", 45_300.0, 7_839_900),
    ],
)
def test_parse_vndirect_fixture_that_va_quy_doi_vnd(ma, dong_cuoi_vnd, kl_cuoi):
    bars = phan_tich_lich_su_vndirect(_doc_fixture(f"vndirect_history_{ma}.json"))
    assert len(bars) >= 15
    assert [b["ngay"] for b in bars] == sorted(b["ngay"] for b in bars)
    cuoi = bars[-1]
    assert cuoi["ngay"] == "2026-12-21"
    assert cuoi["dong"] == dong_cuoi_vnd
    assert cuoi["khoi_luong"] == kl_cuoi

    gia = phan_tich_gia_tu_nen(bars, ma, NGUON_VNDIRECT_DU_PHONG)
    assert gia["ma"] == ma and gia["gia"] == dong_cuoi_vnd
    assert gia["nguon"] == NGUON_VNDIRECT_DU_PHONG


def test_ssi_loi_3_lan_chuyen_sang_vndirect(tmp_path):
    calls = []
    vnd_fpt = _doc_fixture("vndirect_history_FPT.json")

    def fake_fetch(url, timeout, headers):
        calls.append(url)
        if "ssi.com.vn" in url:
            raise urllib.error.URLError("SSI tạm lỗi")
        if "vndirect.com.vn" in url:
            return vnd_fpt
        raise AssertionError(url)

    prov = SsiProvider(cache_dir=tmp_path, fetch_fn=fake_fetch, sleep_fn=lambda _: None)
    gia = prov.gia_hien_tai("FPT")
    assert gia["gia"] == 47_050.0
    assert gia["nguon"] == NGUON_VNDIRECT_DU_PHONG
    assert sum("ssi.com.vn" in u for u in calls) == 3
    assert sum("vndirect.com.vn" in u for u in calls) == 1

    calls.clear()
    bars, nguon = prov.lich_su_kem_nguon("FPT", date(2026, 12, 1), date(2026, 12, 21))
    assert bars[-1]["dong"] == 47_050.0
    assert nguon == NGUON_VNDIRECT_DU_PHONG
    assert sum("ssi.com.vn" in u for u in calls) == 3
    assert sum("vndirect.com.vn" in u for u in calls) == 1


def test_ssi_va_vndirect_lich_su_deu_loi_nem_provider_error(tmp_path):
    def bad_fetch(url, timeout, headers):
        raise urllib.error.URLError("rớt mạng")

    prov = SsiProvider(cache_dir=tmp_path, fetch_fn=bad_fetch, sleep_fn=lambda _: None)
    with pytest.raises(ProviderError, match="SSI.*VNDirect"):
        prov.lich_su_kem_nguon("FPT", date(2026, 12, 1), date(2026, 12, 21))


@pytest.mark.parametrize("code", [403, 404, 429])
def test_loi_http_chan_hoac_doi_endpoint_khong_retry(tmp_path, code):
    calls = []

    def http_err(url, timeout, headers):
        calls.append(url)
        raise urllib.error.HTTPError(url, code, "err", {}, None)

    prov = SsiProvider(cache_dir=tmp_path, fetch_fn=http_err, sleep_fn=lambda _: None)
    with pytest.raises(ProviderError, match=f"HTTP {code}"):
        prov.danh_sach()
    assert len(calls) == 1


# --- 4. Cache trên đĩa & rate-limit Vietcap ---


@pytest.mark.parametrize(
    "ngay_den, luc_ghi, luc_doc, so_lan_goi",
    [
        (21, "11:00", "15:10", 2),
        (21, "11:00", "11:02", 1),
        (21, "11:00", "11:06", 2),
        (21, "15:04", "15:06", 2),
        (21, "15:10", "20:00", 1),
        (21, "15:05", "20:00", 1),
        (22, "11:00", "11:06", 2),  # Ngày kết thúc ở tương lai
    ],
)
def test_cache_lich_su_theo_gio_dong_phien_viet_nam(tmp_path, ngay_den, luc_ghi, luc_doc, so_lan_goi):
    def gio_vn(gio):
        return datetime.fromisoformat(f"2026-12-21T{gio}:00+07:00").timestamp()

    calls = []

    def fake_fetch(url, timeout, headers):
        calls.append(url)
        dong = 90 if len(calls) == 1 else 92
        return {"code": "SUCCESS", "data": {
            "t": [gio_vn("09:00")], "o": [90], "h": [92], "l": [89], "c": [dong], "v": [100],
        }}

    now = gio_vn(luc_ghi)
    prov = SsiProvider(cache_dir=tmp_path, fetch_fn=fake_fetch, clock_fn=lambda: now)
    tu, den = date(2026, 12, 1), date(2026, 12, ngay_den)
    assert prov.lich_su("FPT", tu, den)[-1]["dong"] == 90_000
    now = gio_vn(luc_doc)
    bars, nguon = prov.lich_su_kem_nguon("FPT", tu, den)
    assert len(calls) == so_lan_goi
    assert bars[-1]["dong"] == (90_000 if so_lan_goi == 1 else 92_000)
    assert nguon == NGUON_SSI


def test_cache_cu_ghi_truoc_khi_dong_phien_het_han_dung_15h05(tmp_path):
    ts = datetime.fromisoformat("2026-12-21T15:04:00+07:00").timestamp()
    p = tmp_path / "ssi_hist_FPT_2026-12-01_2026-12-21.json"
    p.write_text(json.dumps({"ts": ts, "data": [{"dong": 90_000}]}), encoding="utf-8")
    prov = SsiProvider(cache_dir=tmp_path, clock_fn=lambda: ts + 60,
                       fetch_fn=lambda *args: {"code": "SUCCESS", "data": {"t": []}})
    assert prov.lich_su("FPT", date(2026, 12, 1), date(2026, 12, 21)) == []


def test_cache_ttl_gia_lich_su_tai_chinh(tmp_path):
    now = [datetime.fromisoformat("2026-12-22T11:00:00+07:00").timestamp()]
    calls = []
    fixtures = {
        "stock": _doc_fixture("ssi_stock_FPT.json"),
        "hist": _doc_fixture("ssi_history_FPT.json"),
        "fin": _doc_fixture("vietcap_fin_FPT.json"),
    }

    def fake_fetch(url, timeout, headers):
        calls.append(url)
        if "/stock/FPT" in url:
            return fixtures["stock"]
        if "/charts/history" in url:
            return fixtures["hist"]
        if "vietcap" in url:
            return fixtures["fin"]
        raise AssertionError(url)

    prov = SsiProvider(
        cache_dir=tmp_path,
        fetch_fn=fake_fetch,
        clock_fn=lambda: now[0],
        sleep_fn=lambda s: now.__setitem__(0, now[0] + s),
    )

    # Giá hiện tại: cache tối đa 60s
    prov.gia_hien_tai("FPT")
    now[0] += TTL_GIA_HIEN_TAI - 1
    prov.gia_hien_tai("FPT")
    assert len(calls) == 1
    now[0] += 2
    prov.gia_hien_tai("FPT")
    assert len(calls) == 2

    # Lịch sử: cache 1 ngày
    tu, den = date(2026, 11, 21), date(2026, 12, 21)
    prov.lich_su("FPT", tu, den)
    now[0] += TTL_LICH_SU - 1
    prov.lich_su("FPT", tu, den)
    assert len(calls) == 3
    now[0] += 2
    prov.lich_su("FPT", tu, den)
    assert len(calls) == 4

    # Tài chính: cache 1 tuần
    prov.chi_so_tai_chinh("FPT")
    now[0] += TTL_TAI_CHINH - 1
    prov.chi_so_tai_chinh("FPT")
    assert len(calls) == 5
    now[0] += 2
    prov.chi_so_tai_chinh("FPT")
    assert len(calls) == 6


def test_vietcap_rate_limit_10_giay(tmp_path):
    now = [1_700_000_000.0]
    slept = []
    fin_fpt = _doc_fixture("vietcap_fin_FPT.json")
    fin_hpg = _doc_fixture("vietcap_fin_HPG.json")

    def fake_fetch(url, timeout, headers):
        return fin_fpt if "/FPT/" in url else fin_hpg

    def fake_sleep(s):
        slept.append(s)
        now[0] += s

    prov = SsiProvider(
        cache_dir=tmp_path,
        fetch_fn=fake_fetch,
        clock_fn=lambda: now[0],
        sleep_fn=fake_sleep,
    )
    prov.chi_so_tai_chinh("FPT")
    assert slept == []
    now[0] += 3.0
    prov.chi_so_tai_chinh("HPG")
    assert len(slept) == 1
    assert slept[0] == pytest.approx(VIETCAP_MIN_INTERVAL - 3.0)


# --- 5. Tích hợp với get_provider() và MCP tool ---


def test_mac_dinh_van_la_fake_va_dang_ky_ssi(monkeypatch):
    monkeypatch.delenv("ZSTOCK_PROVIDER", raising=False)
    data.get_provider.cache_clear()
    assert isinstance(data.get_provider(), data.FakeProvider)

    monkeypatch.setenv("ZSTOCK_PROVIDER", "ssi")
    data.get_provider.cache_clear()
    assert isinstance(data.get_provider(), SsiProvider)


def test_tool_thi_truong_voi_ssi_provider(monkeypatch, tmp_path):
    fixtures = {
        "stock": _doc_fixture("ssi_stock_FPT.json"),
        "fin": _doc_fixture("vietcap_fin_FPT.json"),
    }

    def fake_fetch(url, timeout, headers):
        return fixtures["stock"] if "ssi.com.vn" in url else fixtures["fin"]

    prov = SsiProvider(cache_dir=tmp_path, fetch_fn=fake_fetch, sleep_fn=lambda _: None)
    monkeypatch.setattr(data, "get_provider", lambda: prov)
    monkeypatch.setattr(thi_truong, "get_provider", lambda: prov)

    g = thi_truong.gia_hien_tai("fpt")
    assert g["ma"] == "FPT" and g["gia"] == 47_050.0 and g["nguon"] == NGUON_SSI

    cs = thi_truong.chi_so_tai_chinh("fpt")
    assert cs["pe"] == 8.59 and cs["roe_pct"] == 26.02
    assert cs["tang_truong_doanh_thu_pct"] is None
    assert cs["tang_truong_loi_nhuan_pct"] is None
    assert "nguồn chưa có" in cs["ghi_chu"]
    assert cs["nguon"] == NGUON_SSI


# --- 6. Live test (bỏ qua mặc định, bật bằng ZSTOCK_LIVE=1) ---


@pytest.mark.skipif(os.environ.get("ZSTOCK_LIVE") != "1", reason="Chỉ chạy khi đặt ZSTOCK_LIVE=1")
def test_live_ssi_va_vietcap(monkeypatch, tmp_path):
    monkeypatch.setenv("ZSTOCK_PROVIDER", "ssi")
    monkeypatch.setenv("ZSTOCK_HOME", str(tmp_path))
    data.get_provider.cache_clear()

    g = thi_truong.gia_hien_tai("FPT")
    assert g["gia"] > 0 and g["nguon"] == NGUON_SSI

    cs = thi_truong.chi_so_tai_chinh("FPT")
    assert cs["pe"] is not None and cs["roe_pct"] is not None
    assert cs["tang_truong_doanh_thu_pct"] is None
    assert cs["nguon"] == NGUON_SSI
