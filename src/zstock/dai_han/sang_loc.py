"""Sàng lọc ngoại tuyến. Chạy python -m zstock.dai_han.sang_loc sau bước gop.

Lập danh sách mọi kỳ độc lập với đánh giá. Chỉ phần đánh giá được tính
lợi suất tương lai, mặc định giới hạn trong giai đoạn thiết kế.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import pickle
import sys
from bisect import bisect_right
from calendar import monthrange
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np

from .tai_du_lieu import THU_MUC, ghi_an_toan, ghi_json

KET_QUA = Path(__file__).resolve().parents[3] / "build" / "dai_han"
HIEN_TAI = "2026-12-22"
THIET_KE = ("2015-07-01", "2021-12-31")
KIEM_DINH = ("2022-01-01", HIEN_TAI)
CAC_CACH = ("CL", "CL_DA", "CL_OD", "CL_DG", "CL_DA_OD", "CL_DA_OD_DG",
            "DA", "OD", "DG", "CL_DA_OD_XH", "CL_DA_OD_DG_XH")
NHOM = {"CL": ("roe", "quy_lai", "tang_truong", "no_tai_san", "dong_tien_lai"),
        "DG": ("lai_von_hoa", "so_sach_von_hoa"), "DA": ("da_12_1",),
        "OD": ("bien_dong", "sut_giam")}
THAP_TOT = {"no_tai_san", "bien_dong", "sut_giam"}
SO_MAU, HAT = 2000, 20261222


def ky_chot(lich):
    cuoi = {n[:7]: n for n in lich if "2015-05" <= n[:7] <= "2026-11"
            and n[5:7] in ("02", "05", "08", "11")}
    return [*cuoi.values(), *([HIEN_TAI] if HIEN_TAI in lich else [])]


@lru_cache(None)
def tam_quy(ngay):
    """Tám quý liên tiếp phải có, từ cũ đến mới. Không lùi thêm khi thiếu."""
    moc = date.fromisoformat(ngay) - timedelta(days=60)
    q = moc.year * 4 + (moc.month - 1) // 3
    if moc.month % 3 or moc.day != monthrange(moc.year, moc.month)[1]:
        q -= 1
    ket_qua = []
    for i in range(q - 7, q + 1):
        nam, quy = divmod(i, 4)
        thang = 3 * (quy + 1)
        ket_qua.append(date(nam, thang, monthrange(nam, thang)[1]).isoformat())
    return tuple(ket_qua)


def doc_bctc(tep):
    # Không dùng createdDate. Nếu hai bản ghi cùng chỉ tiêu mâu thuẫn,
    # không tự chọn bản sửa đổi theo thông tin biết sau này.
    bang = defaultdict(lambda: defaultdict(dict))
    with gzip.open(tep, "rt", encoding="utf-8") as f:
        for d in json.load(f):
            if d["numericValue"] is None or not d["modelType"]:
                continue
            quy = bang[d["code"]][d["fiscalDate"][:10]]
            ma = int(d["itemCode"])
            gia_tri = float(d["numericValue"])
            mau = int(d["modelType"])
            if not math.isfinite(gia_tri) or quy.setdefault(ma, gia_tri) != gia_tri:
                quy[ma] = None
            # Ba báo cáo trong cùng quý dùng ba modelType khác nhau.
            # Phân khối theo mẫu báo cáo kết quả kinh doanh của chính quý đó.
            if ma == 23000 and quy.setdefault("mau", mau) != mau:
                quy["mau"] = None
    return bang


def chi_so_bctc(bang, ngay):
    quy = tam_quy(ngay)
    try:
        ds = [bang.get(n, {}) for n in quy]
        cuoi = ds[-1]
        tai_chinh = cuoi["mau"] not in (1, 2, 3)
        if any(not d["mau"] or (d["mau"] not in (1, 2, 3)) != tai_chinh for d in ds):
            return None
        lai = [float(d[23000]) for d in ds]
        truoc, sau = sum(lai[:4]), sum(lai[4:])
        von = float(cuoi[14000])
        binh_quan = (ds[3][14000] + von) / 2
        gop = float(cuoi[14110])
        if not truoc or binh_quan <= 0 or gop <= 0:
            return None
        kq = dict(quy=quy[-1], mau=cuoi["mau"], tai_chinh=tai_chinh,
                  lnst=sau, von_chu=von, von_gop=gop, gia_tri_cp_quy=cuoi.get(14140),
                  roe=sau / binh_quan, quy_lai=sum(x > 0 for x in lai),
                  tang_truong=max(-1., min(1., (sau - truoc) / abs(truoc))))
        if not tai_chinh:
            if cuoi[12700] <= 0 or not sau:
                return None
            kq.update(no_tai_san=cuoi[13000] / cuoi[12700],
                      dong_tien_lai=sum(d[32000] for d in ds[4:]) / sau)
        return kq
    except (KeyError, TypeError):
        return None


def sut_giam(gia):
    """Độ lớn sụt giảm từ đỉnh, 0 là tốt nhất."""
    return float(1 - np.min(gia / np.maximum.accumulate(gia)))


def ho_so(ngay, i, gia, bang):
    if i < 249 or not 10 <= gia["close"][i] <= 120:
        return None
    gt = gia["nmValue"][i-59:i+1]
    kl = gia["nmVolume"][i-119:i+1]
    if not (np.isfinite(kl).all() and np.count_nonzero(kl > 0) >= 114
            and np.isfinite(gt).all() and np.median(gt) >= 10e9):
        return None
    dc = gia["adClose"][i-249:i+1]
    tho = gia["close"][i-249:i+1]
    if not (np.isfinite(dc).all() and np.all(dc > 0)
            and np.isfinite(tho).all() and np.all(tho > 0)):
        return None
    kq = chi_so_bctc(bang, ngay)
    if not kq:
        return None
    # Phiên liền trước hoặc đúng cuối quý làm gốc, chỉ nhân các bước nhảy lớn.
    j = bisect_right(gia["date"], kq["quy"], 0, i + 1) - 1
    if j < i - 249:
        return None
    he_so = gia["adClose"][j:i+1] / gia["close"][j:i+1]
    buoc = he_so[1:] / he_so[:-1]
    chia = float(np.prod(buoc[(buoc > 1.05) | (buoc < .95)]))
    # 14140 là giá trị ghi sổ theo giá mua lại, không phải số lượng.
    so_co = kq["von_gop"] / 10_000 * chia
    gia_dong = float(tho[-1] * 1000)
    von_hoa = gia_dong * so_co
    ma200 = float(dc[-200:].mean())
    kq.update(gia_dong=gia_dong, gia_dieu_chinh=float(dc[-1] * 1000),
              trung_vi_60=float(np.median(gt)), so_phien_khop=int(np.count_nonzero(kl > 0)),
              he_so_chia=chia, so_co=so_co, von_hoa=von_hoa,
              lai_von_hoa=kq["lnst"] / von_hoa, so_sach_von_hoa=kq["von_chu"] / von_hoa,
              da_12_1=float(dc[-22] / dc[0] - 1), sut_giam=sut_giam(dc),
              bien_dong=float(np.std(dc[1:] / dc[:-1] - 1, ddof=1)),
              ma200=ma200 * 1000, XH=bool(dc[-1] > ma200))
    return kq


def loc_lo(viec):
    tep, gia_ma, lich, cac_ky, nghi = viec
    bang = doc_bctc(tep)
    ro = defaultdict(dict)
    for ma, cot in gia_ma.items():
        if ma not in bang:
            continue
        # Ngày cả sàn nghỉ (như HOSE 23–24/01/2018) không phải phiên bị thiếu.
        vi_tri = {n: i for i, n in enumerate(cot["date"])}
        gia = {k: np.asarray(v) for k, v in cot.items() if k not in ("date", "floor")}
        gia["date"] = cot["date"]
        for ngay, t in cac_ky.items():
            i = vi_tri.get(ngay, -1)
            if i < 249 or t < 249:
                continue
            dau = gia["date"][i-249]
            if dau != lich[t-249]:
                san = cot["floor"][i]
                trong = set(lich[bisect_right(lich, dau):t]) - vi_tri.keys()
                if not san or not trong.issubset(nghi[san]):
                    continue
            hs = ho_so(ngay, i, gia, bang[ma])
            if hs:
                ro[ngay][ma] = hs
    return dict(ro)


def lap_ro(gia, lich, goc, so_tien_trinh):
    vi_tri = {n: i for i, n in enumerate(lich)}
    giao_dich = defaultdict(set)
    for cot in gia.values():
        for san, n in zip(cot["floor"], cot["date"], strict=True):
            giao_dich[san].add(n)
    nghi = {san: vi_tri.keys() - ngay for san, ngay in giao_dich.items()}
    cac_ky = {n: vi_tri[n] for n in ky_chot(lich)}
    ro = {n: {} for n in cac_ky}
    # Khi tải lại bằng lô nhỏ hơn, có thể còn lô lớn cũ trong cùng thư mục.
    tep = sorted((goc / "bctc").glob("*.json.gz"), key=lambda f: (f.name.count(","), f.name))
    if not tep:
        raise ValueError("Chưa có lô BCTC")
    da_doc = set()

    def viec():
        for f in tep:
            nhom = f.name.removesuffix(".json.gz").split(",")
            if da_doc.issuperset(nhom):
                continue
            if da_doc.intersection(nhom):
                raise ValueError(f"Lô BCTC trùng mã tại {f.name}")
            da_doc.update(nhom)
            yield (f, {ma: {k: gia[ma][k] for k in
                            ("date", "floor", "close", "adClose", "nmValue", "nmVolume")}
                       for ma in nhom if ma in gia}, lich, cac_ky, nghi)

    with ProcessPoolExecutor(max_workers=so_tien_trinh) as nhom:
        for i, lo in enumerate(nhom.map(loc_lo, viec()), 1):
            for n, ds in lo.items():
                ro[n].update(ds)
            if i % 10 == 0:
                print(f"Đã lọc {i} lô BCTC", flush=True)
    print(f"Đã xét {len(da_doc)} mã trong các lô BCTC", flush=True)
    return ro


def phan_vi(x):
    """Đồng hạng nhận trung điểm, kể cả rổ chỉ có một mã."""
    if len(x) <= 1:
        return np.full(len(x), .5)
    _, vi_tri, dem = np.unique(x, return_inverse=True, return_counts=True)
    return ((np.cumsum(dem) - (dem + 1) / 2) / (len(x) - 1))[vi_tri]


def cham_diem(ro):
    diem = {ma: {} for ma in sorted(ro)}
    for nhom, cot in NHOM.items():
        tap = [[ma for ma in diem if ro[ma]["tai_chinh"] == co] for co in (True, False)]
        for ds in (tap if nhom in ("CL", "DG") else [list(diem)]):
            for k in cot:
                ma_co = [ma for ma in ds if k in ro[ma]]
                huong = -1 if k in THAP_TOT else 1
                hang = phan_vi([huong * ro[ma][k] for ma in ma_co])
                for ma, p in zip(ma_co, hang):
                    diem[ma][k] = float(p)
            for ma in ds:
                d = diem[ma]
                gia_tri = [d[k] for k in cot if k in d]
                d[nhom] = sum(gia_tri) / len(gia_tri)
    for ma, d in diem.items():
        d["XH"] = int(ro[ma]["XH"])
        for cach in CAC_CACH:
            if cach.endswith("_XH") and not d["XH"]:
                continue
            if cach.startswith("CL") and ro[ma]["lnst"] <= 0:
                continue
            nhom = cach.removesuffix("_XH").split("_")
            d["loc_" + cach] = sum(d[k] for k in nhom) / len(nhom)
        ro[ma]["diem"] = d


def xep(ro, ten):
    diem = {ma: hs["diem"][ten] for ma, hs in ro.items() if ten in hs["diem"]}
    return sorted(diem, key=lambda ma: (-diem[ma], ma))


def giu_hang(hang, cu):
    giu = set(hang[:20]).intersection(cu)
    moi = [ma for ma in hang if ma not in giu][:15-len(giu)]
    chon = giu.union(moi)
    return [ma for ma in hang[:20] if ma in chon]


def lap_danh_sach(cac_ro):
    ds = {c: {} for c in CAC_CACH}
    cu = dict.fromkeys(CAC_CACH, ())
    for n in sorted(cac_ro):
        ro = cac_ro[n]
        cham_diem(ro)
        for c in CAC_CACH:
            ds[c][n] = cu[c] = giu_hang(xep(ro, "loc_" + c), cu[c])
    return ds


def cac_moc(lich, gioi_han):
    """Chỉ tạo cửa sổ có cả ngày chốt, phiên mua và cuối kỳ trong giai đoạn."""
    dau, cuoi = gioi_han
    thang_cuoi = {n[:7]: i for i, n in enumerate(lich)}
    for n in ky_chot(lich):
        if n == HIEN_TAI or not dau <= n <= cuoi:
            continue
        bat_dau = thang_cuoi[n[:7]] + 1
        for han in (6, 12):
            nam, t = divmod(int(n[:4]) * 12 + int(n[5:7]) - 1 + han, 12)
            ket_thuc = thang_cuoi.get(f"{nam:04}-{t+1:02}")
            if ket_thuc is not None and lich[ket_thuc] <= cuoi:
                yield n, han, bat_dau, ket_thuc


def tuong_lai(cot, lich, dau, cuoi):
    """Mua 100 cổ ở mở cửa, đánh dấu theo đóng cửa điều chỉnh từng phiên."""
    i = bisect_right(cot["date"], lich[dau - 1])
    j = bisect_right(cot["date"], lich[cuoi], i)
    if i == j or cot["date"][i] != lich[dau] or not cot["nmVolume"][i] > 0:
        return 0., 0., "khong_mua"
    mo = cot["open"][i]
    mo_dc = cot["adOpen"][i]
    if not (0 < mo < math.inf and 0 < mo_dc < math.inf):
        raise ValueError(f"Thiếu giá mở cửa khi có khớp {lich[dau]}")
    # Lợi suất trên số tiền thực mua, không phải trên toàn bộ vốn danh mục.
    chi = mo * 1000 * 100
    don_vi = 100 / (cot["adClose"][i] / cot["close"][i])
    duong = [chi]
    truoc = dau
    for k in range(i, j):
        if not cot["nmVolume"][k] > 0:
            continue
        t = bisect_right(lich, cot["date"][k], dau, cuoi + 1) - 1
        if t - truoc > 60:
            return -1., 1., "ngung"
        if not 0 < cot["adClose"][k] < math.inf:
            raise ValueError(f"Thiếu giá đóng cửa khi có khớp {lich[t]}")
        duong.append(don_vi * cot["adClose"][k] * 1000)
        truoc = t
    if cuoi - truoc >= 60:
        return -1., 1., "ngung"
    return duong[-1] / chi - 1, sut_giam(np.asarray(duong)), "mua"


def rank_ic(x, y):
    a, b = phan_vi(x) - .5, phan_vi(y) - .5
    mau = np.linalg.norm(a) * np.linalg.norm(b)
    return float(a @ b / mau) if mau else None


def thong_ke_ky(ro, ket_qua, ten, da_chon=None):
    hang = xep(ro, ten)
    if not hang:
        return {}
    chuan = math.fsum(v[0] for v in ket_qua.values()) / len(ket_qua)
    kq = {"rank_ic": rank_ic([ro[ma]["diem"][ten] for ma in hang],
                              [ket_qua[ma][0] for ma in hang])}
    so = math.ceil(len(hang) / 5)
    for nhan, ds in (("top10", (hang if da_chon is None else da_chon)[:10]),
                     ("top20pct", hang[:so]), ("day20pct", hang[-so:])):
        vuot = math.fsum(ket_qua[ma][0] for ma in ds) / len(ds) - chuan
        kq[nhan + "_vuot"] = vuot
        kq[nhan + "_thang"] = int(vuot > 0)
        kq[nhan + "_sut"] = sum(ket_qua[ma][1] for ma in ds) / len(ds)
    return kq


@lru_cache(None)
def khoi(n, dai):
    """Bootstrap vòng theo quý, giữ cả các kỳ trống tại đúng vị trí."""
    rng = np.random.default_rng(HAT)
    dau = rng.integers(n, size=(SO_MAU, math.ceil(n / dai), 1))
    return ((dau + np.arange(dai)) % n).reshape(SO_MAU, -1)[:, :n]


def tong_hop(ds, dai):
    kq = {}
    for k in sorted(set().union(*(d.keys() for d in ds))):
        x = np.array([d.get(k) for d in ds], dtype=float)
        so = int(np.isfinite(x).sum())
        if not so:
            kq[k] = None
            continue
        mau = x[khoi(len(ds), dai)]
        dem = np.isfinite(mau).sum(axis=1)
        tb = np.nansum(mau, axis=1)[dem > 0] / dem[dem > 0]
        kq[k] = dict(so_ky=so, tb=float(np.nanmean(x)),
                     ktc95=np.quantile(tb, [.025, .975]).tolist())
    return kq


def danh_gia(gia, lich, cac_ro, ds, gioi_han=THIET_KE, tham_so=()):
    if gioi_han not in (THIET_KE, KIEM_DINH):
        raise ValueError("Giai đoạn đánh giá không hợp lệ")
    if gioi_han == KIEM_DINH:
        if "--mo-kiem-dinh" not in tham_so:
            raise ValueError("Kiểm định bị khoá, cần --mo-kiem-dinh")
        KET_QUA.mkdir(parents=True, exist_ok=True)
        with (KET_QUA / "nhat_ky_mo_kiem_dinh.txt").open("a", encoding="utf-8") as tep:
            print(datetime.now().astimezone().isoformat(), "sang_loc", json.dumps(list(tham_so)), file=tep)
    ten = [k for cot in NHOM.values() for k in cot] + list(NHOM) + ["XH"]
    ten += ["loc_" + c for c in CAC_CACH]
    ky = {6: [], 12: []}
    for n, han, dau, cuoi in cac_moc(lich, gioi_han):
        ro = cac_ro[n]
        if not ro:
            continue
        loi = {ma: tuong_lai(gia[ma], lich, dau, cuoi) for ma in sorted(ro)}
        so = len(ro)
        dong = dict(chot=n, mua=lich[dau], cuoi=lich[cuoi], so_ma=so,
                    loi_ro=math.fsum(v[0] for v in loi.values()) / so,
                    sut_ro=sum(v[1] for v in loi.values()) / so,
                    ngung=sum(v[2] == "ngung" for v in loi.values()),
                    khong_mua=sum(v[2] == "khong_mua" for v in loi.values()))
        dong["ket_qua"] = {k: thong_ke_ky(ro, loi, k, ds[k[4:]][n] if k.startswith("loc_") else None)
                            for k in ten}
        ky[han].append(dong)
    print(f"Số kỳ 6 và 12 tháng lần lượt là {len(ky[6])} và {len(ky[12])}", flush=True)
    bang = {k: {str(h): tong_hop([d["ket_qua"][k] for d in ky[h]], h // 3)
                for h in ky} for k in ten}
    return bang, ky


GHI_CHU = [
    "Giá và vốn hoá tính bằng đồng. Lợi suất, sụt giảm và tỷ lệ ở dạng thập phân trong JSON.",
    "Chốt cuối tháng 2, 5, 8, 11. Dùng tám quý liền kề đã qua 60 ngày, không dùng createdDate. "
    "Dữ liệu nguồn có thể đã được hồi tố. Không có lịch sử ngành nên không áp trần ngành.",
    "Rổ cần 250 phiên có dữ liệu. Ngày không có bản ghi nào trên cả sàn được coi là ngày "
    "sàn nghỉ. Tháng 5/2015 chưa đủ 250 phiên từ đầu nguồn giá tháng 7/2014 nên danh sách trống.",
    "Vốn góp chia 10.000. Chỉ tiêu 14140 là giá trị ghi sổ, không xác định được số cổ phiếu quỹ. "
    "Nhân số cổ theo từng thay đổi hệ số adClose/close trên 5% sau cuối quý. "
    "Có thể nhầm cổ tức tiền lớn, quyền mua và bỏ sót các đợt phát hành nhỏ.",
    "ROE dùng vốn chủ bình quân đầu và cuối bốn quý. Tăng trưởng chia cho trị tuyệt đối "
    "của lợi nhuận kỳ trước, chặn ở ±100%. Rủi ro và đà dùng 250 phiên, đà bỏ 21 phiên cuối.",
    "Phân vị đồng hạng lấy trung điểm. CL và DG xếp riêng hai khối tài chính và phi tài chính. "
    "Mỗi nhóm có trọng số bằng nhau. XH là điều kiện trên MA200. Đồng điểm ưu tiên mã theo ABC.",
    "IC Spearman và hai nhóm 20% dùng toàn bộ mã đủ điều kiện của từng phép xếp hạng, "
    "làm tròn lên số mã. Top 10 cách lọc lấy từ danh sách tối đa 15 mã sau giữ hạng. "
    "CL trong cách lọc chỉ nhận mã có tổng lãi bốn quý dương. Yếu tố riêng không áp điều kiện này.",
    "So với lợi suất bình quân đều toàn rổ cùng kỳ. Mua 100 cổ ở giá mở cửa phiên kế, "
    "định giá theo đơn vị điều chỉnh đến đóng cửa cuối tháng thứ 6 hoặc 12. "
    "Không mua được thì giữ tiền. Không khớp 60 phiên liên tiếp sau mua thì giá trị về 0. "
    "Sụt giảm là trung bình mức giảm từ đỉnh của từng mã, tính cả giá mua ban đầu.",
    "Đây là thống kê chéo trước chi phí, không mô phỏng phân bổ vốn. Kỳ thắng có chênh lệch dương. "
    "Kỳ không có mã và IC không xác định không tham gia trung bình tương ứng.",
    f"Khoảng tin cậy 95% dùng bootstrap vòng {SO_MAU} mẫu, hạt giống {HAT}, "
    "khối 2 quý cho 6 tháng và 4 quý cho 12 tháng. Giải thích thận trọng khi ít kỳ độc lập.",
]


def xep_cach(bang):
    def gia_tri(c, k):
        o = bang["loc_" + c]["12"].get("top10_" + k)
        return o["tb"] if o else None

    def thu_tu(c, k, dau):
        v = gia_tri(c, k)
        return math.inf if v is None else dau * v

    theo_sut = sorted(CAC_CACH, key=lambda c: thu_tu(c, "sut", 1))
    theo_vuot = sorted(CAC_CACH, key=lambda c: (thu_tu(c, "vuot", -1), thu_tu(c, "sut", 1)))
    return [dict(cach=c, vuot=gia_tri(c, "vuot"), sut=gia_tri(c, "sut"),
                 hang_sut=theo_sut.index(c) + 1 if gia_tri(c, "sut") is not None else None)
            for c in theo_vuot]


def markdown(bc):
    def o(d, k):
        v = d.get(k)
        if not v:
            return "—"
        a, b = v["ktc95"]
        he_so = 1 if k == "rank_ic" else 100
        return f"{v['tb']*he_so:.3f} [{a*he_so:.3f}, {b*he_so:.3f}]"

    dong = [f"# Sàng lọc từ {bc['tu']} đến {bc['den']}", "",
            "## Top 10 trong 12 tháng", "",
            "Xếp theo lợi suất vượt rổ giảm dần, đồng hạng ưu tiên sụt giảm nhỏ. "
            "Hạng sụt giảm 1 là thấp nhất. Các khoảng trong ngoặc vuông là KTC 95%.", "",
            "| Cách lọc | Vượt rổ (điểm %) | Sụt giảm (%) | Hạng sụt giảm |",
            "|---|---:|---:|---:|"]
    for d in bc["xep_hang"]:
        c = d["cach"]
        kq = bc["tong_hop"]["loc_" + c]["12"]
        dong.append(f"| {c} | {o(kq, 'top10_vuot')} | {o(kq, 'top10_sut')} | {d['hang_sut'] or '—'} |")
    for h in ("6", "12"):
        dong.extend(["", f"## Kết quả {h} tháng", "",
                     "Vượt rổ tính theo điểm phần trăm. Tỷ lệ thắng và sụt giảm tính theo %. "
                     "Các dòng có tiền tố loc_ là cách lọc.", "",
                     "| Chỉ số | Kỳ | Rank IC | Top 10 vượt | Top 10 thắng | Top 10 sụt | "
                     "Top 20% vượt | Top 20% thắng | Top 20% sụt | Đáy 20% vượt | Đáy 20% thắng | Đáy 20% sụt |",
                     "|---|" + "---:|" * 11])
        for ten, tong in bc["tong_hop"].items():
            d = tong[h]
            so = d.get("top10_vuot", {}).get("so_ky", 0)
            cot = [o(d, nhan + "_" + k) for nhan in ("top10", "top20pct", "day20pct")
                   for k in ("vuot", "thang", "sut")]
            dong.append(f"| {ten} | {so} | {o(d, 'rank_ic')} | " + " | ".join(cot) + " |")
    dong.extend(["", "## Phương pháp và giới hạn", "", *["- " + s for s in bc["ghi_chu"]]])
    return "\n".join(dong) + "\n"


def main(tham_so=None):
    ts = sys.argv[1:] if tham_so is None else tham_so
    lenh = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    lenh.add_argument("--tien-trinh", type=int, default=8, choices=range(1, 21))
    lenh.add_argument("--giai-doan", choices=("thiet-ke", "kiem-dinh"))
    lenh.add_argument("--mo-kiem-dinh", action="store_true")
    args = lenh.parse_args(ts)
    if args.giai_doan == "kiem-dinh" and not args.mo_kiem_dinh:
        lenh.error("Kiểm định bị khoá, cần --mo-kiem-dinh")
    if args.giai_doan == "thiet-ke" and args.mo_kiem_dinh:
        lenh.error("Cờ mở kiểm định không dùng với giai đoạn thiết kế")
    gioi_han = KIEM_DINH if args.mo_kiem_dinh else THIET_KE
    for ten in ("gia", "bctc"):
        tep = THU_MUC / f"loi_{ten}.json"
        if not tep.exists() or json.loads(tep.read_bytes()):
            lenh.error(f"Dữ liệu {ten} chưa tải xong hoặc còn lô lỗi")
    print("Đang đọc giá đã gộp", flush=True)
    with (THU_MUC / "gia.pkl").open("rb") as f:
        gia = pickle.load(f)
    lich = sorted({n for cot in gia.values() for n in cot["date"] if n <= HIEN_TAI})
    if len(ky_chot(lich)) != 48 or lich[-1] != HIEN_TAI:
        lenh.error("Lịch giá chưa đủ 47 kỳ chốt và ngày hiện tại")
    ro = lap_ro(gia, lich, THU_MUC, args.tien_trinh)
    if not ro[HIEN_TAI] or not any(ro[n] for n in ro if THIET_KE[0] <= n <= THIET_KE[1]):
        lenh.error("Rổ trống, cần kiểm tra lại dữ liệu giá và BCTC")
    ds = lap_danh_sach(ro)
    ghi_json(THU_MUC / "danh_sach.json", ds)
    ghi_json(THU_MUC / "ho_so_hien_tai.json", dict(sorted(ro[HIEN_TAI].items())))
    print(f"Đã ghi {len(ro)} kỳ, rổ hiện tại có {len(ro[HIEN_TAI])} mã", flush=True)
    bang, ky = danh_gia(gia, lich, ro, ds, gioi_han, ts)
    bc = dict(tu=gioi_han[0], den=gioi_han[1], ghi_chu=GHI_CHU,
              so_ma={n: len(r) for n, r in ro.items() if gioi_han[0] <= n <= gioi_han[1]},
              xep_hang=xep_cach(bang), tong_hop=bang, tung_ky=ky)
    ten = KET_QUA / ("sang_loc_kiem_dinh" if args.mo_kiem_dinh else "sang_loc_thiet_ke")
    ghi_json(ten.with_suffix(".json"), bc)
    with ghi_an_toan(ten.with_suffix(".md")) as f:
        f.write(markdown(bc).encode())
    print(f"Đã ghi {ten.name}.json và bảng Markdown", flush=True)


if __name__ == "__main__":
    main()
