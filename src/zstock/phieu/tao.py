"""Dựng phiếu từ dữ liệu đã tải. Không truy cập mạng hay cơ sở dữ liệu.

Danh sách "công ty" là một quy tắc cố định, không phải kết quả tối ưu:
8 quý có lãi, P/E dương và không quá trung vị rổ, biến động không quá trung vị rổ.
Xếp theo hạng trung bình của P/E thấp, dòng tiền so với lãi và biến động thấp.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from statistics import fmean, median, stdev

LO, HAN_MUC, PHI = 100, 10_000_000, .0015
SO_CONG_TY, SO_QUET, HAN_NGAY = 5, 5, 14
DUOI_GIA, GIAM_XEM_LAI, PHIEN_XEM_LAI = .05, .10, 120
TU_CAN_DOC = re.compile(
    r"khởi tố|bắt giam|bị bắt|điều tra|vi phạm|trốn thuế|thanh tra|xử phạt|bị phạt|hủy niêm yết|huỷ niêm yết|diện kiểm soát"
    r"|diện cảnh báo|đình chỉ|tạm ngừng giao dịch|thua lỗ|báo lỗ|lỗ ròng|giải trình|thoái vốn|đã bán|bán ra|bán bớt|đăng ký bán"
    r"|phát hành thêm|chào bán|quyền mua|chậm trả|chậm công bố|từ nhiệm|nợ xấu|ngoại trừ|giải chấp|bán ròng", re.I)
TU_DOI_GIA = re.compile("cổ tức|thưởng|quyền mua", re.I)


def dao_han(ngay: str) -> str:
    """Thứ Năm tuần thứ ba gần nhất kể từ ngày này. Chưa xét ngày nghỉ lễ."""
    d = date.fromisoformat(ngay)
    while True:
        dau = d.replace(day=1)
        x = dau + timedelta((3 - dau.weekday()) % 7 + 14)
        if x >= d:
            return x.isoformat()
        d = (dau + timedelta(32)).replace(day=1)


def so_gia(nen, ngay):
    nen = [d for d in nen if d["date"] <= ngay and d["adClose"] and d["close"]]
    if not nen or nen[-1]["date"] != ngay:
        return None
    c = [d["adClose"] for d in nen]
    lai = [b / a - 1 for a, b in zip(c[-121:], c[-120:])]
    return dict(gia=round(nen[-1]["close"] * 1000), so_phien=len(c),
                ma200=c[-1] / fmean(c[-200:]) - 1 if len(c) >= 200 else None,
                dinh=c[-1] / max(c[-250:]) - 1,
                lai20=c[-1] / c[-21] - 1 if len(c) > 20 else None,
                bien_dong=stdev(lai) if len(lai) >= 100 else None,
                gt20=median(d["nmValue"] or 0 for d in nen[-20:]),
                tong20=sum(d["nmValue"] or 0 for d in nen[-20:]))


def dinh_gia(lich, ngay):
    ds = [(d, v) for d, v in sorted(lich.items()) if d <= ngay and v is not None]
    duong = [v for _, v in ds if v > 0]
    # Nguồn thường công bố P/E chậm một phiên. Quá 7 ngày thì coi như thiếu.
    if not ds or date.fromisoformat(ngay) - date.fromisoformat(ds[-1][0]) > timedelta(7):
        return dict(pe=None, pe_ngay=None, pe_tv=None)
    return dict(pe=ds[-1][1], pe_ngay=ds[-1][0], pe_tv=median(duong) if len(duong) >= 60 else None)


def _hang(gia_tri):
    """Hạng 0 đến 1, cao là tốt. Thiếu thì nhận mức giữa."""
    co = sorted(v for v in gia_tri.values() if v is not None)
    n = max(1, len(co) - 1)
    return {k: .5 if v is None else (sum(x < v for x in co) + (co.count(v) - 1) / 2) / n for k, v in gia_tri.items()}


def chon_cong_ty(ho_so: dict) -> list[str]:
    pe_ro = [h["pe"] for h in ho_so.values() if h.get("pe") and h["pe"] > 0]
    bd_ro = [h["bien_dong"] for h in ho_so.values() if h.get("bien_dong")]
    if not pe_ro or not bd_ro:
        return []
    pe_max, bd_max = median(pe_ro), median(bd_ro)
    dat = {m: h for m, h in ho_so.items()
           if (h.get("bctc") or {}).get("quy_lai") == 8 and h.get("pe") and 0 < h["pe"] <= pe_max
           and h.get("bien_dong") and h["bien_dong"] <= bd_max and h["gia"] * LO * (1 + PHI) <= HAN_MUC}
    if not dat:
        return []
    diem = [_hang({m: 1 / h["pe"] for m, h in dat.items()}),
            _hang({m: h["bctc"]["dong_tien_lai"] for m, h in dat.items()}),
            _hang({m: -h["bien_dong"] for m, h in dat.items()})]
    return sorted(dat, key=lambda m: (-fmean(d[m] for d in diem), m))


def _pt(x, dau=False):
    return (f"{x * 100:+.1f}" if dau else f"{x * 100:.1f}").replace(".", ",") + "%"


def _so(x, n=1):
    return f"{x:.{n}f}".replace(".", ",")


def vnd(x):
    return f"{x:,.0f}".replace(",", ".")


def ly_do(h: dict) -> tuple[list[str], list[str]]:
    """Mỗi dòng là một sự kiện đo được. Thiếu dữ liệu được ghi ở phần không nên mua."""
    nen, khong = [], []
    b = h.get("bctc")
    if not b:
        khong.append("Thiếu báo cáo tài chính đủ 8 quý, chưa đánh giá được công ty.")
    else:
        (nen if b["quy_lai"] == 8 else khong).append(f"{b['quy_lai']} trong 8 quý gần nhất có lãi.")
        if b["roe"] >= .15:
            nen.append(f"ROE {_pt(b['roe'])}.")
        elif b["roe"] < .08:
            khong.append(f"ROE chỉ {_pt(b['roe'])}.")
        y = b["quy_cung_ky"]
        if y is not None and abs(y) >= .1:
            (nen if y > 0 else khong).append(f"Lãi quý gần nhất {'tăng' if y > 0 else 'giảm'} {_pt(abs(y))} so với cùng kỳ.")
        d = b["dong_tien_lai"]
        if d is not None and b["lnst"] > 0:
            if d >= .8:
                nen.append(f"Dòng tiền kinh doanh bằng {_so(d)} lần lãi.")
            elif d < .5:
                khong.append("Dòng tiền kinh doanh đang âm dù báo có lãi." if d < 0 else f"Dòng tiền kinh doanh chỉ bằng {_so(d)} lần lãi.")
        if b["no_tai_san"] is not None and b["no_tai_san"] > .65:
            khong.append(f"Nợ chiếm {_pt(b['no_tai_san'])} tài sản.")
    p, tv = h.get("pe"), h.get("pe_tv")
    if not p or p <= 0:
        khong.append("Không có P/E dương gần đây.")
    elif tv:
        r = p / tv - 1
        if r <= -.1:
            nen.append(f"P/E {_so(p)}, thấp hơn mức giữa 120 phiên {_pt(-r)}.")
        elif r >= .1:
            khong.append(f"P/E {_so(p)}, cao hơn mức giữa 120 phiên {_pt(r)}.")
    if p and p > 20:
        khong.append(f"P/E {_so(p)} vượt mức 20 mà A3.5 đang dùng.")
    if h.get("ma200") is not None:
        (nen if h["ma200"] > 0 else khong).append(f"Giá {'trên' if h['ma200'] > 0 else 'dưới'} trung bình 200 phiên {_pt(abs(h['ma200']))}.")
    if h.get("lai20") is not None and h["lai20"] > .15:
        khong.append(f"Giá đã tăng {_pt(h['lai20'])} trong 20 phiên, dễ mua đuổi.")
    if h.get("bien_dong") and h.get("bien_dong_ro"):
        (nen if h["bien_dong"] <= h["bien_dong_ro"] else khong).append(
            f"Giá dao động {'ít' if h['bien_dong'] <= h['bien_dong_ro'] else 'nhiều'} hơn mức giữa của các mã thanh khoản.")
    if h["gt20"] < 10e9:
        khong.append("Thanh khoản dưới 10 tỷ đồng mỗi phiên.")
    for s in h.get("su_kien", ()):
        if (date.fromisoformat(s["ngay"]) - date.fromisoformat(h["ngay"])).days <= 14:
            them = " Giá tham chiếu sẽ đổi, cần tính lại các mốc giá trên phiếu." if TU_DOI_GIA.search(s["ten"]) else ""
            khong.append(f"Sắp có sự kiện ngày {date.fromisoformat(s['ngay']):%d/%m}. {s['ten'].rstrip('.')}.{them}")
    n = sum(t["can_doc"] for t in h.get("tin", ()))
    if n:
        khong.append(f"Có {n} tin cần đọc kỹ trước khi quyết định.")
    if h["thi_truong"] == "Tiêu cực":
        khong.append("Bản quét xếp thị trường chung ở trạng thái tiêu cực.")
    if h["gia"] * LO * (1 + PHI) > HAN_MUC:
        khong.append("Một lô 100 cổ phiếu vượt hạn mức 10 triệu đồng.")
    return nen, khong


def sai_khi(gia: int) -> list[str]:
    moc = round(gia * (1 - GIAM_XEM_LAI))
    return [f"Giá xuống dưới {vnd(moc)} đồng (giảm hơn 10%). Không mua thêm, xem lại lý do mua.",
            "Công ty báo lỗ một quý, hoặc lãi quý giảm trên 20% so với cùng kỳ.",
            "Sau 120 phiên vẫn lỗ hơn 5%."]


def dung(ma, ngay, nguon, h, thi_truong, bien_dong_ro) -> dict:
    h = dict(h, ngay=ngay, thi_truong=thi_truong, bien_dong_ro=bien_dong_ro)
    h["tin"] = [dict(t, can_doc=bool(TU_CAN_DOC.search(t["tieu_de"]))) for t in h.get("tin", ())]
    nen, khong = ly_do(h)
    return dict(h, ma=ma, nguon=nguon, nen=nen, khong=khong, sai_khi=sai_khi(h["gia"]),
                gia_toi_da=round(h["gia"] * (1 + DUOI_GIA)), dao_han=dao_han(ngay),
                tien_lo=round(h["gia"] * LO * (1 + PHI)),
                het_han=(date.fromisoformat(ngay) + timedelta(HAN_NGAY)).isoformat())
