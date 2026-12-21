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


class VnstockProvider:
    nguon = "vnstock"

    def __init__(self):
        try:
            import vnstock  # noqa: F401
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("Chưa cài vnstock (pip install z-stock[vnstock]). Dùng ZSTOCK_PROVIDER=fake.") from e

    def lich_su(self, ma, tu, den):  # pragma: no cover
        raise NotImplementedError("Nối vnstock khi PyPI gỡ cách ly gói.")

    def chi_so_tai_chinh(self, ma):  # pragma: no cover
        raise NotImplementedError

    def danh_sach(self):  # pragma: no cover
        raise NotImplementedError


@lru_cache(maxsize=1)
def get_provider() -> Provider:
    ten = os.environ.get("ZSTOCK_PROVIDER", "fake").lower()
    if ten == "fake":
        return FakeProvider()
    if ten == "vnstock":
        return VnstockProvider()
    raise ValueError(f"ZSTOCK_PROVIDER không hợp lệ: {ten}")


def chuan_hoa_ma(ma: str) -> str:
    m = (ma or "").strip().upper()
    if not (2 <= len(m) <= 10 and m.isalnum()):
        raise ValueError(f"Mã cổ phiếu không hợp lệ: {ma!r}")
    return m
