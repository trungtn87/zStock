"""Khung quy tắc cảnh báo cắm-rút (pluggable rule engine).

Luật cứng:
- Mặc định KHÔNG bật quy tắc mua/bán nào (Owner tự chọn sau khi có kết quả backtest).
- Chống spam theo quyết định của Owner: mỗi (mã, loại_tín_hieu) chỉ báo khi tín hiệu
  *xuất hiện lại* (điều kiện chuyển từ tắt -> bật), KHÔNG dùng số phiên nghỉ.
- Khi nến ngày chưa đóng (ví dụ lần 11:00), tín hiệu gắn nhãn "tạm thời (nến chưa đóng)"
  và KHÔNG khoá chống lặp trong DB.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from .config import quy_tac_config_path

NHAN_TAM_THOI = "tạm thời (nến chưa đóng)"


@dataclass
class TinHieu:
    loai: str
    tieu_de: str
    noi_dung: str
    gap: bool = False
    noi_dung_discord: str | None = None
    thong_tin: dict | None = None


@dataclass
class DuLieuMa:
    ma: str
    loai_danh_sach: str  # "nam_giu" | "theo_doi"
    bars: list[dict]
    gia_hien_tai: float | None
    gia_von_tb: float | None
    so_luong: int
    nen_chua_dong: bool
    chi_so_tai_chinh: dict | None = None
    lots: list[dict] | None = None
    so_phan: int = 0
    so_lan_mua_them: int = 0
    von_da_dung: float = 0.0
    von_phan_1: float = 0.0
    von_doi_buoc: str = ""


class QuyTac(Protocol):
    ten: str
    ap_dung_cho: tuple[str, ...]  # chứa "nam_giu" và/hoặc "theo_doi"

    def danh_gia(self, du_lieu: DuLieuMa) -> TinHieu | None: ...


# Danh bạ quy tắc đã đăng ký — mặc định RỖNG (chưa bật quy tắc đầu tư nào).
DANG_KY: dict[str, QuyTac] = {}


def doc_cau_hinh_quy_tac(path: Path | None = None) -> list[str]:
    """Đọc danh sách tên quy tắc đang bật từ `quy_tac.json` (mặc định `[]`)."""
    p = path or quy_tac_config_path()
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("quy_tac_bat"), list):
            return [str(x).strip() for x in data["quy_tac_bat"] if isinstance(x, str) and x.strip()]
    except (OSError, ValueError, TypeError):
        return []
    return []


def lay_quy_tac_bat(
    dang_ky: dict[str, QuyTac] | None = None,
    ten_bat: list[str] | None = None,
    bo_qua_ten: set[str] | None = None,
) -> list[QuyTac]:
    """Trả về danh sách đối tượng `QuyTac` đang bật. Mặc định không bật quy tắc nào."""
    reg = DANG_KY if dang_ky is None else dang_ky
    names = doc_cau_hinh_quy_tac() if ten_bat is None else ten_bat
    skip = bo_qua_ten or set()
    return [reg[t] for t in names if t in reg and t not in skip]


def doc_trang_thai_tin_hieu(conn: sqlite3.Connection, ma: str, loai: str) -> bool:
    row = conn.execute(
        "SELECT dang_bat FROM trang_thai_quy_tac WHERE ma = ? AND loai_tin_hieu = ?",
        (ma, loai),
    ).fetchone()
    return bool(row[0]) if row else False


def ghi_trang_thai_tin_hieu(
    conn: sqlite3.Connection,
    ma: str,
    loai: str,
    dang_bat: bool,
    now: datetime,
) -> None:
    conn.execute(
        """
        INSERT INTO trang_thai_quy_tac (ma, loai_tin_hieu, dang_bat, cap_nhat_luc)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(ma, loai_tin_hieu) DO UPDATE SET
          dang_bat = excluded.dang_bat,
          cap_nhat_luc = excluded.cap_nhat_luc
        """,
        (ma, loai, 1 if dang_bat else 0, now.isoformat(timespec="seconds")),
    )


def danh_gia_va_loc(
    conn: sqlite3.Connection,
    du_lieu: DuLieuMa,
    cac_quy_tac: list[QuyTac],
    now: datetime,
) -> tuple[list[TinHieu], list[str]]:
    """Chạy các quy tắc áp dụng cho `du_lieu.ma`, áp chống lặp xuất hiện lại.

    Trả về: `(danh_sach_tin_can_gui, danh_sach_loi)`.
    Lỗi một quy tắc không làm sập các quy tắc khác.
    """
    tin_gui: list[TinHieu] = []
    loi: list[str] = []

    for qt in cac_quy_tac:
        if du_lieu.loai_danh_sach not in qt.ap_dung_cho:
            continue
        try:
            tin = qt.danh_gia(du_lieu)
        except Exception as e:
            loi.append(f"{du_lieu.ma}/{qt.ten}: {type(e).__name__}: {e}")
            continue

        cac_loai = getattr(qt, "cac_loai_tin_hieu", None)

        if tin is None:
            # Chỉ hạ trạng thái khi nến đã đóng (tránh dao động tạm lúc 11:00 xoá trạng thái)
            if not du_lieu.nen_chua_dong:
                keys_to_reset = tuple(cac_loai) if cac_loai else (qt.ten,)
                for k in keys_to_reset:
                    if doc_trang_thai_tin_hieu(conn, du_lieu.ma, k):
                        ghi_trang_thai_tin_hieu(conn, du_lieu.ma, k, False, now)
            continue

        loai_key = tin.loai
        da_bat_truoc = doc_trang_thai_tin_hieu(conn, du_lieu.ma, loai_key)

        if du_lieu.nen_chua_dong:
            # Tín hiệu tạm thời: gắn nhãn rõ và KHÔNG khoá chống lặp trong DB.
            if not da_bat_truoc:
                tin_gui.append(
                    TinHieu(
                        loai=tin.loai,
                        tieu_de=f"[{NHAN_TAM_THOI}] {tin.tieu_de}",
                        noi_dung=f"{tin.noi_dung} ({NHAN_TAM_THOI})",
                        gap=tin.gap,
                        noi_dung_discord=(
                            f"{tin.noi_dung_discord} ({NHAN_TAM_THOI})"
                            if tin.noi_dung_discord is not None
                            else None
                        ),
                        thong_tin=tin.thong_tin,
                    )
                )
        else:
            # Nếu quy tắc có nhiều loại tín hiệu, hạ các loại khác không còn kích hoạt.
            if cac_loai:
                for k in cac_loai:
                    if k != loai_key and doc_trang_thai_tin_hieu(conn, du_lieu.ma, k):
                        ghi_trang_thai_tin_hieu(conn, du_lieu.ma, k, False, now)
            # Nến đã đóng: chỉ báo khi điều kiện chuyển từ tắt -> bật.
            if not da_bat_truoc:
                tin_gui.append(tin)
                ghi_trang_thai_tin_hieu(conn, du_lieu.ma, loai_key, True, now)

    return tin_gui, loi
