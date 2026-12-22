"""Web local cho Z Stock (`zstock-web`).

Bảo mật bắt buộc:
- Chỉ lắng nghe trên loopback `127.0.0.1` (cổng cấu hình được, mặc định 8765).
- Kiểm tra header `Host` trên mọi yêu cầu để chống DNS rebinding.
- Mọi thao tác ghi (POST) bắt buộc có CSRF token khớp và kiểm tra `Origin`/`Referer`.
- Không có chức năng đặt lệnh, nối môi giới, chuyển tiền, hay hiển thị URL webhook/bí mật.
"""
from __future__ import annotations

import json
import math
import os
import secrets
import subprocess
import sys
from datetime import date, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, quote, urlencode, urlparse

from . import chia_co_phieu, config, danh_muc, db, notify, quy_tac, theo_doi, vong_doi, web_ui
from .data import get_provider

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_BODY_BYTES = 65_536

TASK_NAMES: tuple[str, ...] = (
    "Z Stock theo doi gia",
    "Z Stock quy tac ky thuat",
)

_LAST_RESULT_MAP = {
    0: "Thành công (0)",
    267009: "Đang chạy",
    267011: "Chưa chạy lần nào",
    267014: "Đã bị dừng bởi người dùng",
    2147942402: "Không tìm thấy tệp chạy (2)",
}

_SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "same-origin"),
    ("Cache-Control", "no-store"),
    (
        "Content-Security-Policy",
        "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; "
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    ),
)


def _lay_gia_an_toan(ma: str, prov) -> tuple[float | None, str | None, str | None, str | None]:
    """Lấy giá hiện tại của một mã mà không làm sập cả trang khi một mã lỗi."""
    try:
        if hasattr(prov, "gia_hien_tai"):
            r = prov.gia_hien_tai(ma)
            if r and r.get("gia") is not None and float(r["gia"]) > 0:
                return float(r["gia"]), str(r.get("nguon") or prov.nguon), None, r.get("ngay")
            return None, str(getattr(prov, "nguon", "")), "Không có giá hợp lệ", None
        hn = date.today()
        bars = prov.lich_su(ma, hn - timedelta(days=10), hn)
        if bars:
            return float(bars[-1]["dong"]), str(prov.nguon), None, bars[-1].get("ngay")
        return None, str(getattr(prov, "nguon", "")), "Không có dữ liệu giá", None
    except Exception as e:
        return None, None, str(e), None


def _dinh_dang_ket_qua_task(val: Any) -> str:
    if val is None or val == "":
        return "không xác định"
    try:
        code = int(val)
    except (TypeError, ValueError):
        return str(val)
    if code in _LAST_RESULT_MAP:
        return _LAST_RESULT_MAP[code]
    return f"Mã {code}"


def doc_trang_thai_lich_chay() -> list[dict[str, str]]:
    """Đọc trạng thái 2 tác vụ Windows Task Scheduler (an toàn, fallback 'không xác định')."""
    chua_ro = [
        {
            "ten": ten,
            "trang_thai": "không xác định",
            "lan_chay_cuoi": "không xác định",
            "ket_qua": "không xác định",
            "lan_ke_tiep": "không xác định",
        }
        for ten in TASK_NAMES
    ]
    if os.name != "nt":
        return chua_ro

    names_ps = ", ".join(f"'{n}'" for n in TASK_NAMES)
    ps_script = (
        f"$names = @({names_ps}); "
        "$out = foreach ($n in $names) { "
        "  $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue; "
        "  if ($null -eq $t) { "
        "    [pscustomobject]@{ ten = $n; ton_tai = $false } "
        "  } else { "
        "    $i = Get-ScheduledTaskInfo -TaskName $n -ErrorAction SilentlyContinue; "
        "    [pscustomobject]@{ "
        "      ten = $n; ton_tai = $true; "
        "      trang_thai = [string]$t.State; "
        "      lan_chay_cuoi = if ($i -and $i.LastRunTime -and $i.LastRunTime.Year -gt 2000) { $i.LastRunTime.ToString('yyyy-MM-dd HH:mm:ss') } else { $null }; "
        "      ket_qua = if ($i) { $i.LastTaskResult } else { $null }; "
        "      lan_ke_tiep = if ($i -and $i.NextRunTime -and $i.NextRunTime.Year -gt 2000) { $i.NextRunTime.ToString('yyyy-MM-dd HH:mm:ss') } else { $null } "
        "    } "
        "  } "
        "}; "
        "$out | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=4,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return chua_ro
        raw = json.loads(proc.stdout.strip())
        items = raw if isinstance(raw, list) else [raw]
        by_name = {str(x.get("ten")): x for x in items if isinstance(x, dict)}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return chua_ro

    ket_qua: list[dict[str, str]] = []
    for ten in TASK_NAMES:
        row = by_name.get(ten)
        if not row:
            ket_qua.append(
                {
                    "ten": ten,
                    "trang_thai": "không xác định",
                    "lan_chay_cuoi": "không xác định",
                    "ket_qua": "không xác định",
                    "lan_ke_tiep": "không xác định",
                }
            )
        elif not row.get("ton_tai"):
            ket_qua.append(
                {
                    "ten": ten,
                    "trang_thai": "Chưa cài đặt",
                    "lan_chay_cuoi": "—",
                    "ket_qua": "—",
                    "lan_ke_tiep": "—",
                }
            )
        else:
            ket_qua.append(
                {
                    "ten": ten,
                    "trang_thai": str(row.get("trang_thai") or "không xác định"),
                    "lan_chay_cuoi": str(row.get("lan_chay_cuoi") or "Chưa chạy"),
                    "ket_qua": _dinh_dang_ket_qua_task(row.get("ket_qua")),
                    "lan_ke_tiep": str(row.get("lan_ke_tiep") or "không xác định"),
                }
            )
    return ket_qua


def _ly_do_chien_luoc_chua_hop_le() -> str:
    p = config.chien_luoc_config_path()
    if not p.exists():
        return "Chưa có file chien_luoc.json."
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as e:
        return f"Không đọc được chien_luoc.json ({e})."
    if not isinstance(raw, dict):
        return "Nội dung chien_luoc.json phải là JSON object."
    if raw.get("chua_xac_nhan") is True:
        return "chien_luoc.json đang đặt chua_xac_nhan=true (chưa xác nhận)."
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
    missing = [k for k in required if k not in raw]
    if missing:
        return f"Thiếu tham số bắt buộc: {', '.join(missing)}."
    if raw.get("kieu_gia_von_sau_ban") != "binh_quan":
        return "kieu_gia_von_sau_ban phải là 'binh_quan'."
    return "Một hoặc nhiều tham số trong chien_luoc.json không hợp lệ."


def _tai_du_lieu_danh_muc(prov) -> dict[str, Any]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM giao_dich").fetchall()
        pos = db.replay(rows, db.da_ap_dung(conn))
        cho = chia_co_phieu.cho_xac_nhan(conn)

    vi_the: list[dict[str, Any]] = []
    loi_gia: dict[str, str] = {}
    tong_gia_tri = 0.0
    tong_von = 0.0
    tong_chua_chot = 0.0
    tong_da_chot = 0.0

    for ma, p in sorted(pos.items()):
        tong_da_chot += p["da_chot"]
        if p["so_luong"] <= 0:
            continue
        gv_tb = p["von"] / p["so_luong"]
        tong_von += p["von"]
        gia, nguon, err, _ = _lay_gia_an_toan(ma, prov)
        if err or gia is None:
            loi_gia[ma] = err or "không có giá"
            gia_tri = None
            ll_vnd = None
            ll_pct = None
        else:
            gia_tri = gia * p["so_luong"]
            ll_vnd = (gia - gv_tb) * p["so_luong"]
            ll_pct = ((gia / gv_tb) - 1.0) * 100.0 if gv_tb > 0 else 0.0
            tong_gia_tri += gia_tri
            tong_chua_chot += ll_vnd
        vi_the.append(
            {
                "ma": ma,
                "so_luong": p["so_luong"],
                "gia_von_tb": gv_tb,
                "gia_hien_tai": gia,
                "gia_tri": gia_tri,
                "lai_lo_vnd": ll_vnd,
                "lai_lo_pct": ll_pct,
                "ty_trong_pct": 0.0,
                "nguon": nguon or prov.nguon,
            }
        )

    if tong_gia_tri > 0:
        for item in vi_the:
            if item["gia_tri"] is not None:
                item["ty_trong_pct"] = (item["gia_tri"] / tong_gia_tri) * 100.0

    tong_von_co_gia = sum(
        pos[x["ma"]]["von"] for x in vi_the if x["gia_hien_tai"] is not None
    )
    tong_chua_chot_pct = (
        (tong_chua_chot / tong_von_co_gia) * 100.0 if tong_von_co_gia > 0 else None
    )
    return {
        "vi_the": vi_the,
        "chia_cho": cho,
        "tong_gia_tri": tong_gia_tri,
        "tong_von": tong_von,
        "tong_chua_chot": tong_chua_chot,
        "tong_chua_chot_pct": tong_chua_chot_pct,
        "tong_da_chot": tong_da_chot,
        "nguon_gia": prov.nguon,
        "loi_gia": loi_gia,
    }


def _tai_du_lieu_vong_doi(prov, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now()
    cfg = vong_doi.doc_cau_hinh_chien_luoc()
    quy_tac_bat = vong_doi.TEN_QUY_TAC in quy_tac.doc_cau_hinh_quy_tac()
    ly_do = "" if cfg is not None else _ly_do_chien_luoc_chua_hop_le()

    with db.connect() as conn:
        rows_gd = conn.execute("SELECT * FROM giao_dich").fetchall()
        rows_vd = {
            r["ma"]: dict(r)
            for r in conn.execute("SELECT * FROM vong_doi").fetchall()
        }

        chia = db.da_ap_dung(conn)
        rep = db.replay(rows_gd, chia)
        suy_ra = vong_doi.suy_ra_vong_doi(rows_gd, chia)
        cho = chia_co_phieu.cho_xac_nhan(conn, now.date(), suy_ra)

    dang_giu: list[dict[str, Any]] = []
    da_dong: list[dict[str, Any]] = []

    for ma in sorted(rep.keys()):
        p = rep[ma]
        info = suy_ra[ma]
        vd_row = rows_vd.get(ma)

        if p["so_luong"] <= 0:
            da_dong.append(
                {
                    "ma": ma,
                    "buoc": (vd_row or {}).get("buoc") or info.get("buoc") or "da_ket_thuc",
                    "da_chot": p["da_chot"],
                    "tin_hieu_cuoi": (vd_row or {}).get("tin_hieu_cuoi"),
                    "cap_nhat_luc": (vd_row or {}).get("cap_nhat_luc"),
                }
            )
            continue

        # Bảng cũ có thể vẫn đếm mỗi lần khớp là một phần cho tới lần đồng bộ sau.
        so_phan = info["so_phan"]
        so_lan_mt = info["so_lan_mua_them"]
        gv_bq = info["gv_bq"]
        buoc = info["buoc"]
        gia, nguon, err, ngay_gia = _lay_gia_an_toan(ma, prov)
        bb_tren = None
        rsi_val = None
        if (
            cfg is not None
            and cfg.che_do_tin_hieu != vong_doi.CHE_DO_CO_DINH
            and hasattr(prov, "lich_su")
        ):
            try:
                bars = prov.lich_su(ma, now.date() - timedelta(days=180), now.date())
                if gia is not None:
                    bars = vong_doi.gop_gia_hien_tai_vao_bars(bars, gia, now, ngay_gia)
                cb = vong_doi.tinh_chi_bao_vong_doi(bars, cfg)
                bb_tren = cb["bb_tren"]
                rsi_val = cb["rsi"]
            except Exception:
                pass

        if cfg is not None:
            moc = vong_doi.tinh_cac_moc(gv_bq, so_phan, cfg, bb_tren=bb_tren)
        elif vd_row and vd_row["so_phan"] == so_phan and math.isclose(vd_row["gv_bq"], gv_bq):
            moc = vd_row
        else:
            moc = {}

        lai_lo_rong_pct = (
            vong_doi.tinh_lai_lo_rong_pct(gia, gv_bq, cfg)
            if (cfg is not None and gia is not None and gv_bq > 0)
            else None
        )

        dang_giu.append(
            {
                "ma": ma,
                "buoc": buoc,
                "so_phan": so_phan,
                "so_lan_mua_them": so_lan_mt,
                "so_luong": p["so_luong"],
                "gv_bq": gv_bq,
                "gia_hien_tai": gia,
                "nguon": nguon,
                "loi_gia": err,
                "lai_lo_rong_pct": lai_lo_rong_pct,
                "bb_tren": bb_tren,
                "rsi": rsi_val,
                "moc_chot": moc.get("moc_chot"),
                "moc_hoa_von": moc.get("moc_hoa_von"),
                "moc_mua_them": moc.get("moc_mua_them"),
                "tin_hieu_cuoi": vd_row.get("tin_hieu_cuoi") if vd_row else None,
                "cap_nhat_luc": vd_row.get("cap_nhat_luc") if vd_row else None,
                "lots": info["lots"],
            }
        )

    return {
        "dang_giu": dang_giu,
        "chia_cho": cho,
        "da_dong": da_dong,
        "cfg": cfg,
        "quy_tac_bat": quy_tac_bat,
        "ly_do_chua_cau_hinh": ly_do,
    }


def _tai_du_lieu_giao_dich(form: dict[str, str] | None = None) -> dict[str, Any]:
    with db.connect() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT id, ma, mua_ban, so_luong, gia, ngay, tao_luc "
                "FROM giao_dich ORDER BY ngay DESC, id DESC LIMIT 200"
            ).fetchall()
        ]
    default_form = {"mua_ban": "mua", "ngay": date.today().isoformat()}
    if form:
        default_form.update(form)
    return {"giao_dich": rows, "form": default_form}


def _tai_du_lieu_theo_doi(prov, form: dict[str, str] | None = None) -> dict[str, Any]:
    rows = danh_muc.xem_theo_doi()["theo_doi"]
    items = []
    for r in rows:
        gia, nguon, err, _ = _lay_gia_an_toan(r["ma"], prov)
        items.append(
            {
                **r,
                "gia_hien_tai": gia,
                "nguon": nguon,
                "loi_gia": err,
            }
        )
    return {"theo_doi": items, "form": form or {}}


def _tai_du_lieu_canh_bao(form: dict[str, str] | None = None) -> dict[str, Any]:
    rows = danh_muc.xem_canh_bao()["canh_bao"]
    return {"canh_bao": rows, "form": form or {"huong": "tren"}}


def _doc_chien_luoc_raw() -> tuple[bool, dict[str, Any]]:
    p = config.chien_luoc_config_path()
    if not p.exists():
        return False, {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return True, raw
    except (OSError, ValueError, TypeError):
        pass
    return True, {}


def _tai_du_lieu_chien_luoc(form_override: dict[str, str] | None = None) -> dict[str, Any]:
    ds_bat = quy_tac.doc_cau_hinh_quy_tac()
    dang_bat = vong_doi.TEN_QUY_TAC in ds_bat
    quy_tac_khac = [x for x in ds_bat if x != vong_doi.TEN_QUY_TAC]
    file_ton_tai, raw = _doc_chien_luoc_raw()
    cfg = vong_doi.doc_cau_hinh_chien_luoc()
    ly_do_loi = "" if cfg is not None else _ly_do_chien_luoc_chua_hop_le()

    if form_override is not None:
        form = dict(form_override)
    elif file_ton_tai and raw:
        form = {
            "che_do_tin_hieu": str(raw.get("che_do_tin_hieu") or vong_doi.CHE_DO_MAC_DINH),
            "muc_chot_loi_pct": "" if raw.get("muc_chot_loi_pct") is None else str(raw.get("muc_chot_loi_pct")),
            "muc_mua_them_pct": "" if raw.get("muc_mua_them_pct") is None else str(raw.get("muc_mua_them_pct")),
            "dung_sai_hoa_von_pct": "" if raw.get("dung_sai_hoa_von_pct") is None else str(raw.get("dung_sai_hoa_von_pct")),
            "so_lan_mua_them_toi_da": "" if raw.get("so_lan_mua_them_toi_da") is None else str(raw.get("so_lan_mua_them_toi_da")),
            "so_luong_moi_phan": "" if raw.get("so_luong_moi_phan") is None else str(raw.get("so_luong_moi_phan")),
            "kieu_gia_von_sau_ban": str(raw.get("kieu_gia_von_sau_ban") or "binh_quan"),
            "phi_mua": "" if raw.get("phi_mua") is None else str(raw.get("phi_mua")),
            "phi_ban": "" if raw.get("phi_ban") is None else str(raw.get("phi_ban")),
            "thue_ban": "" if raw.get("thue_ban") is None else str(raw.get("thue_ban")),
            "bb_chu_ky": str(raw.get("bb_chu_ky", 20)),
            "bb_do_lech": str(raw.get("bb_do_lech", 2.0)),
            "bb_lai_toi_thieu_pct": str(raw.get("bb_lai_toi_thieu_pct", 3.0)),
            "chot_tran_pct": str(raw.get("chot_tran_pct", 25.0)),
            "rsi_chu_ky": str(raw.get("rsi_chu_ky", 14)),
            "rsi_qua_ban": str(raw.get("rsi_qua_ban", 30.0)),
            "rsi_lo_toi_thieu_pct": str(raw.get("rsi_lo_toi_thieu_pct", 5.0)),
            "decay_ngay_phien": str(raw.get("decay_ngay_phien", 0)),
            "da_xac_nhan": "" if raw.get("chua_xac_nhan") is True else "1",
        }
    else:
        form = {
            "che_do_tin_hieu": vong_doi.CHE_DO_MAC_DINH,
            "kieu_gia_von_sau_ban": "binh_quan",
            "bb_chu_ky": "20",
            "bb_do_lech": "2.0",
            "bb_lai_toi_thieu_pct": "3.0",
            "chot_tran_pct": "25.0",
            "rsi_chu_ky": "14",
            "rsi_qua_ban": "30.0",
            "rsi_lo_toi_thieu_pct": "5.0",
            "decay_ngay_phien": "0",
            "da_xac_nhan": "",
        }

    return {
        "dang_bat": dang_bat,
        "cfg_valid": cfg is not None,
        "ly_do_loi": ly_do_loi,
        "form": form,
        "file_ton_tai": file_ton_tai,
        "duong_dan_chien_luoc": str(config.chien_luoc_config_path()),
        "duong_dan_quy_tac": str(config.quy_tac_config_path()),
        "quy_tac_khac": quy_tac_khac,
    }


def _cap_nhat_bat_tat_vong_doi(bat: bool) -> None:
    p = config.quy_tac_config_path()
    data: dict[str, Any] = {}
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = raw
        except (OSError, ValueError, TypeError):
            data = {}
    hien_tai = quy_tac.doc_cau_hinh_quy_tac(p)
    moi = [x for x in hien_tai if x != vong_doi.TEN_QUY_TAC]
    if bat:
        moi.append(vong_doi.TEN_QUY_TAC)
    data["quy_tac_bat"] = moi
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def _parse_float_field(form: dict[str, str], key: str, label: str) -> float:
    val = form.get(key, "").strip()
    if not val:
        raise ValueError(f"Vui lòng nhập {label}.")
    try:
        num = float(val)
    except ValueError as e:
        raise ValueError(f"{label} phải là số hợp lệ.") from e
    if num != num:
        raise ValueError(f"{label} không hợp lệ.")
    return num


def _parse_int_field(form: dict[str, str], key: str, label: str) -> int:
    val = form.get(key, "").strip()
    if not val:
        raise ValueError(f"Vui lòng nhập {label}.")
    try:
        num = int(val)
    except ValueError as e:
        raise ValueError(f"{label} phải là số nguyên.") from e
    return num


def _luu_cau_hinh_chien_luoc(form: dict[str, str]) -> tuple[bool, str]:
    muc_chot = _parse_float_field(form, "muc_chot_loi_pct", "Mốc chốt lời (%)")
    if muc_chot <= 0:
        raise ValueError("Mốc chốt lời (%) phải lớn hơn 0.")
    muc_mua_them = _parse_float_field(form, "muc_mua_them_pct", "Mốc mua thêm (%)")
    if muc_mua_them <= 0:
        raise ValueError("Mốc mua thêm (%) phải lớn hơn 0.")
    dung_sai = _parse_float_field(form, "dung_sai_hoa_von_pct", "Dung sai hoà vốn (%)")
    if dung_sai < 0:
        raise ValueError("Dung sai hoà vốn (%) không được âm.")
    so_lan = _parse_int_field(form, "so_lan_mua_them_toi_da", "Số lần mua thêm tối đa")
    if so_lan < 0:
        raise ValueError("Số lần mua thêm tối đa không được âm.")
    so_luong_phan = _parse_int_field(form, "so_luong_moi_phan", "Số cổ phiếu mỗi phần")
    if so_luong_phan <= 0:
        raise ValueError("Số cổ phiếu mỗi phần phải lớn hơn 0.")
    kieu = form.get("kieu_gia_von_sau_ban", "").strip()
    if kieu != "binh_quan":
        raise ValueError("Kiểu giá vốn sau bán hiện chỉ hỗ trợ 'binh_quan'.")
    phi_mua = _parse_float_field(form, "phi_mua", "Phí mua")
    phi_ban = _parse_float_field(form, "phi_ban", "Phí bán")
    thue_ban = _parse_float_field(form, "thue_ban", "Thuế bán")
    for label, v in (("Phí mua", phi_mua), ("Phí bán", phi_ban), ("Thuế bán", thue_ban)):
        if not (0.0 <= v < 1.0):
            raise ValueError(f"{label} phải trong khoảng [0, 1).")
    if phi_ban + thue_ban >= 1.0:
        raise ValueError("Tổng phí bán + thuế bán phải nhỏ hơn 1.")

    che_do = (form.get("che_do_tin_hieu", "") or vong_doi.CHE_DO_MAC_DINH).strip()
    if che_do not in vong_doi.CAC_CHE_DO_TIN_HIEU:
        raise ValueError(f"Chế độ tín hiệu không hợp lệ ({che_do}).")

    def _opt_int(key: str, default: int, label: str, min_val: int) -> int:
        val = form.get(key, "").strip()
        if not val:
            return default
        num = _parse_int_field(form, key, label)
        if num < min_val:
            raise ValueError(f"{label} phải >= {min_val}.")
        return num

    def _opt_float(key: str, default: float, label: str) -> float:
        val = form.get(key, "").strip()
        if not val:
            return default
        return _parse_float_field(form, key, label)

    bb_chu_ky = _opt_int("bb_chu_ky", 20, "Chu kỳ Bollinger", 2)
    bb_do_lech = _opt_float("bb_do_lech", 2.0, "Độ lệch Bollinger")
    if bb_do_lech <= 0:
        raise ValueError("Độ lệch Bollinger phải > 0.")
    bb_lai_toi_thieu = _opt_float("bb_lai_toi_thieu_pct", 3.0, "Lãi tối thiểu chốt BB (%)")
    if bb_lai_toi_thieu < 0:
        raise ValueError("Lãi tối thiểu chốt BB (%) không được âm.")
    chot_tran = _opt_float("chot_tran_pct", 25.0, "Trần chốt lời (%)")
    if chot_tran <= 0:
        raise ValueError("Trần chốt lời (%) phải > 0.")
    rsi_chu_ky = _opt_int("rsi_chu_ky", 14, "Chu kỳ RSI", 2)
    rsi_qua_ban = _opt_float("rsi_qua_ban", 30.0, "Ngưỡng RSI quá bán")
    if not (0.0 < rsi_qua_ban < 100.0):
        raise ValueError("Ngưỡng RSI quá bán phải nằm trong (0, 100).")
    rsi_lo_toi_thieu = _opt_float("rsi_lo_toi_thieu_pct", 5.0, "Lỗ tối thiểu mua thêm RSI (%)")
    if rsi_lo_toi_thieu < 0:
        raise ValueError("Lỗ tối thiểu mua thêm RSI (%) không được âm.")
    decay_ngay_phien = _opt_int("decay_ngay_phien", 0, "Số phiên hạ mục tiêu chốt lời", 0)

    da_xac_nhan = form.get("da_xac_nhan", "") in ("1", "true", "on")
    payload = {
        "chua_xac_nhan": not da_xac_nhan,
        "che_do_tin_hieu": che_do,
        "kieu_gia_von_sau_ban": kieu,
        "muc_chot_loi_pct": muc_chot,
        "muc_mua_them_pct": muc_mua_them,
        "dung_sai_hoa_von_pct": dung_sai,
        "so_lan_mua_them_toi_da": so_lan,
        "so_luong_moi_phan": so_luong_phan,
        "bb_chu_ky": bb_chu_ky,
        "bb_do_lech": bb_do_lech,
        "bb_lai_toi_thieu_pct": bb_lai_toi_thieu,
        "chot_tran_pct": chot_tran,
        "rsi_chu_ky": rsi_chu_ky,
        "rsi_qua_ban": rsi_qua_ban,
        "rsi_lo_toi_thieu_pct": rsi_lo_toi_thieu,
        "decay_ngay_phien": decay_ngay_phien,
        "phi_mua": phi_mua,
        "phi_ban": phi_ban,
        "thue_ban": thue_ban,
    }
    p = config.chien_luoc_config_path()
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)

    cfg = vong_doi.doc_cau_hinh_chien_luoc(p)
    if cfg is not None:
        with db.connect() as conn:
            vong_doi.dong_bo_vong_doi(conn, cfg=cfg)
        return True, "Đã lưu chien_luoc.json và đồng bộ lại bảng vong_doi."
    return False, "Đã lưu chien_luoc.json nhưng chua_xac_nhan=true nên quy tắc chưa chạy."


def _flatten_form(raw: dict[str, list[str]]) -> dict[str, str]:
    return {k: (v[0] if v else "") for k, v in raw.items()}


class ZStockWebServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class,
        csrf_token: str,
        doc_lich_chay_fn: Callable[[], list[dict[str, str]]],
    ):
        self.csrf_token = csrf_token
        self.doc_lich_chay_fn = doc_lich_chay_fn
        super().__init__(server_address, handler_class)
        self.bound_port = self.server_address[1]
        self.allowed_hosts = {
            f"127.0.0.1:{self.bound_port}",
            f"localhost:{self.bound_port}",
        }
        self.allowed_origins = {
            f"http://127.0.0.1:{self.bound_port}",
            f"http://localhost:{self.bound_port}",
        }
        if self.bound_port == 80:
            self.allowed_hosts.update({"127.0.0.1", "localhost"})
            self.allowed_origins.update({"http://127.0.0.1", "http://localhost"})


class _Handler(BaseHTTPRequestHandler):
    server: ZStockWebServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_headers_sec(self) -> None:
        for k, v in _SECURITY_HEADERS:
            self.send_header(k, v)

    def _send_html(self, status: int, html_body: str) -> None:
        data = html_body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self._send_headers_sec()
        self.end_headers()
        self.wfile.write(data)

    def _drain_small_body(self) -> None:
        if getattr(self, "_body_read", False):
            return
        cl_raw = self.headers.get("Content-Length")
        if not cl_raw:
            return
        try:
            length = int(cl_raw)
        except ValueError:
            return
        if 0 < length <= MAX_BODY_BYTES:
            self._body_read = True
            try:
                self.rfile.read(length)
            except OSError:
                pass

    def _send_error_html(self, status: int, message: str) -> None:
        self._drain_small_body()
        self.close_connection = True
        self._send_html(status, web_ui.render_error_page(status, message))

    def _redirect(self, path: str, msg_ok: str | None = None, msg_warn: str | None = None) -> None:
        params = {}
        if msg_ok:
            params["ok"] = msg_ok
        if msg_warn:
            params["warn"] = msg_warn
        loc = f"{path}?{urlencode(params, quote_via=quote)}" if params else path
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", loc)
        self._send_headers_sec()
        self.end_headers()

    def _kiem_tra_host(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if not host or host not in self.server.allowed_hosts:
            self._send_error_html(403, "Yêu cầu bị từ chối: header Host không hợp lệ (chống DNS rebinding).")
            return False
        return True

    def _kiem_tra_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is not None:
            o = origin.strip().lower()
            if o not in self.server.allowed_origins:
                self._send_error_html(403, "Yêu cầu bị từ chối: Origin không hợp lệ.")
                return False
            return True
        referer = self.headers.get("Referer")
        if referer is not None:
            parsed = urlparse(referer)
            ref_origin = f"{parsed.scheme}://{parsed.netloc}".lower()
            if ref_origin not in self.server.allowed_origins:
                self._send_error_html(403, "Yêu cầu bị từ chối: Referer không hợp lệ.")
                return False
        return True

    def _doc_form_post(self) -> dict[str, str] | None:
        cl_raw = self.headers.get("Content-Length")
        if cl_raw is None:
            length = 0
        else:
            try:
                length = int(cl_raw)
            except ValueError:
                self._body_read = True
                self._send_error_html(400, "Content-Length không hợp lệ.")
                return None
        if length < 0 or length > MAX_BODY_BYTES:
            self._body_read = True
            self._send_error_html(413, "Dữ liệu gửi lên vượt giới hạn cho phép.")
            return None
        self._body_read = True
        raw_bytes = self.rfile.read(length) if length > 0 else b""
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            self._send_error_html(400, "Mã hoá dữ liệu không hợp lệ (cần UTF-8).")
            return None
        return _flatten_form(parse_qs(text, keep_blank_values=True))

    def _kiem_tra_csrf(self, form: dict[str, str]) -> bool:
        token = form.get("csrf_token") or self.headers.get("X-CSRF-Token") or ""
        if not token or not secrets.compare_digest(token, self.server.csrf_token):
            self._send_error_html(403, "Yêu cầu bị từ chối: thiếu hoặc sai mã chống CSRF.")
            return False
        return True

    def _render(
        self,
        *,
        status: int = 200,
        title: str,
        active_nav: str,
        body_html: str,
        prov,
        msg_ok: str | None = None,
        msg_err: str | None = None,
        msg_warn: str | None = None,
    ) -> None:
        env_p = os.environ.get("ZSTOCK_PROVIDER", "fake").lower()
        page = web_ui.render_page(
            title=title,
            active_nav=active_nav,
            body_html=body_html,
            nguon_mac_dinh=prov.nguon,
            la_fake=theo_doi._la_du_lieu_gia(prov),
            provider_env=env_p,
            msg_ok=msg_ok,
            msg_err=msg_err,
            msg_warn=msg_warn,
        )
        self._send_html(status, page)

    def do_GET(self) -> None:  # noqa: N802
        self._body_read = True
        if not self._kiem_tra_host():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        qs = _flatten_form(parse_qs(parsed.query))
        msg_ok = qs.get("ok") or None
        msg_warn = qs.get("warn") or None
        prov = get_provider()

        if path == "/":
            data = _tai_du_lieu_danh_muc(prov)
            data["cho_gui"] = notify.dem_cho_gui()
            self._render(
                title="Danh mục nắm giữ",
                active_nav="danh_muc",
                body_html=web_ui.render_danh_muc(data),
                prov=prov,
                msg_ok=msg_ok,
                msg_warn=msg_warn,
            )
            return

        if path == "/vong-doi":
            data = _tai_du_lieu_vong_doi(prov)
            self._render(
                title="Danh mục theo vòng đời",
                active_nav="vong_doi",
                body_html=web_ui.render_vong_doi(data),
                prov=prov,
                msg_ok=msg_ok,
                msg_warn=msg_warn,
            )
            return

        if path == "/chia-co-phieu":
            with db.connect() as conn:
                data = chia_co_phieu.du_lieu_web(conn)
            data["co_tra"] = callable(getattr(prov, "su_kien_chia", None))
            self._render(
                title="Chia cổ phiếu", active_nav="chia_co_phieu",
                body_html=web_ui.render_chia_co_phieu(data, self.server.csrf_token),
                prov=prov, msg_ok=msg_ok, msg_warn=msg_warn,
            )
            return

        if path == "/giao-dich":
            data = _tai_du_lieu_giao_dich()
            self._render(
                title="Giao dịch",
                active_nav="giao_dich",
                body_html=web_ui.render_giao_dich(data, self.server.csrf_token),
                prov=prov,
                msg_ok=msg_ok,
                msg_warn=msg_warn,
            )
            return

        if path == "/giao-dich/sua":
            gd_id_raw = qs.get("id", "").strip()
            try:
                gd_id = int(gd_id_raw)
            except ValueError:
                self._send_error_html(404, f"ID giao dịch không hợp lệ: {gd_id_raw!r}")
                return
            gd = db.lay_giao_dich(gd_id)
            if gd is None:
                self._send_error_html(404, f"Không tìm thấy giao dịch #{gd_id}.")
                return
            form_init = {
                "mua_ban": gd["mua_ban"],
                "ma": gd["ma"],
                "so_luong": str(gd["so_luong"]),
                "gia": str(gd["gia"]),
                "ngay": gd["ngay"],
            }
            self._render(
                title=f"Sửa giao dịch #{gd['id']}",
                active_nav="giao_dich",
                body_html=web_ui.render_sua_giao_dich({"gd": gd, "form": form_init}, self.server.csrf_token),
                prov=prov,
                msg_ok=msg_ok,
                msg_warn=msg_warn,
            )
            return

        if path == "/giao-dich/xoa":
            gd_id_raw = qs.get("id", "").strip()
            try:
                gd_id = int(gd_id_raw)
            except ValueError:
                self._send_error_html(404, f"ID giao dịch không hợp lệ: {gd_id_raw!r}")
                return
            gd = db.lay_giao_dich(gd_id)
            if gd is None:
                self._send_error_html(404, f"Không tìm thấy giao dịch #{gd_id}.")
                return
            self._render(
                title=f"Xác nhận xoá giao dịch #{gd['id']}",
                active_nav="giao_dich",
                body_html=web_ui.render_xac_nhan_xoa_giao_dich(gd, self.server.csrf_token),
                prov=prov,
                msg_ok=msg_ok,
                msg_warn=msg_warn,
            )
            return

        if path == "/theo-doi":
            data = _tai_du_lieu_theo_doi(prov)
            self._render(
                title="Danh sách theo dõi",
                active_nav="theo_doi",
                body_html=web_ui.render_theo_doi(data, self.server.csrf_token),
                prov=prov,
                msg_ok=msg_ok,
                msg_warn=msg_warn,
            )
            return

        if path == "/canh-bao":
            data = _tai_du_lieu_canh_bao()
            self._render(
                title="Cảnh báo giá",
                active_nav="canh_bao",
                body_html=web_ui.render_canh_bao(data, self.server.csrf_token),
                prov=prov,
                msg_ok=msg_ok,
                msg_warn=msg_warn,
            )
            return

        if path == "/chien-luoc":
            data = _tai_du_lieu_chien_luoc()
            self._render(
                title="Cấu hình chiến lược",
                active_nav="chien_luoc",
                body_html=web_ui.render_chien_luoc(data, self.server.csrf_token),
                prov=prov,
                msg_ok=msg_ok,
                msg_warn=msg_warn,
            )
            return

        if path == "/thong-bao":
            data = {
                "tran_gio": notify.thong_ke_tran_gio(),
                "nhat_ky": notify.doc_nhat_ky(50),
                "lich_chay": self.server.doc_lich_chay_fn(),
            }
            self._render(
                title="Thông báo & Lịch chạy",
                active_nav="thong_bao",
                body_html=web_ui.render_thong_bao(data),
                prov=prov,
                msg_ok=msg_ok,
                msg_warn=msg_warn,
            )
            return

        if path == "/nguon-du-lieu":
            data = {
                "state": theo_doi.doc_trang_thai(),
                "nguon_cau_hinh": prov.nguon,
                "provider_env": os.environ.get("ZSTOCK_PROVIDER", "fake").lower(),
                "la_fake": theo_doi._la_du_lieu_gia(prov),
                "nguong_loi": theo_doi.NGUONG_LOI_LIEN_TIEP,
                "discord_da_cau_hinh": bool(notify._doc_discord_webhook()),
                "db_path": str(config.db_path()),
                "state_path": str(theo_doi.state_path()),
            }
            self._render(
                title="Tình trạng nguồn dữ liệu",
                active_nav="nguon_du_lieu",
                body_html=web_ui.render_nguon_du_lieu(data),
                prov=prov,
                msg_ok=msg_ok,
                msg_warn=msg_warn,
            )
            return

        self._send_error_html(404, f"Không tìm thấy trang: {path}")

    def do_POST(self) -> None:  # noqa: N802
        self._body_read = False
        if not self._kiem_tra_host():
            return
        if not self._kiem_tra_origin():
            return
        form = self._doc_form_post()
        if form is None:
            return
        if not self._kiem_tra_csrf(form):
            return

        path = urlparse(self.path).path
        prov = get_provider()

        if path == "/chia-co-phieu":
            thao_tac = form.get("thao_tac")
            if thao_tac == "kiem_tra":
                if not callable(getattr(prov, "su_kien_chia", None)):
                    self._send_error_html(400, "Nguồn hiện tại không hỗ trợ tra chia cổ phiếu.")
                    return
                ds = chia_co_phieu.kiem_tra(prov)
                with db.connect() as conn:
                    lich = chia_co_phieu.nhat_ky(conn)
                loi = [ma for ma in ds if lich[ma]["loi"]]
                if loi:
                    self._redirect(path, msg_warn=f"Lỗi tra cứu ở một hoặc cả hai nguồn cho {', '.join(loi)}.")
                else:
                    self._redirect(path, msg_ok=f"Đã kiểm tra {len(ds)} mã đang giữ.")
                return
            try:
                id_dot = _parse_int_field(form, "id", "Mã đợt chia")
                doi = chia_co_phieu.quyet_dinh(id_dot, thao_tac, form.get("nguon", ""),
                                               phien_ban=form.get("phien_ban"))
            except ValueError as e:
                self._send_error_html(400, str(e))
                return
            self._redirect(path, msg_ok="Đã cập nhật đợt chia." if doi else "Đợt chia đã được xử lý.")
            return

        if path == "/giao-dich":
            try:
                mua_ban = form.get("mua_ban", "").strip()
                ma = form.get("ma", "").strip()
                so_luong = _parse_int_field(form, "so_luong", "Số lượng")
                gia = _parse_float_field(form, "gia", "Giá khớp")
                ngay = form.get("ngay", "").strip() or None
                kq = danh_muc.ghi_giao_dich(ma, mua_ban, so_luong, gia, ngay)
                nhan = "mua" if kq["mua_ban"] == "mua" else "bán"
                self._redirect(
                    "/giao-dich",
                    msg_ok=f"Đã ghi giao dịch {nhan} {kq['so_luong']:,} {kq['ma']} giá {kq['gia']:,.0f} ngày {kq['ngay']}.",
                )
            except ValueError as e:
                data = _tai_du_lieu_giao_dich(form)
                self._render(
                    status=400,
                    title="Giao dịch",
                    active_nav="giao_dich",
                    body_html=web_ui.render_giao_dich(data, self.server.csrf_token),
                    prov=prov,
                    msg_err=str(e),
                )
            return

        if path == "/giao-dich/sua":
            gd_id = None
            try:
                gd_id = _parse_int_field(form, "id", "ID giao dịch")
                mua_ban = form.get("mua_ban", "").strip()
                ma = form.get("ma", "").strip()
                so_luong = _parse_int_field(form, "so_luong", "Số lượng")
                gia = _parse_float_field(form, "gia", "Giá khớp")
                ngay = form.get("ngay", "").strip()
                kq = db.sua_giao_dich(gd_id, ma, mua_ban, so_luong, gia, ngay)
                ten_bk = Path(kq["ban_sao_luu"]).name
                nhan = "mua" if kq["mua_ban"] == "mua" else "bán"
                self._redirect(
                    "/giao-dich",
                    msg_ok=(
                        f"Đã sửa giao dịch #{kq['id']} ({nhan} {kq['so_luong']:,} {kq['ma']} "
                        f"giá {kq['gia']:,.0f} ngày {kq['ngay']}). Bản sao lưu: {ten_bk}."
                    ),
                )
            except ValueError as e:
                gd_cur = db.lay_giao_dich(gd_id) if gd_id is not None else None
                if gd_cur is None:
                    self._send_error_html(404, str(e))
                    return
                self._render(
                    status=400,
                    title=f"Sửa giao dịch #{gd_cur['id']}",
                    active_nav="giao_dich",
                    body_html=web_ui.render_sua_giao_dich({"gd": gd_cur, "form": form}, self.server.csrf_token),
                    prov=prov,
                    msg_err=str(e),
                )
            return

        if path == "/giao-dich/xoa":
            gd_id = None
            try:
                gd_id = _parse_int_field(form, "id", "ID giao dịch")
                kq = db.xoa_giao_dich(gd_id)
                dx = kq["da_xoa"]
                ten_bk = Path(kq["ban_sao_luu"]).name
                nhan = "mua" if dx["mua_ban"] == "mua" else "bán"
                self._redirect(
                    "/giao-dich",
                    msg_ok=(
                        f"Đã xoá giao dịch #{dx['id']} ({nhan} {dx['so_luong']:,} {dx['ma']} "
                        f"giá {dx['gia']:,.0f} ngày {dx['ngay']}). Bản sao lưu: {ten_bk}."
                    ),
                )
            except ValueError as e:
                gd_cur = db.lay_giao_dich(gd_id) if gd_id is not None else None
                if gd_cur is None:
                    self._send_error_html(404, str(e))
                    return
                self._render(
                    status=400,
                    title=f"Xác nhận xoá giao dịch #{gd_cur['id']}",
                    active_nav="giao_dich",
                    body_html=web_ui.render_xac_nhan_xoa_giao_dich(gd_cur, self.server.csrf_token),
                    prov=prov,
                    msg_err=str(e),
                )
            return

        if path == "/theo-doi/them":
            try:
                kq = danh_muc.them_theo_doi(form.get("ma", ""), form.get("ghi_chu", ""))
                self._redirect(
                    "/theo-doi",
                    msg_ok=f"Đã thêm {kq['ma']} vào danh sách theo dõi (nguồn kiểm tra: {kq['nguon']}).",
                )
            except ValueError as e:
                data = _tai_du_lieu_theo_doi(prov, form)
                self._render(
                    status=400,
                    title="Danh sách theo dõi",
                    active_nav="theo_doi",
                    body_html=web_ui.render_theo_doi(data, self.server.csrf_token),
                    prov=prov,
                    msg_err=str(e),
                )
            return

        if path == "/theo-doi/xoa":
            try:
                kq = danh_muc.xoa_theo_doi(form.get("ma", ""))
                self._redirect("/theo-doi", msg_ok=f"Đã xoá {kq['da_xoa']} khỏi danh sách theo dõi.")
            except ValueError as e:
                data = _tai_du_lieu_theo_doi(prov)
                self._render(
                    status=400,
                    title="Danh sách theo dõi",
                    active_nav="theo_doi",
                    body_html=web_ui.render_theo_doi(data, self.server.csrf_token),
                    prov=prov,
                    msg_err=str(e),
                )
            return

        if path == "/canh-bao/them":
            try:
                ma = form.get("ma", "")
                huong = form.get("huong", "").strip()
                gia = _parse_float_field(form, "gia", "Giá ngưỡng")
                kq = danh_muc.dat_canh_bao(ma, huong, gia)
                self._redirect(
                    "/canh-bao",
                    msg_ok=f"Đã thêm cảnh báo #{kq['id']} cho {kq['ma']} ({kq['huong']} {kq['gia']:,.0f}).",
                )
            except ValueError as e:
                data = _tai_du_lieu_canh_bao(form)
                self._render(
                    status=400,
                    title="Cảnh báo giá",
                    active_nav="canh_bao",
                    body_html=web_ui.render_canh_bao(data, self.server.csrf_token),
                    prov=prov,
                    msg_err=str(e),
                )
            return

        if path == "/canh-bao/xoa":
            try:
                cb_id = _parse_int_field(form, "id", "ID cảnh báo")
                kq = danh_muc.xoa_canh_bao(cb_id)
                self._redirect("/canh-bao", msg_ok=f"Đã xoá cảnh báo #{kq['da_xoa']}.")
            except ValueError as e:
                data = _tai_du_lieu_canh_bao()
                self._render(
                    status=400,
                    title="Cảnh báo giá",
                    active_nav="canh_bao",
                    body_html=web_ui.render_canh_bao(data, self.server.csrf_token),
                    prov=prov,
                    msg_err=str(e),
                )
            return

        if path == "/chien-luoc/bat-tat":
            bat = form.get("bat", "") == "1"
            _cap_nhat_bat_tat_vong_doi(bat)
            if bat:
                if vong_doi.doc_cau_hinh_chien_luoc() is None:
                    self._redirect(
                        "/chien-luoc",
                        msg_warn="Đã BẬT quy tắc chien_luoc_vong_doi, nhưng chien_luoc.json chưa hợp lệ nên chưa chạy.",
                    )
                else:
                    self._redirect("/chien-luoc", msg_ok="Đã BẬT quy tắc chien_luoc_vong_doi.")
            else:
                self._redirect("/chien-luoc", msg_ok="Đã TẮT quy tắc chien_luoc_vong_doi.")
            return

        if path == "/chien-luoc/luu":
            try:
                hop_le, thong_diep = _luu_cau_hinh_chien_luoc(form)
                if hop_le:
                    self._redirect("/chien-luoc", msg_ok=thong_diep)
                else:
                    self._redirect("/chien-luoc", msg_warn=thong_diep)
            except ValueError as e:
                data = _tai_du_lieu_chien_luoc(form)
                self._render(
                    status=400,
                    title="Cấu hình chiến lược",
                    active_nav="chien_luoc",
                    body_html=web_ui.render_chien_luoc(data, self.server.csrf_token),
                    prov=prov,
                    msg_err=str(e),
                )
            return

        self._send_error_html(404, f"Không tìm thấy đường dẫn ghi: {path}")

    def _method_not_allowed(self) -> None:
        if not self._kiem_tra_host():
            return
        self._send_error_html(405, "Phương thức HTTP không được hỗ trợ.")

    do_PUT = _method_not_allowed  # noqa: N815
    do_DELETE = _method_not_allowed  # noqa: N815
    do_PATCH = _method_not_allowed  # noqa: N815


def tao_server(
    port: int = DEFAULT_PORT,
    host: str = DEFAULT_HOST,
    csrf_token: str | None = None,
    doc_lich_chay_fn: Callable[[], list[dict[str, str]]] | None = None,
) -> ZStockWebServer:
    """Tạo server HTTP local chỉ lắng nghe trên loopback 127.0.0.1."""
    if host != DEFAULT_HOST:
        raise ValueError("Chỉ cho phép lắng nghe trên 127.0.0.1 (loopback).")
    if not (0 <= int(port) <= 65535):
        raise ValueError(f"Cổng không hợp lệ: {port}")
    token = csrf_token or secrets.token_urlsafe(32)
    return ZStockWebServer(
        (DEFAULT_HOST, int(port)),
        _Handler,
        csrf_token=token,
        doc_lich_chay_fn=doc_lich_chay_fn or doc_trang_thai_lich_chay,
    )


def main(argv: list[str] | None = None) -> int:
    notify.bat_in_an_toan()
    env_port = os.environ.get("ZSTOCK_WEB_PORT", "").strip()
    mac_dinh = DEFAULT_PORT
    if env_port:
        try:
            mac_dinh = int(env_port)
        except ValueError:
            notify._in_an_toan(f"ZSTOCK_WEB_PORT không hợp lệ ({env_port!r}), dùng mặc định {DEFAULT_PORT}.")

    ap = notify._SafeArgumentParser(
        description="Web local cho Z Stock (chỉ nghe 127.0.0.1, không mở ra mạng ngoài)"
    )
    ap.add_argument(
        "--port",
        type=int,
        default=mac_dinh,
        help=f"cổng lắng nghe trên 127.0.0.1 (mặc định {DEFAULT_PORT}, hoặc ZSTOCK_WEB_PORT)",
    )
    args = ap.parse_args(argv)

    try:
        server = tao_server(port=args.port, host=DEFAULT_HOST)
    except OSError as e:
        notify._in_an_toan(
            f"Không mở được cổng {args.port} trên 127.0.0.1 (có thể cổng đang bận): {e}. "
            "Thử chạy lại với --port <cổng khác>."
        )
        return 1
    except ValueError as e:
        notify._in_an_toan(str(e))
        return 1

    prov = get_provider()
    env_p = os.environ.get("ZSTOCK_PROVIDER", "fake").lower()
    url = f"http://127.0.0.1:{server.bound_port}"
    notify._in_an_toan(f"Z Stock web local đang chạy tại: {url}")
    notify._in_an_toan(f"Nguồn dữ liệu: {prov.nguon} (ZSTOCK_PROVIDER={env_p})")
    if theo_doi._la_du_lieu_gia(prov):
        notify._in_an_toan("CẢNH BÁO: đang dùng dữ liệu GIẢ. Đặt ZSTOCK_PROVIDER=ssi để xem giá thật.")
    notify._in_an_toan(f"DB: {config.db_path()}")
    notify._in_an_toan("Nhấn Ctrl+C để dừng.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        notify._in_an_toan("Đã dừng Z Stock web local.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
