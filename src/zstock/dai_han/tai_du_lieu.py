"""Chạy lần lượt gia, chi-so, bctc và gop bằng python -m zstock.dai_han.tai_du_lieu.

Các lô .json.gz là danh sách bản ghi. Giá giữ nguyên nghìn đồng, giá trị
giao dịch tính bằng đồng. gia.pkl chứa {mã: {tên cột: dãy theo ngày}},
date là chuỗi ISO, floor là tên sàn, các cột số là array('d'), thiếu là NaN.
Chỉ dùng pickle.load với tệp do chính mình tạo.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import pickle
import re
import sys
import threading
import time
from array import array
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from statistics import median
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ..data_ssi import URL_SSI_HISTORY, URL_VNDIRECT_HISTORY, USER_AGENT

THU_MUC = Path(__file__).resolve().parents[3] / "data" / "dai_han"
TU, DEN = date(2014, 7, 1), date(2026, 12, 22)
API = "https://api-finfo.vndirect.com.vn/v4/"
COT_SO = ("basicPrice ceilingPrice floorPrice open high low close adOpen adHigh "
          "adLow adClose nmVolume nmValue ptValue").split()
COT_GIA = ["code", "date", "floor", *COT_SO]
COT_BCTC = "code itemCode modelType fiscalDate numericValue createdDate modifiedDate".split()
CHI_TIEU = "23000,23003,14000,14110,14140,13000,12700,21001,32000"


class BoTai:
    """Dùng chung một đồng hồ cho tất cả luồng, cả khi thử lại."""

    def __init__(self):
        self.khoa = threading.Lock()
        self.lan_sau = 0.0

    def lay(self, url):
        yeu_cau = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        for lan in range(6):
            with self.khoa:
                cho = self.lan_sau - time.monotonic()
                if cho > 0:
                    time.sleep(cho)
                self.lan_sau = time.monotonic() + 0.3
            try:
                with urlopen(yeu_cau, timeout=30) as tra_loi:
                    return tra_loi.read()
            except HTTPError as loi:
                loi.close()
                if lan == 5 or not (loi.code == 429 or 500 <= loi.code < 600):
                    raise
            except (TimeoutError, URLError) as loi:
                if lan == 5 or (isinstance(loi, URLError) and not isinstance(loi.reason, TimeoutError)):
                    raise
            time.sleep(2 ** lan)


@contextmanager
def ghi_an_toan(dich):
    dich.parent.mkdir(parents=True, exist_ok=True)
    tam = NamedTemporaryFile(dir=dich.parent, delete=False)
    try:
        with tam:
            yield tam
        Path(tam.name).replace(dich)
    finally:
        Path(tam.name).unlink(missing_ok=True)


def ghi_json(dich, du_lieu):
    noi_dung = json.dumps(du_lieu, ensure_ascii=False, allow_nan=False,
                          indent=None if dich.suffix == ".gz" else 2).encode()
    with ghi_an_toan(dich) as tep:
        tep.write(gzip.compress(noi_dung, compresslevel=3) if dich.suffix == ".gz" else noi_dung)


def phan_trang(tai, bang, loc, kich_thuoc, cot):
    ket_qua = []
    tong = None
    trang = 1
    while True:
        tham_so = urlencode(dict(q=loc, size=kich_thuoc, page=trang), safe=":,~")
        phan_hoi = tai.lay(API + bang + "?" + tham_so).decode()
        goi = json.loads(phan_hoi)
        if not isinstance(goi, dict) or "totalElements" not in goi:
            raise ValueError(f"Trang {trang} thiếu totalElements: {phan_hoi[:200]}")
        if tong is None:
            tong = goi["totalElements"]
        if type(tong) is not int or tong < 0 or tong != goi["totalElements"]:
            raise ValueError("totalElements không hợp lệ hoặc thay đổi giữa các trang")
        dong = goi["data"]
        if not isinstance(dong, list):
            raise ValueError("data không phải danh sách")
        ket_qua.extend({k: d.get(k) for k in cot} for d in dong)
        if len(ket_qua) == tong:
            return ket_qua
        if not dong or len(ket_qua) > tong or trang >= goi.get("totalPages", tong + 1):
            raise ValueError(f"Nhận {len(ket_qua)} dòng, totalElements={tong}")
        trang += 1


def cac_lo():
    ngay = TU
    while ngay <= DEN:
        dau = ngay
        for _ in range(5):
            cuoi = ngay
            ngay += timedelta(days=1)
            while ngay.weekday() >= 5:
                ngay += timedelta(days=1)
            if ngay > DEN:
                break
        yield dau.isoformat(), cuoi.isoformat()


def kiem_tra_gia(dong, dau, cuoi):
    da_gap = set()
    for d in dong:
        khoa = d["code"], d["date"]
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", d["code"] or "")
                or not dau <= d["date"] <= cuoi or khoa in da_gap):
            raise ValueError(f"Mã/ngày sai hoặc trùng {khoa}")
        da_gap.add(khoa)


def tai_gia(tai, dich, dau, cuoi):
    loc = f"type:STOCK~date:gte:{dau}~date:lte:{cuoi}"
    dong = phan_trang(tai, "stock_prices", loc, 9500, COT_GIA)
    kiem_tra_gia(dong, dau, cuoi)
    ghi_json(dich, dong)


def tai_chi_so(tai, dich, dau, cuoi):
    moc = datetime.combine(dau, datetime.min.time(), tzinfo=timezone.utc)
    tu_ts = int(moc.timestamp())
    den_ts = tu_ts + ((cuoi - dau).days + 1) * 86400 - 1
    loi = []
    for nguon, mau in [("SSI", URL_SSI_HISTORY), ("VNDirect", URL_VNDIRECT_HISTORY)]:
        try:
            goi = json.loads(tai.lay(mau.format(ma="VNINDEX", tu_ts=tu_ts, den_ts=den_ts)))
            if nguon == "SSI":
                if goi["code"] != "SUCCESS":
                    raise ValueError(goi["code"])
                goi = goi["data"]
            elif goi["s"] != "ok":
                raise ValueError(goi["s"])
            diem = {}
            for ts, gia in zip(goi["t"], goi["c"], strict=True):
                ngay = datetime.fromtimestamp(int(ts), timezone.utc).date()
                if dau <= ngay <= cuoi:
                    gia = float(gia)
                    if not 0 < gia < math.inf:
                        raise ValueError(f"VNINDEX sai {ngay}")
                    khoa = ngay.isoformat()
                    if khoa in diem:
                        cu = Decimal(str(diem[khoa]))
                        if abs(Decimal(str(gia)) - cu) * 10000 >= cu:
                            raise ValueError(f"VNINDEX trùng {ngay} khác giá: {cu} và {gia}")
                        print(f"Cảnh báo: {nguon} trùng VNINDEX {ngay}, giữ giá {cu}", flush=True)
                        continue
                    diem[khoa] = gia
            if not diem:
                raise ValueError("Thiếu VNINDEX")
        except Exception as exc:
            loi.append(f"{nguon} {exc}")
            print(loi[-1], flush=True)
            continue
        ghi_json(dich, [{"date": n, "close": diem[n], "nguon": nguon} for n in sorted(diem)])
        return
    raise ValueError(" / ".join(loi))


def doc_gia(goc):
    for dau, cuoi in cac_lo():
        dich = goc / "gia" / f"{dau}_{cuoi}.json.gz"
        with gzip.open(dich, "rt", encoding="utf-8") as tep:
            dong = json.load(tep)
        kiem_tra_gia(dong, dau, cuoi)
        yield from sorted(dong, key=lambda d: d["date"])


def chon_ma(goc):
    cua_so = defaultdict(lambda: deque(maxlen=20))
    dat = set()
    for d in doc_gia(goc):
        ma = d["code"]
        if ma in dat:
            continue
        gia_tri = cua_so[ma]
        gia_tri.append(float(d["nmValue"] or 0))
        if len(gia_tri) == 20 and median(gia_tri) >= 3_000_000_000:
            dat.add(ma)
    return sorted(dat)


def tai_bctc(tai, dich, nhom):
    loc = f"code:{nhom}~reportType:QUARTER~itemCode:{CHI_TIEU}~fiscalDate:gte:2013-01-01"
    dong = phan_trang(tai, "financial_statements", loc, 5000, COT_BCTC)
    da_gap = set()
    for d in dong:
        khoa = d["code"], d["itemCode"], d["modelType"], d["fiscalDate"]
        if khoa in da_gap:
            raise ValueError(f"BCTC trùng {khoa}")
        da_gap.add(khoa)
    ghi_json(dich, dong)


def tai_mau(tai, dich, ma):
    noi_dung = tai.lay(API + f"financial_models?q=codeList:{ma}&size=1000")
    json.loads(noi_dung)
    with ghi_an_toan(dich) as tep:
        tep.write(noi_dung)


def cac_nam():
    for nam in range(TU.year, DEN.year + 1):
        yield max(TU, date(nam, 1, 1)), min(DEN, date(nam, 12, 31))


def cong_viec(lenh, goc):
    if lenh == "gia":
        for dau, cuoi in cac_lo():
            yield goc / "gia" / f"{dau}_{cuoi}.json.gz", tai_gia, (dau, cuoi)
    elif lenh == "chi-so":
        for dau, cuoi in cac_nam():
            yield goc / "chi-so" / f"{dau.year}.json.gz", tai_chi_so, (dau, cuoi)
    else:
        danh_sach = chon_ma(goc)
        for ma in ("VCB", "SSI", "BVH"):
            yield goc / "bctc" / f"mau_{ma}.json", tai_mau, (ma,)
        for i in range(0, len(danh_sach), 7):
            nhom = ",".join(danh_sach[i:i + 7])
            yield goc / "bctc" / f"{nhom}.json.gz", tai_bctc, (nhom,)


def tao_cot():
    return {"date": [], "floor": [], **{k: array("d") for k in COT_SO}}


def gop(goc):
    lich = {}
    for dau, _ in cac_nam():
        with gzip.open(goc / "chi-so" / f"{dau.year}.json.gz", "rt", encoding="utf-8") as tep:
            for d in json.load(tep):
                lich[d["date"]] = len(lich)
    ngay_gia = set()
    ma_nam = defaultdict(set)
    gia = defaultdict(tao_cot)
    su_kien = set()
    bat_thuong = []
    so_khong = 0
    for d in doc_gia(goc):
        ma, ngay, san = d["code"], sys.intern(d["date"]), d["floor"]
        ngay_gia.add(ngay)
        ma_nam[ngay[:4]].add(ma)
        cot = gia[ma]
        cot["date"].append(ngay)
        cot["floor"].append(sys.intern(san) if san else None)
        for k in COT_SO:
            cot[k].append(float(d[k]) if d[k] not in (None, "") else math.nan)
        dong, dieu_chinh = cot["close"], cot["adClose"]
        if dong[-1] == 0 or dieu_chinh[-1] == 0:
            so_khong += 1
        if len(dong) < 2 or not (dieu_chinh[-2] > 0 and dieu_chinh[-1] > 0):
            continue
        if dong[-2] > 0 and dong[-1] > 0:
            ty_le = (dieu_chinh[-1] / dong[-1]) / (dieu_chinh[-2] / dong[-2])
            if ty_le < 0.95 or ty_le > 1.05:
                su_kien.add(ma)
        truoc = cot["date"][-2]
        thay_doi = dieu_chinh[-1] / dieu_chinh[-2] - 1
        if (san in ("HOSE", "HSX") and cot["floor"][-2] in ("HOSE", "HSX")
                and lich.get(ngay, -1) == lich.get(truoc, -3) + 1 and abs(thay_doi) > 0.25):
            bat_thuong.append(dict(code=ma, date=ngay, ngay_truoc=truoc,
                                   adClose_truoc=dieu_chinh[-2], adClose=dieu_chinh[-1],
                                   thay_doi_pct=100 * thay_doi))
    bat_thuong.sort(key=lambda d: -abs(d["thay_doi_pct"]))
    bao_cao = {
        "so_ngay": len(ngay_gia), "so_ma": len(gia),
        "theo_nam": {str(n.year): {
            "so_ma": len(ma_nam[str(n.year)]),
            "so_ngay": sum(x.startswith(str(n.year)) for x in ngay_gia),
        } for n, _ in cac_nam()},
        "ngay_thieu": sorted(lich.keys() - ngay_gia),
        "so_dong_close_hoac_adClose_bang_0": so_khong,
        "so_ma_nhay_he_so_tren_5_pct": len(su_kien),
        "hose_tren_25_pct": bat_thuong[:20],
    }
    with ghi_an_toan(goc / "gia.pkl") as tep:
        pickle.dump(dict(gia), tep, protocol=pickle.HIGHEST_PROTOCOL)
    ghi_json(goc / "chat_luong.json", bao_cao)
    print(f"Đã gộp {len(ngay_gia)} ngày, {len(gia)} mã. Xem {goc / 'chat_luong.json'}", flush=True)


def chay(lenh, goc, luong):
    tai = BoTai()
    loi = {}
    viec = list(cong_viec(lenh, goc))
    with ThreadPoolExecutor(max_workers=luong) as nhom:
        dang_tai = {nhom.submit(ham, tai, dich, *doi_so): dich
                    for dich, ham, doi_so in viec if not dich.is_file()}
        bo_qua = len(viec) - len(dang_tai)
        print(f"Bỏ qua {bo_qua}/{len(viec)} lô đã có", flush=True)
        for i, tac_vu in enumerate(as_completed(dang_tai), bo_qua + 1):
            ten = dang_tai[tac_vu].name
            try:
                tac_vu.result()
            except Exception as exc:
                loi[ten] = repr(exc)
            print(f"[{i}/{len(viec)}] {ten} {loi.get(ten, 'xong')}", flush=True)
    ghi_json(goc / f"loi_{lenh}.json", loi)
    return int(bool(loi))


def main(tham_so=None):
    lenh = argparse.ArgumentParser(description=__doc__)
    lenh.add_argument("tac_vu", choices=["gia", "chi-so", "bctc", "gop"])
    lenh.add_argument("--thu-muc", type=Path, default=THU_MUC)
    lenh.add_argument("--luong", type=int, default=3)
    args = lenh.parse_args(tham_so)
    if args.luong < 1:
        lenh.error("--luong phải dương")
    try:
        if args.tac_vu == "gop":
            gop(args.thu_muc)
            return 0
        return chay(args.tac_vu, args.thu_muc, args.luong)
    except Exception as exc:
        print(f"Lỗi {args.tac_vu} — {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
