from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from datetime import date, datetime
from fractions import Fraction
from pathlib import Path

from .config import backup_dir, chien_luoc_config_path, db_path

MAX_BACKUPS = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS giao_dich (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ma TEXT NOT NULL,
  mua_ban TEXT NOT NULL CHECK (mua_ban IN ('mua','ban')),
  so_luong INTEGER NOT NULL CHECK (so_luong > 0), gia REAL NOT NULL CHECK (gia > 0),
  ngay TEXT NOT NULL, tao_luc TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS canh_bao (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ma TEXT NOT NULL,
  huong TEXT NOT NULL CHECK (huong IN ('tren','duoi')), gia REAL NOT NULL CHECK (gia > 0),
  dang_bat INTEGER NOT NULL DEFAULT 1, da_bao INTEGER NOT NULL DEFAULT 0,
  tao_luc TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS theo_doi (
  ma TEXT PRIMARY KEY,
  ngay_them TEXT NOT NULL DEFAULT (date('now','localtime')),
  ghi_chu TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS trang_thai_quy_tac (
  ma TEXT NOT NULL,
  loai_tin_hieu TEXT NOT NULL,
  dang_bat INTEGER NOT NULL DEFAULT 0,
  cap_nhat_luc TEXT NOT NULL,
  PRIMARY KEY (ma, loai_tin_hieu));
CREATE TABLE IF NOT EXISTS vong_doi (
  ma TEXT PRIMARY KEY,
  buoc TEXT NOT NULL,
  so_phan INTEGER NOT NULL DEFAULT 0,
  so_lan_mua_them INTEGER NOT NULL DEFAULT 0,
  so_luong INTEGER NOT NULL DEFAULT 0,
  gv_bq REAL NOT NULL DEFAULT 0,
  von_da_dung REAL NOT NULL DEFAULT 0,
  moc_chot REAL,
  moc_mua_them REAL,
  moc_hoa_von REAL,
  tin_hieu_cuoi TEXT,
  cap_nhat_luc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chia_co_phieu (
  id INTEGER PRIMARY KEY, ma TEXT NOT NULL, loai TEXT NOT NULL,
  ngay TEXT NOT NULL, ty_le TEXT NOT NULL, du_lieu TEXT NOT NULL,
  trang_thai TEXT NOT NULL DEFAULT 'cho_xac_nhan'
    CHECK (trang_thai IN ('cho_xac_nhan','da_ap_dung','bo_qua')),
  da_bao INTEGER NOT NULL DEFAULT 0, canh_bao TEXT NOT NULL DEFAULT '',
  quyet_dinh_luc TEXT, cap_nhat_luc TEXT NOT NULL,
  UNIQUE (ma, loai, ngay));
CREATE TABLE IF NOT EXISTS tra_chia_co_phieu (
  ma TEXT PRIMARY KEY, tu TEXT NOT NULL, den TEXT NOT NULL,
  tra_luc TEXT NOT NULL, thanh_cong INTEGER NOT NULL, loi TEXT NOT NULL,
  thanh_cong_luc TEXT);
"""


def migrate(conn: sqlite3.Connection) -> None:
    """Migration an toàn cho DB đã có: tạo các bảng mới nếu thiếu."""
    conn.executescript(SCHEMA)


class _Conn(sqlite3.Connection):
    """`with connect() as c:` commit (hoặc rollback) rồi ĐÓNG kết nối."""

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def connect(path=None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or db_path()), factory=_Conn)
    conn.row_factory = sqlite3.Row
    migrate(conn)
    return conn


def da_ap_dung(conn):
    return conn.execute(
        "SELECT id, ma, ngay, ty_le FROM chia_co_phieu WHERE trang_thai='da_ap_dung'"
    ).fetchall()


def _chia_tung_phan(lots, ty_le, them, gia_von):
    """Chia phần nguyên trước, ưu tiên phần dư lớn nhất, nếu bằng nhau ưu tiên phần cũ."""
    chia = [divmod(l["so_luong"] * ty_le, 1) for l in lots]
    du = them - sum(n for n, _ in chia)
    uu_tien = set(sorted(range(len(lots)), key=lambda i: chia[i][1], reverse=True)[:du])
    for i, lot in enumerate(lots):
        cu = lot["so_luong"]
        lot["so_luong"] += chia[i][0] + (i in uu_tien)
        lot["gia_mua"] *= cu / lot["so_luong"]
        lot["von"] = gia_von * lot["so_luong"]


def theo_thu_tu(rows, chia, vi_the):
    """Chỉ trả giao dịch thật. Điều chỉnh số đang giữ trước giao dịch đầu ngày GDKHQ."""
    tong = defaultdict(Fraction)
    for d in chia:
        tong[d["ngay"], d["ma"]] += Fraction(str(d["ty_le"]))
    cac_dot = sorted(tong, reverse=True)

    def ap_dung_den(ngay):
        while cac_dot and (ngay is None or cac_dot[-1][0] <= ngay):
            key = cac_dot.pop()
            p = vi_the.get(key[1])
            if p and p["so_luong"]:
                them = int(p["so_luong"] * tong[key])
                p["so_luong"] += them
                if them and "lots" in p:
                    _chia_tung_phan(p["lots"], tong[key], them, p["von"] / p["so_luong"])

    for r in sorted(rows, key=lambda r: (r["ngay"], r["id"])):
        ap_dung_den(r["ngay"])
        yield r
    ap_dung_den(None)


def replay(rows, chia=()) -> dict[str, dict]:
    """Phát lại giao dịch theo thứ tự ngày: giá vốn bình quân gia quyền, lãi lỗ đã chốt.

    Bỏ qua phí và thuế. Ném ValueError nếu bán quá số đang giữ.
    """
    pos = defaultdict(lambda: {"so_luong": 0, "von": 0.0, "da_chot": 0.0})
    for r in theo_thu_tu(rows, chia, pos):
        p = pos[r["ma"]]
        if r["mua_ban"] == "mua":
            p["so_luong"] += r["so_luong"]
            p["von"] += r["so_luong"] * r["gia"]
        else:
            if r["so_luong"] > p["so_luong"]:
                id_part = f" (giao dịch #{r['id']})" if r["id"] < 10**11 else ""
                raise ValueError(
                    f"Bán {r['so_luong']} {r['ma']}{id_part} nhưng chỉ đang giữ {p['so_luong']} tại {r['ngay']}"
                )
            tb = p["von"] / p["so_luong"]
            p["da_chot"] += (r["gia"] - tb) * r["so_luong"]
            p["von"] -= tb * r["so_luong"]
            p["so_luong"] -= r["so_luong"]
    return dict(pos)


def sao_luu_db(path=None, giu_toi_da: int = MAX_BACKUPS) -> Path:
    """Sao lưu file SQLite vào `data_dir()/backups` và giữ tối đa `giu_toi_da` bản gần nhất."""
    src_path = Path(path or db_path())
    bdir = backup_dir()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dst_path = bdir / f"{src_path.stem}_{ts}.db"
    idx = 1
    while dst_path.exists():
        dst_path = bdir / f"{src_path.stem}_{ts}_{idx}.db"
        idx += 1

    src_conn = sqlite3.connect(str(src_path))
    dst_conn = sqlite3.connect(str(dst_path))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    if giu_toi_da > 0:
        ban_cu = sorted(
            bdir.glob(f"{src_path.stem}_*.db"),
            key=lambda p: p.name,
            reverse=True,
        )
        for p in ban_cu[giu_toi_da:]:
            try:
                p.unlink()
            except OSError:
                pass
    return dst_path


def lay_giao_dich(gd_id: int, path=None) -> dict | None:
    """Đọc một giao dịch theo ID, trả về None nếu không tồn tại."""
    if not isinstance(gd_id, int) or isinstance(gd_id, bool) or gd_id <= 0:
        return None
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM giao_dich WHERE id = ?", (gd_id,)).fetchone()
    return dict(row) if row is not None else None


def _kiem_tra_dau_vao_gd(
    ma: str,
    mua_ban: str,
    so_luong: int,
    gia: float,
    ngay: str,
) -> tuple[str, str, int, float, str]:
    from .data import chuan_hoa_ma

    ma_chuan = chuan_hoa_ma(ma)
    mb = str(mua_ban or "").strip()
    if mb not in ("mua", "ban"):
        raise ValueError("Loại giao dịch phải là 'mua' hoặc 'ban'.")
    if not isinstance(so_luong, int) or isinstance(so_luong, bool) or so_luong <= 0:
        raise ValueError("Số lượng phải là số nguyên dương.")
    try:
        gia_f = float(gia)
    except (TypeError, ValueError) as e:
        raise ValueError("Giá phải là số hợp lệ.") from e
    if not math.isfinite(gia_f) or gia_f <= 0:
        raise ValueError("Giá phải lớn hơn 0.")
    try:
        ngay_iso = date.fromisoformat(str(ngay or "").strip()).isoformat()
    except ValueError as e:
        raise ValueError("Ngày giao dịch không hợp lệ (cần định dạng YYYY-MM-DD).") from e
    return ma_chuan, mb, so_luong, gia_f, ngay_iso


def _dong_bo_sau_thay_doi(
    conn: sqlite3.Connection,
    ma_lien_quan: set[str],
    now: datetime,
) -> None:
    """Tính lại bảng `vong_doi` và xoá cờ chống lặp cho các mã bị ảnh hưởng (không gửi thông báo)."""
    from . import vong_doi

    cfg = vong_doi.doc_cau_hinh_chien_luoc() if chien_luoc_config_path().exists() else None
    rows = conn.execute("SELECT * FROM giao_dich").fetchall()
    tat_ca = vong_doi.suy_ra_vong_doi(rows, da_ap_dung(conn))
    for ma in sorted(ma_lien_quan):
        if ma in tat_ca:
            vong_doi.cap_nhat_bang_vong_doi(
                conn, ma, tat_ca[ma], cfg, now, giu_tin_hieu_cuoi=True
            )
        else:
            conn.execute("DELETE FROM vong_doi WHERE ma = ?", (ma,))
        conn.execute("DELETE FROM trang_thai_quy_tac WHERE ma = ?", (ma,))


def _mo_ket_noi_tx(target_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(target_path), isolation_level=None)
    conn.row_factory = sqlite3.Row
    migrate(conn)
    return conn


def sua_giao_dich(
    gd_id: int,
    ma: str,
    mua_ban: str,
    so_luong: int,
    gia: float,
    ngay: str,
    path=None,
    giu_sao_luu: int = MAX_BACKUPS,
) -> dict:
    """Sửa một giao dịch trong transaction an toàn; sao lưu DB trước khi ghi."""
    if not isinstance(gd_id, int) or isinstance(gd_id, bool) or gd_id <= 0:
        raise ValueError(f"ID giao dịch không hợp lệ: {gd_id!r}.")
    ma_moi, mb_moi, sl_moi, gia_moi, ngay_moi = _kiem_tra_dau_vao_gd(
        ma, mua_ban, so_luong, gia, ngay
    )
    target_path = Path(path or db_path())

    # Kiểm tra trước (chỉ đọc) để không tạo bản sao lưu thừa nếu giao dịch sai/xung đột.
    with connect(target_path) as rconn:
        rows = [dict(r) for r in rconn.execute("SELECT * FROM giao_dich").fetchall()]
        chia = da_ap_dung(rconn)
    cu = next((r for r in rows if r["id"] == gd_id), None)
    if cu is None:
        raise ValueError(f"Không tìm thấy giao dịch #{gd_id}.")
    sau = [
        {
            "id": gd_id,
            "ma": ma_moi,
            "mua_ban": mb_moi,
            "so_luong": sl_moi,
            "gia": gia_moi,
            "ngay": ngay_moi,
        }
        if r["id"] == gd_id
        else r
        for r in rows
    ]
    try:
        replay(sau, chia)
    except ValueError as e:
        raise ValueError(f"Không thể sửa giao dịch #{gd_id} vì gây xung đột: {e}") from e

    backup_path = sao_luu_db(target_path, giu_toi_da=giu_sao_luu)

    conn = _mo_ket_noi_tx(target_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows_tx = [dict(r) for r in conn.execute("SELECT * FROM giao_dich").fetchall()]
        cu_tx = next((r for r in rows_tx if r["id"] == gd_id), None)
        if cu_tx is None:
            raise ValueError(f"Không tìm thấy giao dịch #{gd_id}.")
        sau_tx = [
            {
                "id": gd_id,
                "ma": ma_moi,
                "mua_ban": mb_moi,
                "so_luong": sl_moi,
                "gia": gia_moi,
                "ngay": ngay_moi,
            }
            if r["id"] == gd_id
            else r
            for r in rows_tx
        ]
        try:
            replay(sau_tx, da_ap_dung(conn))
        except ValueError as e:
            raise ValueError(f"Không thể sửa giao dịch #{gd_id} vì gây xung đột: {e}") from e

        conn.execute(
            "UPDATE giao_dich SET ma = ?, mua_ban = ?, so_luong = ?, gia = ?, ngay = ? WHERE id = ?",
            (ma_moi, mb_moi, sl_moi, gia_moi, ngay_moi, gd_id),
        )
        ma_lien_quan = {cu_tx["ma"], ma_moi}
        _dong_bo_sau_thay_doi(conn, ma_lien_quan, datetime.now())
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()

    return {
        "id": gd_id,
        "ma": ma_moi,
        "ma_cu": cu_tx["ma"],
        "mua_ban": mb_moi,
        "so_luong": sl_moi,
        "gia": gia_moi,
        "ngay": ngay_moi,
        "ma_lien_quan": sorted(ma_lien_quan),
        "ban_sao_luu": str(backup_path),
    }


def xoa_giao_dich(
    gd_id: int,
    path=None,
    giu_sao_luu: int = MAX_BACKUPS,
) -> dict:
    """Xoá một giao dịch trong transaction an toàn; sao lưu DB trước khi ghi."""
    if not isinstance(gd_id, int) or isinstance(gd_id, bool) or gd_id <= 0:
        raise ValueError(f"ID giao dịch không hợp lệ: {gd_id!r}.")
    target_path = Path(path or db_path())

    # Kiểm tra trước (chỉ đọc) để không tạo bản sao lưu thừa nếu không hợp lệ/xung đột.
    with connect(target_path) as rconn:
        rows = [dict(r) for r in rconn.execute("SELECT * FROM giao_dich").fetchall()]
        chia = da_ap_dung(rconn)
    cu = next((r for r in rows if r["id"] == gd_id), None)
    if cu is None:
        raise ValueError(f"Không tìm thấy giao dịch #{gd_id}.")
    sau = [r for r in rows if r["id"] != gd_id]
    try:
        replay(sau, chia)
    except ValueError as e:
        raise ValueError(f"Không thể xoá giao dịch #{gd_id} vì gây xung đột: {e}") from e

    backup_path = sao_luu_db(target_path, giu_toi_da=giu_sao_luu)

    conn = _mo_ket_noi_tx(target_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows_tx = [dict(r) for r in conn.execute("SELECT * FROM giao_dich").fetchall()]
        cu_tx = next((r for r in rows_tx if r["id"] == gd_id), None)
        if cu_tx is None:
            raise ValueError(f"Không tìm thấy giao dịch #{gd_id}.")
        sau_tx = [r for r in rows_tx if r["id"] != gd_id]
        try:
            replay(sau_tx, da_ap_dung(conn))
        except ValueError as e:
            raise ValueError(f"Không thể xoá giao dịch #{gd_id} vì gây xung đột: {e}") from e

        conn.execute("DELETE FROM giao_dich WHERE id = ?", (gd_id,))
        ma_lien_quan = {cu_tx["ma"]}
        _dong_bo_sau_thay_doi(conn, ma_lien_quan, datetime.now())
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()

    return {
        "da_xoa": cu_tx,
        "ma_lien_quan": sorted(ma_lien_quan),
        "ban_sao_luu": str(backup_path),
    }
