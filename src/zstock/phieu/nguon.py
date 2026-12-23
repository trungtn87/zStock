"""Tải dữ liệu công khai cho phiếu. Bản quét của Z Stock chỉ được đọc, không bao giờ ghi."""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from ..data_ssi import SsiProvider
from ..dai_han.sang_loc import chi_so_bctc, doc_bctc, tam_quy
from ..dai_han.tai_du_lieu import BoTai, phan_trang

VN = timezone(timedelta(hours=7))
GOC = Path(__file__).resolve().parents[3] / "data"
CAFEF = "https://cafef.vn"
COT_GIA = "code date floor open close adOpen adClose nmVolume nmValue".split()


def thu_muc() -> Path:
    p = Path(os.environ.get("ZSTOCK_PHIEU") or GOC / "phieu")
    p.mkdir(parents=True, exist_ok=True)
    return p


def thu_muc_quet() -> Path:
    goc = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(os.environ.get("ZSTOCK_QUET") or Path(goc) / "z-stock" / "scanner")


def ban_quet(folder: Path) -> dict:
    """Bản quét mới nhất do Z Stock đã lưu."""
    tep = sorted(p for p in folder.glob("*.json") if re.fullmatch(r"\d{4}-\d\d-\d\d", p.stem))
    if not tep:
        raise FileNotFoundError("Chưa có bản quét nào của Z Stock. Hãy chạy quét sau 15h05.")
    ban = json.loads(tep[-1].read_text(encoding="utf-8"))
    if ban["day"] != tep[-1].stem:
        raise ValueError("Ngày trong bản quét không khớp tên tệp.")
    return ban


def _nhom(ma, n):
    ma = sorted(ma)
    return [ma[i:i + n] for i in range(0, len(ma), n)]


def gia(tai, ma, tu, den) -> dict:
    """{mã: [nến theo ngày]}. Cả chuỗi điều chỉnh của một mã đến từ cùng một lần tải."""
    ra = {m: [] for m in ma}
    for nhom in _nhom(ma, 30):
        loc = f"code:{','.join(nhom)}~type:STOCK~date:gte:{tu}~date:lte:{den}"
        for d in phan_trang(tai, "stock_prices", loc, 9500, COT_GIA):
            ra[d["code"]].append(d)
    for ds in ra.values():
        ds.sort(key=lambda d: d["date"])
    return ra


def pe(tai, ma, tu, den) -> dict:
    ra = {m: {} for m in ma}
    for nhom in _nhom(ma, 22):
        loc = f"ratioCode:PRICE_TO_EARNINGS~code:{','.join(nhom)}~reportDate:gte:{tu}~reportDate:lte:{den}"
        for d in phan_trang(tai, "ratios", loc, 9500, ("code", "reportDate", "value")):
            ra[d["code"]][d["reportDate"]] = d["value"]
    return ra


def khoi_ngoai(tai, ma, tu, den) -> dict:
    ra = {m: {} for m in ma}
    for nhom in _nhom(ma, 50):
        loc = f"code:{','.join(nhom)}~tradingDate:gte:{tu}~tradingDate:lte:{den}"
        for d in phan_trang(tai, "foreigns", loc, 9500, ("code", "tradingDate", "netVal")):
            ra[d["code"]][d["tradingDate"]] = d["netVal"]
    return ra


def su_kien(tai, ma, tu, den) -> dict:
    ra = {m: [] for m in ma}
    for nhom in _nhom(ma, 50):
        loc = f"code:{','.join(nhom)}~effectiveDate:gte:{tu}~effectiveDate:lte:{den}~locale:VN"
        for d in phan_trang(tai, "events", loc, 500, ("code", "effectiveDate", "typeDesc", "note")):
            ra[d["code"]].append(dict(ngay=d["effectiveDate"], ten=f"{d['typeDesc'] or 'Sự kiện'}. {d['note'] or ''}".strip()))
    for ds in ra.values():
        ds.sort(key=lambda x: x["ngay"])
    return ra


def ten(tai, ma) -> dict:
    ra = {}
    for nhom in _nhom(ma, 50):
        for d in phan_trang(tai, "stocks", f"code:{','.join(nhom)}", 500, ("code", "companyName", "shortName")):
            ra[d["code"]] = d["shortName"] or d["companyName"]
    return ra


def doc_tin(noi_dung: bytes, tu: datetime, den: datetime) -> list[dict]:
    """Chỉ nhận liên kết trên cafef.vn và tin đăng trong khoảng [tu, den]."""
    ra, thay = [], set()
    for d in json.loads(noi_dung).get("Data") or []:
        moc = re.search(r"\d{10,}", d.get("DeployDate") or "")
        link = (d.get("LinkDetail") or "").split("?")[0]
        tieu_de = " ".join((d.get("Title") or "").split())
        if not moc or not tieu_de or not re.fullmatch(r"/[A-Za-z0-9/_.\-]+", link) or link.startswith("//"):
            continue
        luc = datetime.fromtimestamp(int(moc[0]) / 1000, VN)
        if tu <= luc <= den and tieu_de not in thay:
            thay.add(tieu_de)
            ra.append(dict(luc=luc.isoformat(timespec="minutes"), tieu_de=tieu_de, link=CAFEF + link))
    return sorted(ra, key=lambda x: x["luc"], reverse=True)


def tin(tai, ma, den: datetime, so_ngay=21) -> list[dict]:
    if not re.fullmatch(r"[A-Z0-9]{3,10}", ma):
        raise ValueError("Mã không hợp lệ")
    url = f"{CAFEF}/du-lieu/Ajax/PageNew/News.ashx?Symbol={ma}&NewsType=0&PageIndex=1&PageSize=30"
    return doc_tin(tai.lay(url), den - timedelta(days=so_ngay), den)


def bao_cao(ngay: str, ma, folder: Path | None = None) -> dict:
    """Chỉ số từ báo cáo quý đã qua 60 ngày, đọc từ kho đã tải sẵn trên máy."""
    can, ra = set(ma), {}
    quy = tam_quy(ngay)
    for tep in sorted((folder or GOC / "dai_han" / "bctc").glob("*.json.gz")):
        bang = doc_bctc(tep)
        for m in can & bang.keys():
            k = chi_so_bctc(bang[m], ngay)
            if not k:
                continue
            nay, truoc = bang[m][quy[-1]].get(23000), bang[m][quy[-5]].get(23000)
            ra[m] = {x: k.get(x) for x in ("quy", "roe", "quy_lai", "lnst", "tang_truong", "tai_chinh", "no_tai_san", "dong_tien_lai")}
            ra[m]["quy_cung_ky"] = (nay - truoc) / abs(truoc) if nay is not None and truoc else None
    return ra


def vnindex(tu: date, den: date) -> list[dict]:
    dem = thu_muc() / "dem"
    dem.mkdir(exist_ok=True)
    return SsiProvider(cache_dir=dem).lich_su("VNINDEX", tu, den) or []


def bo_tai():
    return BoTai()
