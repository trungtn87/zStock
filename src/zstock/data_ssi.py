"""Adapter dữ liệu thật: SSI iBoard (giá hiện tại, lịch sử OHLCV, VN100) + Vietcap IQ (chỉ số tài chính).

Lưu ý:
- Chỉ dùng thư viện chuẩn (`urllib`), không cần đăng nhập, không cần khoá API.
- Đây là các endpoint công khai/nội bộ của giao diện web SSI iBoard và Vietcap IQ — có thể thay đổi bất cứ lúc nào.
- Tuyệt đối KHÔNG âm thầm quay về dữ liệu giả khi API lỗi hoặc bị chặn.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, time as dt_time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from .config import data_dir

NGUON_SSI = "ssi-iboard+vietcap-iq"
NGUON_VNDIRECT_DU_PHONG = "vndirect (du phong)"
USER_AGENT = "ZStock/0.1 (personal-research; +https://github.com/trungtn87/zStock)"

DEFAULT_TIMEOUT = 10.0
MAX_RETRIES = 2  # tổng tối đa 1 + 2 = 3 lần gọi

TTL_LICH_SU = 86_400       # 1 ngày
TTL_LICH_SU_TRONG_PHIEN = 5 * 60  # 5 phút
GIO_DONG_PHIEN_VN = dt_time(15, 5, tzinfo=timezone(timedelta(hours=7)))
TTL_TAI_CHINH = 7 * 86_400  # 1 tuần
TTL_GIA_HIEN_TAI = 60      # tối đa 1 phút
VIETCAP_MIN_INTERVAL = 10.0  # tối thiểu 10 giây giữa 2 lần gọi Vietcap

URL_SSI_VN100 = "https://iboard-query.ssi.com.vn/stock/group/VN100"
URL_SSI_STOCK = "https://iboard-query.ssi.com.vn/stock/{ma}"
URL_SSI_HISTORY = (
    "https://iboard-api.ssi.com.vn/statistics/charts/history"
    "?resolution=1D&symbol={ma}&from={tu_ts}&to={den_ts}"
)
URL_VNDIRECT_HISTORY = (
    "https://dchart-api.vndirect.com.vn/dchart/history"
    "?resolution=D&symbol={ma}&from={tu_ts}&to={den_ts}"
)
URL_VIETCAP_FIN = (
    "https://iq.vietcap.com.vn/api/iq-insight-service/v1/company/{ma}/statistics-financial"
)

GHI_CHU_THIEU_TANG_TRUONG = (
    "nguồn chưa có tăng trưởng doanh thu/lợi nhuận "
    "(tang_truong_doanh_thu_pct, tang_truong_loi_nhuan_pct)"
)


class ProviderError(RuntimeError):
    """Lỗi rõ ràng bằng tiếng Việt khi nguồn dữ liệu thật lỗi, bị chặn, hoặc đổi cấu trúc."""


def _so(val: Any) -> float | None:
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return f


def _lam_tron(val: Any, ndigits: int = 2) -> float | None:
    f = _so(val)
    return None if f is None else round(f, ndigits)


def _chuyen_ngay_ts(ts: Any) -> str:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")


def phan_tich_lich_su_ssi(
    payload: dict[str, Any],
    tu: date | None = None,
    den: date | None = None,
) -> list[dict]:
    """Chuyển phản hồi SSI `charts/history` sang danh sách nến chuẩn (giá tính bằng VND).

    SSI trả giá lịch sử theo đơn vị **nghìn đồng** nên nhân 1000 để chuẩn hóa về VND.
    """
    if not isinstance(payload, dict) or payload.get("code") != "SUCCESS":
        code = payload.get("code") if isinstance(payload, dict) else type(payload).__name__
        raise ProviderError(f"Cấu trúc lịch sử SSI đã thay đổi hoặc báo lỗi (code={code!r}).")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ProviderError("Cấu trúc lịch sử SSI thiếu trường 'data'.")
    ts_list = data.get("t")
    if ts_list is None:
        return []
    o_list = data.get("o") or []
    h_list = data.get("h") or []
    l_list = data.get("l") or []
    c_list = data.get("c") or []
    v_list = data.get("v") or []
    n = len(ts_list)
    if not (len(o_list) == len(h_list) == len(l_list) == len(c_list) == len(v_list) == n):
        raise ProviderError("Cấu trúc lịch sử SSI không nhất quán độ dài mảng OHLCV.")

    out: list[dict] = []
    for i in range(n):
        ngay = _chuyen_ngay_ts(ts_list[i])
        if tu is not None and ngay < tu.isoformat():
            continue
        if den is not None and ngay > den.isoformat():
            continue
        dong_raw = _so(c_list[i])
        if dong_raw is None:
            continue
        mo_raw = _so(o_list[i])
        cao_raw = _so(h_list[i])
        thap_raw = _so(l_list[i])
        kl_raw = _so(v_list[i])
        out.append({
            "ngay": ngay,
            "mo": round((mo_raw if mo_raw is not None else dong_raw) * 1000, 2),
            "cao": round((cao_raw if cao_raw is not None else dong_raw) * 1000, 2),
            "thap": round((thap_raw if thap_raw is not None else dong_raw) * 1000, 2),
            "dong": round(dong_raw * 1000, 2),
            "khoi_luong": int(kl_raw) if kl_raw is not None else 0,
        })
    out.sort(key=lambda b: b["ngay"])
    return out


def phan_tich_lich_su_vndirect(
    payload: dict[str, Any],
    tu: date | None = None,
    den: date | None = None,
) -> list[dict]:
    """Chuyển phản hồi VNDirect `dchart/history` sang danh sách nến chuẩn (giá tính bằng VND).

    VNDirect trả giá theo đơn vị **nghìn đồng** nên nhân 1000 giống SSI.
    """
    if not isinstance(payload, dict):
        raise ProviderError("Cấu trúc lịch sử VNDirect không hợp lệ.")
    status = payload.get("s")
    if status == "no_data":
        return []
    if status != "ok":
        raise ProviderError(f"Cấu trúc lịch sử VNDirect đã thay đổi hoặc báo lỗi (s={status!r}).")
    ts_list = payload.get("t")
    if not isinstance(ts_list, list):
        raise ProviderError("Cấu trúc lịch sử VNDirect thiếu trường 't'.")
    o_list = payload.get("o") or []
    h_list = payload.get("h") or []
    l_list = payload.get("l") or []
    c_list = payload.get("c") or []
    v_list = payload.get("v") or []
    n = len(ts_list)
    if not (len(o_list) == len(h_list) == len(l_list) == len(c_list) == len(v_list) == n):
        raise ProviderError("Cấu trúc lịch sử VNDirect không nhất quán độ dài mảng OHLCV.")

    out: list[dict] = []
    for i in range(n):
        ngay = _chuyen_ngay_ts(ts_list[i])
        if tu is not None and ngay < tu.isoformat():
            continue
        if den is not None and ngay > den.isoformat():
            continue
        dong_raw = _so(c_list[i])
        if dong_raw is None:
            continue
        mo_raw = _so(o_list[i])
        cao_raw = _so(h_list[i])
        thap_raw = _so(l_list[i])
        kl_raw = _so(v_list[i])
        out.append({
            "ngay": ngay,
            "mo": round((mo_raw if mo_raw is not None else dong_raw) * 1000, 2),
            "cao": round((cao_raw if cao_raw is not None else dong_raw) * 1000, 2),
            "thap": round((thap_raw if thap_raw is not None else dong_raw) * 1000, 2),
            "dong": round(dong_raw * 1000, 2),
            "khoi_luong": int(kl_raw) if kl_raw is not None else 0,
        })
    out.sort(key=lambda b: b["ngay"])
    return out


def phan_tich_gia_tu_nen(bars: list[dict], ma: str, nguon: str) -> dict:
    """Dựng giá hiện tại từ nến ngày mới nhất (dùng cho nguồn dự phòng VNDirect)."""
    if not bars:
        raise ProviderError(f"Nguồn {nguon} không có nến giá gần nhất cho mã {ma}.")
    cuoi = bars[-1]
    truoc = bars[-2]["dong"] if len(bars) > 1 else None
    thay_doi = None if not truoc else round((cuoi["dong"] / truoc - 1) * 100, 2)
    return {
        "ma": ma.upper(),
        "ngay": cuoi["ngay"],
        "gia": cuoi["dong"],
        "thay_doi_pct": thay_doi,
        "khoi_luong": cuoi["khoi_luong"],
        "nguon": nguon,
    }


def _dinh_dang_ngay_ssi(raw: Any) -> str:
    if isinstance(raw, str):
        s = raw.strip()
        if len(s) == 8 and s.isdigit():
            return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
        if len(s) >= 10 and s[4] == "-" and s[7] == "-":
            return s[:10]
    return date.today().isoformat()


def phan_tich_gia_hien_tai_ssi(payload: dict[str, Any], ma: str) -> dict:
    """Chuyển phản hồi SSI `/stock/{ma}` sang giá hiện tại (đã ở đơn vị VND)."""
    if not isinstance(payload, dict) or payload.get("code") != "SUCCESS":
        code = payload.get("code") if isinstance(payload, dict) else type(payload).__name__
        raise ProviderError(f"Cấu trúc giá hiện tại SSI đã thay đổi hoặc báo lỗi (code={code!r}).")
    d = payload.get("data")
    if not isinstance(d, dict):
        raise ProviderError(f"Không có dữ liệu giá hiện tại cho mã {ma} từ SSI.")

    gia = _so(d.get("matchedPrice"))
    if gia is None or gia <= 0:
        gia = _so(d.get("refPrice"))
    if gia is None or gia <= 0:
        raise ProviderError(f"SSI không trả giá hợp lệ cho mã {ma}.")

    kl = _so(d.get("nmTotalTradedQty"))
    thay_doi = _lam_tron(d.get("priceChangePercent"), 2)
    return {
        "ma": ma.upper(),
        "ngay": _dinh_dang_ngay_ssi(d.get("tradingDate")),
        "gia": round(gia, 2),
        "thay_doi_pct": thay_doi,
        "khoi_luong": int(kl) if kl is not None else 0,
        "nguon": NGUON_SSI,
    }


def phan_tich_vn100_ssi(payload: dict[str, Any]) -> list[str]:
    """Lấy danh sách mã rổ VN100 từ SSI `/stock/group/VN100`."""
    if not isinstance(payload, dict) or payload.get("code") != "SUCCESS":
        code = payload.get("code") if isinstance(payload, dict) else type(payload).__name__
        raise ProviderError(f"Cấu trúc danh sách VN100 SSI đã thay đổi hoặc báo lỗi (code={code!r}).")
    items = payload.get("data")
    if not isinstance(items, list):
        raise ProviderError("Cấu trúc VN100 SSI thiếu danh sách 'data'.")
    syms = sorted({
        str(it["stockSymbol"]).strip().upper()
        for it in items
        if isinstance(it, dict) and it.get("stockSymbol")
    })
    if not syms:
        raise ProviderError("SSI trả danh sách VN100 rỗng.")
    return syms


def phan_tich_tai_chinh_vietcap(payload: dict[str, Any]) -> dict:
    """Chuyển phản hồi Vietcap IQ `statistics-financial` sang chỉ số tài chính chuẩn.

    - `roe` / `roa` từ Vietcap là tỷ lệ thập phân (vd `0.2602`) → nhân 100 thành `%`.
    - `tang_truong_doanh_thu_pct` và `tang_truong_loi_nhuan_pct` trả `None` kèm `ghi_chu`.
    """
    if not isinstance(payload, dict) or payload.get("successful") is False:
        msg = payload.get("msg") if isinstance(payload, dict) else type(payload).__name__
        raise ProviderError(f"Cấu trúc dữ liệu Vietcap IQ đã thay đổi hoặc báo lỗi ({msg!r}).")
    rows = payload.get("data")
    if not isinstance(rows, list):
        raise ProviderError("Phản hồi Vietcap IQ thiếu danh sách 'data'.")
    if not rows:
        return {
            "pe": None,
            "pb": None,
            "roe_pct": None,
            "roa_pct": None,
            "von_hoa": None,
            "ky_bao_cao": None,
            "tang_truong_doanh_thu_pct": None,
            "tang_truong_loi_nhuan_pct": None,
            "ghi_chu": f"Vietcap IQ không có dữ liệu chỉ số tài chính; {GHI_CHU_THIEU_TANG_TRUONG}",
        }

    def _khoa_sap_xep(r: dict) -> tuple[int, int, int]:
        try:
            y = int(r.get("year") or 0)
        except (TypeError, ValueError):
            y = 0
        try:
            q = int(r.get("quarter") or 0)
        except (TypeError, ValueError):
            q = 0
        ttm = 1 if r.get("ratioType") == "RATIO_TTM" else 0
        # Dòng năm có quarter=5, nên phải ưu tiên TTM trước khi so năm và quý.
        return (ttm, y, q)

    latest = max((r for r in rows if isinstance(r, dict)), key=_khoa_sap_xep)
    roe_raw = _so(latest.get("roe"))
    roa_raw = _so(latest.get("roa"))
    market_cap = _so(latest.get("marketCap"))
    year = latest.get("year")
    quarter = latest.get("quarter")
    ky = f"{year} Q{quarter}" if year is not None and quarter is not None else None

    return {
        "pe": _lam_tron(latest.get("pe"), 2),
        "pb": _lam_tron(latest.get("pb"), 2),
        "roe_pct": None if roe_raw is None else round(roe_raw * 100, 2),
        "roa_pct": None if roa_raw is None else round(roa_raw * 100, 2),
        "von_hoa": None if market_cap is None else round(market_cap),
        "ky_bao_cao": ky,
        "tang_truong_doanh_thu_pct": None,
        "tang_truong_loi_nhuan_pct": None,
        "ghi_chu": GHI_CHU_THIEU_TANG_TRUONG,
    }


def _doc_dot_chia(r, vietcap, ma, tu, den):
    if not isinstance(r, dict) or r["ticker" if vietcap else "code"] != ma:
        raise ValueError
    if vietcap:
        if r["eventCode"] != "ISS" or not isinstance(r["eventTitleVi"], str):
            raise ValueError
        ten = r["eventTitleVi"].casefold().removeprefix("phát hành cổ phiếu - ").strip()
        if ten.startswith("cổ phiếu thưởng"):
            loai = "thuong"
        elif ten.startswith("trả cổ tức bằng cổ phiếu"):
            loai = "co_tuc"
        else:
            return None
        if r["exrightDate"] is None:
            return None
        ngay = datetime.fromisoformat(r["exrightDate"]).date()
        so = r["exerciseRatio"]
    else:
        loai = {"STOCKDIV": "co_tuc", "KINDDIV": "thuong"}[r["type"]]
        ngay = date.fromisoformat(r["effectiveDate"])
        so = r["ratio"]
    if type(so) not in (int, float) or not (0 < so < float("inf")):
        raise ValueError
    if tu <= ngay <= den:
        ty_le = Decimal(str(so)) / (1 if vietcap else 100)
        return (loai, ngay), format(ty_le.normalize(), "f")


def _ghep_dot_chia(ma, vc, vn):
    """Ghép một-một, dành cặp trùng ngày trước khi xét hai ngày gần nhau."""
    cap = sorted((abs((a[1] - b[1]).days), a, b) for a in vc for b in vn if a[0] == b[0])
    ghep = {}
    da_ghep = set()
    for cach, a, b in cap:
        if cach <= 10 and a not in ghep and b not in da_ghep:
            ghep[a] = b
            da_ghep.add(b)
    ds = []
    for a in sorted(vc.keys() | (vn.keys() - da_ghep)):
        b = ghep.get(a, a)
        viet = dict(ngay=a[1].isoformat(), ty_le=vc[a]) if a in vc else None
        vnd = dict(ngay=b[1].isoformat(), ty_le=vn[b]) if b in vn else None
        if viet and vnd:
            khop = a == b and abs(Decimal(vc[a]) - Decimal(vn[b])) <= Decimal("0.0005")
            doi_chieu = "khop" if khop else "lech"
        else:
            doi_chieu = "vietcap" if viet else "vndirect"
        ds.append(dict(ma=ma, loai=a[0], **(viet or vnd), vietcap=viet,
                       vndirect=vnd, doi_chieu=doi_chieu))
    return ds


def _mac_dinh_fetch(url: str, timeout: float, headers: dict[str, str]) -> dict[str, Any]:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


class SsiProvider:
    """Adapter cho dữ liệu thật từ SSI iBoard + Vietcap IQ (chỉ dùng cá nhân)."""

    nguon = NGUON_SSI

    def __init__(
        self,
        cache_dir: Path | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = MAX_RETRIES,
        vietcap_min_interval: float = VIETCAP_MIN_INTERVAL,
        fetch_fn: Callable[[str, float, dict[str, str]], dict[str, Any]] | None = None,
        clock_fn: Callable[[], float] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ):
        self._cache_dir = Path(cache_dir) if cache_dir is not None else (data_dir() / "cache")
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._timeout = timeout
        self._max_retries = max_retries
        self._vietcap_min_interval = vietcap_min_interval
        self._fetch_fn = fetch_fn or _mac_dinh_fetch
        self._clock = clock_fn or time.time
        self._sleep = sleep_fn or time.sleep
        self._vietcap_lock = threading.Lock()
        self._last_vietcap_ts = 0.0

    # --- Cache trên đĩa ---
    def _cache_file(self, key: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in key)
        return self._cache_dir / f"{safe}.json"

    def _doc_cache(self, key: str, ttl: float, *, dong_phien: float | None = None) -> Any | None:
        p = self._cache_file(key)
        if not p.exists():
            return None
        try:
            entry = json.loads(p.read_text(encoding="utf-8"))
            ts = float(entry["ts"])
            now = self._clock()
            if dong_phien is not None and ts < dong_phien:
                if now >= dong_phien:
                    return None
                ttl = TTL_LICH_SU_TRONG_PHIEN
            if now - ts <= ttl:
                return entry["data"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return None

    def _ghi_cache(self, key: str, data: Any) -> None:
        p = self._cache_file(key)
        payload = {"ts": self._clock(), "data": data}
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)

    # --- Giới hạn tần suất Vietcap ---
    def _cho_vietcap(self) -> None:
        with self._vietcap_lock:
            marker = self._cache_dir / ".vietcap_last_call"
            last = self._last_vietcap_ts
            if marker.exists():
                try:
                    last = max(last, float(marker.read_text(encoding="utf-8").strip()))
                except (OSError, ValueError):
                    pass
            now = self._clock()
            wait = self._vietcap_min_interval - (now - last)
            if last > 0 and wait > 0:
                self._sleep(wait)
                now = self._clock()
            self._last_vietcap_ts = now
            try:
                marker.write_text(str(now), encoding="utf-8")
            except OSError:
                pass

    # --- Gọi HTTP với timeout, retry tối đa 2 lần, User-Agent trung thực ---
    def _goi_json(self, ten_nguon: str, url: str) -> dict[str, Any]:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
        }
        loi_cuoi: Exception | None = None
        for lan in range(self._max_retries + 1):
            try:
                return self._fetch_fn(url, self._timeout, headers)
            except urllib.error.HTTPError as e:
                if e.code in (403, 429):
                    raise ProviderError(
                        f"Nguồn {ten_nguon} từ chối truy cập hoặc giới hạn tần suất (HTTP {e.code}). "
                        "Không dùng dữ liệu giả thay thế."
                    ) from e
                if e.code == 404:
                    raise ProviderError(
                        f"Nguồn {ten_nguon} không tìm thấy endpoint (HTTP 404) — API có thể đã đổi. "
                        "Không dùng dữ liệu giả thay thế."
                    ) from e
                loi_cuoi = e
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as e:
                loi_cuoi = e
            if lan < self._max_retries:
                self._sleep(0.5 * (lan + 1))

        raise ProviderError(
            f"Không lấy được dữ liệu từ {ten_nguon} sau {self._max_retries + 1} lần thử: {loi_cuoi}. "
            "Không dùng dữ liệu giả thay thế."
        ) from loi_cuoi

    # --- Giao diện Provider (SSI chính → VNDirect dự phòng cho giá & lịch sử) ---
    def _tra_chia(self, ma, tu, den, vietcap):
        ds = {}
        ten = "Vietcap" if vietcap else "VNDirect"
        try:
            for i in range(100):
                if vietcap:
                    url = ("https://iq.vietcap.com.vn/api/iq-insight-service/v1/events"
                           f"?ticker={ma}&fromDate={tu:%Y%m%d}&toDate={den:%Y%m%d}"
                           f"&eventCode=ISS&page={i}&size=50")
                    self._cho_vietcap()
                    payload = self._goi_json(ten, url)
                    if payload["successful"] is not True:
                        raise ValueError
                    trang = payload["data"]
                    rows = trang["content"]
                else:
                    url = ("https://api-finfo.vndirect.com.vn/v4/events"
                           f"?q=code:{ma}~locale:VN~type:STOCKDIV,KINDDIV&sort=effectiveDate:desc&size=50")
                    trang = self._goi_json(ten, url + (f"&page={i+1}" if i else ""))
                    rows = trang["data"]
                if not isinstance(rows, list):
                    raise ValueError
                if "last" in trang and type(trang["last"]) is not bool:
                    raise ValueError
                for key in ("totalPages", "totalElements"):
                    if key in trang and (type(trang[key]) is not int or trang[key] < 0):
                        raise ValueError
                for row in rows:
                    dot = _doc_dot_chia(row, vietcap, ma, tu, den)
                    if dot:
                        key, ty_le = dot
                        if ds.setdefault(key, ty_le) != ty_le:
                            raise ValueError
                if "totalPages" in trang:
                    con = i + 1 < trang["totalPages"]
                elif "last" in trang:
                    con = not trang["last"]
                elif "totalElements" in trang:
                    con = (i + 1) * 50 < trang["totalElements"]
                else:
                    con = len(rows) == 50
                if not con:
                    return ds
                if not rows:
                    raise ValueError
        except (ValueError, TypeError, KeyError) as e:
            raise ProviderError(f"Dữ liệu chia cổ phiếu của {ten} sai cấu trúc.") from e
        raise ProviderError(f"Không đọc hết các trang chia cổ phiếu của {ten}.")

    def su_kien_chia(self, ma: str, tu: date, den: date) -> dict:
        """Trả tỷ lệ dạng chuỗi thập phân và lỗi từng nguồn, kể cả khi không có đợt nào."""
        ma = ma.strip().upper()
        loi = []
        nguon = []
        for vietcap in (True, False):
            try:
                nguon.append(self._tra_chia(ma, tu, den, vietcap))
            except ProviderError as e:
                loi.append(str(e))
                nguon.append({})
        if len(loi) == 2:
            raise ProviderError(" | ".join(loi))
        return {"su_kien": _ghep_dot_chia(ma, *nguon), "loi": " | ".join(loi)}

    def _lich_su_vndirect(self, ma_chuan: str, tu: date, den: date) -> list[dict]:
        tu_ts = int(datetime.combine(tu, dt_time.min, tzinfo=timezone.utc).timestamp())
        den_ts = int(datetime.combine(den, dt_time.max, tzinfo=timezone.utc).timestamp())
        url = URL_VNDIRECT_HISTORY.format(ma=ma_chuan, tu_ts=tu_ts, den_ts=den_ts)
        payload = self._goi_json("VNDirect dchart", url)
        return phan_tich_lich_su_vndirect(payload, tu=tu, den=den)

    def gia_hien_tai(self, ma: str) -> dict:
        ma_chuan = ma.strip().upper()
        key = f"ssi_snap_{ma_chuan}"
        cached = self._doc_cache(key, TTL_GIA_HIEN_TAI)
        if cached is not None:
            return dict(cached)
        try:
            payload = self._goi_json("SSI iBoard", URL_SSI_STOCK.format(ma=ma_chuan))
            result = phan_tich_gia_hien_tai_ssi(payload, ma_chuan)
            self._ghi_cache(key, result)
            return dict(result)
        except ProviderError as loi_ssi:
            # Chuyển sang nguồn dự phòng VNDirect (lấy từ nến ngày mới nhất)
            den = date.today()
            tu = den - timedelta(days=14)
            try:
                bars = self._lich_su_vndirect(ma_chuan, tu, den)
                return phan_tich_gia_tu_nen(bars, ma_chuan, NGUON_VNDIRECT_DU_PHONG)
            except ProviderError as loi_vnd:
                raise ProviderError(
                    f"Cả hai nguồn giá đều lỗi cho {ma_chuan} — "
                    f"SSI: {loi_ssi} | VNDirect: {loi_vnd}. "
                    "Không dùng dữ liệu giả thay thế."
                ) from loi_vnd

    def lich_su_kem_nguon(self, ma: str, tu: date, den: date) -> tuple[list[dict], str]:
        ma_chuan = ma.strip().upper()
        key = f"ssi_hist_{ma_chuan}_{tu.isoformat()}_{den.isoformat()}"
        dong_phien = datetime.combine(den, GIO_DONG_PHIEN_VN).timestamp()
        cached = self._doc_cache(key, TTL_LICH_SU, dong_phien=dong_phien)
        if cached is not None:
            return [dict(b) for b in cached], NGUON_SSI
        tu_ts = int(datetime.combine(tu, dt_time.min, tzinfo=timezone.utc).timestamp())
        den_ts = int(datetime.combine(den, dt_time.max, tzinfo=timezone.utc).timestamp())
        url = URL_SSI_HISTORY.format(ma=ma_chuan, tu_ts=tu_ts, den_ts=den_ts)
        try:
            payload = self._goi_json("SSI iBoard", url)
            bars = phan_tich_lich_su_ssi(payload, tu=tu, den=den)
            self._ghi_cache(key, bars)
            return [dict(b) for b in bars], NGUON_SSI
        except ProviderError as loi_ssi:
            # Không ghi đè cache SSI khi dùng dự phòng để tự quay lại SSI khi phục hồi
            try:
                bars = self._lich_su_vndirect(ma_chuan, tu, den)
                return [dict(b) for b in bars], NGUON_VNDIRECT_DU_PHONG
            except ProviderError as loi_vnd:
                raise ProviderError(
                    f"Cả hai nguồn lịch sử đều lỗi cho {ma_chuan} — "
                    f"SSI: {loi_ssi} | VNDirect: {loi_vnd}. "
                    "Không dùng dữ liệu giả thay thế."
                ) from loi_vnd

    def lich_su(self, ma: str, tu: date, den: date) -> list[dict]:
        bars, _ = self.lich_su_kem_nguon(ma, tu, den)
        return bars

    def chi_so_tai_chinh(self, ma: str) -> dict:
        ma_chuan = ma.strip().upper()
        key = f"vietcap_fin_{ma_chuan}"
        cached = self._doc_cache(key, TTL_TAI_CHINH)
        if cached is not None:
            return dict(cached)
        self._cho_vietcap()
        payload = self._goi_json("Vietcap IQ", URL_VIETCAP_FIN.format(ma=ma_chuan))
        result = phan_tich_tai_chinh_vietcap(payload)
        self._ghi_cache(key, result)
        return dict(result)

    def danh_sach(self) -> list[str]:
        key = "ssi_vn100"
        cached = self._doc_cache(key, TTL_LICH_SU)
        if cached is not None:
            return list(cached)
        payload = self._goi_json("SSI iBoard", URL_SSI_VN100)
        syms = phan_tich_vn100_ssi(payload)
        self._ghi_cache(key, syms)
        return list(syms)
