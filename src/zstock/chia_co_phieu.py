"""Đối chiếu đợt chia với vòng nắm giữ. Chỉ web được xác nhận, không ghi giao dịch."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal

from . import db, vong_doi
from .config import chien_luoc_config_path

LOAI = {"co_tuc": "Cổ tức bằng cổ phiếu", "thuong": "Cổ phiếu thưởng"}
NGUON = {"vietcap": "Vietcap", "vndirect": "VNDirect"}


def phan_tram(ty_le):
    return format((Decimal(ty_le) * 100).normalize(), "f") + "%"


def _luu(conn, ma, ds, ts, tu, den, loi):
    """Ghép lại theo loại và ngày, kể cả ngày của nguồn không được chọn."""
    cu = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM chia_co_phieu WHERE ma=?", (ma,))}
    for r in cu.values():
        r["du_lieu"] = json.loads(r["du_lieu"])

    def ngay(d):
        return {date.fromisoformat(d["ngay"])} | {
            date.fromisoformat(d[k]["ngay"]) for k in NGUON if d[k]
        }

    # Ghép trùng ngày trước để không nuốt mất đợt khác cùng loại trong cùng lượt.
    cap = []
    for i, d in enumerate(ds):
        for r in cu.values():
            if r["loai"] == d["loai"]:
                ngay_cu = ngay(r["du_lieu"]) | {date.fromisoformat(r["ngay"])}
                cach = min(abs((a - b).days) for a in ngay(d) for b in ngay_cu)
                cap.append((cach, r["ngay"] != d["ngay"], i, r["id"]))
    ghep = {}
    for cach, _, i, id_cu in sorted(cap):
        if cach <= 10 and i not in ghep and id_cu not in ghep.values():
            ghep[i] = id_cu

    # Khi nguồn dời xa hơn 10 ngày, chỉ nối lại nếu còn đúng một cặp thay thế
    # trong cùng khoảng tra và cùng nguồn. Không gộp hai đợt vẫn cùng xuất hiện.
    for loai in LOAI:
        con_cu = [r for r in cu.values() if r["loai"] == loai and r["id"] not in ghep.values()
                  and tu <= date.fromisoformat(r["ngay"]) <= den]
        con_moi = [i for i, d in enumerate(ds) if d["loai"] == loai and i not in ghep]
        if len(con_cu) == len(con_moi) == 1:
            r, i = con_cu[0], con_moi[0]
            if r["trang_thai"] != "cho_xac_nhan" and any(
                r["du_lieu"][k] and ds[i][k] for k in NGUON
            ):
                ghep[i] = r["id"]

    for i, d in enumerate(ds):
        r = cu.get(ghep.get(i))
        if r and loi and r["du_lieu"]["doi_chieu"] == "lech" and d["doi_chieu"] != "khop":
            # Mất một nguồn không có nghĩa là hai nguồn đã hết lệch.
            for k in NGUON:
                if not d[k]:
                    d = {**d, k: r["du_lieu"][k], "doi_chieu": "lech", "nguon_cu": k}
        if r and r["du_lieu"] == d:
            continue
        raw = json.dumps(d, ensure_ascii=False, sort_keys=True)
        if i not in ghep:
            conn.execute("""INSERT INTO chia_co_phieu(ma,loai,ngay,ty_le,du_lieu,cap_nhat_luc)
                            VALUES (?,?,?,?,?,?)""", (ma, d["loai"], d["ngay"], d["ty_le"], raw, ts))
            continue
        if r["trang_thai"] == "cho_xac_nhan":
            conn.execute("""UPDATE chia_co_phieu SET ngay=?, ty_le=?, du_lieu=?, cap_nhat_luc=?
                            WHERE id=?""", (d["ngay"], d["ty_le"], raw, ts, r["id"]))
        else:
            canh_bao = r["canh_bao"]
            for k in NGUON:
                truoc = r["du_lieu"][k]
                if d[k] and d[k] != (truoc or {"ngay": r["ngay"], "ty_le": r["ty_le"]}):
                    canh_bao = "Nguồn đã đổi ngày hoặc tỷ lệ. Vẫn giữ quyết định trước đây."
            conn.execute("""UPDATE chia_co_phieu SET du_lieu=?, canh_bao=?, cap_nhat_luc=?
                            WHERE id=?""", (raw, canh_bao, ts, r["id"]))

    if not loi:
        for id_cu in cu.keys() - set(ghep.values()):
            r = cu[id_cu]
            if r["trang_thai"] == "cho_xac_nhan" and tu <= date.fromisoformat(r["ngay"]) <= den:
                conn.execute("DELETE FROM chia_co_phieu WHERE id=?", (id_cu,))


def nhat_ky(conn):
    return {r["ma"]: dict(r) for r in conn.execute("SELECT * FROM tra_chia_co_phieu")}


def kiem_tra(prov, now=None, *, tu_dong=False):
    """Web tra ngay mọi mã đang giữ. Bộ canh giá tra tối đa 3 mã đến hạn."""
    if not callable(getattr(prov, "su_kien_chia", None)):
        return []
    now = now or datetime.now()
    ts = now.isoformat(timespec="seconds")
    den = now.date() + timedelta(days=100)
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM giao_dich ORDER BY ngay").fetchall()
        pos = db.replay(rows, db.da_ap_dung(conn))
        lich = nhat_ky(conn)
    dau = {}
    for r in rows:
        if pos[r["ma"]]["so_luong"] > 0:
            dau.setdefault(r["ma"], r["ngay"])
    ds = sorted(dau, key=lambda ma: (lich.get(ma, {}).get("tra_luc", ""), ma))
    if tu_dong:
        ds = [ma for ma in ds if ma not in lich or dau[ma] < lich[ma]["tu"]
              or now - datetime.fromisoformat(lich[ma]["tra_luc"]) >= timedelta(hours=6)][:3]
    for ma in ds:
        tu = date.fromisoformat(dau[ma])
        try:
            kq = prov.su_kien_chia(ma, tu, den)
            cac_dot, loi = kq["su_kien"], kq["loi"]
        except Exception as e:
            cac_dot, loi = None, str(e) or "Lỗi tra cứu chia cổ phiếu."
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if cac_dot is not None:
                try:
                    _luu(conn, ma, cac_dot, ts, tu, den, loi)
                except (KeyError, ValueError, TypeError, sqlite3.IntegrityError):
                    # Không giữ một phần kết quả hoặc làm gián đoạn lượt canh giá.
                    conn.rollback()
                    cac_dot, loi = None, "Dữ liệu chia cổ phiếu sai cấu trúc hoặc trùng ngày."
            conn.execute("""
                INSERT INTO tra_chia_co_phieu(ma,tu,den,tra_luc,thanh_cong,loi,thanh_cong_luc)
                VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(ma) DO UPDATE SET tu=excluded.tu, den=excluded.den,
                  tra_luc=excluded.tra_luc, thanh_cong=excluded.thanh_cong, loi=excluded.loi,
                  thanh_cong_luc=coalesce(excluded.thanh_cong_luc,thanh_cong_luc)
            """, (ma, tu.isoformat(), den.isoformat(), ts, cac_dot is not None, loi,
                  ts if cac_dot is not None else None))
    return ds


def cho_xac_nhan(conn, hom_nay=None, tat_ca=None):
    """LIFO giữ phần đầu đến khi đóng vòng. Mua ngày GDKHQ không được hưởng."""
    hom_nay = (hom_nay or date.today()).isoformat()
    rows = conn.execute("SELECT * FROM chia_co_phieu WHERE trang_thai='cho_xac_nhan'").fetchall()
    if not rows:
        return []
    if tat_ca is None:
        gd = conn.execute("SELECT * FROM giao_dich").fetchall()
        tat_ca = vong_doi.suy_ra_vong_doi(gd, db.da_ap_dung(conn))
    ds = []
    for r in rows:
        lots = tat_ca.get(r["ma"], {}).get("lots")
        if not lots:
            continue
        d = json.loads(r["du_lieu"])
        hop_le = [k for k in NGUON if d[k] and lots[0]["ngay"] < d[k]["ngay"] <= hom_nay]
        if hop_le:
            ds.append({**dict(r), **d, "hop_le": hop_le})
    return ds


def tom_tat_cho(conn):
    return [{k: d[k] for k in ("ma", "loai", "ngay", "ty_le", "doi_chieu", *NGUON)}
            for d in cho_xac_nhan(conn)]


def _xet_dot(r, d, rows, chia, hom_nay):
    """Web xét từng ngày GDKHQ trong lịch sử, độc lập với vòng đang giữ."""
    def xem_truoc(so):
        ma, ngay = r["ma"], so["ngay"]
        gd = [g for g in rows if g["ma"] == ma and g["ngay"] < ngay]
        dot = [d for d in chia if d["ma"] == ma and d["ngay"] <= ngay and d["id"] != r["id"]]
        truoc = db.replay(gd, dot).get(ma)
        if not truoc or not truoc["so_luong"]:
            return None
        sau = db.replay(gd, dot + [dict(ma=ma, ngay=ngay, ty_le=so["ty_le"])])[ma]
        return [(p["so_luong"], p["von"] / p["so_luong"]) for p in (truoc, sau)]

    nguon = {k: d[k] for k in NGUON if d[k]}
    cho = r["trang_thai"] == "cho_xac_nhan"
    lech = d["doi_chieu"] == "lech"
    lua_chon = nguon if cho and lech else {"": r}
    so_lieu = {k: xem_truoc(so) for k, so in lua_chon.items()}
    hop_le = [k for k, so in nguon.items()
              if cho and so["ngay"] <= hom_nay and so_lieu[k if lech else ""]]
    return {**dict(r), "nguon": nguon, "lech": lech, "hop_le": hop_le,
            "nguon_cu": d.get("nguon_cu"), "xem_truoc": so_lieu}


def du_lieu_web(conn):
    rows = conn.execute("SELECT * FROM giao_dich").fetchall()
    chia = db.da_ap_dung(conn)
    hom_nay = date.today().isoformat()
    ds = []
    for r in conn.execute("SELECT * FROM chia_co_phieu ORDER BY ngay DESC, ma"):
        dot = _xet_dot(r, json.loads(r["du_lieu"]), rows, chia, hom_nay)
        if (r["trang_thai"] != "cho_xac_nhan" or dot["hop_le"]
                or any(so["ngay"] > hom_nay for so in dot["nguon"].values())):
            ds.append(dot)
    ds.sort(key=lambda d: not d["hop_le"])
    return {"cac_dot": ds, "lich": nhat_ky(conn)}


def quyet_dinh(id_dot, thao_tac, nguon="", *, phien_ban=None):
    """Đọc lại sau khi khoá ghi để hai lần bấm không thể cộng hai lần."""
    if thao_tac not in ("ap_dung", "bo_qua", "hoan_tac"):
        raise ValueError("Thao tác không hợp lệ.")
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        r = conn.execute("SELECT * FROM chia_co_phieu WHERE id=?", (id_dot,)).fetchone()
        if not r:
            raise ValueError("Không tìm thấy đợt chia.")
        cho = r["trang_thai"] == "cho_xac_nhan"
        if cho and thao_tac == "hoan_tac":
            return False
        if not cho and thao_tac != "hoan_tac":
            return False
        if phien_ban is not None and phien_ban != r["cap_nhat_luc"]:
            raise ValueError("Đợt chia đã thay đổi. Vui lòng tải lại trang và kiểm tra.")
        d = json.loads(r["du_lieu"])
        so = d
        rows = conn.execute("SELECT * FROM giao_dich").fetchall()
        chia = db.da_ap_dung(conn)
        if cho:
            dot = _xet_dot(r, d, rows, chia, date.today().isoformat())
            if not dot["hop_le"]:
                raise ValueError("Đợt chia chưa đến ngày hoặc không giữ cổ phiếu trước ngày GDKHQ.")
            if thao_tac == "ap_dung" and d["doi_chieu"] == "lech":
                if nguon not in dot["hop_le"]:
                    raise ValueError("Cần chọn nguồn có ngày GDKHQ hợp lệ để áp dụng.")
                so = d[nguon]
        trang_thai = {"ap_dung": "da_ap_dung", "bo_qua": "bo_qua", "hoan_tac": "cho_xac_nhan"}[thao_tac]
        now = datetime.now()
        ts = now.isoformat()
        doi_vi_the = thao_tac == "ap_dung" or r["trang_thai"] == "da_ap_dung"
        if doi_vi_the:
            sau = [x for x in chia if x["id"] != id_dot]
            if thao_tac == "ap_dung":
                sau.append(dict(ma=r["ma"], ngay=so["ngay"], ty_le=so["ty_le"]))
            try:
                db.replay(rows, sau)
            except ValueError as e:
                ten = "áp dụng" if thao_tac == "ap_dung" else "hoàn tác"
                raise ValueError(f"Không thể {ten} vì sẽ bán quá số đang giữ. {e}") from e
        if thao_tac != "bo_qua":
            db.sao_luu_db()
        conn.execute("""UPDATE chia_co_phieu SET trang_thai=?, ngay=?, ty_le=?, quyet_dinh_luc=?,
                        cap_nhat_luc=?, canh_bao='' WHERE id=?""",
                     (trang_thai, so["ngay"], so["ty_le"], ts if cho else None, ts, id_dot))
        if doi_vi_the:
            cfg = vong_doi.doc_cau_hinh_chien_luoc() if chien_luoc_config_path().exists() else None
            vong_doi.dong_bo_vong_doi(conn, cfg, now, {r["ma"]})
            vong_doi.reset_tin_hieu_vong_doi(conn, r["ma"], now)
        return True
