"""Theo dõi vòng đời từng phần (lot) và quy tắc cảnh báo `ChienLuocVongDoi`.

Luật cứng:
- Chỉ báo tín hiệu theo quy tắc Owner đã chốt; KHÔNG đặt lệnh, KHÔNG nối môi giới.
- Mặc định TẮT: chỉ chạy khi bật trong `quy_tac.json` VÀ có file `chien_luoc.json` hợp lệ.
- KHÔNG bịa `von_toi_da_moi_ma_vnd`: nếu để trống (null), không báo "mua thêm" và ghi log nhắc Owner.
- Giá vốn dùng nguyên tắc bình quân gia quyền (`binh_quan`), khớp chính xác `db.replay()`.
- Lãi/lỗ ròng tính SAU phí mua 0,15%, phí bán 0,15%, thuế bán 0,10% (theo cấu hình).
- Discord KHÔNG nhận số lượng cổ phiếu hay tổng vốn.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import chien_luoc_config_path
from .quy_tac import DuLieuMa, TinHieu

log = logging.getLogger(__name__)

TEN_QUY_TAC = "chien_luoc_vong_doi"

LOAI_CHOT_HET = "vong_doi:chot_het"
LOAI_BAN_PHAN_CUOI = "vong_doi:ban_phan_cuoi"
LOAI_MUA_THEM = "vong_doi:mua_them"
LOAI_HET_MUC = "vong_doi:het_muc_mua_them"

CAC_LOAI_TIN_HIEU: tuple[str, ...] = (
    LOAI_CHOT_HET,
    LOAI_BAN_PHAN_CUOI,
    LOAI_MUA_THEM,
    LOAI_HET_MUC,
)

_TEN_TIN_HIEU: dict[str, str] = {
    LOAI_CHOT_HET: "CHỐT HẾT",
    LOAI_BAN_PHAN_CUOI: "BÁN PHẦN MỚI NHẤT (HOÀ VỐN)",
    LOAI_MUA_THEM: "MUA THÊM",
    LOAI_HET_MUC: "HẾT MỨC MUA THÊM",
}

_EPS = 1e-9


@dataclass(frozen=True)
class CauHinhVongDoi:
    """Tham số chiến lược vòng đời do Owner chọn trong `chien_luoc.json`."""

    muc_chot_loi_pct: float
    muc_mua_them_pct: float
    dung_sai_hoa_von_pct: float
    so_lan_mua_them_toi_da: int
    ty_le_von_moi_phan: float
    kieu_gia_von_sau_ban: str
    phi_mua: float
    phi_ban: float
    thue_ban: float
    von_toi_da_moi_ma_vnd: float | None = None


def _la_so(val) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def doc_cau_hinh_chien_luoc(path: Path | None = None) -> CauHinhVongDoi | None:
    """Đọc và kiểm tra `chien_luoc.json`.

    Trả về `None` (và ghi log rõ lý do) nếu thiếu file, chưa xác nhận, hoặc tham số sai.
    Không bao giờ tự bịa `von_toi_da_moi_ma_vnd` khi Owner chưa điền.
    """
    p = path or chien_luoc_config_path()
    if not p.exists():
        log.warning("Chưa có file cấu hình %s — quy tắc %s không chạy.", p, TEN_QUY_TAC)
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as e:
        log.warning("Không đọc được file cấu hình %s (%s) — quy tắc %s không chạy.", p, e, TEN_QUY_TAC)
        return None
    if not isinstance(data, dict):
        log.warning("File cấu hình %s phải là JSON object — quy tắc %s không chạy.", p, TEN_QUY_TAC)
        return None
    if data.get("chua_xac_nhan") is True:
        log.warning("File cấu hình %s đang đặt chua_xac_nhan=true — quy tắc %s không chạy.", p, TEN_QUY_TAC)
        return None

    required = (
        "kieu_gia_von_sau_ban",
        "muc_chot_loi_pct",
        "muc_mua_them_pct",
        "dung_sai_hoa_von_pct",
        "so_lan_mua_them_toi_da",
        "ty_le_von_moi_phan",
        "phi_mua",
        "phi_ban",
        "thue_ban",
    )
    missing = [k for k in required if k not in data]
    if missing:
        log.warning(
            "File cấu hình %s thiếu tham số %s — quy tắc %s không chạy.",
            p, ", ".join(missing), TEN_QUY_TAC,
        )
        return None

    kieu = data["kieu_gia_von_sau_ban"]
    if kieu != "binh_quan":
        log.warning(
            "kieu_gia_von_sau_ban=%r chưa được hỗ trợ ở chế độ live (Owner đã chốt 'binh_quan') — quy tắc %s không chạy.",
            kieu, TEN_QUY_TAC,
        )
        return None

    so_lan = data["so_lan_mua_them_toi_da"]
    if not isinstance(so_lan, int) or isinstance(so_lan, bool) or so_lan < 0:
        log.warning("so_lan_mua_them_toi_da không hợp lệ (%r) — quy tắc %s không chạy.", so_lan, TEN_QUY_TAC)
        return None

    for key in ("muc_chot_loi_pct", "muc_mua_them_pct", "ty_le_von_moi_phan"):
        if not _la_so(data[key]) or float(data[key]) <= 0:
            log.warning("%s không hợp lệ (%r) — quy tắc %s không chạy.", key, data[key], TEN_QUY_TAC)
            return None

    if not _la_so(data["dung_sai_hoa_von_pct"]) or float(data["dung_sai_hoa_von_pct"]) < 0:
        log.warning(
            "dung_sai_hoa_von_pct không hợp lệ (%r) — quy tắc %s không chạy.",
            data["dung_sai_hoa_von_pct"], TEN_QUY_TAC,
        )
        return None

    for key in ("phi_mua", "phi_ban", "thue_ban"):
        if not _la_so(data[key]) or not (0.0 <= float(data[key]) < 1.0):
            log.warning("%s không hợp lệ (%r) — quy tắc %s không chạy.", key, data[key], TEN_QUY_TAC)
            return None

    phi_mua = float(data["phi_mua"])
    phi_ban = float(data["phi_ban"])
    thue_ban = float(data["thue_ban"])
    if phi_ban + thue_ban >= 1.0:
        log.warning("Tổng phi_ban + thue_ban phải < 1 — quy tắc %s không chạy.", TEN_QUY_TAC)
        return None

    raw_cap = data.get("von_toi_da_moi_ma_vnd")
    von_toi_da: float | None = None
    if raw_cap is None or (isinstance(raw_cap, str) and not raw_cap.strip()):
        log.warning(
            "Chưa điền von_toi_da_moi_ma_vnd trong %s — Z Stock sẽ KHÔNG báo 'mua thêm' có tính hạn mức; "
            "Owner vui lòng tự điền hạn mức vốn tối đa mỗi mã (VND).",
            p,
        )
    elif _la_so(raw_cap) and float(raw_cap) > 0:
        von_toi_da = float(raw_cap)
    else:
        log.warning(
            "von_toi_da_moi_ma_vnd không hợp lệ (%r) — quy tắc %s không chạy.",
            raw_cap, TEN_QUY_TAC,
        )
        return None

    return CauHinhVongDoi(
        muc_chot_loi_pct=float(data["muc_chot_loi_pct"]),
        muc_mua_them_pct=float(data["muc_mua_them_pct"]),
        dung_sai_hoa_von_pct=float(data["dung_sai_hoa_von_pct"]),
        so_lan_mua_them_toi_da=so_lan,
        ty_le_von_moi_phan=float(data["ty_le_von_moi_phan"]),
        kieu_gia_von_sau_ban=kieu,
        phi_mua=phi_mua,
        phi_ban=phi_ban,
        thue_ban=thue_ban,
        von_toi_da_moi_ma_vnd=von_toi_da,
    )


def _buoc_tu_so_phan(so_phan: int) -> str:
    if so_phan <= 0:
        return "da_ket_thuc"
    if so_phan == 1:
        return "giu_1_phan"
    return f"mua_them_{so_phan - 1}_lan"


def suy_ra_vong_doi(rows) -> dict[str, dict]:
    """Suy ra các phần (lot) và trạng thái vòng đời từ chuỗi giao dịch.

    - Duyệt giao dịch theo thứ tự `(ngay, id)` khớp `db.replay()`.
    - Mua khi chưa giữ cp -> mở vòng đời mới (phần 1).
    - Mua khi đang giữ cp -> thêm phần mới.
    - Bán -> trừ dần từ phần mới nhất trước (LIFO về số lượng phần),
      nhưng giá vốn còn lại tính theo bình quân gia quyền (`binh_quan`),
      khớp chính xác `db.replay()`.
    - Bán quá số đang giữ -> ném `ValueError` như `db.replay()`.
    """
    state = defaultdict(
        lambda: {
            "lots": [],
            "so_luong": 0,
            "von": 0.0,
            "da_chot": 0.0,
            "tong_lan_mua_them": 0,
            "so_vong_da_dong": 0,
        }
    )

    for r in sorted(rows, key=lambda x: (x["ngay"], x["id"])):
        ma = r["ma"]
        p = state[ma]
        sl = int(r["so_luong"])
        gia = float(r["gia"])

        if r["mua_ban"] == "mua":
            if p["so_luong"] == 0:
                p["lots"] = []
                p["tong_lan_mua_them"] = 0
            else:
                p["tong_lan_mua_them"] += 1
            p["so_luong"] += sl
            p["von"] += sl * gia
            p["lots"].append(
                {
                    "phan": len(p["lots"]) + 1,
                    "so_luong": sl,
                    "gia_mua": gia,
                    "von_goc": sl * gia,
                    "von": sl * gia,
                    "ngay": r["ngay"],
                    "gd_id": r["id"],
                }
            )
            tb = p["von"] / p["so_luong"]
            for lt in p["lots"]:
                lt["von"] = lt["so_luong"] * tb
        else:
            if sl > p["so_luong"]:
                raise ValueError(
                    f"Bán {sl} {ma} nhưng chỉ đang giữ {p['so_luong']} tại {r['ngay']}"
                )
            tb = p["von"] / p["so_luong"]
            p["da_chot"] += (gia - tb) * sl
            p["von"] -= tb * sl
            p["so_luong"] -= sl

            con_can_tru = sl
            while con_can_tru > 0 and p["lots"]:
                last = p["lots"][-1]
                if last["so_luong"] <= con_can_tru:
                    con_can_tru -= last["so_luong"]
                    p["lots"].pop()
                else:
                    last["so_luong"] -= con_can_tru
                    con_can_tru = 0

            if p["so_luong"] == 0:
                p["von"] = 0.0
                p["lots"] = []
                p["tong_lan_mua_them"] = 0
                p["so_vong_da_dong"] += 1
            else:
                # Bình quân gia quyền: giá vốn đơn vị các phần còn lại giữ nguyên = tb
                tb_moi = p["von"] / p["so_luong"]
                for lt in p["lots"]:
                    lt["von"] = lt["so_luong"] * tb_moi

    ket_qua: dict[str, dict] = {}
    for ma, p in state.items():
        so_phan = len(p["lots"])
        so_lan_mua_them = max(0, so_phan - 1)
        gv_bq = (p["von"] / p["so_luong"]) if p["so_luong"] > 0 else 0.0
        von_phan_1 = p["lots"][0]["von_goc"] if p["lots"] else 0.0
        ket_qua[ma] = {
            "ma": ma,
            "lots": p["lots"],
            "so_phan": so_phan,
            "so_lan_mua_them": so_lan_mua_them,
            "tong_lan_mua_them": p["tong_lan_mua_them"],
            "so_vong_da_dong": p["so_vong_da_dong"],
            "so_luong": p["so_luong"],
            "von": p["von"],
            "von_da_dung": p["von"],
            "von_phan_1": von_phan_1,
            "gv_bq": gv_bq,
            "da_chot": p["da_chot"],
            "buoc": _buoc_tu_so_phan(so_phan),
        }
    return ket_qua


def tinh_lai_lo_rong_pct(gia_hien_tai: float, gv_bq: float, cfg: CauHinhVongDoi) -> float:
    """Lãi/lỗ ròng (%) sau phí mua, phí bán và thuế bán so với giá vốn bình quân."""
    gv_sau_phi = gv_bq * (1.0 + cfg.phi_mua)
    gia_rong = gia_hien_tai * (1.0 - cfg.phi_ban - cfg.thue_ban)
    return (gia_rong / gv_sau_phi - 1.0) * 100.0


def tinh_cac_moc(
    gv_bq: float,
    so_phan: int,
    cfg: CauHinhVongDoi,
) -> dict[str, float | None]:
    """Tính các mốc giá theo % ròng sau phí/thuế bán."""
    if so_phan <= 0 or gv_bq <= 0:
        return {"moc_chot": None, "moc_mua_them": None, "moc_hoa_von": None}
    gv_sau_phi = gv_bq * (1.0 + cfg.phi_mua)
    ban_net = 1.0 - cfg.phi_ban - cfg.thue_ban
    moc_chot = gv_sau_phi * (1.0 + cfg.muc_chot_loi_pct / 100.0) / ban_net
    moc_giam = gv_sau_phi * (1.0 - cfg.muc_mua_them_pct / 100.0) / ban_net
    so_lan = so_phan - 1
    moc_mua_them = moc_giam if so_lan < cfg.so_lan_mua_them_toi_da else None
    moc_hoa_von = (
        gv_sau_phi * (1.0 + cfg.dung_sai_hoa_von_pct / 100.0) / ban_net
        if so_phan >= 2
        else None
    )
    return {
        "moc_chot": moc_chot,
        "moc_mua_them": moc_mua_them,
        "moc_hoa_von": moc_hoa_von,
    }


def _dinh_dang_gia(gia: float) -> str:
    return f"{gia:,.0f}" if gia >= 1000 else f"{gia:,.2f}"


def _nhan_buoc(so_phan: int, so_lan_mua_them_toi_da: int) -> str:
    toi_da_phan = 1 + so_lan_mua_them_toi_da
    if so_phan <= 0:
        return "Đã kết thúc vòng đời"
    if so_phan == 1:
        return f"Giữ 1/{toi_da_phan} phần"
    if so_phan - 1 >= so_lan_mua_them_toi_da:
        return f"Hết mức mua thêm ({so_phan}/{toi_da_phan} phần)"
    return f"Mua thêm lần {so_phan - 1} ({so_phan}/{toi_da_phan} phần)"


def _mo_ta_moc_ke_tiep(
    loai: str,
    moc: dict[str, float | None],
    cfg: CauHinhVongDoi,
    so_phan_sau: int,
) -> str:
    if loai == LOAI_CHOT_HET:
        return "Kết thúc vòng đời"
    if loai == LOAI_BAN_PHAN_CUOI:
        if so_phan_sau <= 1:
            chot = moc["moc_chot"]
            return f"Chốt +{cfg.muc_chot_loi_pct:g}%: {_dinh_dang_gia(chot)}" if chot else "Theo dõi mốc chốt"
        hv = moc["moc_hoa_von"]
        return f"Hoà vốn phần kế tiếp: {_dinh_dang_gia(hv)}" if hv else "Theo dõi mốc hoà vốn"
    if loai == LOAI_MUA_THEM:
        hv = moc["moc_hoa_von"]
        chot = moc["moc_chot"]
        parts = []
        if hv is not None:
            parts.append(f"Hoà vốn: {_dinh_dang_gia(hv)}")
        if chot is not None:
            parts.append(f"Chốt +{cfg.muc_chot_loi_pct:g}%: {_dinh_dang_gia(chot)}")
        return "; ".join(parts) if parts else "Chờ hồi về hoà vốn"
    # LOAI_HET_MUC
    hv = moc["moc_hoa_von"]
    if hv is not None:
        return f"Không đề xuất mua thêm; theo dõi hồi về hoà vốn {_dinh_dang_gia(hv)}"
    chot = moc["moc_chot"]
    return f"Không đề xuất mua thêm; mốc chốt {_dinh_dang_gia(chot)}" if chot else "Không đề xuất mua thêm"


def cap_nhat_bang_vong_doi(
    conn: sqlite3.Connection,
    ma: str,
    info: dict,
    cfg: CauHinhVongDoi | None,
    now: datetime,
    tin_hieu_cuoi: str | None = None,
    giu_tin_hieu_cuoi: bool = False,
) -> None:
    """Lưu trạng thái vòng đời hiện tại của một mã vào bảng `vong_doi`."""
    moc = tinh_cac_moc(info["gv_bq"], info["so_phan"], cfg) if cfg else {
        "moc_chot": None, "moc_mua_them": None, "moc_hoa_von": None,
    }
    if giu_tin_hieu_cuoi:
        row = conn.execute("SELECT tin_hieu_cuoi FROM vong_doi WHERE ma = ?", (ma,)).fetchone()
        tin_cuoi = row[0] if row else None
    else:
        tin_cuoi = tin_hieu_cuoi

    conn.execute(
        """
        INSERT INTO vong_doi (
          ma, buoc, so_phan, so_lan_mua_them, so_luong, gv_bq, von_da_dung,
          moc_chot, moc_mua_them, moc_hoa_von, tin_hieu_cuoi, cap_nhat_luc
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(ma) DO UPDATE SET
          buoc = excluded.buoc,
          so_phan = excluded.so_phan,
          so_lan_mua_them = excluded.so_lan_mua_them,
          so_luong = excluded.so_luong,
          gv_bq = excluded.gv_bq,
          von_da_dung = excluded.von_da_dung,
          moc_chot = excluded.moc_chot,
          moc_mua_them = excluded.moc_mua_them,
          moc_hoa_von = excluded.moc_hoa_von,
          tin_hieu_cuoi = excluded.tin_hieu_cuoi,
          cap_nhat_luc = excluded.cap_nhat_luc
        """,
        (
            ma,
            info["buoc"],
            int(info["so_phan"]),
            int(info["so_lan_mua_them"]),
            int(info["so_luong"]),
            float(info["gv_bq"]),
            float(info["von_da_dung"]),
            moc["moc_chot"],
            moc["moc_mua_them"],
            moc["moc_hoa_von"],
            tin_cuoi,
            now.isoformat(timespec="seconds"),
        ),
    )


def reset_tin_hieu_vong_doi(
    conn: sqlite3.Connection,
    ma: str,
    now: datetime,
) -> None:
    """Hạ toàn bộ cờ chống lặp của quy tắc vòng đời cho `ma` khi `so_phan` thay đổi."""
    ts = now.isoformat(timespec="seconds")
    for loai_k in CAC_LOAI_TIN_HIEU:
        conn.execute(
            """
            INSERT INTO trang_thai_quy_tac (ma, loai_tin_hieu, dang_bat, cap_nhat_luc)
            VALUES (?, ?, 0, ?)
            ON CONFLICT(ma, loai_tin_hieu) DO UPDATE SET
              dang_bat = 0,
              cap_nhat_luc = excluded.cap_nhat_luc
            WHERE dang_bat != 0
            """,
            (ma, loai_k, ts),
        )


def dong_bo_vong_doi(
    conn: sqlite3.Connection,
    cfg: CauHinhVongDoi | None = None,
    now: datetime | None = None,
    chi_cap_nhat_ma: set[str] | None = None,
) -> dict[str, dict]:
    """Suy ra vòng đời từ bảng `giao_dich` và đồng bộ sang bảng `vong_doi`."""
    now = now or datetime.now()
    rows = conn.execute("SELECT * FROM giao_dich").fetchall()
    tat_ca = suy_ra_vong_doi(rows)
    for ma, info in tat_ca.items():
        if chi_cap_nhat_ma is not None and ma not in chi_cap_nhat_ma:
            continue
        old = conn.execute("SELECT so_phan FROM vong_doi WHERE ma = ?", (ma,)).fetchone()
        if old is not None and int(old[0]) != int(info["so_phan"]):
            reset_tin_hieu_vong_doi(conn, ma, now)
        cap_nhat_bang_vong_doi(conn, ma, info, cfg, now, giu_tin_hieu_cuoi=True)
    return tat_ca


class ChienLuocVongDoi:
    """Quy tắc chiến lược vòng đời cắm vào khung `quy_tac.py`."""

    ten: str = TEN_QUY_TAC
    ap_dung_cho: tuple[str, ...] = ("nam_giu",)
    cac_loai_tin_hieu: tuple[str, ...] = CAC_LOAI_TIN_HIEU

    def __init__(self, cfg: CauHinhVongDoi):
        self.cfg = cfg

    def _tao_tin_hieu(
        self,
        loai: str,
        du_lieu: DuLieuMa,
        gia: float,
        gv_bq: float,
        lai_lo_pct: float,
        so_phan: int,
        so_phan_sau: int,
    ) -> TinHieu:
        moc = tinh_cac_moc(gv_bq, so_phan_sau, self.cfg)
        nhan_buoc = _nhan_buoc(so_phan, self.cfg.so_lan_mua_them_toi_da)
        moc_tiep = _mo_ta_moc_ke_tiep(loai, moc, self.cfg, so_phan_sau)
        ten_th = _TEN_TIN_HIEU[loai]
        dau = "+" if lai_lo_pct >= 0 else ""

        tieu_de = f"{du_lieu.ma}: {ten_th}"
        if loai == LOAI_HET_MUC:
            noi_dung_chung = (
                f"{du_lieu.ma} giá {_dinh_dang_gia(gia)}, vốn BQ {_dinh_dang_gia(gv_bq)} "
                f"({dau}{lai_lo_pct:.2f}% sau phí/thuế). "
                f"Đã hết mức mua thêm, mã đang lỗ so với vốn bình quân. "
                f"Bước: {nhan_buoc}. Tiếp: {moc_tiep}."
            )
        else:
            noi_dung_chung = (
                f"{du_lieu.ma} giá {_dinh_dang_gia(gia)}, vốn BQ {_dinh_dang_gia(gv_bq)} "
                f"({dau}{lai_lo_pct:.2f}% sau phí/thuế). "
                f"Bước: {nhan_buoc}. Tiếp: {moc_tiep}."
            )

        # Discord TUYỆT ĐỐI không chứa số lượng cổ phiếu hay tổng vốn
        noi_dung_discord = noi_dung_chung
        # Z Desk cũng dùng bản gọn đầy đủ thông tin yêu cầu (có thể chứa SL khi đơn mã <= 300 ký tự)
        noi_dung_zdesk = noi_dung_chung
        gap = loai in (LOAI_CHOT_HET, LOAI_HET_MUC)

        return TinHieu(
            loai=loai,
            tieu_de=tieu_de,
            noi_dung=noi_dung_zdesk,
            gap=gap,
            noi_dung_discord=noi_dung_discord,
            thong_tin={
                "ma": du_lieu.ma,
                "loai_ngan": ten_th,
                "gia": gia,
                "gv_bq": gv_bq,
                "lai_lo_pct": lai_lo_pct,
                "buoc": nhan_buoc,
                "moc_tiep": moc_tiep,
                "so_phan": so_phan,
            },
        )

    def danh_gia(self, du_lieu: DuLieuMa) -> TinHieu | None:
        if du_lieu.loai_danh_sach != "nam_giu":
            return None
        gia = du_lieu.gia_hien_tai
        gv_bq = du_lieu.gia_von_tb
        if gia is None or gia <= 0 or gv_bq is None or gv_bq <= 0 or du_lieu.so_luong <= 0:
            return None

        so_phan = du_lieu.so_phan if du_lieu.so_phan > 0 else 1
        so_lan_da_mua_them = max(0, so_phan - 1)
        lai_lo_pct = tinh_lai_lo_rong_pct(gia, gv_bq, self.cfg)

        # Ưu tiên 1 (bao gồm nhảy gap khi đang giữ >= 2 phần): CHỐT HẾT, kết thúc vòng đời.
        if lai_lo_pct >= self.cfg.muc_chot_loi_pct - _EPS:
            return self._tao_tin_hieu(
                LOAI_CHOT_HET, du_lieu, gia, gv_bq, lai_lo_pct, so_phan, so_phan_sau=0
            )

        # Ưu tiên 2: đang giữ >= 2 phần và đạt hoà vốn sau phí/thuế -> bán phần mua thêm mới nhất.
        if so_phan >= 2 and lai_lo_pct >= self.cfg.dung_sai_hoa_von_pct - _EPS:
            return self._tao_tin_hieu(
                LOAI_BAN_PHAN_CUOI,
                du_lieu,
                gia,
                gv_bq,
                lai_lo_pct,
                so_phan,
                so_phan_sau=so_phan - 1,
            )

        # Ưu tiên 3 & 4: giảm <= -muc_mua_them_pct so với GV BQ sau phí/thuế.
        if lai_lo_pct <= -self.cfg.muc_mua_them_pct + _EPS:
            if so_lan_da_mua_them < self.cfg.so_lan_mua_them_toi_da:
                if self.cfg.von_toi_da_moi_ma_vnd is None:
                    log.warning(
                        "%s chạm mức mua thêm nhưng chưa điền von_toi_da_moi_ma_vnd — không báo mua thêm.",
                        du_lieu.ma,
                    )
                    return None
                von_da_dung = (
                    du_lieu.von_da_dung
                    if du_lieu.von_da_dung > 0
                    else du_lieu.so_luong * gv_bq
                )
                von_phan_1 = (
                    du_lieu.von_phan_1
                    if du_lieu.von_phan_1 > 0
                    else von_da_dung / so_phan
                )
                von_them = von_phan_1 * self.cfg.ty_le_von_moi_phan
                if von_da_dung + von_them > self.cfg.von_toi_da_moi_ma_vnd + 1e-6:
                    log.warning(
                        "%s vượt hạn mức von_toi_da_moi_ma_vnd — không báo mua thêm.",
                        du_lieu.ma,
                    )
                    return None
                return self._tao_tin_hieu(
                    LOAI_MUA_THEM,
                    du_lieu,
                    gia,
                    gv_bq,
                    lai_lo_pct,
                    so_phan,
                    so_phan_sau=so_phan + 1,
                )
            # Đã hết số lần mua thêm tối đa -> chỉ báo tình trạng, KHÔNG đề xuất giao dịch.
            return self._tao_tin_hieu(
                LOAI_HET_MUC,
                du_lieu,
                gia,
                gv_bq,
                lai_lo_pct,
                so_phan,
                so_phan_sau=so_phan,
            )

        return None


def dinh_dang_tom_tat(tin_ds: list[TinHieu]) -> tuple[str, str, str, bool]:
    """Gộp nhiều tín hiệu cùng một lượt thành MỘT tin tóm tắt duy nhất.

    Trả về `(tieu_de, noi_dung_zdesk, noi_dung_discord, gap)`.
    """
    if len(tin_ds) == 1:
        t = tin_ds[0]
        return (t.tieu_de, t.noi_dung, t.noi_dung_discord or t.noi_dung, t.gap)

    ma_ds = [
        (t.thong_tin or {}).get("ma", t.tieu_de.split(":", 1)[0])
        for t in tin_ds
    ]
    tieu_de = f"Vòng đời: {len(tin_ds)} mã chạm mốc ({', '.join(ma_ds)})"
    dong_discord: list[str] = []
    dong_zdesk: list[str] = []
    gap = any(t.gap for t in tin_ds)

    for t in tin_ds:
        info = t.thong_tin
        if info:
            dau = "+" if info["lai_lo_pct"] >= 0 else ""
            dong = (
                f"- {info['ma']} [{info['loai_ngan']}] giá {_dinh_dang_gia(info['gia'])}, "
                f"BQ {_dinh_dang_gia(info['gv_bq'])} ({dau}{info['lai_lo_pct']:.2f}%), "
                f"{info['buoc']}, tiếp: {info['moc_tiep']}"
            )
            dong_discord.append(dong)
            dong_zdesk.append(
                f"{info['ma']}:{info['loai_ngan']} {_dinh_dang_gia(info['gia'])}"
                f"/BQ {_dinh_dang_gia(info['gv_bq'])} ({dau}{info['lai_lo_pct']:.1f}%)"
            )
        else:
            dong_discord.append(f"- {t.noi_dung_discord or t.noi_dung}")
            dong_zdesk.append(t.noi_dung)

    return tieu_de, "; ".join(dong_zdesk), "\n".join(dong_discord), gap


def nap_quy_tac_vong_doi(config_path: Path | None = None) -> ChienLuocVongDoi | None:
    """Nạp `ChienLuocVongDoi` từ file cấu hình Owner (trả None nếu thiếu/lỗi)."""
    cfg = doc_cau_hinh_chien_luoc(config_path)
    if cfg is None:
        return None
    return ChienLuocVongDoi(cfg)
