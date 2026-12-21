"""Nguồn dữ liệu giá. Giai đoạn 1 dùng dữ liệu GIẢ (vnstock đang bị PyPI cách ly).

Mọi kết quả mang trường `nguon` để người dùng biết số đó thật hay giả.
"""
from __future__ import annotations

import os
import random
import zlib
from datetime import date, timedelta
from functools import lru_cache
from typing import Protocol

# Tập con VN30 làm danh sách thay cho VN100 cho đến khi có nguồn thật.
DANH_SACH = (
    "ACB BCM BID BVH CTG FPT GAS GVR HDB HPG MBB MSN MWG PLX POW SAB SHB SSB SSI STB "
    "TCB TPB VCB VHM VIB VIC VJC VNM VPB VRE"
).split()


class Provider(Protocol):
    nguon: str

    def lich_su(self, ma: str, tu: date, den: date) -> list[dict]: ...
    def chi_so_tai_chinh(self, ma: str) -> dict: ...
    def danh_sach(self) -> list[str]: ...


def _ngay_lam_viec(tu: date, so: int):
    d, out = tu, []
    while len(out) < so:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


class FakeProvider:
    nguon = "du-lieu-gia (khong phai gia that)"
    _BAT_DAU = date(2020, 1, 1)
    _SO_PHIEN = 2600

    @lru_cache(maxsize=256)
    def _chuoi(self, ma: str) -> tuple:
        rng = random.Random(zlib.crc32(ma.encode()))
        goc = gia = rng.uniform(10_000, 120_000)
        out = []
        for d in _ngay_lam_viec(self._BAT_DAU, self._SO_PHIEN):
            mo = gia
            gia = min(goc * 2.5, max(goc * 0.4, gia * (1 + rng.gauss(0.0, 0.017))))
            rong = rng.uniform(0.003, 0.02)
            out.append({
                "ngay": d.isoformat(), "mo": round(mo, -1),
                "cao": round(max(mo, gia) * (1 + rong), -1),
                "thap": round(min(mo, gia) * (1 - rong), -1),
                "dong": round(gia, -1), "khoi_luong": rng.randint(200_000, 5_000_000),
            })
        return tuple(out)

    def lich_su(self, ma, tu, den):
        return [dict(b) for b in self._chuoi(ma) if tu.isoformat() <= b["ngay"] <= den.isoformat()]

    def chi_so_tai_chinh(self, ma):
        rng = random.Random(zlib.crc32(("tc" + ma).encode()))
        return {
            "pe": round(rng.uniform(6, 30), 1), "pb": round(rng.uniform(0.7, 5), 1),
            "roe_pct": round(rng.uniform(5, 28), 1),
            "tang_truong_doanh_thu_pct": round(rng.uniform(-8, 30), 1),
            "tang_truong_loi_nhuan_pct": round(rng.uniform(-15, 40), 1),
        }

    def danh_sach(self):
        return list(DANH_SACH)


def _chuyen_ngay(val) -> str:
    if hasattr(val, "date") and callable(val.date):
        return val.date().isoformat()
    if hasattr(val, "isoformat") and callable(val.isoformat):
        return str(val.isoformat())[:10]
    return str(val)[:10]


def _so(val) -> float | None:
    if val is None or val == "":
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return f


def _lay_cot(row: dict, *ten_cot: str):
    for ten in ten_cot:
        if ten in row and row[ten] is not None:
            return row[ten]
    return None


def _thanh_records(df) -> list[dict]:
    if df is None:
        return []
    if hasattr(df, "to_dict"):
        return list(df.to_dict(orient="records"))
    if isinstance(df, list):
        return [dict(x) for x in df]
    return list(df)


class VnstockProvider:
    """Adapter dự phòng cho thư viện `vnstock` — **CHƯA KIỂM CHỨNG**.

    Lưu ý: tính đến 21/12/2026 gói `vnstock` đã bị gỡ khỏi PyPI (HTTP 404).
    Khuyến nghị dùng `ZSTOCK_PROVIDER=ssi` (dữ liệu thật SSI iBoard + Vietcap IQ)
    hoặc giữ mặc định `ZSTOCK_PROVIDER=fake` khi thử nghiệm offline.
    """

    nguon = "vnstock (chua kiem chung)"

    def __init__(self, source: str | None = None):
        try:
            import vnstock
        except ImportError as e:  # pragma: no cover
            raise RuntimeError(
                "Chưa cài vnstock (pip install z-stock[vnstock]). Dùng ZSTOCK_PROVIDER=fake."
            ) from e
        self._vnstock = vnstock
        self._source = source or os.environ.get("ZSTOCK_VNSTOCK_SOURCE", "ssi")

    def _quote(self, ma: str, tu: date, den: date):
        if hasattr(self._vnstock, "Market"):
            return self._vnstock.Market(self._source).equity(ma).ohlcv(
                start=tu.isoformat(),
                end=den.isoformat(),
                interval="1D",
            )
        raise RuntimeError("Phiên bản vnstock không có Market.equity(...).ohlcv(...).")

    def _ratio(self, ma: str):
        if hasattr(self._vnstock, "Fundamental"):
            return self._vnstock.Fundamental().equity(ma).ratio(
                period="quarter",
                source=self._source,
            )
        raise RuntimeError("Phiên bản vnstock không có Fundamental.equity(...).ratio(...).")

    def _vn100(self):
        if hasattr(self._vnstock, "Reference"):
            return self._vnstock.Reference(self._source).index("VN100").members()
        raise RuntimeError("Phiên bản vnstock không có Reference.index('VN100').members().")

    def lich_su(self, ma: str, tu: date, den: date) -> list[dict]:
        ma_chuan = chuan_hoa_ma(ma)
        rows = _thanh_records(self._quote(ma_chuan, tu, den))
        out = []
        for r in rows:
            ngay_raw = _lay_cot(r, "ngay", "time", "date", "tradingDate")
            if ngay_raw is None:
                continue
            ngay = _chuyen_ngay(ngay_raw)
            if not (tu.isoformat() <= ngay <= den.isoformat()):
                continue
            mo = _so(_lay_cot(r, "mo", "open"))
            cao = _so(_lay_cot(r, "cao", "high"))
            thap = _so(_lay_cot(r, "thap", "low"))
            dong = _so(_lay_cot(r, "dong", "close"))
            kl = _so(_lay_cot(r, "khoi_luong", "volume"))
            if dong is None:
                continue
            out.append({
                "ngay": ngay,
                "mo": mo if mo is not None else dong,
                "cao": cao if cao is not None else dong,
                "thap": thap if thap is not None else dong,
                "dong": dong,
                "khoi_luong": int(kl) if kl is not None else 0,
            })
        out.sort(key=lambda b: b["ngay"])
        return out

    def chi_so_tai_chinh(self, ma: str) -> dict:
        ma_chuan = chuan_hoa_ma(ma)
        rows = _thanh_records(self._ratio(ma_chuan))
        r = rows[0] if rows else {}

        def _num(*keys: str) -> float | None:
            v = _so(_lay_cot(r, *keys))
            return None if v is None else round(v, 2)

        def _pct(*keys: str) -> float | None:
            v = _so(_lay_cot(r, *keys))
            return None if v is None else round(v, 2)

        return {
            "pe": _num("pe", "P/E", "price_to_earning", "priceToEarning"),
            "pb": _num("pb", "P/B", "price_to_book", "priceToBook"),
            "roe_pct": _pct("roe_pct", "roe", "ROE", "returnOnEquity"),
            "tang_truong_doanh_thu_pct": _pct(
                "tang_truong_doanh_thu_pct",
                "revenue_growth",
                "revenueGrowth",
                "doanh_thu_yoy",
            ),
            "tang_truong_loi_nhuan_pct": _pct(
                "tang_truong_loi_nhuan_pct",
                "profit_growth",
                "net_profit_growth",
                "netProfitGrowth",
                "loi_nhuan_yoy",
            ),
        }

    def danh_sach(self) -> list[str]:
        raw = self._vn100()
        if isinstance(raw, dict):
            items = raw.get("symbols") or raw.get("data") or []
        else:
            items = _thanh_records(raw)
        ket_qua = set()
        for item in items:
            if isinstance(item, str):
                ma = item
            elif isinstance(item, dict):
                ma = _lay_cot(item, "symbol", "ticker", "ma", "code")
            else:
                continue
            if not ma:
                continue
            try:
                ket_qua.add(chuan_hoa_ma(str(ma)))
            except ValueError:
                continue
        return sorted(ket_qua)


@lru_cache(maxsize=1)
def get_provider() -> Provider:
    ten = os.environ.get("ZSTOCK_PROVIDER", "fake").lower()
    if ten == "fake":
        return FakeProvider()
    if ten == "ssi":
        from .data_ssi import SsiProvider
        return SsiProvider()
    if ten == "vnstock":
        return VnstockProvider()
    raise ValueError(f"ZSTOCK_PROVIDER không hợp lệ: {ten}. Hỗ trợ: fake, ssi, vnstock.")


def chuan_hoa_ma(ma: str) -> str:
    m = (ma or "").strip().upper()
    if not (2 <= len(m) <= 10 and m.isalnum()):
        raise ValueError(f"Mã cổ phiếu không hợp lệ: {ma!r}")
    return m
