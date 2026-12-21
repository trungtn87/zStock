"""Chạy backtest 10 năm VN100 (2016-2026) cho "chiến lược vòng đời" của Owner.

Đọc cache có sẵn từ `%LOCALAPPDATA%\\z-stock\\cache\\backtest\\` (không gọi lại API nếu đã có).
Xuất JSON tóm tắt vào cache (ngoài repo) và biểu đồ `docs/chien_luoc_vong_doi_bieu_do.png`.
"""
from __future__ import annotations

import json
from pathlib import Path

from zstock.backtest.chart import ve_duong_von_png
from zstock.backtest.data_loader import backtest_cache_dir
from zstock.backtest.engine import phan_loai_giai_doan_thi_truong
from zstock.backtest.vong_doi import (
    VongDoiConfig,
    chay_backtest_vong_doi,
    mo_phong_danh_muc_tuan_tu,
)

TRAIN_END = "2021-12-31"
TEST_START = "2022-01-01"


def _doc_cache_vn100() -> dict[str, list[dict]]:
    cdir = backtest_cache_dir()
    history: dict[str, list[dict]] = {}
    for p in sorted(cdir.glob("hist_*.json")):
        parts = p.stem.split("_")
        if len(parts) >= 2:
            sym = parts[1].upper()
            entry = json.loads(p.read_text(encoding="utf-8"))
            bars = entry.get("bars", [])
            if bars:
                history[sym] = bars
    return history


def main() -> None:
    history = _doc_cache_vn100()
    print(f"Loaded {len(history)} symbols from cache.")
    regimes = phan_loai_giai_doan_thi_truong(history, window=60)

    # 1. Lưới tham số (chốt 8/10/12%, mua thêm 8/10/15%, tối đa 0/1/2/3 lần) — điểm vào đầu mỗi tháng
    grid_configs: list[tuple[str, VongDoiConfig]] = [
        ("chot10_K0 (khong mua them)", VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=10, so_lan_mua_them_toi_da=0)),
        ("chot8_mua8_K2", VongDoiConfig(muc_chot_loi_pct=8, muc_mua_them_pct=8, so_lan_mua_them_toi_da=2)),
        ("chot10_mua8_K2", VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=8, so_lan_mua_them_toi_da=2)),
        ("chot10_mua10_K1", VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=10, so_lan_mua_them_toi_da=1)),
        ("chot10_mua10_K2", VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=10, so_lan_mua_them_toi_da=2)),
        ("chot10_mua10_K3", VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=10, so_lan_mua_them_toi_da=3)),
        ("chot10_mua15_K2", VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=15, so_lan_mua_them_toi_da=2)),
        ("chot12_mua10_K2", VongDoiConfig(muc_chot_loi_pct=12, muc_mua_them_pct=10, so_lan_mua_them_toi_da=2)),
        ("chot12_mua15_K3", VongDoiConfig(muc_chot_loi_pct=12, muc_mua_them_pct=15, so_lan_mua_them_toi_da=3)),
        # Kiểm tra độ nhạy dung sai hoà vốn & LIFO tách lot trên cấu hình gốc (10%, 10%, K=2)
        ("chot10_mua10_K2_hs0.5", VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=10, dung_sai_hoa_von_pct=0.5, so_lan_mua_them_toi_da=2)),
        ("chot10_mua10_K2_hs1.0", VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=10, dung_sai_hoa_von_pct=1.0, so_lan_mua_them_toi_da=2)),
        ("chot10_mua10_K2_LIFO", VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=10, so_lan_mua_them_toi_da=2, kieu_gia_von_sau_ban="lifo")),
    ]

    grid_dau_thang: dict[str, dict] = {}
    grid_ngau_nhien: dict[str, dict] = {}
    train_test_base: dict[str, dict] = {}

    for label, cfg in grid_configs:
        dt = chay_backtest_vong_doi(history, cfg, kieu_vao="dau_thang", regimes_by_date=regimes)
        grid_dau_thang[label] = dt
        print(
            f"[dau_thang] {label:26s} | n={dt['so_vong_doi']} | chot={dt['da_ket_thuc_pct']:5.1f}% "
            f"| lai={dt['co_lai_pct']:5.1f}% | ket={dt['ket_xe_pct']:4.1f}% "
            f"| med={dt['phien_trung_vi']:5.1f}p max={dt['phien_dai_nhat']:4d}p "
            f"| ROI_max={dt['roi_von_max_tb_pct']:6.2f}% | worstDD={dt['lo_chua_chot_te_nhat_pct']:6.1f}%"
        )

    # Điểm vào ngẫu nhiên cho nhóm cấu hình chính (kiểm tra tính ổn định)
    for label, cfg in grid_configs[:8]:
        rn = chay_backtest_vong_doi(history, cfg, kieu_vao="ngau_nhien", so_diem_ngau_nhien=40, seed=42)
        grid_ngau_nhien[label] = rn

    # Train vs Test cho (chot10_K0, chot10_mua10_K1/K2/K3, LIFO)
    for label in ("chot10_K0 (khong mua them)", "chot10_mua10_K1", "chot10_mua10_K2", "chot10_mua10_K3", "chot10_mua10_K2_LIFO"):
        cfg = dict(grid_configs)[label]
        train_test_base[label] = {
            "train": chay_backtest_vong_doi(history, cfg, kieu_vao="dau_thang", den_ngay=TRAIN_END),
            "test": chay_backtest_vong_doi(history, cfg, kieu_vao="dau_thang", tu_ngay=TEST_START),
        }

    # 2. Mô phỏng danh mục tuần tự 1 slot/mã (so sánh đường vốn, MDD danh mục, % vốn chiếm dụng)
    print("\nSequential portfolio simulation (2016-2026, equal capital per stock):")
    seq_results: dict[str, dict] = {}
    chart_series = []
    bh_cfg = VongDoiConfig(muc_chot_loi_pct=10, muc_mua_them_pct=10, so_lan_mua_them_toi_da=0)
    bh = mo_phong_danh_muc_tuan_tu(history, bh_cfg, giu_den_cuoi=True)
    seq_results["BH_1_phan"] = {k: v for k, v in bh.items() if k not in ("dates", "equity_curve")}
    chart_dates = bh["dates"]
    chart_series.append(("BH 1 PHAN", bh["equity_curve"], (40, 50, 65)))
    print(f"  BH_1_phan          | ret={bh['loi_suat_ew_pct']:7.2f}% | MDD={bh['mdd_ew_pct']:6.2f}% | occ_tb={bh['von_chiem_dung_tb_pct']:5.1f}% occ_max={bh['von_chiem_dung_max_pct']:5.1f}%")

    for label, color in [
        ("chot10_K0 (khong mua them)", (190, 120, 20)),
        ("chot10_mua10_K1", (210, 65, 55)),
        ("chot10_mua10_K2", (35, 130, 210)),
        ("chot10_mua10_K3", (35, 165, 95)),
    ]:
        cfg = dict(grid_configs)[label]
        sr = mo_phong_danh_muc_tuan_tu(history, cfg, giu_den_cuoi=False)
        seq_results[label] = {k: v for k, v in sr.items() if k not in ("dates", "equity_curve")}
        short_lbl = label.split(" ")[0].replace("chot10_", "").replace("mua10_", "")
        chart_series.append((short_lbl, sr["equity_curve"], color))
        print(
            f"  {label:26s} | ret={sr['loi_suat_ew_pct']:7.2f}% | MDD={sr['mdd_ew_pct']:6.2f}% "
            f"| occ_tb={sr['von_chiem_dung_tb_pct']:5.1f}% occ_max={sr['von_chiem_dung_max_pct']:5.1f}% "
            f"| vong={sr['tong_vong']} chot={sr['tong_chot']} ma_ket={sr['so_ma_ket_cuoi_ky']}"
        )

    out_json = backtest_cache_dir() / "vong_doi_summary.json"
    out_json.write_text(
        json.dumps(
            {
                "symbols": len(history),
                "train_end": TRAIN_END,
                "test_start": TEST_START,
                "grid_dau_thang": grid_dau_thang,
                "grid_ngau_nhien": grid_ngau_nhien,
                "train_test": train_test_base,
                "sequential_portfolio": seq_results,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    png_path = Path("docs") / "chien_luoc_vong_doi_bieu_do.png"
    ve_duong_von_png(
        chart_dates,
        chart_series,
        png_path,
        title="VN100 2016-2026: LIFECYCLE STRATEGY VS BH (RESERVED 1+K LOTS)",
    )
    print(f"\nSaved JSON -> {out_json}")
    print(f"Saved Chart -> {png_path}")


if __name__ == "__main__":
    main()
