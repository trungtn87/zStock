"""Sổ riêng của phiếu. Phiếu và lựa chọn chỉ được thêm, không sửa, để tránh nhìn kết quả rồi sửa lại."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from statistics import fmean, median

from .nguon import VN, thu_muc

CHON = {"mua": "Mua", "bo_qua": "Bỏ qua", "cho": "Chờ"}
MOC = (20, 60, 120)
TOI_THIEU = 30
SCHEMA = """
CREATE TABLE IF NOT EXISTS phieu (
  id INTEGER PRIMARY KEY, ngay TEXT NOT NULL, ma TEXT NOT NULL, nguon TEXT NOT NULL,
  het_han TEXT NOT NULL, tao_luc TEXT NOT NULL, noi_dung TEXT NOT NULL, UNIQUE (ngay, ma));
CREATE TABLE IF NOT EXISTS lua_chon (
  id INTEGER PRIMARY KEY, phieu_id INTEGER NOT NULL REFERENCES phieu(id),
  chon TEXT NOT NULL CHECK (chon IN ('mua','bo_qua','cho')), ly_do TEXT NOT NULL, luc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ket_qua (
  phieu_id INTEGER NOT NULL REFERENCES phieu(id), moc INTEGER NOT NULL, vao TEXT NOT NULL, ra TEXT NOT NULL,
  lai REAL NOT NULL, lai_vni REAL NOT NULL, giam_nhat REAL NOT NULL, PRIMARY KEY (phieu_id, moc));
"""


@contextmanager
def mo(tep=None):
    conn = sqlite3.connect(tep or thu_muc() / "phieu.db", timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA)
        with conn:
            yield conn
    finally:
        conn.close()


def con_hieu_luc(conn, ngay) -> set[str]:
    return {r["ma"] for r in conn.execute("SELECT ma FROM phieu WHERE ngay<=? AND het_han>=?", (ngay, ngay))}


def them_phieu(conn, p: dict, luc: datetime) -> bool:
    cur = conn.execute("INSERT OR IGNORE INTO phieu(ngay,ma,nguon,het_han,tao_luc,noi_dung) VALUES(?,?,?,?,?,?)",
                       (p["ngay"], p["ma"], p["nguon"], p["het_han"], luc.isoformat(timespec="seconds"),
                        json.dumps(p, ensure_ascii=False, allow_nan=False)))
    return cur.rowcount == 1


def khoa_luc(luc: str) -> datetime:
    """Lựa chọn mua hoặc bỏ qua bị khóa lúc 9h00 ngày làm việc kế tiếp, trước khi biết giá chấm."""
    d = datetime.fromisoformat(luc).astimezone(VN).date() + timedelta(1)
    while d.weekday() >= 5:
        d += timedelta(1)
    return datetime.combine(d, time(9), VN)


def cuoi_cung(ds):
    """Dòng cuối cùng. chon() đã bảo đảm không ghi thêm sau khi khóa."""
    return ds[-1] if ds else None


def chon(conn, phieu_id: int, lua: str, ly_do: str, luc: datetime):
    ly_do = " ".join(ly_do.split())[:300]
    p = conn.execute("SELECT * FROM phieu WHERE id=?", (phieu_id,)).fetchone()
    if not p or lua not in CHON:
        raise ValueError("Phiếu hoặc lựa chọn không hợp lệ.")
    if not ly_do:
        raise ValueError("Hãy ghi một dòng lý do để sau này xem lại.")
    if luc.astimezone(VN).date().isoformat() > p["het_han"]:
        raise ValueError("Phiếu đã hết hạn.")
    ds = conn.execute("SELECT * FROM lua_chon WHERE phieu_id=? ORDER BY id", (phieu_id,)).fetchall()
    # Đổi ý trong thời gian chưa khóa vẫn giữ mốc khóa của lựa chọn đầu tiên.
    dau = next((r for r in ds if r["chon"] != "cho"), None)
    if dau and luc >= khoa_luc(dau["luc"]):
        raise ValueError("Lựa chọn này đã khóa từ 9h00 để kết quả chấm được công bằng.")
    conn.execute("INSERT INTO lua_chon(phieu_id,chon,ly_do,luc) VALUES(?,?,?,?)",
                 (phieu_id, lua, ly_do, luc.astimezone(VN).isoformat(timespec="seconds")))


def danh_sach(conn) -> list[dict]:
    lc, kq = {}, {}
    for r in conn.execute("SELECT * FROM lua_chon ORDER BY id"):
        lc.setdefault(r["phieu_id"], []).append(dict(r))
    for r in conn.execute("SELECT * FROM ket_qua"):
        kq.setdefault(r["phieu_id"], {})[r["moc"]] = dict(r)
    return [dict(json.loads(r["noi_dung"]), id=r["id"], tao_luc=r["tao_luc"], lua_chon=lc.get(r["id"], []),
                 cuoi=cuoi_cung(lc.get(r["id"])), ket_qua=kq.get(r["id"], {}))
            for r in conn.execute("SELECT * FROM phieu ORDER BY ngay DESC, id")]


def ngay_neo(p: dict) -> str:
    """Phiên vào lệnh phải sau ngày này. Có mua hoặc bỏ qua thì tính từ lúc chọn, còn lại từ lúc tạo phiếu."""
    dau = next((r for r in p["lua_chon"] if r["chon"] != "cho"), None)
    return max(p["ngay"], datetime.fromisoformat(dau["luc"] if dau else p["tao_luc"]).astimezone(VN).date().isoformat())


def cham(nen, vni, neo: str, moc: int, hom_nay: str):
    """Vào ở giá mở cửa phiên đầu tiên mã có khớp lệnh sau ngày neo, ra ở giá đóng cửa phiên thứ `moc`. Chưa trừ phí.

    Mã nghỉ giao dịch lúc vào thì chờ tối đa 10 phiên, chỉ số cũng tính từ cùng ngày.
    Mã nghỉ lúc ra thì lấy giá đóng cửa gần nhất trong 10 phiên trước đó.
    """
    lich = [d for d in vni if neo < d["ngay"] <= hom_nay and d["mo"] and d["dong"]]
    khop = {d["date"]: d for d in nen if d["adOpen"] and d["adClose"] and d["nmVolume"]}
    i = next((i for i, d in enumerate(lich[:10]) if d["ngay"] in khop), None)
    if i is None or len(lich) < i + moc:
        return None
    doan = lich[i:i + moc]
    if not any(d["ngay"] in khop for d in doan[-10:]):
        return None
    trong = [khop[d["ngay"]] for d in doan if d["ngay"] in khop]
    g = trong[0]["adOpen"]
    return dict(vao=doan[0]["ngay"], ra=doan[-1]["ngay"], lai=trong[-1]["adClose"] / g - 1,
                lai_vni=doan[-1]["dong"] / doan[0]["mo"] - 1, giam_nhat=min(0., min(d["adClose"] for d in trong) / g - 1))


def con_thieu(conn, hom_nay: str) -> list[tuple[dict, int]]:
    """Mốc chưa chấm và đã đủ số ngày làm việc, để không tải giá khi chưa cần."""
    ra = []
    for p in danh_sach(conn):
        if not any(r["chon"] != "cho" for r in p["lua_chon"]) and hom_nay <= p["het_han"]:
            continue  # người dùng còn có thể chọn, chưa chốt ngày vào
        for m in MOC:
            if m not in p["ket_qua"] and (date.fromisoformat(hom_nay) - date.fromisoformat(ngay_neo(p))).days >= m * 7 // 5:
                ra.append((p, m))
    return ra


def ghi_ket_qua(conn, phieu_id, moc, k):
    conn.execute("INSERT OR IGNORE INTO ket_qua VALUES(?,?,?,?,?,?,?)",
                 (phieu_id, moc, k["vao"], k["ra"], k["lai"], k["lai_vni"], k["giam_nhat"]))


def nhom(p) -> str:
    return p["cuoi"]["chon"] if p["cuoi"] else "khong_chon"


def thong_ke(ds) -> list[dict]:
    ra = []
    for khoa, ten in (*CHON.items(), ("khong_chon", "Không trả lời"), ("tat_ca", "Tất cả phiếu")):
        for m in MOC:
            hon = [p["ket_qua"][m]["lai"] - p["ket_qua"][m]["lai_vni"] for p in ds
                   if m in p["ket_qua"] and khoa in ("tat_ca", nhom(p))]
            dong = dict(nhom=ten, moc=m, n=len(hon), du=len(hon) >= TOI_THIEU)
            if dong["du"]:
                dong.update(tb=fmean(hon), tv=median(hon), ty_le=fmean(x > 0 for x in hon))
            ra.append(dong)
    return ra
