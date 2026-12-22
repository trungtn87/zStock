"""Server MCP `z-stock-danh-muc`: dữ liệu tiền riêng tư. Khai `private: true` trong Z Desk.

Luật cứng: không đặt lệnh mua bán, không nối tài khoản chứng khoán, không chuyển tiền.
`ghi_giao_dich` chỉ GHI LẠI giao dịch do chủ tự nhập.
"""
from __future__ import annotations

from datetime import date

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from . import chia_co_phieu, db, vong_doi
from .config import chien_luoc_config_path
from .data import chuan_hoa_ma, get_provider

DOC = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
GHI = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
XOA = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False)


def _gia(ma: str) -> float:
    from datetime import timedelta

    prov = get_provider()
    gia_hien_tai = getattr(prov, "gia_hien_tai", None)
    if callable(gia_hien_tai):
        gia = (gia_hien_tai(ma) or {}).get("gia")
        if gia is None or gia <= 0:
            raise ValueError(f"Không có giá cho {ma}")
        return gia
    hn = date.today()
    bars = prov.lich_su(ma, hn - timedelta(days=10), hn)
    if not bars:
        raise ValueError(f"Không có giá cho {ma}")
    return bars[-1]["dong"]


def _vi_tri(conn):
    rows = conn.execute("SELECT * FROM giao_dich").fetchall()
    return db.replay(rows, db.da_ap_dung(conn))


def xem_danh_muc() -> dict:
    """Các mã đang giữ: số lượng, giá vốn bình quân, giá hiện tại, giá trị."""
    with db.connect() as conn:
        ds = []
        for ma, p in sorted(_vi_tri(conn).items()):
            if p["so_luong"] == 0:
                continue
            gia = _gia(ma)
            ds.append({"ma": ma, "so_luong": p["so_luong"], "gia_von_tb": round(p["von"] / p["so_luong"]),
                       "gia_hien_tai": gia, "gia_tri": round(gia * p["so_luong"])})
        cho = chia_co_phieu.tom_tat_cho(conn)
    return {"vi_the": ds, "tong_gia_tri": sum(x["gia_tri"] for x in ds), "nguon_gia": get_provider().nguon,
            "chia_cho_xac_nhan": cho}


def lai_lo() -> dict:
    """Lãi/lỗ chưa chốt (theo giá hiện tại) và đã chốt (từ các lệnh bán). Chưa tính phí, thuế."""
    with db.connect() as conn:
        ds, chua, da = [], 0.0, 0.0
        for ma, p in sorted(_vi_tri(conn).items()):
            lo_chua = 0.0
            if p["so_luong"]:
                lo_chua = (_gia(ma) - p["von"] / p["so_luong"]) * p["so_luong"]
            ds.append({"ma": ma, "chua_chot": round(lo_chua), "da_chot": round(p["da_chot"])})
            chua += lo_chua
            da += p["da_chot"]
        cho = chia_co_phieu.tom_tat_cho(conn)
    return {"chi_tiet": ds, "tong_chua_chot": round(chua), "tong_da_chot": round(da),
            "chia_cho_xac_nhan": cho,
            "luu_y": "Chưa tính phí và thuế.", "nguon_gia": get_provider().nguon}


def xem_canh_bao() -> dict:
    """Các cảnh báo giá đang đặt."""
    with db.connect() as conn:
        rows = conn.execute("SELECT id, ma, huong, gia, dang_bat, da_bao FROM canh_bao ORDER BY id").fetchall()
    return {"canh_bao": [dict(r) for r in rows]}


def ghi_giao_dich(ma: str, mua_ban: str, so_luong: int, gia: float, ngay: str | None = None) -> dict:
    """GHI LẠI một giao dịch bạn đã làm ở nơi khác (mua_ban: 'mua' hoặc 'ban'). Không đặt lệnh thật."""
    ma = chuan_hoa_ma(ma)
    if mua_ban not in ("mua", "ban"):
        raise ValueError("mua_ban phải là 'mua' hoặc 'ban'")
    if not isinstance(so_luong, int) or so_luong <= 0:
        raise ValueError("so_luong phải là số nguyên dương")
    if gia <= 0:
        raise ValueError("gia phải lớn hơn 0")
    ngay = date.fromisoformat(ngay).isoformat() if ngay else date.today().isoformat()
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = list(conn.execute("SELECT * FROM giao_dich").fetchall())
        moi = dict(id=10**12, ma=ma, mua_ban=mua_ban, so_luong=so_luong, gia=gia, ngay=ngay)
        try:
            db.replay(rows + [moi], db.da_ap_dung(conn))
        except ValueError as e:
            if mua_ban == "ban" and any(d["ma"] == ma for d in chia_co_phieu.cho_xac_nhan(conn)):
                raise ValueError(f"{e}. Vào trang Chia cổ phiếu để xác nhận đợt đang chờ.") from e
            raise
        cur = conn.execute("INSERT INTO giao_dich (ma,mua_ban,so_luong,gia,ngay) VALUES (?,?,?,?,?)",
                           (ma, mua_ban, so_luong, gia, ngay))
        cfg_vd = vong_doi.doc_cau_hinh_chien_luoc() if chien_luoc_config_path().exists() else None
        vong_doi.dong_bo_vong_doi(conn, cfg=cfg_vd, chi_cap_nhat_ma={ma})
    return {"id": cur.lastrowid, "ma": ma, "mua_ban": mua_ban, "so_luong": so_luong, "gia": gia, "ngay": ngay}


def dat_canh_bao(ma: str, huong: str, gia: float) -> dict:
    """Báo qua điện thoại khi giá chạm ngưỡng. huong: 'tren' (giá >= ngưỡng) hoặc 'duoi' (giá <= ngưỡng)."""
    ma = chuan_hoa_ma(ma)
    if huong not in ("tren", "duoi"):
        raise ValueError("huong phải là 'tren' hoặc 'duoi'")
    if gia <= 0:
        raise ValueError("gia phải lớn hơn 0")
    with db.connect() as conn:
        cur = conn.execute("INSERT INTO canh_bao (ma,huong,gia) VALUES (?,?,?)", (ma, huong, gia))
    return {"id": cur.lastrowid, "ma": ma, "huong": huong, "gia": gia}


def xoa_canh_bao(id: int) -> dict:
    """Xóa một cảnh báo theo id."""
    with db.connect() as conn:
        cur = conn.execute("DELETE FROM canh_bao WHERE id = ?", (id,))
    if cur.rowcount == 0:
        raise ValueError(f"Không có cảnh báo id={id}")
    return {"da_xoa": id}


def _kiem_tra_ma_ton_tai(ma: str) -> dict:
    """Xác minh mã tồn tại qua provider; báo lỗi rõ ràng bằng tiếng Việt nếu sai."""
    from datetime import timedelta

    prov = get_provider()
    try:
        if hasattr(prov, "gia_hien_tai"):
            r = prov.gia_hien_tai(ma)
            if not r or r.get("gia") is None or r["gia"] <= 0:
                raise ValueError(f"Mã {ma} không có dữ liệu giá hợp lệ từ {prov.nguon}.")
            return {"gia": r["gia"], "nguon": r.get("nguon", prov.nguon)}
        hn = date.today()
        bars = prov.lich_su(ma, hn - timedelta(days=30), hn)
        if not bars:
            raise ValueError(f"Mã {ma} không tồn tại hoặc không có lịch sử giá từ {prov.nguon}.")
        return {"gia": bars[-1]["dong"], "nguon": prov.nguon}
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"Không xác minh được mã {ma} qua {prov.nguon}: {e}") from e


def xem_theo_doi() -> dict:
    """Danh sách mã Owner đang theo dõi (chưa nhất thiết đã mua)."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT ma, ngay_them, ghi_chu FROM theo_doi ORDER BY ma"
        ).fetchall()
    return {"theo_doi": [dict(r) for r in rows], "so_ma": len(rows)}


def them_theo_doi(ma: str, ghi_chu: str = "") -> dict:
    """Thêm một mã vào danh sách theo dõi sau khi kiểm tra mã tồn tại qua nguồn giá."""
    ma = chuan_hoa_ma(ma)
    info = _kiem_tra_ma_ton_tai(ma)
    ngay = date.today().isoformat()
    note = str(ghi_chu or "").strip()
    with db.connect() as conn:
        existing = conn.execute("SELECT ma FROM theo_doi WHERE ma = ?", (ma,)).fetchone()
        if existing:
            raise ValueError(f"Mã {ma} đã có trong danh sách theo dõi.")
        conn.execute(
            "INSERT INTO theo_doi (ma, ngay_them, ghi_chu) VALUES (?, ?, ?)",
            (ma, ngay, note),
        )
    return {
        "ma": ma,
        "ngay_them": ngay,
        "ghi_chu": note,
        "gia_kiem_tra": info["gia"],
        "nguon": info["nguon"],
    }


def xoa_theo_doi(ma: str) -> dict:
    """Xóa một mã khỏi danh sách theo dõi."""
    ma = chuan_hoa_ma(ma)
    with db.connect() as conn:
        cur = conn.execute("DELETE FROM theo_doi WHERE ma = ?", (ma,))
    if cur.rowcount == 0:
        raise ValueError(f"Mã {ma} không có trong danh sách theo dõi.")
    return {"da_xoa": ma}


def build() -> FastMCP:
    mcp = FastMCP("z-stock-danh-muc")
    for f in (xem_danh_muc, lai_lo, xem_canh_bao, xem_theo_doi):
        mcp.tool(annotations=DOC)(f)
    mcp.tool(annotations=GHI)(ghi_giao_dich)
    mcp.tool(annotations=GHI)(dat_canh_bao)
    mcp.tool(annotations=XOA)(xoa_canh_bao)
    mcp.tool(annotations=GHI)(them_theo_doi)
    mcp.tool(annotations=XOA)(xoa_theo_doi)
    return mcp


def main() -> None:
    build().run(transport="stdio")


if __name__ == "__main__":
    main()
