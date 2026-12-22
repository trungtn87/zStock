from __future__ import annotations

import sqlite3
from collections import defaultdict

from .config import db_path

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


def replay(rows) -> dict[str, dict]:
    """Phát lại giao dịch theo thứ tự ngày: giá vốn bình quân gia quyền, lãi lỗ đã chốt.

    Bỏ qua phí và thuế. Ném ValueError nếu bán quá số đang giữ.
    """
    pos = defaultdict(lambda: {"so_luong": 0, "von": 0.0, "da_chot": 0.0})
    for r in sorted(rows, key=lambda r: (r["ngay"], r["id"])):
        p = pos[r["ma"]]
        if r["mua_ban"] == "mua":
            p["so_luong"] += r["so_luong"]
            p["von"] += r["so_luong"] * r["gia"]
        else:
            if r["so_luong"] > p["so_luong"]:
                raise ValueError(f"Bán {r['so_luong']} {r['ma']} nhưng chỉ đang giữ {p['so_luong']} tại {r['ngay']}")
            tb = p["von"] / p["so_luong"]
            p["da_chot"] += (r["gia"] - tb) * r["so_luong"]
            p["von"] -= tb * r["so_luong"]
            p["so_luong"] -= r["so_luong"]
    return dict(pos)
