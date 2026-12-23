"""Mô phỏng theo phiên, giá đầu vào nghìn đồng, tiền và lãi lỗ đầu ra đồng.

Chốt danh sách và tín hiệu sau đóng cửa, khớp sáng hôm sau. Ưu tiên bán,
mua thêm rồi mở vị thế theo thứ hạng. Trần dùng NAV đã biết cuối hôm trước.
"""
from __future__ import annotations

import json
import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import numpy as np

from .quy_tac_dh import RA, THEM, VAO, CauHinh, tin_hieu

GOC = Path(__file__).resolve().parents[3]
KET_QUA = GOC / "build" / "dai_han"
DAU, CUOI = "2015-07-01", "2021-12-31"
DAU_KD, CUOI_KD = "2022-01-01", "2026-12-22"
VON = 100_000_000.


@dataclass(frozen=True, slots=True)
class ChiPhi:
    phi_mua: float = .0015
    phi_ban: float = .0015
    thue: float = .001
    truot: float = .001
    mat_gia: int = 60
    lai_nam: float = 0.

    def __post_init__(self):
        if (not all(0 <= x < 1 for x in (self.phi_mua, self.phi_ban, self.thue, self.truot))
                or self.phi_ban + self.thue >= 1 or self.mat_gia < 1
                or not 0 <= self.lai_nam < math.inf):
            raise ValueError("Chi phí, lãi suất hoặc số phiên mất giá không hợp lệ")


@dataclass
class ThiTruong:
    ngay: list[str]
    ma: list[str]
    bang: dict[str, np.ndarray]
    kiem_dinh: bool


def chuan_bi(gia, lich=None, *, den=CUOI, tham_so=()):
    """Cắt trước khi tính chỉ báo. Lịch chung vẫn chạy khi một mã ngừng giao dịch."""
    if date.fromisoformat(den).isoformat() != den:
        raise ValueError("Ngày phải theo dạng YYYY-MM-DD")
    if den > CUOI_KD:
        raise ValueError("Vượt ngày cuối kiểm định")
    if den > CUOI:
        if isinstance(tham_so, str) or "--mo-kiem-dinh" not in tham_so:
            raise ValueError("Kiểm định bị khoá, cần --mo-kiem-dinh")
        KET_QUA.mkdir(parents=True, exist_ok=True)
        with (KET_QUA / "nhat_ky_mo_kiem_dinh.txt").open("a", encoding="utf-8") as tep:
            print(datetime.now().astimezone().isoformat(), "quet_luoi",
                  json.dumps(list(tham_so)), den, file=tep)
    if lich is None:
        lich = {n for cot in gia.values() for n in cot["date"][:bisect_right(cot["date"], den)]}
    ngay = sorted(n for n in lich if n <= den)
    if not ngay:
        raise ValueError("Không có phiên giao dịch")
    stt = {n: i for i, n in enumerate(ngay)}
    ma = sorted(m for m, cot in gia.items() if cot["date"] and cot["date"][0] <= den)
    n = len(ngay)
    # Mỗi mã một đoạn liên tiếp, chia sẻ chỉ đọc giữa các tiến trình qua mmap.
    bang = {k: np.zeros(len(ma) * n, dtype=t) for k, t in (
        ("dong", "d"), ("mo", "d"), ("don_vi", "d"), ("mo_dc", "d"),
        ("co", "H"), ("ngung", "i"), ("thanh_khoan", "d"))}
    phien = np.arange(n)
    for j, m in enumerate(ma):
        cot = gia[m]
        so = bisect_right(cot["date"], den)
        vi_tri = np.array([stt.get(d, -1) for d in cot["date"][:so]])
        def lay(k):
            return np.asarray(cot[k][:so], dtype=float)

        tho, dc, kl = lay("close"), lay("adClose"), lay("nmVolume")
        dat = (vi_tri >= 0) & (tho > 0) & (dc > 0) & (kl > 0) & np.isfinite(dc + tho)
        if not dat.any():
            bang["ngung"][j*n:(j+1)*n] = n + 1
            continue
        i = vi_tri[dat]
        o = j*n + i
        doan = slice(j*n, (j+1)*n)
        dong = dc[dat]
        cao = lay("adHigh")[dat]
        bang["co"][o] = tin_hieu(dong, np.where(cao > 0, cao, np.nan))
        # Chỉ chuyển tiếp giá đánh dấu, tuyệt đối không chuyển tiếp lệnh khớp.
        cuoi = np.full(n, -1)
        cuoi[i] = i
        np.maximum.accumulate(cuoi, out=cuoi)
        bang["ngung"][doan] = np.where(cuoi < 0, n + 1, phien - cuoi)
        bang["dong"][o] = dong * 1000
        bang["dong"][doan] = np.where(cuoi < 0, 0., bang["dong"][doan][cuoi])
        mo, mo_dc = lay("open")[dat], lay("adOpen")[dat]
        hop_le = (mo > 0) & (mo_dc > 0) & np.isfinite(mo + mo_dc)
        mua = hop_le & (mo < lay("ceilingPrice")[dat])
        ban = hop_le & (mo > lay("floorPrice")[dat])
        bang["mo"][o] = np.where(mua, mo * 1000, 0.)
        bang["don_vi"][o] = 100 * tho[dat] / dong
        # Dấu âm đánh dấu không thể bán, vẫn dùng được adOpen để ghi giá mua.
        bang["mo_dc"][o] = np.where(hop_le, np.where(ban, 1, -1) * mo_dc * 1000, 0.)
        if "nmValue" in cot:
            gt = np.zeros(n)
            gt[i] = np.nan_to_num(lay("nmValue")[dat], nan=0.)
            tong = np.cumsum(gt)
            tong[20:] -= tong[:-20].copy()
            bang["thanh_khoan"][doan] = tong / 20
    return ThiTruong(ngay, ma, bang, den > CUOI)


def xep_hang(tt, danh_sach):
    """Chỉ số i chỉ danh sách đã biết trước mở cửa i, kể cả chốt cuối tuần."""
    n = len(tt.ngay)
    ma = {m: j*n for j, m in enumerate(tt.ma)}
    lich = [({}, (), None)] * n
    for ngay, ds in sorted(danh_sach.items()):
        i = bisect_right(tt.ngay, ngay)
        if i >= n:
            continue
        hang = dict.fromkeys(ma[m] for m in ds if m in ma)
        lich[i:] = [({m: j for j, m in enumerate(hang)}, tuple(hang), ngay)] * (n-i)
    return lich


@dataclass(slots=True)
class ViThe:
    don_vi: float = 0.
    von: float = 0.
    dinh: float = 0.
    gia_cuoi: float = 0.
    lan_cuoi: int = 0
    so_mua: int = 0
    da_chot: bool = False
    lai_vong: float = 0.
    cho_ve: list = field(default_factory=list)
    cho_ban: float = 0.
    ly_do: str = ""
    bao_ban: int = 0


def thong_ke(ngay, nav, ty_trong, so_lenh, thang, vong):
    """CAGR theo lịch, độ lệch chuẩn lợi suất ngày quy năm theo 252 phiên."""
    duong = np.r_[VON, nav]
    nam = ((date.fromisoformat(ngay[-1]) - date.fromisoformat(ngay[0])).days + 1) / 365.25
    cagr = float((duong[-1] / VON) ** (1/nam) - 1)
    mdd = float(np.min(duong / np.maximum.accumulate(duong) - 1))
    loi_suat = np.divide(np.diff(duong), duong[:-1], out=np.zeros(len(nav)), where=duong[:-1] > 0)
    lai_nam = {}
    moc = VON
    for i, d in enumerate(ngay):
        if i == len(ngay)-1 or ngay[i+1][:4] != d[:4]:
            lai_nam[d[:4]] = nav[i] - moc
            moc = nav[i]
    return dict(cagr=cagr, tong_lai=nav[-1]-VON, mdd=mdd,
                cagr_mdd=cagr / abs(mdd) if mdd else 0.,
                do_lech_nam=float(loi_suat.std() * math.sqrt(252)),
                ty_trong=ty_trong / len(nav), so_lenh=so_lenh, so_vong=vong,
                ty_le_thang=thang / vong if vong else 0., lai_nam=lai_nam)


def mo_phong(tt, lich, cau_hinh=CauHinh(), *, tu=DAU, phi=ChiPhi(), chi_tiet=False):
    """Nhận thị trường từ chuan_bi và lịch từ xep_hang. Bán phần đã về trước."""
    ngay = tt.ngay
    dau_ky, cuoi_ky = (DAU_KD, CUOI_KD) if tt.kiem_dinh else (DAU, CUOI)
    if not dau_ky <= tu <= cuoi_ky or ngay[-1] > cuoi_ky:
        raise ValueError("Sai giai đoạn hoặc kiểm định bị khoá")
    dau = bisect_left(ngay, tu)
    n = len(ngay)
    if dau >= n:
        raise ValueError("Không có phiên trong giai đoạn")
    dong, mo, dv, mo_dc, co, ngung = (tt.bang[k].data for k in (
        "dong", "mo", "don_vi", "mo_dc", "co", "ngung"))
    vao, them, ra = VAO[cau_hinh.vao], THEM[cau_hinh.them], RA[cau_hinh.ra]
    he_mua = 100 * (1 + phi.truot) * (1 + phi.phi_mua)
    rong = 1 - phi.phi_ban - phi.thue
    he_ban = (1 - phi.truot) * rong
    tien = nav = VON
    cho_tien = [0.] * (n+3)
    giu, nghi, cho_ban = {}, {}, set()
    lai_ma = defaultdict(float)
    mua_them, so, duong, nhat_ky = [], [], [], []
    thang = vong = so_lenh = 0
    ty_trong = lai_tien = 0.

    def ghi(m, bao, loai, ly_do, luong, tien_rong):
        so.append(dict(ngay=ngay[i], bao=ngay[bao] if bao >= 0 else lich[i][2],
                       ma=tt.ma[m//n], loai=loai, ly_do=ly_do,
                       so_co=100 if loai == "mua" else luong * 100 / dv[m+i],
                       don_vi=luong, tien_rong=tien_rong))

    for i in range(dau, n):
        if phi.lai_nam and i > dau:
            cach = (date.fromisoformat(ngay[i]) - date.fromisoformat(ngay[i-1])).days
            lai = tien * ((1+phi.lai_nam) ** (cach/365.25) - 1)
            tien += lai
            lai_tien += lai
        tien += cho_tien[i]
        tran = nav * cau_hinh.tran
        for m in tuple(cho_ban):
            v = giu[m]
            gia = mo_dc[m+i]
            if gia <= 0:
                continue
            v.cho_ve = [(d, sl) for d, sl in v.cho_ve if d > i]
            luong = min(v.cho_ban, v.don_vi - sum(sl for d, sl in v.cho_ve))
            if luong <= 1e-9:
                continue
            thu = luong * gia * he_ban
            cho_tien[i+3] += thu
            von = v.von * (luong / v.don_vi)
            v.von -= von
            v.don_vi -= luong
            v.cho_ban -= luong
            v.lai_vong += thu - von
            lai_ma[m] += thu - von
            so_lenh += 1
            if chi_tiet:
                ghi(m, v.bao_ban, "ban", v.ly_do, luong, thu)
            if v.cho_ban <= 1e-9:
                cho_ban.remove(m)
                v.da_chot = True
            if v.don_vi <= 1e-9:
                nghi[m] = i + (21 if v.ly_do in ("R2", "R3", "R7") else 1)
                vong += 1
                thang += v.lai_vong > 0
                del giu[m]

        hang, ds, _ = lich[i]
        # Chỉ các mã chưa giữ cuối phiên t mới được mở vị thế sáng t+1.
        for la_them, ung_vien in ((True, mua_them), (False, ds)):
            for m in ung_vien:
                if not la_them:
                    if len(giu) >= cau_hinh.so_ma:
                        break
                    if m in giu or nghi.get(m, 0) > i:
                        continue
                    if vao != VAO["V1"] and (not i or not co[m+i-1] & vao):
                        continue
                k = m+i
                chi = mo[k] * he_mua
                if not 0 < chi <= tien or chi + (giu[m].von if la_them else 0.) > tran:
                    continue
                if not la_them:
                    giu[m] = ViThe()
                v = giu[m]
                tien -= chi
                v.von += chi
                v.don_vi += dv[k]
                v.cho_ve = [(d, sl) for d, sl in v.cho_ve if d > i]
                v.cho_ve.append((i+3, dv[k]))
                v.gia_cuoi = abs(mo_dc[k]) * (1 + phi.truot)
                v.lan_cuoi = i
                v.so_mua += 1
                so_lenh += 1
                if chi_tiet:
                    ghi(m, i-1, "mua", cau_hinh.them if la_them else cau_hinh.vao, dv[k], -chi)

        # Danh sách chốt hôm nay dùng cho lệnh ngày mai.
        hang = lich[i+1][0] if i+1 < n else hang
        mua_them = []
        co_phieu = 0.
        for m, v in giu.items():
            k = m+i
            g = dong[k] if ngung[k] < phi.mat_gia else 0.
            gt = v.don_vi * g * rong
            co_phieu += gt
            if m in cho_ban and v.ly_do != "R8":
                continue
            if g > v.dinh:
                v.dinh = g
            trong = m in hang
            lai = gt / v.von - 1
            c = co[k]
            ly_do = ra(v, g, c, trong, lai)
            if ly_do and (m not in cho_ban or ly_do != "R8"):
                v.ly_do, v.bao_ban = ly_do, i
                v.cho_ban = v.don_vi * (.5 if ly_do == "R8" else 1.)
                cho_ban.add(m)
            elif (them and c and m not in cho_ban and not v.da_chot
                  and them(v, g, c, trong, i, lai)):
                mua_them.append(m)
        if len(mua_them) > 1:
            mua_them.sort(key=lambda m: hang.get(m, len(hang)))
        phai_thu = cho_tien[i+1] + cho_tien[i+2] + cho_tien[i+3]
        nav = tien + phai_thu + co_phieu
        if not (tien >= 0 and math.isfinite(nav)):
            raise ArithmeticError(f"Sai số dư ngày {ngay[i]}")
        duong.append(nav)
        ty_trong += co_phieu / nav if nav else 0.
        if chi_tiet:
            nhat_ky.append(dict(ngay=ngay[i], nav=nav, tien=tien, cho_ve=phai_thu,
                                co_phieu=co_phieu, so_ma=len(giu)))

    for m, v in giu.items():
        k = m+n-1
        lai_ma[m] += (v.don_vi * dong[k] * rong if ngung[k] < phi.mat_gia else 0.) - v.von
    dong_gop = {tt.ma[m//n]: x for m, x in lai_ma.items()}
    if lai_tien:
        dong_gop["TIEN_MAT"] = lai_tien
    if not math.isclose(nav, VON + math.fsum(dong_gop.values()), abs_tol=.01, rel_tol=1e-12):
        raise ArithmeticError("NAV cuối không khớp tổng đóng góp")
    kq = thong_ke(ngay[dau:], duong, ty_trong, so_lenh, thang, vong)
    kq["dong_gop"] = dong_gop
    if chi_tiet:
        kq.update(so_lenh_khop=so, nav_ngay=nhat_ky)
    return kq
