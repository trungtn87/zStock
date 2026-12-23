"""Tín hiệu trên nến đã đóng. Giá trong các quy tắc đều đã điều chỉnh."""
from dataclasses import dataclass
from itertools import product

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from ..backtest.rules import rsi_series


@dataclass(frozen=True, slots=True)
class CauHinh:
    vao: str = "V1"
    them: str = "T0"
    ra: str = "R1"
    so_ma: int = 8
    tran: float = .12

    def __post_init__(self):
        if self.vao not in VAO or self.them not in THEM or self.ra not in RA:
            raise ValueError("Sai tên quy tắc")
        if self.so_ma < 1 or not 0 < self.tran <= 1:
            raise ValueError("Sai giới hạn danh mục")


def luoi():
    them = [f"T{i}" for i in range(7)]
    return [CauHinh(*bo) for bo in product(VAO, them, RA, (8, 12), (.12, .20))]


# Gói các điều kiện chỉ phụ thuộc vào giá thành cờ để dùng lại cho cả lưới.
VAO = {f"V{i}": 1 << (i - 1) for i in range(1, 6)}
MA20, MA50, MA200, QUA_BAN, RSI35, DUOI_200, BB = (1 << i for i in range(5, 12))


def _cuon(x, n, ham=np.mean):
    kq = np.full(len(x), np.nan)
    if len(x) >= n:
        kq[n-1:] = ham(sliding_window_view(x, n), axis=1)
    return kq


def tin_hieu(dong, cao):
    """V3 vượt đỉnh cao nhất của 55 nến trước, không kể nến đang xét."""
    ma20, ma50, ma200 = (_cuon(dong, n) for n in (20, 50, 200))
    rsi = np.asarray(rsi_series(dong.tolist()), dtype=float)
    dinh = np.r_[np.nan, _cuon(cao, 55, np.max)[:-1]]
    tren = ma20 + 2 * _cuon(dong, 20, np.std)
    dieu_kien = {
        VAO["V1"]: dong > 0,
        VAO["V2"]: (dong > ma200) & (rsi <= 45),
        VAO["V3"]: dong > dinh,
        VAO["V4"]: rsi <= 30,
        VAO["V5"]: (dong > ma200) & (dong > ma50),
        MA20: dong > ma20, MA50: dong > ma50, MA200: dong > ma200,
        QUA_BAN: rsi <= 30, RSI35: rsi <= 35,
        DUOI_200: dong < .97 * ma200, BB: dong >= tren - 1e-10,
    }
    co = np.zeros(len(dong), dtype=np.uint16)
    for bit, dat in dieu_kien.items():
        co[dat] |= bit
    return co


# v là vị thế, g là giá đóng, c là các cờ, ds là còn trong danh sách,
# i là phiên tín hiệu, lai là tỷ suất ròng trên giá vốn còn giữ.
def t1(v, g, c, ds, i, lai):
    return g <= .90 * v.gia_cuoi


def t2(v, g, c, ds, i, lai):
    return ds and c & MA20 and t1(v, g, c, ds, i, lai)


def t3(v, g, c, ds, i, lai):
    return c & MA50 and g >= 1.08 * v.gia_cuoi


def t4(v, g, c, ds, i, lai):
    # Nếu không khớp, bỏ kỳ này và đợi kỳ kế tiếp.
    return ds and (i + 1 - v.lan_cuoi) % 10 == 0


def t5(v, g, c, ds, i, lai):
    return c & MA200 and t4(v, g, c, ds, i, lai)


def t6(v, g, c, ds, i, lai):
    return c & RSI35 and g <= .93 * v.gia_cuoi


def bb_rsi30(v, g, c, ds, i, lai):
    return v.so_mua < 3 and lai <= -.05 + 1e-12 and c & QUA_BAN


THEM = dict(T0=None, T1=t1, T2=t2, T3=t3, T4=t4, T5=t5, T6=t6, BB=bb_rsi30)


# Trả nguyên nhân để phân biệt chốt nửa, thoát vì danh sách và cắt lỗ.
def r1(v, g, c, ds, lai):
    return None if ds else "R1"


def r2(v, g, c, ds, lai):
    return "R2" if c & DUOI_200 else None


def r3(v, g, c, ds, lai):
    return "R3" if g <= .80 * v.dinh else None


def r4(v, g, c, ds, lai):
    if lai >= .25 - 1e-12 or (lai >= .03 - 1e-12 and c & BB):
        return "R4"


def r5(*args):
    return r3(*args) or r1(*args)


def r6(*args):
    return r2(*args) or r1(*args)


def r7(v, g, c, ds, lai):
    return "R7" if lai <= -.15 + 1e-12 else r1(v, g, c, ds, lai)


def r8(v, g, c, ds, lai):
    thoat = r5(v, g, c, ds, lai)
    if thoat:
        return thoat
    if not v.da_chot and lai >= .30 - 1e-12:
        return "R8"


RA = dict(R1=r1, R2=r2, R3=r3, R4=r4, R5=r5, R6=r6, R7=r7, R8=r8)
