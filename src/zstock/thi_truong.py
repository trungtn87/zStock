"""Server MCP `z-stock-thi-truong`: dữ liệu công khai, chỉ đọc. Không riêng tư."""
from __future__ import annotations

from datetime import date, timedelta

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from . import indicators
from .data import chuan_hoa_ma, get_provider

DOC = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


def _lich_su_kem_nguon(ma: str, tu: date, den: date) -> tuple[list[dict], str]:
    prov = get_provider()
    ma_chuan = chuan_hoa_ma(ma)
    if hasattr(prov, "lich_su_kem_nguon"):
        return prov.lich_su_kem_nguon(ma_chuan, tu, den)
    return prov.lich_su(ma_chuan, tu, den), prov.nguon


def _lich_su(ma: str, tu: date, den: date) -> list[dict]:
    bars, _ = _lich_su_kem_nguon(ma, tu, den)
    return bars


def _ngay(s: str | None, mac_dinh: date) -> date:
    return mac_dinh if not s else date.fromisoformat(s)


def gia_hien_tai(ma: str) -> dict:
    """Giá hiện tại / khớp lệnh gần nhất của mã cổ phiếu (VND)."""
    ma_chuan = chuan_hoa_ma(ma)
    prov = get_provider()
    if hasattr(prov, "gia_hien_tai"):
        return prov.gia_hien_tai(ma_chuan)
    hom_nay = date.today()
    bars = _lich_su(ma_chuan, hom_nay - timedelta(days=10), hom_nay)
    if len(bars) < 1:
        raise ValueError(f"Không có giá cho {ma_chuan}")
    b = bars[-1]
    truoc = bars[-2]["dong"] if len(bars) > 1 else None
    return {
        "ma": ma_chuan, "ngay": b["ngay"], "gia": b["dong"],
        "thay_doi_pct": None if truoc is None else round((b["dong"] / truoc - 1) * 100, 2),
        "khoi_luong": b["khoi_luong"], "nguon": prov.nguon,
    }


def lich_su_gia(ma: str, tu: str | None = None, den: str | None = None) -> dict:
    """Lịch sử OHLC theo ngày. Ngày dạng YYYY-MM-DD; mặc định 30 ngày gần nhất. Tối đa 400 phiên."""
    d_den = _ngay(den, date.today())
    d_tu = _ngay(tu, d_den - timedelta(days=30))
    if d_tu > d_den:
        raise ValueError("`tu` phải trước `den`")
    bars, nguon = _lich_su_kem_nguon(ma, d_tu, d_den)
    return {"ma": chuan_hoa_ma(ma), "phien": bars[-400:], "nguon": nguon}


def chi_bao(ma: str) -> dict:
    """RSI14, MACD(12,26,9), MA20/50/200, ATR14 tính từ khoảng 1 năm giá."""
    hom_nay = date.today()
    bars, nguon = _lich_su_kem_nguon(ma, hom_nay - timedelta(days=420), hom_nay)
    return {"ma": chuan_hoa_ma(ma), **indicators.tat_ca(bars), "nguon": nguon}


def chi_so_tai_chinh(ma: str) -> dict:
    """P/E, P/B, ROE, tăng trưởng doanh thu và lợi nhuận."""
    return {"ma": chuan_hoa_ma(ma), **get_provider().chi_so_tai_chinh(chuan_hoa_ma(ma)),
            "nguon": get_provider().nguon}


_DIEU_KIEN = {
    "pe_max": ("pe", "<="), "pb_max": ("pb", "<="), "roe_min": ("roe_pct", ">="),
    "rsi_max": ("rsi14", "<="), "rsi_min": ("rsi14", ">="),
    "tang_truong_loi_nhuan_min": ("tang_truong_loi_nhuan_pct", ">="),
}


def loc_vn100(dieu_kien: dict) -> dict:
    """Lọc rổ VN100 theo pe_max, pb_max, roe_min, rsi_max, rsi_min, tang_truong_loi_nhuan_min.

    pe_max và pb_max chỉ nhận P/E và P/B dương. P/E âm cho biết doanh nghiệp đang lỗ.
    """
    sai = set(dieu_kien) - set(_DIEU_KIEN)
    if sai:
        raise ValueError(f"Điều kiện không hỗ trợ: {sorted(sai)}. Dùng: {sorted(_DIEU_KIEN)}")
    prov = get_provider()
    ket_qua = []
    for ma in prov.danh_sach():
        gia_tri = {**prov.chi_so_tai_chinh(ma)}
        if any(k.startswith("rsi") for k in dieu_kien):
            hn = date.today()
            gia_tri["rsi14"] = indicators.tat_ca(prov.lich_su(ma, hn - timedelta(days=420), hn))["rsi14"]
        ok = True
        for khoa, nguong in dieu_kien.items():
            truong, so_sanh = _DIEU_KIEN[khoa]
            v = gia_tri.get(truong)
            if (
                v is None
                or (khoa in ("pe_max", "pb_max") and v <= 0)
                or (v > nguong if so_sanh == "<=" else v < nguong)
            ):
                ok = False
                break
        if ok:
            ket_qua.append({"ma": ma, **{_DIEU_KIEN[k][0]: gia_tri[_DIEU_KIEN[k][0]] for k in dieu_kien}})
    return {"so_ma": len(ket_qua), "ket_qua": ket_qua, "nguon": prov.nguon}


def build() -> FastMCP:
    mcp = FastMCP("z-stock-thi-truong")
    for f in (gia_hien_tai, lich_su_gia, chi_bao, chi_so_tai_chinh, loc_vn100):
        mcp.tool(annotations=DOC)(f)
    return mcp


def main() -> None:
    build().run(transport="stdio")


if __name__ == "__main__":
    main()
