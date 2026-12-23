"""Đối chiếu các quy tắc đã khoá, chạy ngoại tuyến.

python -m zstock.dai_han.kiem_dinh {ung-vien,luoi,tung-ma,hien-tai} --thu
Thử trong thiết kế, ghi vào kiem_dinh/thu. Chỉ người giám sát mở kỳ thật.
"""
import argparse
import csv
import json
import math
import pickle
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from . import quet_luoi as quet, sang_loc as loc
from .mo_phong import (CUOI, CUOI_KD, DAU, DAU_KD, KET_QUA, VON, ChiPhi, ThiTruong,
                       chuan_bi, mo_phong, xep_hang)
from ..backtest.rules import rsi_series
from .quy_tac_dh import VAO, CauHinh, luoi, tin_hieu
from .tai_du_lieu import THU_MUC, ghi_an_toan, ghi_json

DICH = KET_QUA / "kiem_dinh"
PHI = ChiPhi()
BO = luoi()
RIENG = [replace(ch, so_ma=1) for ch in BO if ch.so_ma == 8 and ch.tran == .2]
CHI_SO = ("cagr", "mdd", "cagr_mdd")
DO = ("cagr", "cagr_mdd")
NHAN = {"cagr": "CAGR", "cagr_mdd": "C/M"}
LENH = ("ung-vien", "luoi", "tung-ma", "hien-tai")


def doc_chot():
    tep = KET_QUA / "chot_truoc_kiem_dinh.json"
    ds = json.loads(tep.read_bytes())["ung_vien"]
    chot = {d["ten"]: (d["cach_loc"], CauHinh(**{k: d[k] for k in asdict(CauHinh())}))
            for d in ds}
    if len(ds) != 4 or len(chot) != 4 or any(
            c not in loc.CAC_CACH or ch not in BO or not ten.isidentifier()
            for ten, (c, ch) in chot.items()):
        raise ValueError("Cần đúng bốn ứng viên hợp lệ đã khoá")
    return chot


def mot_ma(tt, ma):
    """Luôn có mặt từ trước ngày bắt đầu, kể cả khi mã tạm ngừng khớp."""
    if ma not in tt.ma:
        return xep_hang(tt, {})
    return xep_hang(tt, {"0001-01-01": [ma]})


def _khoi_tao(duong_dan, mo_ta, ds, ro, moc):
    global _tt, _ds, _ro, _moc
    _ds, _ro, _moc = ds, ro, moc
    _tt = {}
    for ky, (ngay, ma, kd) in mo_ta.items():
        bang = {p.stem: np.load(p, mmap_mode="r") for p in (Path(duong_dan) / ky).glob("*.npy")}
        _tt[ky] = ThiTruong(ngay, ma, bang, kd)
    _lich.cache_clear()


@lru_cache(maxsize=4)
def _lich(ky, cach):
    return xep_hang(_tt[ky], _ds[cach])


def chay_nhom(nhom, ham, viec, nhan, goi=1):
    tong = len(viec)
    dau = perf_counter()
    for i, kq in enumerate(nhom.map(ham, viec, chunksize=goi), 1):
        yield kq
        if i == tong or i % max(1, tong // 10) == 0:
            print(f"{nhan} {i}/{tong} sau {perf_counter()-dau:.1f}s", flush=True)


def lay(d, cot=CHI_SO):
    return {k: d[k] for k in cot}


def phan_vi(x, mau):
    a = np.asarray(mau)
    return float(((a < x).sum() + .5 * (a == x).sum()) / len(a))


def phan_vi_hai(d, mau):
    return {k: phan_vi(d[k], [m[k] for m in mau]) for k in DO}


def ktc(mau):
    return np.quantile(mau, [.025, .975]).tolist()


def chenhlech_thang(nav, diem):
    # Hai đường vốn dùng cùng ngày quan sát cuối mỗi tháng.
    cuoi = {}
    dau = None
    for d in nav:
        n = d["ngay"]
        if n in diem:
            if dau is None:
                dau = diem[n]
            cuoi[n[:7]] = (d["nav"], diem[n])
    if not cuoi or set(cuoi) != {d["ngay"][:7] for d in nav}:
        raise ValueError("Thiếu cả tháng VNINDEX")
    a = np.array([(VON, dau), *cuoi.values()])
    loi = a[1:] / a[:-1] - 1
    x = loi[:, 0] - loi[:, 1]
    mau = x[loc.khoi(len(x), 3)].mean(axis=1) * 12
    return dict(theo_thang=dict(zip(cuoi, x.tolist())), quy_nam=float(x.mean()*12),
                ktc95=ktc(mau))


def _ngau_nhien(viec):
    cach, ch, hat = viec
    tt = _tt["cham"]
    lich = xep_hang(tt, quet.ngau_nhien(_ds[cach], _ro, hat))
    return [lay(mo_phong(tt, lich, ch, tu=tu)) for tu in _moc]


def theo_nam(d):
    von = VON
    kq = {}
    for nam, lai in d["lai_nam"].items():
        kq[nam] = lai / von if von else None
        von += lai
    return kq


def ung_vien(nhom, tt, ds, chot, moc, dich):
    diem = quet.doc_chi_so(tt.ngay[-1])
    thieu = [n for n in tt.ngay if n >= moc[0] and n not in diem]
    kq = {}
    for ten, (cach, ch) in chot.items():
        lich = xep_hang(tt, ds[cach])
        viec = [(cach, ch, i) for i in range(500)]
        mau = list(chay_nhom(nhom, _ngau_nhien, viec, ten, 2))
        kq[ten] = {}
        for i, tu in enumerate(moc):
            d = mo_phong(tt, lich, ch, tu=tu, chi_tiet=True)
            vuot = chenhlech_thang(d["nav_ngay"], diem)
            tep = {}
            for k in ("nav_ngay", "so_lenh_khop"):
                tep[k] = f"{ten}_{tu}_{k}.csv"
                dong = d.pop(k)
                if dong:
                    quet._ghi(dich / tep[k], dong)
                else:
                    (dich / tep[k]).write_text("ngay,bao,ma,loai,ly_do,so_co,don_vi,tien_rong\n",
                                               encoding="utf-8-sig")
            gop = d["dong_gop"]
            bo = max(gop, key=gop.get, default=None)
            con = {n: [m for m in hang if m != bo] for n, hang in ds[cach].items()}
            dc = dict(ung_vien=d, vnindex=quet.vnindex(tt, diem, tu),
                      bb_rsi30=mo_phong(tt, lich, CauHinh("V1", "BB", "R4", ch.so_ma, ch.tran), tu=tu),
                      mua_ngay=mo_phong(tt, lich, replace(ch, vao="V1", them="T4", ra="R1"), tu=tu),
                      truot_003=mo_phong(tt, lich, ch, tu=tu, phi=replace(PHI, truot=.003)),
                      bo_ma=mo_phong(tt, xep_hang(tt, con), ch, tu=tu))
            for dong in dc.values():
                dong["loi_suat_nam"] = theo_nam(dong)
            nn = [m[i] for m in mau]
            kq[ten][tu] = dict(ket_qua=dc, ma_loai=bo, csv=tep, vuot_vnindex=vuot,
                               ngau_nhien=dict(so_mau=len(nn), trung_vi=quet._trung_vi(nn),
                                               phan_vi=phan_vi_hai(d, nn)))
    return dict(moc_chinh=moc[0], thieu_vnindex=thieu, ung_vien=kq)


def _quet(viec):
    cach, ch = viec
    if "chon" in _tt:
        tk = lay(mo_phong(_tt["chon"], _lich("chon", cach), ch, tu=DAU))
    else:
        tk = None
    return tk, lay(mo_phong(_tt["cham"], _lich("cham", cach), ch, tu=_moc[0]))


def doc_luoi(cach):
    thu_muc = quet.DICH / cach
    if json.loads((thu_muc / "chon.json").read_bytes())["phi"] != asdict(PHI):
        raise ValueError("Chi phí khác thiết kế")
    with (thu_muc / "luoi.csv").open(encoding="utf-8-sig", newline="") as f:
        bang = {CauHinh(d["vao"], d["them"], d["ra"], int(d["so_ma"]), float(d["tran"])):
                {k: float(d[k]) for k in (*CHI_SO, "diem")} for d in csv.DictReader(f)}
    if set(bang) != set(BO):
        raise ValueError(f"Thiếu lưới thiết kế {cach}")
    return bang


def tong_luoi(ds):
    diem = [d["chon"]["diem"] for d in ds]
    dau = sorted(ds, key=lambda d: -d["chon"]["diem"])[:len(ds)//10]
    return dict(so=len(ds), spearman={k: loc.rank_ic(diem, [d["cham"][k] for d in ds]) for k in DO},
                dau_10=quet._trung_vi([d["cham"] for d in dau]),
                tat_ca=quet._trung_vi([d["cham"] for d in ds]))


def doi_chieu(nhom, chot, thu):
    viec = [(c, ch) for c in loc.CAC_CACH for ch in BO]
    bang = {c: {} for c in loc.CAC_CACH}
    for (c, ch), (tk, kd) in zip(viec, chay_nhom(nhom, _quet, viec, "Lưới", 5), strict=True):
        bang[c][ch] = dict(chon=tk, cham=kd)
    nhom_phan = defaultdict(lambda: defaultdict(list))
    tong = {}
    tat_ca = []
    for c, cac_dong in bang.items():
        if thu:
            diem = quet.lam_tron({ch: d["chon"]["cagr_mdd"] for ch, d in cac_dong.items()})
            for ch, d in cac_dong.items():
                d["chon"]["diem"] = diem[ch]
        else:
            for ch, tk in doc_luoi(c).items():
                cac_dong[ch]["chon"] = tk
        for ch, d in cac_dong.items():
            for k, v in dict(cach_loc=c, **asdict(ch)).items():
                nhom_phan[k][v].append(d)
            tat_ca.append(d)
        tong[c] = tong_luoi(list(cac_dong.values()))
    tong["gop"] = tong_luoi(tat_ca)
    tac_dong = {k: {v: {ky: quet._trung_vi([d[ky] for d in ds]) for ky in ("chon", "cham")}
                    for v, ds in nhom_muc.items()} for k, nhom_muc in nhom_phan.items()}
    uv = {}
    for ten, (c, ch) in chot.items():
        d = bang[c][ch]
        pv = {k: phan_vi_hai(d["cham"], [x["cham"] for x in ds])
              for k, ds in (("gop", tat_ca), ("cung_loc", bang[c].values()))}
        uv[ten] = dict(**d, phan_vi=pv, theo_them={
            t: bang[c][replace(ch, them=t)] for t in (f"T{i}" for i in range(7))})
    return dict(tong_hop=tong, tac_dong=tac_dong, ung_vien=uv)


def dem_ky(ds, cuoi):
    return Counter(m for n, hang in ds["OD"].items() if DAU <= n <= cuoi
                   for m in set(hang).union(ds["CL_OD"][n]))


def _quet_ma(viec):
    ky, ma = viec
    tt = _tt[ky]
    hang = mot_ma(tt, ma)
    tu = DAU if ky == "chon" else _moc[0]
    return [lay(mo_phong(tt, hang, ch, tu=tu)) for ch in RIENG]


def so_sanh_ma(dong, k):
    x = np.array([d["rieng"][k] - d["chung"][k] for d in dong])
    mau = x[loc.khoi(len(x), 1)]
    return dict(trung_binh=float(x.mean()), ktc95_tb=ktc(mau.mean(axis=1)),
                trung_vi=float(np.median(x)), ktc95_tv=ktc(np.median(mau, axis=1)),
                ty_le_thang=float((x > 0).mean()))


def tung_ma(nhom, tt, dem, tu):
    # Khoá cả hai lựa chọn trước khi xét mã còn giao dịch ở kỳ chấm.
    ds = sorted(m for m, so in dem.items() if so >= 4)
    if not ds:
        raise ValueError("Không có mã đủ bốn kỳ")
    diem, rieng = {}, {}
    viec = [("chon", m) for m in ds]
    for m, tk in zip(ds, chay_nhom(nhom, _quet_ma, viec, "Chọn từng mã"), strict=True):
        d = quet.lam_tron({ch: x["cagr_mdd"] for ch, x in zip(RIENG, tk)})
        diem[m] = [d[ch] for ch in RIENG]
        rieng[m] = int(np.argmax(diem[m]))
    hang = np.mean([loc.phan_vi(diem[m]) for m in ds], axis=0)
    chung = int(hang.argmax())
    co = tt.bang["co"].reshape(len(tt.ma), -1)[:, bisect_left(tt.ngay, tu):]
    con = [m for m, cot in zip(tt.ma, co) if m in diem and cot.any()]
    if not con:
        raise ValueError("Không còn mã giao dịch trong kỳ chấm")
    dong = []
    viec = [("cham", m) for m in con]
    for m, kd in zip(con, chay_nhom(nhom, _quet_ma, viec, "Chấm từng mã"), strict=True):
        i = rieng[m]
        dong.append(dict(ma=m, so_ky=dem[m], quy_tac=asdict(RIENG[i]), diem_rieng=diem[m][i],
                         diem_chung=diem[m][chung], rieng=kd[i], chung=kd[chung],
                         spearman={k: loc.rank_ic(diem[m], [x[k] for x in kd]) for k in DO}))
    tb = {}
    for k in DO:
        a = [d["spearman"][k] for d in dong if d["spearman"][k] is not None]
        tb[k] = dict(so_ma=len(a), tb=sum(a)/len(a) if a else None)
    return dict(so_ma_thiet_ke=len(ds), so_ma=len(con), quy_tac_chung=asdict(RIENG[chung]),
                khong_giao_dich=sorted(set(ds)-set(con)), spearman=tb,
                chenh_lech={k: so_sanh_ma(dong, k) for k in DO}, tung_ma=dong)


def lam_tron_gia(gia, san, len_tren=False, nghiem=False):
    """Giá đồng. Chọn bước ở phía thoả điều kiện, kể cả đúng biên 10 và 50 nghìn."""
    if san not in ("HOSE", "HSX", "HNX", "UPCOM"):
        raise ValueError(f"Chưa rõ bước giá sàn {san}")
    gia = round(gia, 7)
    x = math.nextafter(gia, math.inf if len_tren else -math.inf) if nghiem else gia
    buoc = 100 if san in ("HNX", "UPCOM") or x >= 50000 else 50 if x >= 10000 else 10
    return (math.ceil(x/buoc) if len_tren else math.floor(x/buoc)) * buoc


def kich_hoat(ch, gia, san, dong):
    """Đổi ngưỡng tín hiệu điều chỉnh về giá thô theo hệ số hiện tại."""
    gia_mua = gia * (1 + PHI.truot)
    chi = gia_mua * 100 * (1 + PHI.phi_mua)
    he_so = gia / dong[-1]
    them = ban = None
    if ch.them == "T3":
        # g > MA50 kể cả g tương đương g > bình quân 49 phiên trước.
        them = max(lam_tron_gia(1.08 * gia_mua, san, True),
                   lam_tron_gia(dong[-49:].mean() * he_so, san, True, True))
        dk_them = "≥ 108% giá khớp và trên MA50"
    elif ch.them == "T4":
        dk_them = "Còn trong danh sách, mỗi 10 phiên"
    elif ch.them == "T5":
        dk_them = "Còn trong danh sách, mỗi 10 phiên và trên MA200"
        them = lam_tron_gia(dong[-199:].mean() * he_so, san, True, True)
    else:
        raise ValueError(f"Chưa có ngưỡng {ch.them}")
    if ch.ra == "R5":
        ban = lam_tron_gia(.8 * gia, san)
        dk_ban = "≤ 80% đỉnh đóng cửa từ khi mua"
    elif ch.ra == "R6":
        ban = lam_tron_gia(.97 * dong[-199:].sum() * he_so / (200 - .97), san, nghiem=True)
        dk_ban = "< 97% MA200"
    elif ch.ra == "R7":
        ban = lam_tron_gia(.85 * chi / 100 / (1 - PHI.phi_ban - PHI.thue), san)
        dk_ban = "Lỗ ròng ≥ 15%"
    else:
        raise ValueError(f"Chưa có ngưỡng {ch.ra}")
    return dict(tien_lo_gom_phi=round(gia * 100 * (1 + PHI.phi_mua)),
                tien_lo=round(chi), du_tran=chi <= VON * ch.tran,
                gia_them=them, dieu_kien_them=dk_them, gia_ban=ban,
                dieu_kien_ban=dk_ban + " hoặc rời danh sách")


def thong_tin(cot, hs, ch):
    tho, dc, kl, cao = (np.asarray(cot[k]) for k in ("close", "adClose", "nmVolume", "adHigh"))
    dat = (tho > 0) & (dc > 0) & (kl > 0) & np.isfinite(dc + tho)
    dong = dc[dat]
    san = cot["floor"][-1]
    gia = float(tho[-1] * 1000)
    dinh = cao[:-1][dat[:-1]][-55:]
    co = tin_hieu(dong, np.where(cao[dat] > 0, cao[dat], np.nan))
    return dict(san=san, gia=gia, gia_dc=float(dc[-1]*1000), quy=hs["quy"], roe=hs["roe"],
                tang_truong=hs["tang_truong"], pe=hs["von_hoa"]/hs["lnst"] if hs["lnst"] else None,
                pb=hs["von_hoa"]/hs["von_chu"] if hs["von_chu"] else None,
                loi_12_thang=float(dc[-1]/dc[-250]-1), mdd_1_nam=-hs["sut_giam"],
                do_lech_nam=hs["bien_dong"] * math.sqrt(252),
                **{f"ma{n}": float(dong[-n:].mean()*1000) for n in (20, 50, 200)},
                rsi14=rsi_series(dong.tolist())[-1],
                dinh55=float(dinh.max()*1000) if len(dinh) == 55 and np.all(dinh > 0) else None,
                dat_vao=bool(ch.vao == "V1" or (dat[-1] and co[-1] & VAO[ch.vao])),
                **kich_hoat(ch, gia, san, dong))


def _giu_ma(viec):
    ma, ch = viec
    giu = CauHinh(so_ma=1, tran=ch.tran)
    kq = {}
    for ky, tu in (("chon", DAU), ("cham", _moc[0])):
        tt = _tt[ky]
        lich = mot_ma(tt, ma)
        kq[ky] = {ten: lay(mo_phong(tt, lich, qt, tu=tu), (*CHI_SO, "so_vong", "ty_le_thang", "so_lenh"))
                  for ten, qt in (("quy_tac", replace(ch, so_ma=1)), ("giu", giu))}
    return kq


def hien_tai(nhom, gia, ds, chot, ngay, ho_so):
    ds_viec = [(ten, hang, m, ch) for ten, (c, ch) in chot.items()
               for hang, m in enumerate(ds[c][ngay], 1)]
    viec = [(m, ch) for _, _, m, ch in ds_viec]
    kq = defaultdict(list)
    quy = loc.tam_quy(ngay)[-1]
    for (ten, hang, m, ch), tk in zip(ds_viec, chay_nhom(nhom, _giu_ma, viec, "Hiện tại"), strict=True):
        if (gia[m]["date"][-1] != ngay or ho_so[m]["quy"] != quy
                or not math.isclose(ho_so[m]["gia_dong"], gia[m]["close"][-1] * 1000)):
            raise ValueError(f"Hồ sơ {m} không khớp giá hoặc quý được biết tại {ngay}")
        lich = ds[chot[ten][0]]
        so = sum(m in lich[n] for n in sorted(lich)[-8:])
        kq[ten].append(dict(hang=hang, ma=m, so_ky=so, **thong_tin(gia[m], ho_so[m], ch), mo_phong=tk))
    return dict(ngay=ngay, ung_vien=dict(kq))


def ho_so_thu(gia, lich, ds, so):
    """Tạo kỳ chốt giả cuối 2021 từ giá và BCTC, không đọc hồ sơ hiện tại."""
    ngay = lich[-1]
    giao_dich = defaultdict(set)
    for cot in gia.values():
        for san, n in zip(cot["floor"], cot["date"]):
            giao_dich[san].add(n)
    nghi = {san: set(lich)-ns for san, ns in giao_dich.items()}
    viec = []
    da_doc = set()
    for tep in sorted((THU_MUC / "bctc").glob("*.json.gz"), key=lambda p: (p.name.count(","), p.name)):
        ma = set(tep.name.removesuffix(".json.gz").split(",")) - da_doc
        da_doc.update(ma)
        lo = {m: {k: gia[m][k] for k in ("date", "floor", "close", "adClose", "nmValue", "nmVolume")}
              for m in ma if m in gia}
        if lo:
            viec.append((tep, lo, lich, {ngay: len(lich)-1}, nghi))
    ro = {}
    with ProcessPoolExecutor(so) as nhom:
        for lo in chay_nhom(nhom, loc.loc_lo, viec, "Hồ sơ thử"):
            ro.update(lo.get(ngay, {}))
    loc.cham_diem(ro)
    for c, cac_ky in ds.items():
        cac_ky[ngay] = loc.giu_hang(loc.xep(ro, "loc_" + c), cac_ky[max(cac_ky)])
    return ro


def du_lieu(den):
    with (THU_MUC / "gia.pkl").open("rb") as tep:
        gia = pickle.load(tep)
    lich = set()
    for m, cot in gia.items():
        i = bisect_right(cot["date"], den)
        if i < len(cot["date"]):
            gia[m] = {k: v[:i] for k, v in cot.items()}
        lich.update(gia[m]["date"])
    if max(lich) != den:
        raise ValueError(f"Thiếu giá ngày {den}")
    ds = json.loads((THU_MUC / "danh_sach.json").read_bytes())
    return gia, sorted(lich), {c: {n: ds[c][n] for n in sorted(ds[c]) if n <= den}
                               for c in loc.CAC_CACH}


def thuc_hien(args, argv, dich, cuoi, tu, den, chot):
    lenh = args.lenh
    so = args.tien_trinh
    moc = [f"{tu[:4]}-{t:02}-01" for t in (1, 4, 7, 10)]
    gia, lich, ds = du_lieu(den)
    print(f"Đã đọc {len(lich)} phiên, đang tính chỉ báo", flush=True)
    if lenh == "hien-tai":
        if args.thu:
            ho_so = ho_so_thu(gia, lich, ds, so)
        ma = {m for c, _ in chot.values() for m in ds[c][den]}
    elif lenh == "tung-ma":
        dem = dem_ky(ds, cuoi)
        ma = {m for m in dem if dem[m] >= 4}
    elif lenh == "luoi":
        ma = {m for cac_ky in ds.values() for hang in cac_ky.values() for m in hang}
    else:
        ma = set(gia)
    # Giữ lịch toàn thị trường cho T+3, kể cả khi chỉ tính chỉ báo vài mã.
    gia = {m: cot for m, cot in gia.items() if m in ma}
    tt = chuan_bi(gia, lich, den=den, tham_so=["kiem_dinh", *argv])
    ro = {}
    if lenh == "ung-vien":
        ds, ro = quet.doc_danh_sach(tt, gia, argparse.Namespace(
            tam=False, cach_loc=[c for c, _ in chot.values()], tien_trinh=so))
        ro = {n: sorted(r) for n, r in ro.items()}
    if lenh == "hien-tai" and not args.thu:
        ho_so = json.loads((THU_MUC / "ho_so_hien_tai.json").read_bytes())
    thi_truong = {"cham": tt}
    if lenh in ("tung-ma", "hien-tai") or (lenh == "luoi" and args.thu):
        thi_truong["chon"] = chuan_bi(gia, lich, den=cuoi)
    if lenh != "hien-tai":
        del gia
    print(f"{len(tt.ma)} mã, chuẩn bị {so} tiến trình", flush=True)
    with TemporaryDirectory(dir=dich) as tam:
        mo_ta = {}
        for ky, thi in thi_truong.items():
            thu_muc = Path(tam) / ky
            thu_muc.mkdir()
            mo_ta[ky] = thi.ngay, thi.ma, thi.kiem_dinh
            for k, a in thi.bang.items():
                if k != "thanh_khoan":
                    np.save(thu_muc / k, a)
        with ProcessPoolExecutor(so, initializer=_khoi_tao, initargs=(tam, mo_ta, ds, ro, moc)) as nhom:
            if lenh == "ung-vien":
                return ung_vien(nhom, tt, ds, chot, moc, dich)
            if lenh == "luoi":
                return doi_chieu(nhom, chot, args.thu)
            if lenh == "tung-ma":
                return tung_ma(nhom, tt, dem, tu)
            return hien_tai(nhom, gia, ds, chot, den, ho_so)


def main(tham_so=None):
    argv = sys.argv[1:] if tham_so is None else tham_so
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("lenh", choices=LENH)
    p.add_argument("--tien-trinh", type=int, default=10, choices=range(1, 21))
    che_do = p.add_mutually_exclusive_group()
    che_do.add_argument("--mo-kiem-dinh", action="store_true")
    che_do.add_argument("--thu", action="store_true")
    args = p.parse_args(argv)
    if not args.thu and not args.mo_kiem_dinh:
        p.error("Kiểm định bị khoá, cần --mo-kiem-dinh hoặc chạy --thu trong thiết kế")
    dau = perf_counter()
    cuoi, tu, den = ("2018-12-31", "2019-01-01", CUOI) if args.thu else (CUOI, DAU_KD, CUOI_KD)
    dich = DICH / "thu" if args.thu else DICH
    dich.mkdir(parents=True, exist_ok=True)
    chot = doc_chot()
    print(f"{args.lenh} chọn đến {cuoi}, chấm {tu} → {den}", flush=True)
    bc = dict(lenh=args.lenh, thu=args.thu, chon=[DAU, cuoi], cham=[tu, den],
              von=VON, phi=asdict(PHI), chot={ten: dict(cach_loc=c, **asdict(ch))
                                              for ten, (c, ch) in chot.items()})
    bc.update(thuc_hien(args, argv, dich, cuoi, tu, den, chot))
    tep = dich / args.lenh.replace("-", "_")
    ghi_json(tep.with_suffix(".json"), bc)
    with ghi_an_toan(tep.with_suffix(".md")) as f:
        f.write(markdown(bc).encode())
    print(f"Đã ghi {tep.name}.json và .md sau {perf_counter()-dau:.1f}s", flush=True)


def so(x):
    return "—" if x is None else f"{x:.3f}"


def pt(x):
    return "—" if x is None else f"{x:.2%}"


def tien(x):
    return "—" if x is None else f"{x:,.0f}".replace(",", ".")


def qt(d):
    return "/".join(d[k] for k in ("vao", "them", "ra"))


def ten_uv(ten, d):
    return f"{ten} · {d['cach_loc']} · {qt(d)} · {d['so_ma']} mã · trần {pt(d['tran'])}"


def bang(md, cot, dong):
    md.extend(["", "| " + " | ".join(cot) + " |", "|---|" + "---:|"*(len(cot)-1)])
    for d in dong:
        md.append("| " + " | ".join(map(str, d)) + " |")
    md.append("")


def bo_ba(d):
    return pt(d["cagr"]), pt(d["mdd"]), so(d["cagr_mdd"])


def khoang(x, ham):
    return f"[{ham(x[0])}, {ham(x[1])}]"


def md_ung_vien(md, bc):
    md.extend([f"Mốc chính **{bc['moc_chinh']}**. Mỗi mốc bắt đầu lại với 100 triệu đồng. "
               "Cột C/M là CAGR chia cho độ lớn MDD. Tỷ trọng là bình quân theo phiên.",
               "", "VNINDEX từ giá đóng cửa đầu kỳ, thiếu "
               f"{len(bc['thieu_vnindex'])} phiên. Lợi suất tháng dùng ngày cuối cùng có cả NAV và chỉ số. "
               f"KTC 95% cho trung bình chênh lệch tháng nhân 12, bootstrap vòng {loc.SO_MAU} mẫu "
               f"khối 3 tháng, hạt {loc.HAT}. Tháng đầu và cuối có thể không trọn tháng.",
               "", "Mỗi mốc so với 500 danh sách, hạt 0–499, lấy không hoàn lại trong rổ từng kỳ. "
               "Bỏ mã đóng góp lớn nhất là phép thử độ nhạy sau mô phỏng."])
    nhan = dict(ung_vien="Ứng viên", vnindex="VNINDEX", bb_rsi30="bb_rsi30",
                mua_ngay="V1/T4/R1", truot_003="Trượt 0,3%", bo_ma="Bỏ mã")
    for ten, cac_moc in bc["ung_vien"].items():
        md.extend(["", "## " + ten_uv(ten, bc["chot"][ten])])
        for tu, d in cac_moc.items():
            kq, nn, vuot = d["ket_qua"], d["ngau_nhien"], d["vuot_vnindex"]
            uv = kq["ung_vien"]
            md.extend(["", f"### Từ {tu}" + (" (chính)" if tu == bc["moc_chinh"] else "")])
            nhan["bo_ma"] = "Bỏ " + (d["ma_loai"] or "—")
            bang(md, ["Phương án", "CAGR", "MDD", "C/M", "Tỷ trọng", "Lệnh"],
                 [[nhan[k], *bo_ba(x), pt(x["ty_trong"]), x["so_lenh"]] for k, x in kq.items()]
                 + [["Trung vị ngẫu nhiên", *bo_ba(nn["trung_vi"]), "—", "—"]])
            md.append(f"Phân vị ngẫu nhiên theo CAGR {pt(nn['phan_vi']['cagr'])}, "
                      f"theo C/M {pt(nn['phan_vi']['cagr_mdd'])}. "
                      f"Chênh lệch với VNINDEX quy năm {pt(vuot['quy_nam'])}, "
                      f"KTC 95% {khoang(vuot['ktc95'], pt)}.")
            nam = list(uv["loi_suat_nam"])
            bang(md, ["Theo năm", *nam],
                 ([nhan[k], *(pt(x["loi_suat_nam"].get(n)) for n in nam)] for k, x in kq.items()))
            bang(md, ["Mã", "Đóng góp (đồng)"],
                 ([m, tien(lai)] for m, lai in sorted(uv["dong_gop"].items(), key=lambda x: -x[1])))
            md.append(f"[Sổ lệnh]({d['csv']['so_lenh_khop']}) · [NAV ngày]({d['csv']['nav_ngay']})")


def md_luoi(md, bc):
    nguon = "từ mốc 07/2015" if bc["thu"] else "trung vị bốn mốc đã khoá"
    md.extend([f"Điểm chọn là CAGR/|MDD| {nguon} đã làm trơn theo lân cận. "
               "C/M là CAGR/|MDD|. Mỗi nhóm lấy đúng 10% theo điểm chọn, hoà theo thứ tự lưới. "
               "Các kết quả chấm dùng mốc tháng 1. Giữ nguyên cả bốn ứng viên.",
               "", "## Spearman và trung vị kỳ chấm"])
    bang(md, ["Lọc", "Số", "ρ CAGR", "ρ C/M", "CAGR đầu 10%", "CAGR tất cả", "C/M đầu 10%", "C/M tất cả"],
         ([c, d["so"], so(d["spearman"]["cagr"]), so(d["spearman"]["cagr_mdd"]),
           pt(d["dau_10"]["cagr"]), pt(d["tat_ca"]["cagr"]),
           so(d["dau_10"]["cagr_mdd"]), so(d["tat_ca"]["cagr_mdd"])] for c, d in bc["tong_hop"].items()))
    md.append("## Phân vị kỳ chấm")
    bang(md, ["Ứng viên", "CAGR cùng lọc", "C/M cùng lọc", "CAGR gộp", "C/M gộp"],
         ([ten, *(pt(d["phan_vi"][g][k]) for g in ("cung_loc", "gop") for k in DO)]
          for ten, d in bc["ung_vien"].items()))
    cot = ["CAGR chọn", "MDD chọn", "C/M chọn", "CAGR chấm", "MDD chấm", "C/M chấm"]
    md.append("## Trung vị theo thành phần")
    nhan = dict(cach_loc="Lọc", vao="Vào", them="Thêm", ra="Ra", so_ma="Số mã", tran="Trần")
    bang(md, ["Thành phần", "Mức", *cot],
         ([nhan[k], pt(float(v)) if k == "tran" else v, *bo_ba(d["chon"]), *bo_ba(d["cham"])]
          for k, muc in bc["tac_dong"].items() for v, d in muc.items()))
    md.append("## Chỉ thay quy tắc mua thêm")
    for ten, d in bc["ung_vien"].items():
        md.extend(["", "### " + ten_uv(ten, bc["chot"][ten])])
        bang(md, ["Thêm", *cot], ([t, *bo_ba(x["chon"]), *bo_ba(x["cham"])]
                                 for t, x in d["theo_them"].items()))


def md_tung_ma(md, bc):
    md.extend([f"Đủ bốn kỳ trong hợp OD và CL_OD có {bc['so_ma_thiet_ke']} mã, "
               f"còn giao dịch khi chấm có **{bc['so_ma']} mã**. Mỗi kỳ chỉ đếm một lần. "
               "Danh sách cố định một mã, trần 20%, R1 không kích hoạt.",
               "", f"Quy tắc chung **{qt(bc['quy_tac_chung'])}** có hạng trung bình tốt nhất "
               "trên tất cả mã đủ kỳ thiết kế. Mỗi mã xếp 280 quy tắc theo điểm C/M làm trơn, "
               "hoà lấy thứ tự lưới. C/M là CAGR/|MDD|.",
               "", f"Chênh lệch riêng trừ chung, bootstrap ghép cặp theo mã {loc.SO_MAU} mẫu, "
               f"hạt {loc.HAT}. Thắng khi dương. Spearman tính giữa điểm chọn và kết quả chấm "
               "của 280 quy tắc trên từng mã, bỏ tương quan không xác định."])
    bang(md, ["Chỉ số", "Trung bình", "KTC 95%", "Trung vị", "KTC 95%", "Thắng", "ρ TB", "Số mã có ρ"],
         ([NHAN[k], ham(d["trung_binh"]), khoang(d["ktc95_tb"], ham),
           ham(d["trung_vi"]), khoang(d["ktc95_tv"], ham), pt(d["ty_le_thang"]),
           so(bc["spearman"][k]["tb"]), bc["spearman"][k]["so_ma"]]
          for k, d in bc["chenh_lech"].items() for ham in [pt if k == "cagr" else so]))
    bang(md, ["Mã", "Kỳ", "Riêng", "Điểm riêng", "Điểm chung", "CAGR riêng", "CAGR chung",
              "C/M riêng", "C/M chung", "ρ CAGR", "ρ C/M"],
         ([d["ma"], d["so_ky"], qt(d["quy_tac"]), so(d["diem_rieng"]), so(d["diem_chung"]),
           pt(d["rieng"]["cagr"]), pt(d["chung"]["cagr"]), so(d["rieng"]["cagr_mdd"]),
           so(d["chung"]["cagr_mdd"]), *(so(d["spearman"][k]) for k in DO)] for d in bc["tung_ma"]))


def md_hien_tai(md, bc):
    md.extend(["Giá tính bằng đồng. Lợi suất, sụt giảm và độ lệch chuẩn dùng 250 phiên, "
               "quy năm theo 252 phiên. Tăng trưởng lợi nhuận chặn ở ±100%, định giá dùng "
               "ước tính vốn hoá của bộ lọc. Số kỳ tính cả kỳ này trong tám kỳ mới nhất.",
               "", "MA và đỉnh 55 phiên trước dùng giá điều chỉnh. Cột vào chỉ xét tín hiệu. "
               "Lô 100 gồm phí mua ở giá đóng cửa. Cột mô phỏng tính thêm trượt giá, dùng để xét "
               "trần lô đầu và tính ngưỡng. Mức thêm tối thiểu "
               "và bán tối đa là giá đóng cửa thô theo bước giá, giữ nguyên hệ số điều chỉnh. "
               "Ngưỡng MA tính cho nến kế tiếp và thay đổi theo ngày, T5 chỉ xét đúng kỳ. "
               "Đỉnh tăng sẽ kéo ngưỡng R5 lên. T4 không có ngưỡng giá.",
               "", "Ưu tiên bán, chỉ mua khi còn tiền và đủ trần. Khớp mở cửa phiên kế tiếp "
               "nếu giao dịch được. Mô phỏng từng mã hồi cứu trên danh sách cố định, R1 không "
               "kích hoạt. Đối chứng giữ một lô V1/T0/R1 cùng trần. Mẫu này đã biết mã còn "
               "trong danh sách cuối kỳ nên chỉ có giá trị mô tả."])
    for ten, ds in bc["ung_vien"].items():
        md.extend(["", "## " + ten_uv(ten, bc["chot"][ten])])
        bang(md, ["Hạng", "Mã", "Sàn", "Giá thô", "ROE", "Tăng trưởng", "P/E", "P/B",
                  "12 tháng", "MDD", "Độ lệch năm", "Kỳ/8"],
             ([d["hang"], d["ma"], d["san"], tien(d["gia"]), pt(d["roe"]), pt(d["tang_truong"]),
               so(d["pe"]), so(d["pb"]), pt(d["loi_12_thang"]), pt(d["mdd_1_nam"]),
               pt(d["do_lech_nam"]), d["so_ky"]] for d in ds))
        bang(md, ["Mã", "Giá ĐC", "MA20", "MA50", "MA200", "RSI14", "Đỉnh 55", "Vào",
                  "Lô 100", "Mô phỏng", "Đủ trần"],
             ([d["ma"], *(tien(d[k]) for k in ("gia_dc", "ma20", "ma50", "ma200")),
               so(d["rsi14"]), tien(d["dinh55"]), "Đạt" if d["dat_vao"] else "Chưa",
               tien(d["tien_lo_gom_phi"]), tien(d["tien_lo"]), "Có" if d["du_tran"] else "Không"] for d in ds))
        bang(md, ["Mã", "Thêm từ", "Điều kiện thêm", "Bán từ mức này trở xuống", "Điều kiện bán"],
             ([d["ma"], tien(d["gia_them"]), d["dieu_kien_them"], tien(d["gia_ban"]),
               d["dieu_kien_ban"]] for d in ds))
        for ky, nhan in (("chon", "Giai đoạn chọn"), ("cham", "Giai đoạn chấm")):
            md.append("### " + nhan)
            bang(md, ["Mã", "CAGR", "MDD", "Vòng", "Thắng", "CAGR giữ", "MDD giữ"],
                 ([d["ma"], pt(x["cagr"]), pt(x["mdd"]), x["so_vong"],
                   pt(x["ty_le_thang"]) if x["so_vong"] else "—",
                   pt(y["cagr"]), pt(y["mdd"])] for d in ds
                  for x, y in [(d["mo_phong"][ky]["quy_tac"], d["mo_phong"][ky]["giu"])]))


def markdown(bc):
    ten = {"luoi": "Kiểm tra toàn lưới", "ung-vien": "Bốn ứng viên đã khoá",
           "tung-ma": "Quy tắc riêng từng mã", "hien-tai": "Danh sách tại ngày " + bc["cham"][1]}
    md = ["# " + ("THỬ · " if bc["thu"] else "") + ten[bc["lenh"]], "",
          f"Chọn từ {bc['chon'][0]} đến {bc['chon'][1]}. Chấm từ {bc['cham'][0]} đến {bc['cham'][1]}.",
          "", "Mô phỏng với 100 triệu đồng, mỗi lần mua 100 cổ phiếu. "
          "Phí mỗi chiều 0,15%, thuế bán 0,1%, trượt giá cơ sở 0,1%.", ""]
    if bc["thu"]:
        md.extend(["**Chỉ thử đường chạy.** Bốn cấu hình khóa sẵn đã dùng cả thiết kế đến 2021. "
                   "Kết quả thử không phải bằng chứng ngoài mẫu.", ""])
    {"luoi": md_luoi, "ung-vien": md_ung_vien, "tung-ma": md_tung_ma,
     "hien-tai": md_hien_tai}[bc["lenh"]](md, bc)
    return "\n".join(md) + "\n"


if __name__ == "__main__":
    main()
