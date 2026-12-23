"""Quét thiết kế ngoại tuyến: python -m zstock.dai_han.quet_luoi [--tam].

Mỗi cách lọc có bảng trung vị, bảng từng mốc và đối chứng trong build/dai_han/quet_luoi.
Kiểm định chỉ đọc cấu hình đã chốt, không xếp hạng lại. Tỷ suất là số thập phân.
"""
import argparse
import csv
import gzip
import json
import pickle
import random
import re
import sys
from bisect import bisect_left, bisect_right
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, astuple
from functools import lru_cache
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from .mo_phong import (CUOI, CUOI_KD, DAU, DAU_KD, GOC, KET_QUA, VON, ChiPhi,
                       ThiTruong, chuan_bi, mo_phong, thong_ke, xep_hang)
from .quy_tac_dh import CauHinh, luoi

DU_LIEU = GOC / "data" / "dai_han"
DICH = KET_QUA / "quet_luoi"
MOC = (DAU, "2015-10-01", "2016-01-01", "2016-04-01")


def lam_tron(diem):
    """Mỗi hàng xóm có cùng bốn trong năm thành phần, trọng số bằng nhau."""
    nhom = defaultdict(list)
    def khoa(ch):
        bo = astuple(ch)
        for i in range(len(bo)):
            yield i, bo[:i] + bo[i+1:]
    for ch, d in diem.items():
        for k in khoa(ch):
            nhom[k].append(d)
    kq = {}
    for ch, d in diem.items():
        cac_nhom = [nhom[k] for k in khoa(ch)]
        lap = len(cac_nhom)-1
        kq[ch] = (sum(map(sum, cac_nhom)) - lap*d) / (sum(map(len, cac_nhom))-lap)
    return kq


def doc_chi_so(den):
    diem = {}
    for nam in range(2014, int(den[:4])+1):
        with gzip.open(DU_LIEU / "chi-so" / f"{nam}.json.gz", "rt", encoding="utf-8") as f:
            diem.update((d["date"], d["close"]) for d in json.load(f) if d["date"] <= den)
    if max(diem) != den:
        raise ValueError(f"Thiếu VNINDEX cuối kỳ {den}")
    return diem


def vnindex(tt, diem, tu):
    """Chỉ dùng các phiên có điểm đóng cửa, không nội suy các phiên thiếu."""
    ngay = [d for d in tt.ngay[bisect_left(tt.ngay, tu):] if d in diem]
    nav = [VON * diem[d] / diem[ngay[0]] for d in ngay]
    return dict(thong_ke(ngay, nav, len(ngay), 1, 0, 0), dong_gop={"VNINDEX": nav[-1]-VON})


def ro_thanh_khoan(tt, cac_ngay):
    """Rổ tại kỳ chốt gồm các mã có giá trị khớp lệnh trong 20 phiên gần nhất."""
    gt = tt.bang["thanh_khoan"].reshape(len(tt.ma), -1)
    ro = {}
    for d in cac_ngay:
        i = bisect_right(tt.ngay, d) - 1
        ro[d] = [] if i < 0 else [tt.ma[j] for j in np.argsort(-gt[:, i], kind="stable")
                                  if gt[j, i] > 0]
    return ro


def danh_sach_tam(tt):
    ky = {d[:7]: d for d in tt.ngay if d >= "2015-05" and d[5:7] in ("02", "05", "08", "11")}
    ro = ro_thanh_khoan(tt, ky.values())
    return {"tam_thanh_khoan": {d: ds[:15] for d, ds in ro.items()}}, ro


def doc_danh_sach(tt, gia, args):
    if args.tam:
        return danh_sach_tam(tt)
    ds = json.loads((DU_LIEU / "danh_sach.json").read_text(encoding="utf-8-sig"))
    cac_ds = {ten: {d: ma for d, ma in loc.items() if d <= tt.ngay[-1]}
              for ten, loc in ds.items() if not args.cach_loc or ten in args.cach_loc}
    ky = {d for loc in cac_ds.values() for d in loc}
    # Rổ gốc phải gồm cả các mã không được chọn. Với bộ lọc 2b, dựng lại
    # đúng điều kiện thanh khoản và BCTC tại mỗi kỳ, chỉ một lần cho mọi cách.
    tep_ro = DU_LIEU / "ro.json"
    if tep_ro.exists():
        ro = {d: sorted(ma) for d, ma in json.loads(tep_ro.read_bytes()).items() if d in ky}
    else:
        from .sang_loc import CAC_CACH, lap_ro
        if set(cac_ds).intersection(CAC_CACH):
            ro = {d: sorted(ma) for d, ma in
                  lap_ro(gia, tt.ngay, DU_LIEU, args.tien_trinh).items()}
        else:
            print("Danh sách riêng không kèm rổ, lấy rổ có khớp lệnh 20 phiên", flush=True)
            ro = ro_thanh_khoan(tt, ky)
    for ten, loc in cac_ds.items():
        for d, ma in loc.items():
            if d not in ro or not set(ma) <= set(ro[d]) or len(ma) != len(set(ma)):
                raise ValueError(f"Danh sách {ten} sai rổ hoặc trùng mã ngày {d}")
    return cac_ds, ro


def ngau_nhien(ds, ro, hat):
    rng = random.Random(hat)
    return {d: rng.sample(ro[d], len(ds[d])) for d in sorted(ds)}


def _khoi_tao(thu_muc, ngay, ma, kiem_dinh, cac_ds, ro, phi):
    global _tt, _ds, _ro, _phi
    bang = {p.stem: np.load(p, mmap_mode="r") for p in Path(thu_muc).glob("*.npy")}
    _tt = ThiTruong(ngay, ma, bang, kiem_dinh)
    _ds, _ro, _phi = cac_ds, ro, phi


@lru_cache(maxsize=1)
def _lich(ten):
    return xep_hang(_tt, _ds[ten])


def _chay(viec):
    ten, ch, hat = viec
    lich = _lich(ten) if hat is None else xep_hang(_tt, ngau_nhien(_ds[ten], _ro, hat))
    return [mo_phong(_tt, lich, ch, tu=tu, phi=_phi)
            for tu in ((DAU_KD,) if _tt.kiem_dinh else MOC)]


def _ghi(tep, dong):
    with tep.open("w", encoding="utf-8-sig", newline="") as f:
        ghi = csv.DictWriter(f, fieldnames=list(dong[0]))
        ghi.writeheader()
        for d in dong:
            ghi.writerow({k: json.dumps(v, ensure_ascii=False, sort_keys=True, allow_nan=False)
                          if isinstance(v, dict) else v for k, v in d.items()})


def _trung_vi(kq):
    return {k: median(d[k] for d in kq) for k, v in kq[0].items() if not isinstance(v, dict)}


def tong_hop_thiet_ke(cac_ten, so_phien_thieu):
    """Mỗi hàng là cấu hình đứng đầu của một cách lọc theo điểm đã làm trơn."""
    bang = []
    for ten in cac_ten:
        with (DICH / ten / "luoi.csv").open(encoding="utf-8-sig", newline="") as f:
            dong = dict(cach_loc=ten, **next(csv.DictReader(f)))
        with (DICH / ten / "doi_chung.csv").open(encoding="utf-8-sig", newline="") as f:
            dc = list(csv.DictReader(f))
        mau = [d for d in dc if d["loai"] == "ngau_nhien"]
        for k in ("cagr", "mdd", "cagr_mdd"):
            for d in dc:
                if d["loai"] in ("bb_rsi30", "VNINDEX"):
                    dong[d["loai"] + "_" + k] = d[k]
            dong["trung_vi_ngau_nhien_" + k] = median(float(d[k]) for d in mau)
        dong["so_hat_co_cagr_mdd_thap_hon"] = sum(
            float(d["cagr_mdd"]) < float(dong["cagr_mdd"]) for d in mau)
        dong["so_phien_thieu_vnindex"] = so_phien_thieu
        bang.append(dong)
    _ghi(DICH / "tong_hop_thiet_ke.csv", bang)


def quet(nhom, ten, dich, phi):
    bo = luoi()
    dau = perf_counter()
    bang, tung_moc = {}, []
    viec = [(ten, ch, None) for ch in bo]
    for i, (ch, kq) in enumerate(zip(bo, nhom.map(_chay, viec, chunksize=3), strict=True), 1):
        bang[ch] = _trung_vi(kq)
        tung_moc.extend(dict(**asdict(ch), tu=tu, **d) for tu, d in zip(MOC, kq))
        if i % 100 == 0 or i == len(bo):
            print(f"{ten} {i}/{len(bo)} sau {perf_counter()-dau:.1f}s", flush=True)
    diem = lam_tron({ch: d["cagr_mdd"] for ch, d in bang.items()})
    hang = sorted(bo, key=diem.get, reverse=True)
    _ghi(dich / "luoi.csv", [dict(**asdict(ch), **bang[ch], diem=diem[ch]) for ch in hang])
    _ghi(dich / "tung_moc.csv", tung_moc)
    chon = hang[0]
    (dich / "chon.json").write_text(json.dumps(dict(cau_hinh=asdict(chon), phi=asdict(phi)),
                                              indent=2), encoding="utf-8")
    print(f"{ten} đã chốt {chon}, toàn lưới {perf_counter()-dau:.1f}s", flush=True)
    return chon


def doi_chung(nhom, tt, diem, ten, ds, ch, phi, dich, chi_tiet):
    moc = (DAU_KD,) if tt.kiem_dinh else MOC
    lich = xep_hang(tt, ds)
    bb = CauHinh("V1", "BB", "R4", ch.so_ma, ch.tran)
    dong, tong = [], []

    def them(loai, hat, kq):
        dong.extend(dict(loai=loai, hat=hat, tu=tu, **d) for tu, d in zip(moc, kq))
        tong.append(dict(loai=loai, hat=hat, **_trung_vi(kq)))

    for loai, cau_hinh in (("chon", ch), ("bb_rsi30", bb)):
        kq = []
        for tu in moc:
            d = mo_phong(tt, lich, cau_hinh, tu=tu, phi=phi, chi_tiet=chi_tiet)
            if chi_tiet:
                for k in ("so_lenh_khop", "nav_ngay"):
                    bang = d.pop(k)
                    if bang:
                        _ghi(dich / f"{loai}_{tu}_{k}.csv", bang)
            kq.append(d)
        them(loai, "", kq)
    them("VNINDEX", "", [vnindex(tt, diem, tu) for tu in moc])
    viec = [(ten, ch, hat) for hat in range(200)]
    for hat, kq in enumerate(nhom.map(_chay, viec, chunksize=2)):
        them("ngau_nhien", hat, kq)
        if (hat+1) % 50 == 0:
            print(f"{ten} đối chứng {hat+1}/200", flush=True)
    _ghi(dich / "doi_chung.csv", tong)
    _ghi(dich / "doi_chung_tung_moc.csv", dong)


def main(tham_so=None):
    argv = sys.argv[1:] if tham_so is None else tham_so
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--tam", action="store_true", help="15 mã thanh khoản cao mỗi quý")
    p.add_argument("--cach-loc", action="append", help="mặc định chạy mọi cách lọc")
    p.add_argument("--tien-trinh", type=int, default=20, choices=range(1, 21))
    p.add_argument("--chi-tiet", action="store_true", help="xuất sổ lệnh và NAV của cấu hình chốt và BB")
    p.add_argument("--giai-doan", choices=("thiet-ke", "kiem-dinh"))
    p.add_argument("--mo-kiem-dinh", action="store_true", help="chỉ dùng cấu hình đã chốt")
    for k, v in asdict(ChiPhi()).items():
        p.add_argument("--" + k.replace("_", "-"), type=type(v), default=v)
    args = p.parse_args(argv)
    phi = ChiPhi(**{k: getattr(args, k) for k in asdict(ChiPhi())})
    kd = args.mo_kiem_dinh
    if args.giai_doan == "kiem-dinh" and not kd:
        p.error("Kiểm định bị khoá, cần --mo-kiem-dinh")
    if args.giai_doan == "thiet-ke" and kd:
        p.error("Không dùng cờ mở kiểm định trong thiết kế")
    den = CUOI_KD if kd else CUOI
    dau = perf_counter()
    tep = DU_LIEU / "gia.pkl"
    print(f"Đang đọc {tep.name}, tính chỉ báo đến {den}", flush=True)
    diem = doc_chi_so(den)
    with tep.open("rb") as f:
        gia = pickle.load(f)
    # VNINDEX thiếu cả một số ngày chốt có giao dịch trên cả ba sàn.
    # Lịch mô phỏng và T+3 phải lấy từ giá cổ phiếu, giống bộ lọc.
    tt = chuan_bi(gia, den=den, tham_so=argv)
    if tt.ngay[-1] != den:
        p.error(f"Thiếu giá cổ phiếu cuối kỳ {den}")
    thieu = [d for d in tt.ngay if d >= (DAU_KD if kd else DAU) and d not in diem]
    if thieu:
        print(f"Đối chứng VNINDEX thiếu {len(thieu)} phiên, chỉ dùng điểm quan sát được", flush=True)
    cac_ds, ro = doc_danh_sach(tt, gia, args)
    del gia
    if not cac_ds or set(args.cach_loc or ()) - cac_ds.keys():
        p.error("Không tìm thấy cách lọc yêu cầu")
    print(f"{len(tt.ngay)} phiên, {len(tt.ma)} mã, chuẩn bị {perf_counter()-dau:.1f}s", flush=True)
    DICH.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=DICH) as tam:
        for k, a in tt.bang.items():
            np.save(Path(tam) / k, a)
        init = (tam, tt.ngay, tt.ma, kd, cac_ds, ro, phi)
        with ProcessPoolExecutor(args.tien_trinh, initializer=_khoi_tao, initargs=init) as nhom:
            for ten, ds in cac_ds.items():
                if not re.fullmatch(r"[\w .-]+", ten) or not ten.strip(". "):
                    p.error(f"Tên cách lọc không hợp lệ: {ten}")
                dich = DICH / ten
                dich.mkdir(exist_ok=True)
                if kd:
                    chot = json.loads((dich / "chon.json").read_bytes())
                    if chot["phi"] != asdict(phi):
                        p.error("Chi phí kiểm định phải giống thiết kế")
                    ch = CauHinh(**chot["cau_hinh"])
                    dich = dich / "kiem_dinh"
                    dich.mkdir(exist_ok=True)
                else:
                    if args.tam:
                        (dich / "danh_sach_tam.json").write_text(
                            json.dumps(cac_ds, indent=2), encoding="utf-8")
                    ch = quet(nhom, ten, dich, phi)
                doi_chung(nhom, tt, diem, ten, ds, ch, phi, dich, args.chi_tiet)
    if not (kd or args.tam or args.cach_loc):
        tong_hop_thiet_ke(cac_ds, len(thieu))
    print(f"Xong sau {perf_counter()-dau:.1f}s", flush=True)


if __name__ == "__main__":
    main()
