"""python -m zstock.phieu.chay tao | cham | web. Không đặt lệnh, không gửi tin, không ghi vào dữ liệu của Z Stock."""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime, timedelta

from . import nguon, so, tao


def ho_so(tai, ma, ngay):
    """Dữ liệu định lượng cho cả rổ, chưa gồm tin và sự kiện."""
    den = date.fromisoformat(ngay)
    nen = nguon.gia(tai, ma, (den - timedelta(400)).isoformat(), ngay)
    pe = nguon.pe(tai, ma, (den - timedelta(175)).isoformat(), ngay)
    bc = nguon.bao_cao(ngay, ma)
    ra = {}
    for m in ma:
        g = tao.so_gia(nen[m], ngay)
        if g:
            ra[m] = dict(g, **tao.dinh_gia(pe[m], ngay), bctc=bc.get(m), phien20=[d["date"] for d in nen[m][-20:]])
    return ra


def lam_phieu(tai, chon: dict[str, str], hs, ban, luc):
    from statistics import median
    ngay, ma = ban["day"], sorted(chon)
    den = date.fromisoformat(ngay)
    bd = [h["bien_dong"] for m, h in hs.items() if h["bien_dong"] and m in ban["pool"]]
    ngoai = nguon.khoi_ngoai(tai, ma, (den - timedelta(40)).isoformat(), ngay)
    sk = nguon.su_kien(tai, ma, (den + timedelta(1)).isoformat(), (den + timedelta(45)).isoformat())
    ten = nguon.ten(tai, ma)
    ra = []
    for m, ng in chon.items():
        h = dict(hs[m])
        p20 = h.pop("phien20")
        rong = [ngoai[m][d] for d in p20 if ngoai[m].get(d) is not None]
        try:
            tin, loi_tin = nguon.tin(tai, m, luc), False
        except (OSError, ValueError):
            tin, loi_tin = [], True
        q = ban["pool"].get(m, {})
        ra.append(tao.dung(m, ngay, ng, dict(
            h, ten=ten.get(m, m), nganh=q.get("sector"), diem=q.get("score"), mau_hinh=q.get("patterns", []),
            ngoai20=sum(rong) if len(rong) >= 15 else None, su_kien=sk[m], tin=tin, loi_tin=loi_tin),
            ban["market"]["state"], median(bd) if bd else None))
    return ra


def lay_ban(luc):
    ban = nguon.ban_quet(nguon.thu_muc_quet())
    tuoi = (luc.date() - date.fromisoformat(ban["day"])).days
    if not 0 <= tuoi <= 5:
        raise ValueError(f"Bản quét gần nhất là ngày {ban['day']}, đã quá cũ để tạo phiếu.")
    return ban


def tao_ngay(tep=None, luc=None, tai=None) -> int:
    luc, tai = luc or datetime.now(nguon.VN), tai or nguon.bo_tai()
    ban = lay_ban(luc)
    with so.mo(tep) as conn:
        dang = so.con_hieu_luc(conn, ban["day"])
    hs = ho_so(tai, sorted(ban["pool"]), ban["day"])
    chon = {m: "Quét kỹ thuật" for m in ban["picks"][:tao.SO_QUET] if m in hs and m not in dang}
    # Mã đang có phiếu còn hạn thì không tạo lại, để một ý tưởng không bị chấm nhiều lần.
    cty = tao.chon_cong_ty(hs)[:tao.SO_CONG_TY]
    for m in cty:
        if m not in dang:
            chon[m] = "Công ty và quét kỹ thuật" if m in chon else "Công ty"
    if not chon:
        return 0
    ds = lam_phieu(tai, chon, hs, ban, luc)
    with so.mo(tep) as conn:
        return sum(so.them_phieu(conn, p, luc) for p in ds)


def tao_ma(ma: str, tep=None, luc=None, tai=None) -> bool:
    ma = ma.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3}", ma):
        raise ValueError("Mã cổ phiếu gồm 3 chữ cái hoặc chữ số.")
    luc, tai = luc or datetime.now(nguon.VN), tai or nguon.bo_tai()
    ban = lay_ban(luc)
    with so.mo(tep) as conn:
        if ma in so.con_hieu_luc(conn, ban["day"]):
            raise ValueError(f"{ma} đang có phiếu còn hạn.")
    hs = ho_so(tai, sorted({ma, *ban["pool"]}), ban["day"])
    if ma not in hs:
        raise ValueError(f"Không có giá ngày {ban['day']} cho mã {ma}.")
    p, = lam_phieu(tai, {ma: "Bạn thêm"}, hs, ban, luc)
    with so.mo(tep) as conn:
        return so.them_phieu(conn, p, luc)


def cham(tep=None, luc=None, tai=None) -> int:
    luc = luc or datetime.now(nguon.VN)
    # Trước 15h30 thì phiên hôm nay chưa có giá đóng cửa chắc chắn.
    hom = luc.date() if (luc.hour, luc.minute) >= (15, 30) else luc.date() - timedelta(1)
    nay = hom.isoformat()
    with so.mo(tep) as conn:
        can = so.con_thieu(conn, nay)
    if not can:
        return 0
    tu = min(date.fromisoformat(so.ngay_neo(p)) for p, _ in can)
    nen = nguon.gia(tai or nguon.bo_tai(), sorted({p["ma"] for p, _ in can}), tu.isoformat(), nay)
    vni = nguon.vnindex(tu, hom)
    n = 0
    with so.mo(tep) as conn:
        for p, moc in can:
            if k := so.cham(nen[p["ma"]], vni, so.ngay_neo(p), moc, nay):
                so.ghi_ket_qua(conn, p["id"], moc, k)
                n += 1
    return n


def main():
    lenh = argparse.ArgumentParser(description=__doc__)
    lenh.add_argument("viec", choices=["tao", "cham", "web"])
    lenh.add_argument("--ma", help="Tạo phiếu cho một mã bạn chọn.")
    lenh.add_argument("--cong", type=int, default=8770)
    a = lenh.parse_args()
    if a.viec == "web":
        from .web import chay
        return chay(a.cong)
    try:
        if a.viec == "cham":
            print("Đã chấm thêm", cham(), "kết quả.")
        elif a.ma:
            print("Đã tạo phiếu." if tao_ma(a.ma) else "Phiếu đã có.")
        else:
            print("Đã tạo", tao_ngay(), "phiếu mới.")
    except (OSError, ValueError, KeyError) as loi:
        lenh.exit(1, f"Chưa làm được. {loi}\n")


if __name__ == "__main__":
    for luong in (sys.stdout, sys.stderr):
        luong.reconfigure(encoding="utf-8")
    main()
