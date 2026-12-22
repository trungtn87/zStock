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

from . import chia_co_phieu, db, notify, quy_tac, vong_doi
from .config import data_dir
from .data import get_provider

NGUONG_LOI_LIEN_TIEP = 3
MOC_CHAY_QUY_TAC = ((11, 0), (14, 15), (15, 10))


def _la_du_lieu_gia(prov) -> bool:
    nguon = str(getattr(prov, "nguon", "")).lower()
    return "du-lieu-gia" in nguon or "khong phai gia that" in nguon


def _canh_bao_neu_fake(prov) -> str | None:
    if _la_du_lieu_gia(prov):
        return f"CẢNH BÁO: đang chạy bằng dữ liệu giả ({prov.nguon}). Đặt ZSTOCK_PROVIDER=ssi để dùng giá thật."
    return None


def state_path() -> Path:
    return data_dir() / "theo_doi_state.json"


def _doc_trang_thai() -> dict:
    mac_dinh = {
        "loi_lien_tiep": 0,
        "da_bao_mat_nguon": False,
        "lan_lay_gia_gan_nhat": None,
        "nguon_gan_nhat": None,
        "dung_du_phong": False,
        "lan_chay_gan_nhat": None,
    }
    p = state_path()
    if not p.exists():
        return mac_dinh
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            return mac_dinh
        return {
            "loi_lien_tiep": int(d.get("loi_lien_tiep", 0)),
            "da_bao_mat_nguon": bool(d.get("da_bao_mat_nguon", False)),
            "lan_lay_gia_gan_nhat": d.get("lan_lay_gia_gan_nhat") or None,
            "nguon_gan_nhat": d.get("nguon_gan_nhat") or None,
            "dung_du_phong": bool(d.get("dung_du_phong", False)),
            "lan_chay_gan_nhat": d.get("lan_chay_gan_nhat") or None,
        }
    except (OSError, ValueError, TypeError):
        return mac_dinh


def doc_trang_thai() -> dict:
    """Đọc trạng thái nguồn dữ liệu bền trên đĩa (`theo_doi_state.json`)."""
    return _doc_trang_thai()


def _ghi_trang_thai(state: dict) -> None:
    p = state_path()
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def trong_gio(now: datetime) -> bool:
    return now.weekday() < 5 and 9 <= now.hour < 15


def _lay_gia(ma: str, now: datetime) -> tuple[float | None, str, str | None]:
    prov = get_provider()
    if hasattr(prov, "gia_hien_tai"):
        r = prov.gia_hien_tai(ma)
        return r["gia"], r.get("nguon", prov.nguon), r.get("ngay")
    bars = prov.lich_su(ma, now.date() - timedelta(days=10), now.date())
    return (bars[-1]["dong"] if bars else None), prov.nguon, (bars[-1].get("ngay") if bars else None)


def chay(now: datetime | None = None, bo_qua_gio: bool = False) -> dict:
    now = now or datetime.now()
    if not bo_qua_gio and not trong_gio(now):
        return {"da_chay": False, "ly_do": "ngoai gio giao dich", "da_bao": 0}
    gui_lai = notify.gui_lai(now=now)
    da_bao = 0
    co_loi = 0
    co_thanh_cong = 0
    dung_du_phong = 0
    nguon_cuoi: str | None = None
    loi_mau = ""
    gia_cache: dict[str, tuple[float | None, str, str | None]] = {}
    loi_cache: dict[str, str] = {}

    def _lay_gia_mot_lan(ma: str) -> tuple[float | None, str, str | None]:
        nonlocal co_loi, co_thanh_cong, dung_du_phong, nguon_cuoi, loi_mau
        if ma in loi_cache:
            raise RuntimeError(loi_cache[ma])
        if ma in gia_cache:
            return gia_cache[ma]
        try:
            gia, nguon, ngay_gia = _lay_gia(ma, now)
        except Exception as e:
            msg = f"{ma}: {e}"
            loi_cache[ma] = msg
            co_loi += 1
            if not loi_mau:
                loi_mau = msg
            raise
        gia_cache[ma] = (gia, nguon, ngay_gia)
        if gia is not None and gia > 0:
            co_thanh_cong += 1
            nguon_cuoi = nguon
            if "du phong" in nguon:
                dung_du_phong += 1
        return gia_cache[ma]

    qt_vong_doi: vong_doi.ChienLuocVongDoi | None = None
    if vong_doi.TEN_QUY_TAC in quy_tac.doc_cau_hinh_quy_tac():
        qt_vong_doi = vong_doi.nap_quy_tac_vong_doi()

    tin_vong_doi: list[quy_tac.TinHieu] = []
    loi_quy_tac: list[str] = []
    chua_kiem_tra = []
    prov = get_provider()
    co_tra = callable(getattr(prov, "su_kien_chia", None))

    with db.connect() as conn:
        for cb in conn.execute("SELECT * FROM canh_bao WHERE dang_bat = 1").fetchall():
            try:
                gia, _, _ = _lay_gia_mot_lan(cb["ma"])
            except Exception:
                continue
            if gia is None:
                continue
            cham = gia >= cb["gia"] if cb["huong"] == "tren" else gia <= cb["gia"]
            if cham and not cb["da_bao"]:
                tu = "lên tới" if cb["huong"] == "tren" else "xuống tới"
                notify.gui(
                    f"{cb['ma']} chạm {cb['gia']:,.0f}",
                    f"{cb['ma']} {tu} {gia:,.0f} (ngưỡng {cb['gia']:,.0f}).",
                    now=now,
                )
                conn.execute("UPDATE canh_bao SET da_bao = 1 WHERE id = ?", (cb["id"],))
                da_bao += 1
            elif not cham and cb["da_bao"]:
                conn.execute("UPDATE canh_bao SET da_bao = 0 WHERE id = ?", (cb["id"],))
            conn.commit()

        if qt_vong_doi is not None:
            if co_tra:
                chia_co_phieu.kiem_tra(prov, now, tu_dong=True)
            lich = chia_co_phieu.nhat_ky(conn)
            rows_gd = conn.execute("SELECT * FROM giao_dich").fetchall()
            tat_ca_vd = vong_doi.suy_ra_vong_doi(rows_gd, db.da_ap_dung(conn))
            cho = chia_co_phieu.cho_xac_nhan(conn, now.date(), tat_ca_vd)
            tam_hoan = {d["ma"] for d in cho}
            for d in cho:
                if d["da_bao"]:
                    continue
                # Nhận quyền báo trước khi gửi, kể cả khi hai lượt chạy trùng nhau.
                nhan = conn.execute("""UPDATE chia_co_phieu SET da_bao=1
                    WHERE id=? AND da_bao=0 AND trang_thai='cho_xac_nhan'""", (d["id"],))
                conn.commit()
                if nhan.rowcount:
                    so = d[d["hop_le"][0]]
                    notify.gui(
                        f"{d['ma']} · {chia_co_phieu.LOAI[d['loai']]}",
                        f"{chia_co_phieu.phan_tram(so['ty_le'])}, ngày GDKHQ {so['ngay']}. "
                        "Vào web Z Stock → Chia cổ phiếu để xác nhận.", now=now,
                    )
                    da_bao += 1
            for ma, info in sorted(tat_ca_vd.items()):
                if info["so_luong"] <= 0:
                    # Vòng đời đã đóng qua giao dịch do Owner nhập -> cập nhật bảng trạng thái.
                    vong_doi.cap_nhat_bang_vong_doi(
                        conn, ma, info, qt_vong_doi.cfg, now, giu_tin_hieu_cuoi=True
                    )
                    for loai_k in vong_doi.CAC_LOAI_TIN_HIEU:
                        if quy_tac.doc_trang_thai_tin_hieu(conn, ma, loai_k):
                            quy_tac.ghi_trang_thai_tin_hieu(conn, ma, loai_k, False, now)
                    continue
                if ma in tam_hoan or (co_tra and ma not in lich):
                    continue
                # Không giữ khoá ghi của mã trước trong lúc chờ nguồn giá.
                conn.commit()
                try:
                    gia, _, ngay_gia = _lay_gia_mot_lan(ma)
                except Exception:
                    # Nguồn dữ liệu lỗi: KHÔNG đổi trạng thái vòng đời, KHÔNG báo nhầm.
                    continue
                if gia is None or gia <= 0:
                    co_loi += 1
                    if not loi_mau:
                        loi_mau = f"{ma}: giá không hợp lệ"
                    continue
                bars_ma: list[dict] = []
                bb_tren_ma: float | None = None
                cfg = qt_vong_doi.cfg
                can_lich_su = cfg.che_do_tin_hieu != vong_doi.CHE_DO_CO_DINH or cfg.decay_ngay_phien > 0
                if can_lich_su and hasattr(prov, "lich_su"):
                    try:
                        raw_bars = prov.lich_su(ma, now.date() - timedelta(days=180), now.date())
                        bars_ma = vong_doi.gop_gia_hien_tai_vao_bars(raw_bars, gia, now, ngay_gia)
                        bb_tren_ma = vong_doi.tinh_chi_bao_vong_doi(bars_ma, cfg)["bb_tren"]
                    except Exception as e:
                        bars_ma = []
                        loi_quy_tac.append(f"{ma}/lich_su: {type(e).__name__}: {e}")

                # Chỉ bắt đầu ghi sau khi đã lấy cả giá và lịch sử.
                old_vd = conn.execute("SELECT so_phan FROM vong_doi WHERE ma = ?", (ma,)).fetchone()
                if old_vd is not None and int(old_vd[0]) != int(info["so_phan"]):
                    vong_doi.reset_tin_hieu_vong_doi(conn, ma, now)

                dl = quy_tac.DuLieuMa(
                    ma=ma,
                    loai_danh_sach="nam_giu",
                    bars=bars_ma,
                    gia_hien_tai=gia,
                    gia_von_tb=info["gv_bq"],
                    so_luong=info["so_luong"],
                    nen_chua_dong=False,
                    lots=info["lots"],
                    so_phan=info["so_phan"],
                    so_lan_mua_them=info["so_lan_mua_them"],
                    von_da_dung=info["von_da_dung"],
                    von_phan_1=info["von_phan_1"],
                    von_doi_buoc=info["buoc"],
                )
                tin_ds, loi_ma = quy_tac.danh_gia_va_loc(conn, dl, [qt_vong_doi], now)
                loi_quy_tac.extend(loi_ma)
                if tin_ds:
                    if co_tra and not lich[ma]["thanh_cong"]:
                        lan_cuoi = lich[ma]["thanh_cong_luc"]
                        if not lan_cuoi or now - datetime.fromisoformat(lan_cuoi) > timedelta(days=3):
                            chua_kiem_tra.append(ma)
                    tin_vong_doi.extend(tin_ds)
                    vong_doi.cap_nhat_bang_vong_doi(
                        conn, ma, info, qt_vong_doi.cfg, now,
                        tin_hieu_cuoi=tin_ds[-1].loai,
                        giu_tin_hieu_cuoi=False,
                        bb_tren=bb_tren_ma,
                    )
                else:
                    vong_doi.cap_nhat_bang_vong_doi(
                        conn, ma, info, qt_vong_doi.cfg, now,
                        giu_tin_hieu_cuoi=True,
                        bb_tren=bb_tren_ma,
                    )

    if tin_vong_doi:
        tieu_de, nd_zdesk, nd_discord, gap = vong_doi.dinh_dang_tom_tat(tin_vong_doi)
        if chua_kiem_tra:
            nhac = f"{', '.join(chua_kiem_tra)} chưa kiểm tra được chia cổ phiếu. "
            nd_zdesk = nhac + nd_zdesk
            nd_discord = nhac + nd_discord
        notify.gui(tieu_de, nd_zdesk, gap=gap, noi_dung_discord=nd_discord, now=now)
        da_bao += 1

    state = _doc_trang_thai()
    ts_iso = now.isoformat(timespec="seconds")
    if co_loi > 0 and co_thanh_cong == 0:
        state["loi_lien_tiep"] += 1
        state["lan_chay_gan_nhat"] = ts_iso
        if state["loi_lien_tiep"] >= NGUONG_LOI_LIEN_TIEP and not state["da_bao_mat_nguon"]:
            notify.gui(
                "Z Stock mất nguồn giá",
                f"Z Stock không lấy được giá ({state['loi_lien_tiep']} lượt liên tiếp), "
                f"cảnh báo giá tạm ngưng. {loi_mau}",
                gap=True,
                now=now,
            )
            state["da_bao_mat_nguon"] = True
        _ghi_trang_thai(state)
    elif co_thanh_cong > 0:
        if state["da_bao_mat_nguon"]:
            notify.gui(
                "Z Stock đã lấy lại được giá",
                "Nguồn giá đã hoạt động trở lại, cảnh báo giá tiếp tục bình thường.",
                gap=False,
                now=now,
            )
        state["loi_lien_tiep"] = 0
        state["da_bao_mat_nguon"] = False
        state["lan_lay_gia_gan_nhat"] = ts_iso
        state["lan_chay_gan_nhat"] = ts_iso
        if nguon_cuoi:
            state["nguon_gan_nhat"] = nguon_cuoi
        state["dung_du_phong"] = dung_du_phong > 0
        _ghi_trang_thai(state)

    canh_bao_nguon = _canh_bao_neu_fake(prov)

    return {
        "da_chay": True,
        "da_bao": da_bao,
        "da_bao_vong_doi": len(tin_vong_doi),
        "vong_doi_bat": qt_vong_doi is not None,
        "gui_lai": gui_lai,
        "loi_ma": co_loi,
        "loi_quy_tac": loi_quy_tac,
        "dung_du_phong": dung_du_phong,
        "loi_lien_tiep": state["loi_lien_tiep"],
        "da_bao_mat_nguon": state["da_bao_mat_nguon"],
        "nguon": prov.nguon,
        **({"canh_bao_nguon": canh_bao_nguon} if canh_bao_nguon else {}),
    }


def _lay_danh_sach_muc_tieu(conn) -> list[tuple[str, str, float | None, int]]:
    """Trả về [(ma, loai_danh_sach, gia_von_tb, so_luong)]. KHÔNG quét VN100."""
    muc_tieu: list[tuple[str, str, float | None, int]] = []
    da_co_nam_giu: set[str] = set()
    rows_gd = conn.execute("SELECT * FROM giao_dich").fetchall()
    for ma, p in sorted(db.replay(rows_gd, db.da_ap_dung(conn)).items()):
        if p["so_luong"] > 0:
            da_co_nam_giu.add(ma)
            muc_tieu.append((ma, "nam_giu", p["von"] / p["so_luong"], p["so_luong"]))
    for r in conn.execute("SELECT ma FROM theo_doi ORDER BY ma").fetchall():
        ma = r["ma"]
        if ma not in da_co_nam_giu:
            muc_tieu.append((ma, "theo_doi", None, 0))
    return muc_tieu


def chay_quy_tac(
    now: datetime | None = None,
    bo_qua_gio: bool = False,
    cac_quy_tac: list[quy_tac.QuyTac] | None = None,
    nen_chua_dong: bool | None = None,
) -> dict:
    """Chạy khung quy tắc kỹ thuật trên hai danh sách: nắm giữ & theo dõi.

    - Lịch chạy: 11:00, 14:15, 15:10 (T2–T6).
    - Mặc định KHÔNG bật quy tắc nào (khi `cac_quy_tac` là None và `quy_tac.json` rỗng).
    - KHÔNG quét VN100.
    """
    now = now or datetime.now()
    if not bo_qua_gio and not (now.weekday() < 5 and 9 <= now.hour <= 15):
        return {"da_chay": False, "ly_do": "ngoai gio giao dich", "da_bao": 0}

    prov = get_provider()
    canh_bao_nguon = _canh_bao_neu_fake(prov)
    rules = (
        quy_tac.lay_quy_tac_bat(bo_qua_ten={vong_doi.TEN_QUY_TAC})
        if cac_quy_tac is None
        else list(cac_quy_tac)
    )
    if not rules:
        return {
            "da_chay": True,
            "so_quy_tac": 0,
            "so_ma": 0,
            "da_bao": 0,
            "loi": [],
            "nguon": prov.nguon,
            **({"canh_bao_nguon": canh_bao_nguon} if canh_bao_nguon else {}),
        }

    is_incomplete = (now.hour, now.minute) < (15, 0) if nen_chua_dong is None else bool(nen_chua_dong)
    gui_lai = notify.gui_lai()
    da_bao = 0
    loi: list[str] = []
    so_ma = 0

    with db.connect() as conn:
        muc_tieu = _lay_danh_sach_muc_tieu(conn)
        so_ma = len(muc_tieu)
        tu = now.date() - timedelta(days=400)
        den = now.date()
        for ma, loai_ds, gia_von_tb, so_luong in muc_tieu:
            try:
                bars = prov.lich_su(ma, tu, den)
                gia = None
                if hasattr(prov, "gia_hien_tai"):
                    r = prov.gia_hien_tai(ma)
                    gia = r.get("gia") if r else None
                if gia is None and bars:
                    gia = bars[-1]["dong"]
            except Exception as e:
                loi.append(f"{ma}: {type(e).__name__}: {e}")
                continue

            dl = quy_tac.DuLieuMa(
                ma=ma,
                loai_danh_sach=loai_ds,
                bars=bars,
                gia_hien_tai=gia,
                gia_von_tb=gia_von_tb,
                so_luong=so_luong,
                nen_chua_dong=is_incomplete,
            )
            tin_ds, loi_ma = quy_tac.danh_gia_va_loc(conn, dl, rules, now)
            loi.extend(loi_ma)
            for tin in tin_ds:
                notify.gui(tin.tieu_de, tin.noi_dung, gap=tin.gap)
                da_bao += 1

    return {
        "da_chay": True,
        "so_quy_tac": len(rules),
        "so_ma": so_ma,
        "nen_chua_dong": is_incomplete,
        "da_bao": da_bao,
        "gui_lai": gui_lai,
        "loi": loi,
        "nguon": prov.nguon,
        **({"canh_bao_nguon": canh_bao_nguon} if canh_bao_nguon else {}),
    }


def main() -> None:
    notify.bat_in_an_toan()
    ap = notify._SafeArgumentParser(description="Kiểm tra cảnh báo giá & khung quy tắc của Z Stock")
    ap.add_argument("--bo-qua-gio", action="store_true", help="chạy cả ngoài giờ giao dịch (để thử)")
    ap.add_argument("--quy-tac", action="store_true", help="chạy khung quy tắc kỹ thuật trên 2 danh sách (không quét VN100)")
    args = ap.parse_args()
    kq = chay_quy_tac(bo_qua_gio=args.bo_qua_gio) if args.quy_tac else chay(bo_qua_gio=args.bo_qua_gio)
    if kq.get("canh_bao_nguon"):
        notify._in_an_toan(kq["canh_bao_nguon"])
    notify._in_an_toan(str(kq))


if __name__ == "__main__":
    main()
