"""Chạy backtest dài hạn (~10 năm) cho các quy tắc ứng viên Z Stock trên rổ VN100.

Lưu cache ở `data_dir()/cache/backtest/` (KHÔNG commit cache nặng vào repo).
Xuất biểu đồ đường vốn `docs/backtest_duong_von.png` và JSON kết quả vào cache.
"""
from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

from zstock.backtest.chart import ve_duong_von_png
from zstock.backtest.data_loader import (
    backtest_cache_dir,
    doi_chieu_hai_nguon,
    tai_lich_su_dai_han,
)
from zstock.backtest.engine import (
    BacktestConfig,
    chay_backtest_ban,
    chay_backtest_mua,
    phan_loai_giai_doan_thi_truong,
)
from zstock.backtest.rules import QUY_TAC_BAN, QUY_TAC_MUA, build_context
from zstock.data_ssi import SsiProvider

TU_NGAY = date(2016, 1, 1)
TRAIN_END = "2021-12-31"
TEST_START = "2022-01-01"


def main() -> None:
    prov = SsiProvider()
    syms = prov.danh_sach()
    den = date.today()
    cdir = backtest_cache_dir()

    print(f"1. Doi chieu SSI vs VNDirect (tu 2015-01-01) cho 3 ma HOSE...")
    reconcile = [doi_chieu_hai_nguon(prov, m, date(2015, 1, 1), den) for m in ("FPT", "HPG", "VCB")]
    for r in reconcile:
        print("  ", r)

    print(f"\n2. Tai lich su dai han ({TU_NGAY} -> {den}) cho {len(syms)} ma VN100...")
    history: dict[str, list[dict]] = {}
    sources: dict[str, int] = {}
    errors: dict[str, str] = {}
    earliest_dates: list[str] = []

    for i, sym in enumerate(syms, 1):
        try:
            bars, ng = tai_lich_su_dai_han(prov, sym, TU_NGAY, den, cache_dir=cdir)
            history[sym] = bars
            sources[ng] = sources.get(ng, 0) + 1
            if bars:
                earliest_dates.append(bars[0]["ngay"])
            if i % 20 == 0 or i == 1 or i == len(syms):
                print(f"  [{i}/{len(syms)}] {sym}: {len(bars)} bars ({bars[0]['ngay'] if bars else '-'} -> {bars[-1]['ngay'] if bars else '-'}) [{ng}]", flush=True)
        except Exception as e:
            errors[sym] = str(e)
            print(f"  [{i}/{len(syms)}] {sym} ERROR: {e}", flush=True)
        time.sleep(0.1)

    contexts = {s: build_context(b) for s, b in history.items()}
    regimes = phan_loai_giai_doan_thi_truong(history, window=60)
    cfg = BacktestConfig(phi_mua=0.0015, phi_ban=0.0015, thue_ban=0.0010, gia_khop="mo")

    print("\n3. Backtest quy tac BAN (Full / Train 2016-2021 / Test 2022-2026)...")
    sell_results: dict[str, dict] = {}
    chart_series = []
    chart_colors = {
        "B&H DCA": (40, 50, 65),
        "S1c": (210, 65, 55),
        "S2b": (35, 130, 210),
        "S2c": (35, 165, 95),
        "S3": (190, 120, 20),
    }

    for seg_name, tu_s, den_s in [("full", None, None), ("train", None, TRAIN_END), ("test", TEST_START, None)]:
        seg_out = {}
        bh = chay_backtest_ban(history, contexts, "B&H DCA", None, cfg, tu_ngay=tu_s, den_ngay=den_s, tinh_ngau_nhien=False)
        seg_out["B&H DCA"] = {k: v for k, v in bh.items() if k not in ("dates", "equity_curve")}
        if seg_name == "full":
            chart_dates = bh["dates"]
            chart_series.append(("BH DCA", bh["equity_curve"], chart_colors["B&H DCA"]))
        for rname, rfn in QUY_TAC_BAN.items():
            res = chay_backtest_ban(history, contexts, rname, rfn, cfg, tu_ngay=tu_s, den_ngay=den_s, tinh_ngau_nhien=True)
            seg_out[rname] = {k: v for k, v in res.items() if k not in ("dates", "equity_curve")}
            if seg_name == "full":
                chart_series.append((rname, res["equity_curve"], chart_colors.get(rname, (120, 120, 120))))
        sell_results[seg_name] = seg_out

    print("4. Backtest quy tac MUA THEM (hold=20 phien, Full / Train / Test + Regime)...")
    buy_results: dict[str, dict] = {}
    for seg_name, tu_s, den_s in [("full", None, None), ("train", None, TRAIN_END), ("test", TEST_START, None)]:
        seg_out = {}
        base = chay_backtest_mua(history, contexts, "Baseline", None, cfg, hold_days=20, tu_ngay=tu_s, den_ngay=den_s, regimes_by_date=regimes)
        seg_out["Baseline"] = base
        for rname, rfn in QUY_TAC_MUA.items():
            res = chay_backtest_mua(history, contexts, rname, rfn, cfg, hold_days=20, tu_ngay=tu_s, den_ngay=den_s, regimes_by_date=regimes)
            seg_out[rname] = res
        buy_results[seg_name] = seg_out

    # Save JSON in cache (outside git repo)
    summary = {
        "fetched_at": den.isoformat(),
        "tu": TU_NGAY.isoformat(),
        "den": den.isoformat(),
        "train_end": TRAIN_END,
        "test_start": TEST_START,
        "config": {
            "phi_mua": cfg.phi_mua,
            "phi_ban": cfg.phi_ban,
            "thue_ban": cfg.thue_ban,
            "gia_khop": cfg.gia_khop,
            "ty_le_dca_thang": cfg.ty_le_dca_thang,
        },
        "symbols_ok": len(history),
        "symbols_err": len(errors),
        "sources": sources,
        "earliest_min": min(earliest_dates) if earliest_dates else None,
        "earliest_median": sorted(earliest_dates)[len(earliest_dates) // 2] if earliest_dates else None,
        "reconcile": reconcile,
        "sell": sell_results,
        "buy": buy_results,
    }
    out_json = cdir / "backtest_summary.json"
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    # Render PNG equity curve in docs/
    png_path = Path("docs") / "backtest_duong_von.png"
    ve_duong_von_png(
        chart_dates,
        chart_series,
        png_path,
        title="VN100 BACKTEST 2016-2026: SELL RULES VS BH DCA (NET OF FEES)",
    )
    print(f"\nDONE! Summary -> {out_json}")
    print(f"Chart -> {png_path}")


if __name__ == "__main__":
    main()
