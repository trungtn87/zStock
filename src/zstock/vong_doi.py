"""Theo dõi vòng đời từng phần (lot) và quy tắc cảnh báo `ChienLuocVongDoi`.

Luật cứng:
- Chỉ báo tín hiệu theo quy tắc Owner đã chốt; KHÔNG đặt lệnh, KHÔNG nối môi giới.
- Mặc định TẮT: chỉ chạy khi bật trong `quy_tac.json` VÀ có file `chien_luoc.json` hợp lệ.
- Không giới hạn theo vốn cần có: mỗi phần mua cố định `so_luong_moi_phan` (Owner chốt `100` cp, lô tối thiểu).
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

from . import db, indicators
from .config import chien_luoc_config_path
from .quy_tac import DuLieuMa, TinHieu

log = logging.getLogger(__name__)

TEN_QUY_TAC = "chien_luoc_vong_doi"

CHE_DO_BB_RSI30 = "bb_rsi30"
CHE_DO_BB_ADD15 = "bb_add15"
CHE_DO_CO_DINH = "co_dinh"
CHE_DO_MAC_DINH = CHE_DO_BB_RSI30
CAC_CHE_DO_TIN_HIEU: tuple[str, ...] = (
    CHE_DO_BB_RSI30,
    CHE_DO_BB_ADD15,
    CHE_DO_CO_DINH,
)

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
    so_luong_moi_phan: int
    kieu_gia_von_sau_ban: str
    phi_mua: float
    phi_ban: float
    thue_ban: float
    che_do_tin_hieu: str = CHE_DO_MAC_DINH
    bb_chu_ky: int = 20
    bb_do_lech: float = 2.0
    bb_lai_toi_thieu_pct: float = 3.0
    chot_tran_pct: float = 25.0
    rsi_chu_ky: int = 14
    rsi_qua_ban: float = 30.0
    rsi_lo_toi_thieu_pct: float = 5.0
    decay_ngay_phien: int = 0


def _la_so(val) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def doc_cau_hinh_chien_luoc(path: Path | None = None) -> CauHinhVongDoi | None:
    """Đọc và kiểm tra `chien_luoc.json`.

    Trả về `None` (và ghi log rõ lý do) nếu thiếu file, chưa xác nhận, hoặc tham số sai.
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
        "so_luong_moi_phan",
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

    so_luong_phan = data["so_luong_moi_phan"]
    if not isinstance(so_luong_phan, int) or isinstance(so_luong_phan, bool) or so_luong_phan <= 0:
        log.warning("so_luong_moi_phan không hợp lệ (%r) — quy tắc %s không chạy.", so_luong_phan, TEN_QUY_TAC)
        return None

    for key in ("muc_chot_loi_pct", "muc_mua_them_pct"):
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

    che_do = str(data.get("che_do_tin_hieu", CHE_DO_MAC_DINH) or CHE_DO_MAC_DINH).strip()
    if che_do not in CAC_CHE_DO_TIN_HIEU:
        log.warning(
            "che_do_tin_hieu=%r không hợp lệ (hỗ trợ %s) — quy tắc %s không chạy.",
            che_do, ", ".join(CAC_CHE_DO_TIN_HIEU), TEN_QUY_TAC,
        )
        return None

    bb_chu_ky = data.get("bb_chu_ky", 20)
    if not isinstance(bb_chu_ky, int) or isinstance(bb_chu_ky, bool) or bb_chu_ky < 2:
        log.warning("bb_chu_ky không hợp lệ (%r) — quy tắc %s không chạy.", bb_chu_ky, TEN_QUY_TAC)
        return None

    bb_do_lech = data.get("bb_do_lech", 2.0)
    if not _la_so(bb_do_lech) or float(bb_do_lech) <= 0:
        log.warning("bb_do_lech không hợp lệ (%r) — quy tắc %s không chạy.", bb_do_lech, TEN_QUY_TAC)
        return None

    bb_lai_toi_thieu = data.get("bb_lai_toi_thieu_pct", 3.0)
    if not _la_so(bb_lai_toi_thieu) or float(bb_lai_toi_thieu) < 0:
        log.warning("bb_lai_toi_thieu_pct không hợp lệ (%r) — quy tắc %s không chạy.", bb_lai_toi_thieu, TEN_QUY_TAC)
        return None

    chot_tran = data.get("chot_tran_pct", 25.0)
    if not _la_so(chot_tran) or float(chot_tran) <= 0:
        log.warning("chot_tran_pct không hợp lệ (%r) — quy tắc %s không chạy.", chot_tran, TEN_QUY_TAC)
        return None

    rsi_chu_ky = data.get("rsi_chu_ky", 14)
    if not isinstance(rsi_chu_ky, int) or isinstance(rsi_chu_ky, bool) or rsi_chu_ky < 2:
        log.warning("rsi_chu_ky không hợp lệ (%r) — quy tắc %s không chạy.", rsi_chu_ky, TEN_QUY_TAC)
        return None

    rsi_qua_ban = data.get("rsi_qua_ban", 30.0)
    if not _la_so(rsi_qua_ban) or not (0.0 < float(rsi_qua_ban) < 100.0):
        log.warning("rsi_qua_ban không hợp lệ (%r) — quy tắc %s không chạy.", rsi_qua_ban, TEN_QUY_TAC)
        return None

    rsi_lo_toi_thieu = data.get("rsi_lo_toi_thieu_pct", 5.0)
    if not _la_so(rsi_lo_toi_thieu) or float(rsi_lo_toi_thieu) < 0:
        log.warning("rsi_lo_toi_thieu_pct không hợp lệ (%r) — quy tắc %s không chạy.", rsi_lo_toi_thieu, TEN_QUY_TAC)
        return None

    decay_ngay_phien = data.get("decay_ngay_phien", 0)
    if not isinstance(decay_ngay_phien, int) or isinstance(decay_ngay_phien, bool) or decay_ngay_phien < 0:
        log.warning("decay_ngay_phien không hợp lệ (%r) — quy tắc %s không chạy.", decay_ngay_phien, TEN_QUY_TAC)
        return None

    return CauHinhVongDoi(
        muc_chot_loi_pct=float(data["muc_chot_loi_pct"]),
        muc_mua_them_pct=float(data["muc_mua_them_pct"]),
        dung_sai_hoa_von_pct=float(data["dung_sai_hoa_von_pct"]),
        so_lan_mua_them_toi_da=so_lan,
        so_luong_moi_phan=so_luong_phan,
        kieu_gia_von_sau_ban=kieu,
        phi_mua=phi_mua,
        phi_ban=phi_ban,
        thue_ban=thue_ban,
        che_do_tin_hieu=che_do,
        bb_chu_ky=bb_chu_ky,
        bb_do_lech=float(bb_do_lech),
        bb_lai_toi_thieu_pct=float(bb_lai_toi_thieu),
        chot_tran_pct=float(chot_tran),
        rsi_chu_ky=rsi_chu_ky,
        rsi_qua_ban=float(rsi_qua_ban),
        rsi_lo_toi_thieu_pct=float(rsi_lo_toi_thieu),
        decay_ngay_phien=decay_ngay_phien,
    )


def _buoc_tu_so_phan(so_phan: int) -> str:
    if so_phan <= 0:
        return "da_ket_thuc"
    if so_phan == 1:
        return "giu_1_phan"
    return f"mua_them_{so_phan - 1}_lan"


def suy_ra_vong_doi(rows, chia=()) -> dict[str, dict]:
    """Suy ra các phần (lot) và trạng thái vòng đời từ chuỗi giao dịch.

    - Duyệt giao dịch theo thứ tự `(ngay, id)` khớp `db.replay()`.
    - Mua khi chưa giữ cp -> mở vòng đời mới (phần 1).
    - Các lần mua cùng mã, cùng ngày, không có lần bán mã đó xen giữa
      -> gộp vào phần mới nhất, giữ ngày và ID lần đầu, tính giá mua
      bình quân gia quyền của phần.
    - Mua khác ngày hoặc sau khi bán một phần -> thêm phần mới.
    - Bán -> trừ dần từ phần mới nhất trước (LIFO về số lượng phần),
      nhưng giá vốn còn lại tính theo bình quân gia quyền (`binh_quan`),
      khớp chính xác `db.replay()`.
    - Bán quá số đang giữ -> ném `ValueError` như `db.replay()`.
    """
    state = defaultdict(
        lambda: {
            "lots": [],
            "ngay_co_the_gop": None,
            "so_luong": 0,
            "von": 0.0,
            "da_chot": 0.0,
            "tong_lan_mua_them": 0,
            "so_vong_da_dong": 0,
        }
    )

    for r in db.theo_thu_tu(rows, chia, state):
        ma = r["ma"]
        p = state[ma]
        sl = int(r["so_luong"])
        gia = float(r["gia"])

        if r["mua_ban"] == "mua":
            if p["ngay_co_the_gop"] == r["ngay"]:
                last = p["lots"][-1]
                last["so_luong"] += sl
                last["von_goc"] += sl * gia
                last["gia_mua"] = last["von_goc"] / last["so_luong"]
            else:
                if p["so_luong"] > 0:
                    p["tong_lan_mua_them"] += 1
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
                p["ngay_co_the_gop"] = r["ngay"]
            p["so_luong"] += sl
            p["von"] += sl * gia
            tb = p["von"] / p["so_luong"]
            for lt in p["lots"]:
                lt["von"] = lt["so_luong"] * tb
        else:
            p["ngay_co_the_gop"] = None
            if sl > p["so_luong"]:
                raise ValueError(
                    f"Bán {sl} {ma} nhưng chỉ đang giữ {p['so_luong']} tại {r['ngay']}"
                )
            tb = p["von"] / p["so_luong"]
            p["da_chot"] += (gia - tb) * sl
            # Không ép vốn về 0 khi bán hết để khớp cả sai số làm tròn của db.replay().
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


def tinh_chi_bao_vong_doi(
    bars: list[dict],
    cfg: CauHinhVongDoi,
) -> dict[str, float | None]:
    """Tính Bollinger trên và RSI từ chuỗi nến `bars` (không nhìn trước tương lai)."""
    if not bars:
        return {"bb_tren": None, "rsi": None}
    closes = [float(b["dong"]) for b in bars if b.get("dong") is not None]
    bb = indicators.bollinger(closes, n=cfg.bb_chu_ky, k=cfg.bb_do_lech)
    r = indicators.rsi(closes, n=cfg.rsi_chu_ky)
    return {
        "bb_tren": bb["upper"] if bb is not None else None,
        "rsi": r,
    }


def gop_gia_hien_tai_vao_bars(
    bars: list[dict],
    gia_hien_tai: float,
    now: datetime,
    ngay_gia: str | None = None,
) -> list[dict]:
    """Chỉ ghép giá của phiên hôm nay, tránh tạo nến từ giá phiên trước."""
    ngay = now.date().isoformat()
    out = [dict(b) for b in bars]
    if gia_hien_tai <= 0 or now.weekday() >= 5 or now.hour < 9 or (ngay_gia and ngay_gia != ngay):
        return out
    ngay_cuoi = str(out[-1].get("ngay", "")) if out else ""
    if ngay_cuoi == ngay:
        out[-1]["dong"] = float(gia_hien_tai)
    elif ngay_cuoi < ngay:
        out.append({"ngay": ngay, "dong": float(gia_hien_tai)})
    return out


def tinh_cac_moc(
    gv_bq: float,
    so_phan: int,
    cfg: CauHinhVongDoi,
    *,
    bb_tren: float | None = None,
) -> dict[str, float | None]:
    """Tính các mốc giá theo % ròng sau phí/thuế bán và chế độ tín hiệu đang chọn."""
    if so_phan <= 0 or gv_bq <= 0:
        return {"moc_chot": None, "moc_mua_them": None, "moc_hoa_von": None}
    gv_sau_phi = gv_bq * (1.0 + cfg.phi_mua)
    ban_net = 1.0 - cfg.phi_ban - cfg.thue_ban
    so_lan = so_phan - 1

    if cfg.che_do_tin_hieu == CHE_DO_CO_DINH:
        moc_chot = gv_sau_phi * (1.0 + cfg.muc_chot_loi_pct / 100.0) / ban_net
        moc_giam = gv_sau_phi * (1.0 - cfg.muc_mua_them_pct / 100.0) / ban_net
        moc_mua_them = moc_giam if so_lan < cfg.so_lan_mua_them_toi_da else None
    else:
        moc_min_tp = gv_sau_phi * (1.0 + cfg.bb_lai_toi_thieu_pct / 100.0) / ban_net
        moc_tran = gv_sau_phi * (1.0 + cfg.chot_tran_pct / 100.0) / ban_net
        if bb_tren is not None:
            moc_chot = min(moc_tran, max(moc_min_tp, bb_tren))
        else:
            moc_chot = moc_tran

        if so_lan >= cfg.so_lan_mua_them_toi_da:
            moc_mua_them = None
        elif cfg.che_do_tin_hieu == CHE_DO_BB_RSI30:
            # Mốc giá tối đa để RSI<=30 có thể kích hoạt mua thêm (-rsi_lo_toi_thieu_pct)
            moc_mua_them = gv_sau_phi * (1.0 - cfg.rsi_lo_toi_thieu_pct / 100.0) / ban_net
        else:
            # CHE_DO_BB_ADD15
            moc_mua_them = gv_sau_phi * (1.0 - cfg.muc_mua_them_pct / 100.0) / ban_net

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
    if cfg.che_do_tin_hieu == CHE_DO_CO_DINH:
        nhan_chot = f"Chốt +{cfg.muc_chot_loi_pct:g}%"
    else:
        nhan_chot = f"Chốt BB({cfg.bb_chu_ky},{cfg.bb_do_lech:g})/trần +{cfg.chot_tran_pct:g}%"

    if loai == LOAI_CHOT_HET:
        return "Kết thúc vòng đời"
    if loai == LOAI_BAN_PHAN_CUOI:
        if so_phan_sau <= 1:
            chot = moc["moc_chot"]
            return f"{nhan_chot}: {_dinh_dang_gia(chot)}" if chot else "Theo dõi mốc chốt"
        hv = moc["moc_hoa_von"]
        return f"Hoà vốn phần kế tiếp: {_dinh_dang_gia(hv)}" if hv else "Theo dõi mốc hoà vốn"
    if loai == LOAI_MUA_THEM:
        hv = moc["moc_hoa_von"]
        chot = moc["moc_chot"]
        parts = []
        if hv is not None:
            parts.append(f"Hoà vốn: {_dinh_dang_gia(hv)}")
        if chot is not None:
            parts.append(f"{nhan_chot}: {_dinh_dang_gia(chot)}")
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
    *,
    bb_tren: float | None = None,
) -> None:
    """Lưu trạng thái vòng đời hiện tại của một mã vào bảng `vong_doi`."""
    moc = (
        tinh_cac_moc(info["gv_bq"], info["so_phan"], cfg, bb_tren=bb_tren)
        if cfg
        else {"moc_chot": None, "moc_mua_them": None, "moc_hoa_von": None}
    )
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
    tat_ca = suy_ra_vong_doi(rows, db.da_ap_dung(conn))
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
        *,
        bb_tren: float | None = None,
        rsi_val: float | None = None,
    ) -> TinHieu:
        gv_tinh_moc = gv_bq
        if loai == LOAI_MUA_THEM:
            dang_giu = du_lieu.so_luong
            mua_them = self.cfg.so_luong_moi_phan
            gv_tinh_moc = (gv_bq * dang_giu + gia * mua_them) / (dang_giu + mua_them)
        moc = tinh_cac_moc(gv_tinh_moc, so_phan_sau, self.cfg, bb_tren=bb_tren)
        nhan_buoc = _nhan_buoc(so_phan, self.cfg.so_lan_mua_them_toi_da)
        moc_tiep = _mo_ta_moc_ke_tiep(loai, moc, self.cfg, so_phan_sau)
        if loai == LOAI_MUA_THEM:
            moc_tiep = f"Nếu mua thêm ở giá {_dinh_dang_gia(gia)} → {moc_tiep}"
        ten_th = _TEN_TIN_HIEU[loai]
        dau = "+" if lai_lo_pct >= 0 else ""

        cb_parts = []
        if bb_tren is not None:
            cb_parts.append(f"BB trên {_dinh_dang_gia(bb_tren)}")
        if rsi_val is not None:
            cb_parts.append(f"RSI {rsi_val:.1f}")
        cb_txt = f" [{', '.join(cb_parts)}]" if cb_parts else ""

        tieu_de = f"{du_lieu.ma}: {ten_th}"
        if loai == LOAI_HET_MUC:
            noi_dung_chung = (
                f"{du_lieu.ma} giá {_dinh_dang_gia(gia)}, vốn BQ {_dinh_dang_gia(gv_bq)} "
                f"({dau}{lai_lo_pct:.2f}% sau phí/thuế){cb_txt}. "
                f"Đã hết mức mua thêm, mã đang lỗ so với vốn bình quân. "
                f"Bước: {nhan_buoc}. Tiếp: {moc_tiep}."
            )
        else:
            noi_dung_chung = (
                f"{du_lieu.ma} giá {_dinh_dang_gia(gia)}, vốn BQ {_dinh_dang_gia(gv_bq)} "
                f"({dau}{lai_lo_pct:.2f}% sau phí/thuế){cb_txt}. "
                f"Bước: {nhan_buoc}. Tiếp: {moc_tiep}."
            )

        # Discord TUYỆT ĐỐI không chứa số lượng cổ phiếu hay tổng vốn
        noi_dung_discord = noi_dung_chung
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
                "che_do": self.cfg.che_do_tin_hieu,
                "gia": gia,
                "gv_bq": gv_bq,
                "lai_lo_pct": lai_lo_pct,
                "bb_tren": bb_tren,
                "rsi": rsi_val,
                "buoc": nhan_buoc,
                "moc_tiep": moc_tiep,
                "so_phan": so_phan,
            },
        )

    def _so_phien_da_giu(self, du_lieu: DuLieuMa) -> int:
        if not du_lieu.lots or not du_lieu.bars:
            return 0
        ngay_vao = str(du_lieu.lots[0].get("ngay", ""))
        if not ngay_vao:
            return 0
        return sum(1 for b in du_lieu.bars if str(b.get("ngay", "")) >= ngay_vao)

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
        cb = tinh_chi_bao_vong_doi(du_lieu.bars, self.cfg)
        bb_tren = cb["bb_tren"]
        rsi_val = cb["rsi"]

        decay_hit = (
            self.cfg.decay_ngay_phien > 0
            and self._so_phien_da_giu(du_lieu) >= self.cfg.decay_ngay_phien
            and lai_lo_pct >= 1.5 - _EPS
        )

        if self.cfg.che_do_tin_hieu == CHE_DO_CO_DINH:
            can_chot = decay_hit or (lai_lo_pct >= self.cfg.muc_chot_loi_pct - _EPS)
            can_mua_them = lai_lo_pct <= -self.cfg.muc_mua_them_pct + _EPS
        elif self.cfg.che_do_tin_hieu == CHE_DO_BB_ADD15:
            can_chot = (
                decay_hit
                or (lai_lo_pct >= self.cfg.chot_tran_pct - _EPS)
                or (
                    bb_tren is not None
                    and lai_lo_pct >= self.cfg.bb_lai_toi_thieu_pct - _EPS
                    and gia >= bb_tren - _EPS
                )
            )
            can_mua_them = lai_lo_pct <= -self.cfg.muc_mua_them_pct + _EPS
        else:
            # CHE_DO_BB_RSI30
            can_chot = (
                decay_hit
                or (lai_lo_pct >= self.cfg.chot_tran_pct - _EPS)
                or (
                    bb_tren is not None
                    and lai_lo_pct >= self.cfg.bb_lai_toi_thieu_pct - _EPS
                    and gia >= bb_tren - _EPS
                )
            )
            can_mua_them = (
                rsi_val is not None
                and lai_lo_pct <= -self.cfg.rsi_lo_toi_thieu_pct + _EPS
                and rsi_val <= self.cfg.rsi_qua_ban + _EPS
            )

        # Ưu tiên 1 (bao gồm nhảy gap khi đang giữ >= 2 phần): CHỐT HẾT, kết thúc vòng đời.
        if can_chot:
            return self._tao_tin_hieu(
                LOAI_CHOT_HET, du_lieu, gia, gv_bq, lai_lo_pct, so_phan, so_phan_sau=0,
                bb_tren=bb_tren, rsi_val=rsi_val,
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
                bb_tren=bb_tren,
                rsi_val=rsi_val,
            )

        # Ưu tiên 3 & 4: đạt điều kiện mua thêm theo chế độ đang chọn.
        if can_mua_them:
            if so_lan_da_mua_them < self.cfg.so_lan_mua_them_toi_da:
                return self._tao_tin_hieu(
                    LOAI_MUA_THEM,
                    du_lieu,
                    gia,
                    gv_bq,
                    lai_lo_pct,
                    so_phan,
                    so_phan_sau=so_phan + 1,
                    bb_tren=bb_tren,
                    rsi_val=rsi_val,
                )
            return self._tao_tin_hieu(
                LOAI_HET_MUC,
                du_lieu,
                gia,
                gv_bq,
                lai_lo_pct,
                so_phan,
                so_phan_sau=so_phan,
                bb_tren=bb_tren,
                rsi_val=rsi_val,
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
            cb_parts = []
            if info.get("bb_tren") is not None:
                cb_parts.append(f"BB {_dinh_dang_gia(info['bb_tren'])}")
            if info.get("rsi") is not None:
                cb_parts.append(f"RSI {info['rsi']:.1f}")
            cb_txt = f" [{'/'.join(cb_parts)}]" if cb_parts else ""
            dong = (
                f"- {info['ma']} [{info['loai_ngan']}] giá {_dinh_dang_gia(info['gia'])}, "
                f"BQ {_dinh_dang_gia(info['gv_bq'])} ({dau}{info['lai_lo_pct']:.2f}%){cb_txt}, "
                f"{info['buoc']}, tiếp: {info['moc_tiep']}"
            )
            dong_discord.append(dong)
            dong_zdesk.append(
                f"{info['ma']}:{info['loai_ngan']} {_dinh_dang_gia(info['gia'])}"
                f"/BQ {_dinh_dang_gia(info['gv_bq'])} ({dau}{info['lai_lo_pct']:.1f}%){cb_txt}"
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
