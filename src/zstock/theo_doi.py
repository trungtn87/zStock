"""Bộ theo dõi giá: Task Scheduler chạy mỗi 5 phút, 9:00–15:00 thứ Hai–thứ Sáu. Không dùng AI.

Mỗi cảnh báo báo một lần khi chạm ngưỡng; giá quay về phía bên kia ngưỡng thì cảnh báo lên đạn lại.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta

from . import db, notify
from .data import get_provider


def trong_gio(now: datetime) -> bool:
    return now.weekday() < 5 and 9 <= now.hour < 15


def _gia(ma: str, now: datetime) -> float | None:
    prov = get_provider()
    if hasattr(prov, "gia_hien_tai"):
        return prov.gia_hien_tai(ma)["gia"]
    bars = prov.lich_su(ma, now.date() - timedelta(days=10), now.date())
    return bars[-1]["dong"] if bars else None


def chay(now: datetime | None = None, bo_qua_gio: bool = False) -> dict:
    now = now or datetime.now()
    if not bo_qua_gio and not trong_gio(now):
        return {"da_chay": False, "ly_do": "ngoai gio giao dich", "da_bao": 0}
    gui_lai = notify.gui_lai()
    da_bao = 0
    with db.connect() as conn:
        for cb in conn.execute("SELECT * FROM canh_bao WHERE dang_bat = 1").fetchall():
            gia = _gia(cb["ma"], now)
            if gia is None:
                continue
            cham = gia >= cb["gia"] if cb["huong"] == "tren" else gia <= cb["gia"]
            if cham and not cb["da_bao"]:
                tu = "lên tới" if cb["huong"] == "tren" else "xuống tới"
                notify.gui(f"{cb['ma']} chạm {cb['gia']:,.0f}", f"{cb['ma']} {tu} {gia:,.0f} (ngưỡng {cb['gia']:,.0f}).")
                conn.execute("UPDATE canh_bao SET da_bao = 1 WHERE id = ?", (cb["id"],))
                da_bao += 1
            elif not cham and cb["da_bao"]:
                conn.execute("UPDATE canh_bao SET da_bao = 0 WHERE id = ?", (cb["id"],))
    return {"da_chay": True, "da_bao": da_bao, "gui_lai": gui_lai}


def main() -> None:
    ap = argparse.ArgumentParser(description="Kiểm tra cảnh báo giá của Z Stock")
    ap.add_argument("--bo-qua-gio", action="store_true", help="chạy cả ngoài giờ giao dịch (để thử)")
    print(chay(bo_qua_gio=ap.parse_args().bo_qua_gio))


if __name__ == "__main__":
    main()
