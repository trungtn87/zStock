"""Tải & cache lịch sử OHLCV dài hạn (SSI chính -> VNDirect dự phòng), đối chiếu 2 nguồn."""
from __future__ import annotations

import json
import time
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path

from ..config import data_dir
from ..data_ssi import (
    URL_SSI_HISTORY,
    URL_VNDIRECT_HISTORY,
    SsiProvider,
    phan_tich_lich_su_ssi,
    phan_tich_lich_su_vndirect,
)

NGAY_BAT_DAU_MAC_DINH = date(2016, 1, 1)


def backtest_cache_dir() -> Path:
    p = data_dir() / "cache" / "backtest"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _epoch_range(tu: date, den: date) -> tuple[int, int]:
    tu_ts = int(datetime.combine(tu, dt_time.min, tzinfo=timezone.utc).timestamp())
    den_ts = int(datetime.combine(den, dt_time.max, tzinfo=timezone.utc).timestamp())
    return tu_ts, den_ts


def tai_lich_su_dai_han(
    prov: SsiProvider,
    ma: str,
    tu: date = NGAY_BAT_DAU_MAC_DINH,
    den: date | None = None,
    cache_dir: Path | None = None,
    ttl_giay: int = 7 * 86_400,
) -> tuple[list[dict], str]:
    """Lấy lịch sử OHLCV dài hạn có cache trên đĩa (SSI chính -> VNDirect dự phòng)."""
    den = den or date.today()
    ma_chuan = ma.strip().upper()
    cdir = cache_dir or backtest_cache_dir()
    cfile = cdir / f"hist_{ma_chuan}_{tu.isoformat()}_{den.isoformat()}.json"
    if cfile.exists():
        try:
            entry = json.loads(cfile.read_text(encoding="utf-8"))
            if time.time() - float(entry["ts"]) <= ttl_giay and isinstance(entry.get("bars"), list):
                return entry["bars"], str(entry.get("nguon", "ssi-iboard"))
        except (OSError, ValueError, KeyError, TypeError):
            pass

    tu_ts, den_ts = _epoch_range(tu, den)
    nguon = "ssi-iboard"
    try:
        raw = prov._goi_json("SSI iBoard", URL_SSI_HISTORY.format(ma=ma_chuan, tu_ts=tu_ts, den_ts=den_ts))
        bars = phan_tich_lich_su_ssi(raw, tu=tu, den=den)
    except Exception:
        nguon = "vndirect (du phong)"
        raw = prov._goi_json("VNDirect dchart", URL_VNDIRECT_HISTORY.format(ma=ma_chuan, tu_ts=tu_ts, den_ts=den_ts))
        bars = phan_tich_lich_su_vndirect(raw, tu=tu, den=den)

    tmp = cfile.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"ts": time.time(), "nguon": nguon, "bars": bars}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(cfile)
    return bars, nguon


def doi_chieu_hai_nguon(
    prov: SsiProvider,
    ma: str,
    tu: date = date(2015, 1, 1),
    den: date | None = None,
) -> dict:
    """So sánh giá đóng cửa giữa SSI và VNDirect để xác minh độ khớp & điều chỉnh cổ tức."""
    den = den or date.today()
    tu_ts, den_ts = _epoch_range(tu, den)
    ma_chuan = ma.strip().upper()
    ssi_raw = prov._goi_json("SSI iBoard", URL_SSI_HISTORY.format(ma=ma_chuan, tu_ts=tu_ts, den_ts=den_ts))
    ssi_bars = phan_tich_lich_su_ssi(ssi_raw, tu=tu, den=den)
    vnd_raw = prov._goi_json("VNDirect dchart", URL_VNDIRECT_HISTORY.format(ma=ma_chuan, tu_ts=tu_ts, den_ts=den_ts))
    vnd_bars = phan_tich_lich_su_vndirect(vnd_raw, tu=tu, den=den)

    sm = {b["ngay"]: b["dong"] for b in ssi_bars}
    vm = {b["ngay"]: b["dong"] for b in vnd_bars}
    common = sorted(set(sm) & set(vm))
    diffs = sorted(abs(sm[d] - vm[d]) / vm[d] for d in common if vm[d] > 0)
    return {
        "ma": ma_chuan,
        "ssi_bars": len(ssi_bars),
        "ssi_tu": ssi_bars[0]["ngay"] if ssi_bars else None,
        "ssi_den": ssi_bars[-1]["ngay"] if ssi_bars else None,
        "vnd_bars": len(vnd_bars),
        "vnd_tu": vnd_bars[0]["ngay"] if vnd_bars else None,
        "vnd_den": vnd_bars[-1]["ngay"] if vnd_bars else None,
        "so_ngay_chung": len(common),
        "median_rel_diff_pct": round(diffs[len(diffs) // 2] * 100, 4) if diffs else None,
        "max_rel_diff_pct": round(max(diffs) * 100, 4) if diffs else None,
    }
