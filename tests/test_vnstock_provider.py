"""Kiểm thử VnstockProvider bằng dữ liệu ghi sẵn (vnstock đang chưa có trên PyPI)."""
from __future__ import annotations

import sys
import types
from datetime import date, datetime

import pytest

from zstock import data, theo_doi


class _FakeDataFrame:
    def __init__(self, rows: list[dict]):
        self._rows = rows

    def to_dict(self, orient: str = "records") -> list[dict]:
        assert orient == "records"
        return [dict(r) for r in self._rows]


def _tao_module_vnstock_gia() -> types.ModuleType:
    mod = types.ModuleType("vnstock")

    class _EquityMarket:
        def __init__(self, symbol: str):
            self.symbol = symbol

        def ohlcv(self, start: str, end: str, interval: str = "1D"):
            assert interval == "1D"
            return _FakeDataFrame([
                {
                    "time": "2026-12-18T00:00:00",
                    "open": 120_000,
                    "high": 123_000,
                    "low": 119_000,
                    "close": 122_500,
                    "volume": 1_500_000,
                },
                {
                    "time": "2026-12-21",
                    "open": 122_500,
                    "high": 125_000,
                    "low": 122_000,
                    "close": 124_000,
                    "volume": 2_100_000,
                },
                {
                    # ngoài khoảng lọc sẽ bị bỏ
                    "time": "2026-01-02",
                    "open": 90_000,
                    "high": 91_000,
                    "low": 89_000,
                    "close": 90_500,
                    "volume": 500_000,
                },
            ])

    class Market:
        def __init__(self, source: str):
            self.source = source

        def equity(self, symbol: str):
            return _EquityMarket(symbol)

    class _EquityFundamental:
        def __init__(self, symbol: str):
            self.symbol = symbol

        def ratio(self, period: str = "quarter", source: str = "ssi"):
            assert period == "quarter"
            return _FakeDataFrame([
                {
                    "P/E": 18.4,
                    "P/B": 3.2,
                    "ROE": 21.5,
                    "revenue_growth": 14.2,
                    "net_profit_growth": 19.8,
                }
            ])

    class Fundamental:
        def equity(self, symbol: str):
            return _EquityFundamental(symbol)

    class _IndexRef:
        def __init__(self, name: str):
            self.name = name

        def members(self):
            return _FakeDataFrame([
                {"symbol": "fpt"},
                {"symbol": "HPG"},
                {"symbol": "HPG"},  # trùng sẽ bị loại
                {"symbol": "VNM"},
                {"symbol": "bad!"},  # không hợp lệ sẽ bị bỏ
            ])

    class Reference:
        def __init__(self, source: str):
            self.source = source

        def index(self, name: str):
            return _IndexRef(name)

    mod.Market = Market
    mod.Fundamental = Fundamental
    mod.Reference = Reference
    return mod


def test_vnstock_provider_lich_su_chi_so_va_danh_sach(monkeypatch):
    monkeypatch.setitem(sys.modules, "vnstock", _tao_module_vnstock_gia())
    monkeypatch.setenv("ZSTOCK_PROVIDER", "vnstock")
    monkeypatch.setenv("ZSTOCK_VNSTOCK_SOURCE", "ssi")
    data.get_provider.cache_clear()

    prov = data.get_provider()
    assert prov.nguon == "vnstock (chua kiem chung)"

    bars = prov.lich_su("fpt", date(2026, 12, 15), date(2026, 12, 21))
    assert [b["ngay"] for b in bars] == ["2026-12-18", "2026-12-21"]
    assert bars[-1] == {
        "ngay": "2026-12-21",
        "mo": 122_500.0,
        "cao": 125_000.0,
        "thap": 122_000.0,
        "dong": 124_000.0,
        "khoi_luong": 2_100_000,
    }

    chi_so = prov.chi_so_tai_chinh("FPT")
    assert chi_so == {
        "pe": 18.4,
        "pb": 3.2,
        "roe_pct": 21.5,
        "tang_truong_doanh_thu_pct": 14.2,
        "tang_truong_loi_nhuan_pct": 19.8,
    }

    assert prov.danh_sach() == ["FPT", "HPG", "VNM"]


def test_theo_doi_dung_gia_dong_cua_vnstock(monkeypatch):
    monkeypatch.setitem(sys.modules, "vnstock", _tao_module_vnstock_gia())
    monkeypatch.setenv("ZSTOCK_PROVIDER", "vnstock")
    data.get_provider.cache_clear()

    gia, nguon, ngay = theo_doi._lay_gia("FPT", datetime(2026, 12, 21))
    assert nguon == "vnstock (chua kiem chung)"
    assert gia == 124_000.0 and ngay == "2026-12-21"


def test_provider_khong_hop_le(monkeypatch):
    monkeypatch.setenv("ZSTOCK_PROVIDER", "khong-ton-tai")
    data.get_provider.cache_clear()
    with pytest.raises(ValueError, match="ZSTOCK_PROVIDER"):
        data.get_provider()
