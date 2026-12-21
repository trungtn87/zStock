"""Bộ theo dõi giá: Task Scheduler chạy mỗi 5 phút, 9:00–15:00 thứ Hai–thứ Sáu. Không dùng AI.

- Mỗi cảnh báo báo một lần khi chạm ngưỡng; giá quay về phía bên kia ngưỡng thì lên đạn lại.
- Lỗi một mã không làm sập cả lượt; các mã khác vẫn được kiểm tra.
- Khi cả nguồn chính (SSI) và dự phòng (VNDirect) đều lỗi liên tiếp >= 3 lượt (~15 phút)
  trong giờ giao dịch: gửi MỘT cảnh báo `--gap`, không báo lặp.
- Khi nguồn hoạt động trở lại: gửi MỘT thông báo phục hồi và đặt lại bộ đếm bền trên đĩa.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

from . import db, notify
from .config import data_dir
from .data import get_provider

NGUONG_LOI_LIEN_TIEP = 3


def state_path() -> Path:
    return data_dir() / "theo_doi_state.json"


def _doc_trang_thai() -> dict:
    p = state_path()
    if not p.exists():
        return {"loi_lien_tiep": 0, "da_bao_mat_nguon": False}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return {
            "loi_lien_tiep": int(d.get("loi_lien_tiep", 0)),
            "da_bao_mat_nguon": bool(d.get("da_bao_mat_nguon", False)),
        }
    except (OSError, ValueError, TypeError):
        return {"loi_lien_tiep": 0, "da_bao_mat_nguon": False}


def _ghi_trang_thai(state: dict) -> None:
    p = state_path()
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def trong_gio(now: datetime) -> bool:
    return now.weekday() < 5 and 9 <= now.hour < 15


def _lay_gia(ma: str, now: datetime) -> tuple[float | None, str]:
    prov = get_provider()
    if hasattr(prov, "gia_hien_tai"):
        r = prov.gia_hien_tai(ma)
        return r["gia"], r.get("nguon", prov.nguon)
    bars = prov.lich_su(ma, now.date() - timedelta(days=10), now.date())
    return (bars[-1]["dong"] if bars else None), prov.nguon


def chay(now: datetime | None = None, bo_qua_gio: bool = False) -> dict:
    now = now or datetime.now()
    if not bo_qua_gio and not trong_gio(now):
        return {"da_chay": False, "ly_do": "ngoai gio giao dich", "da_bao": 0}
    gui_lai = notify.gui_lai()
    da_bao = 0
    co_loi = 0
    co_thanh_cong = 0
    dung_du_phong = 0
    loi_mau = ""

    with db.connect() as conn:
        for cb in conn.execute("SELECT * FROM canh_bao WHERE dang_bat = 1").fetchall():
            try:
                gia, nguon = _lay_gia(cb["ma"], now)
            except Exception as e:
                co_loi += 1
                if not loi_mau:
                    loi_mau = f"{cb['ma']}: {e}"
                continue
            if gia is None:
                continue
            co_thanh_cong += 1
            if "du phong" in nguon:
                dung_du_phong += 1
            cham = gia >= cb["gia"] if cb["huong"] == "tren" else gia <= cb["gia"]
            if cham and not cb["da_bao"]:
                tu = "lên tới" if cb["huong"] == "tren" else "xuống tới"
                notify.gui(
                    f"{cb['ma']} chạm {cb['gia']:,.0f}",
                    f"{cb['ma']} {tu} {gia:,.0f} (ngưỡng {cb['gia']:,.0f}).",
                )
                conn.execute("UPDATE canh_bao SET da_bao = 1 WHERE id = ?", (cb["id"],))
                da_bao += 1
            elif not cham and cb["da_bao"]:
                conn.execute("UPDATE canh_bao SET da_bao = 0 WHERE id = ?", (cb["id"],))

    state = _doc_trang_thai()
    if co_loi > 0 and co_thanh_cong == 0:
        state["loi_lien_tiep"] += 1
        if state["loi_lien_tiep"] >= NGUONG_LOI_LIEN_TIEP and not state["da_bao_mat_nguon"]:
            notify.gui(
                "Z Stock mất nguồn giá",
                f"Z Stock không lấy được giá ({state['loi_lien_tiep']} lượt liên tiếp), "
                f"cảnh báo giá tạm ngưng. {loi_mau}",
                gap=True,
            )
            state["da_bao_mat_nguon"] = True
        _ghi_trang_thai(state)
    elif co_thanh_cong > 0:
        if state["da_bao_mat_nguon"]:
            notify.gui(
                "Z Stock đã lấy lại được giá",
                "Nguồn giá đã hoạt động trở lại, cảnh báo giá tiếp tục bình thường.",
                gap=False,
            )
        if state["loi_lien_tiep"] != 0 or state["da_bao_mat_nguon"]:
            state["loi_lien_tiep"] = 0
            state["da_bao_mat_nguon"] = False
            _ghi_trang_thai(state)

    return {
        "da_chay": True,
        "da_bao": da_bao,
        "gui_lai": gui_lai,
        "loi_ma": co_loi,
        "dung_du_phong": dung_du_phong,
        "loi_lien_tiep": state["loi_lien_tiep"],
        "da_bao_mat_nguon": state["da_bao_mat_nguon"],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Kiểm tra cảnh báo giá của Z Stock")
    ap.add_argument("--bo-qua-gio", action="store_true", help="chạy cả ngoài giờ giao dịch (để thử)")
    print(chay(bo_qua_gio=ap.parse_args().bo_qua_gio))


if __name__ == "__main__":
    main()
