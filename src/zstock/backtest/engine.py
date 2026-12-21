"""Động cơ mô phỏng backtest nhẹ theo từng phiên (thuần Python, không nhìn trước tương lai)."""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass
from typing import Callable

from .rules import IndicatorContext, build_context


@dataclass
class BacktestConfig:
    phi_mua: float = 0.0015   # 0,15%
    phi_ban: float = 0.0015   # 0,15%
    thue_ban: float = 0.0010  # 0,10%
    gia_khop: str = "mo"      # "mo" hoặc "dong" tại phiên t+1
    von_ban_dau: float = 100_000_000.0
    ty_le_dca_thang: float = 1.0 / 12.0  # mỗi đầu tháng giải ngân 1/12 vốn ban đầu nếu còn tiền mặt
    min_bars: int = 200


def gia_khop_phien(bar: dict, kieu: str = "mo") -> float:
    return float(bar["mo"] if kieu == "mo" else bar["dong"])


def phi_thue_ban(gia_tri: float, cfg: BacktestConfig) -> float:
    return gia_tri * (cfg.phi_ban + cfg.thue_ban)


def tinh_max_drawdown(equity: list[float]) -> float:
    """Trả về max drawdown dạng % âm (vd -23.5)."""
    if not equity:
        return 0.0
    peak = equity[0]
    mdd = 0.0
    for v in equity:
        if v > peak:
            peak = v
        if peak > 0:
            dd = (v / peak - 1.0) * 100.0
            if dd < mdd:
                mdd = dd
    return round(mdd, 2)


def lai_rong_sau_phi(gia_mua: float, gia_ban: float, cfg: BacktestConfig) -> float:
    """Lợi suất ròng (%) của một giao dịch mua->bán đã trừ đủ phí mua, phí bán, thuế bán."""
    chi = gia_mua * (1.0 + cfg.phi_mua)
    thu = gia_ban * (1.0 - cfg.phi_ban - cfg.thue_ban)
    if chi <= 0:
        return 0.0
    return (thu / chi - 1.0) * 100.0


def mo_phong_ban_mot_ma(
    bars: list[dict],
    ctx: IndicatorContext,
    sell_fn: Callable[[IndicatorContext, int], bool] | None,
    cfg: BacktestConfig,
    tu_ngay: str | None = None,
    den_ngay: str | None = None,
    allowed_sell_indices: set[int] | None = None,
) -> dict:
    """Mô phỏng DCA đầu tháng + bán toàn bộ khi tín hiệu bán nổ & đang có lãi ròng.

    - Tín hiệu tính ở cuối phiên `t` -> lệnh giả khớp ở phiên `t+1` (`cfg.gia_khop`).
    - Nếu `sell_fn is None` và `allowed_sell_indices is None`: chế độ Giữ đến cuối kỳ (DCA B&H).
    - Nếu `allowed_sell_indices` được truyền: dùng tập ngày tín hiệu cho trước (cho mốc ngẫu nhiên).
    """
    n = len(bars)
    if n < 3:
        return {"so_tin_hieu": 0, "so_giao_dich": 0, "trades": [], "equity": [], "dates": [], "loi_suat_pct": 0.0, "mdd_pct": 0.0}

    cash = cfg.von_ban_dau
    qty = 0.0
    total_cost = 0.0  # gồm phí mua
    last_month = ""
    pending_sell = False
    pending_buy_amount = 0.0
    so_tin_hieu = 0
    trades: list[float] = []
    equity: list[float] = []
    dates: list[str] = []

    for i in range(n):
        d = bars[i]["ngay"]
        in_window = (tu_ngay is None or d >= tu_ngay) and (den_ngay is None or d <= den_ngay)
        if not in_window:
            continue

        # 1. Thực thi lệnh treo từ cuối phiên trước (t -> t+1, KHÔNG nhìn trước)
        exec_price = gia_khop_phien(bars[i], cfg.gia_khop)
        if exec_price > 0:
            if pending_sell and qty > 0:
                gross = qty * exec_price
                net = gross - phi_thue_ban(gross, cfg)
                ret_pct = (net / total_cost - 1.0) * 100.0 if total_cost > 0 else 0.0
                trades.append(ret_pct)
                cash += net
                qty = 0.0
                total_cost = 0.0
                pending_sell = False
            elif pending_buy_amount > 0 and cash > 0:
                alloc = min(cash, pending_buy_amount)
                buy_qty = alloc / (exec_price * (1.0 + cfg.phi_mua))
                qty += buy_qty
                total_cost += alloc
                cash -= alloc
                pending_buy_amount = 0.0
            else:
                pending_sell = False
                pending_buy_amount = 0.0

        # 2. Ghi nhận giá trị tài sản cuối phiên i (mark-to-market theo giá đóng cửa)
        close_p = float(bars[i]["dong"])
        equity.append(cash + qty * close_p)
        dates.append(d)

        # 3. Sinh quyết định cuối phiên i cho phiên i+1
        if i + 1 >= n:
            continue
        next_d = bars[i + 1]["ngay"]
        if den_ngay is not None and next_d > den_ngay:
            continue

        # Kiểm tra tín hiệu bán (chỉ khi đang giữ VÀ đang có lãi ròng sau phí/thuế!)
        fired_sell = False
        if qty > 0 and total_cost > 0 and i >= cfg.min_bars:
            avg_cost_incl_buy = total_cost / qty
            co_lai_rong = close_p * (1.0 - cfg.phi_ban - cfg.thue_ban) > avg_cost_incl_buy
            if co_lai_rong:
                if allowed_sell_indices is not None:
                    fired_sell = i in allowed_sell_indices
                elif sell_fn is not None:
                    fired_sell = bool(sell_fn(ctx, i))
        if fired_sell:
            so_tin_hieu += 1
            pending_sell = True
            pending_buy_amount = 0.0
            continue

        # Quy tắc vào lệnh cố định, độc lập: DCA đầu mỗi tháng
        ym = next_d[:7]
        if ym != last_month and cash >= cfg.von_ban_dau * 0.01:
            last_month = ym
            pending_buy_amount = cfg.von_ban_dau * cfg.ty_le_dca_thang

    final_val = equity[-1] if equity else cfg.von_ban_dau
    ret_pct = (final_val / cfg.von_ban_dau - 1.0) * 100.0
    return {
        "so_tin_hieu": so_tin_hieu,
        "so_giao_dich": len(trades),
        "trades": trades,
        "equity": equity,
        "dates": dates,
        "loi_suat_pct": round(ret_pct, 2),
        "mdd_pct": tinh_max_drawdown(equity),
    }


def _tom_tat_giao_dich(trades: list[float]) -> dict:
    if not trades:
        return {"so_lenh": 0, "tb_pct": None, "trung_vi_pct": None, "ty_le_thang_pct": None}
    wins = sum(1 for r in trades if r > 0)
    return {
        "so_lenh": len(trades),
        "tb_pct": round(statistics.mean(trades), 2),
        "trung_vi_pct": round(statistics.median(trades), 2),
        "ty_le_thang_pct": round(wins / len(trades) * 100.0, 1),
    }


def gop_duong_von_deu(results: list[dict], von_ban_dau: float) -> tuple[list[str], list[float]]:
    """Gộp đường vốn tỷ trọng đều theo ngày cho toàn bộ rổ mã."""
    by_date: dict[str, list[float]] = {}
    for r in results:
        for d, v in zip(r["dates"], r["equity"]):
            by_date.setdefault(d, []).append(v / von_ban_dau * 100.0)
    dates = sorted(by_date)
    vals = [sum(by_date[d]) / len(by_date[d]) for d in dates]
    return dates, vals


def chay_backtest_ban(
    history: dict[str, list[dict]],
    contexts: dict[str, IndicatorContext],
    sell_name: str,
    sell_fn: Callable[[IndicatorContext, int], bool] | None,
    cfg: BacktestConfig,
    tu_ngay: str | None = None,
    den_ngay: str | None = None,
    seed: int = 42,
    tinh_ngau_nhien: bool = False,
) -> dict:
    """Chạy backtest bán trên toàn rổ mã, tuỳ chọn chạy kèm mốc ngẫu nhiên cùng tần suất."""
    rng = random.Random(seed)
    res_list: list[dict] = []
    all_trades: list[float] = []
    tong_tin_hieu = 0
    rand_res_list: list[dict] = []
    rand_trades: list[float] = []

    for sym in sorted(history):
        bars = history[sym]
        ctx = contexts[sym]
        if len(bars) <= cfg.min_bars + 5:
            continue
        r = mo_phong_ban_mot_ma(bars, ctx, sell_fn, cfg, tu_ngay=tu_ngay, den_ngay=den_ngay)
        res_list.append(r)
        all_trades.extend(r["trades"])
        tong_tin_hieu += r["so_tin_hieu"]

        if tinh_ngau_nhien and sell_fn is not None and r["so_tin_hieu"] > 0:
            elig = [
                i
                for i in range(cfg.min_bars, len(bars) - 1)
                if (tu_ngay is None or bars[i]["ngay"] >= tu_ngay)
                and (den_ngay is None or bars[i]["ngay"] <= den_ngay)
            ]
            k = min(len(elig), r["so_tin_hieu"])
            picked = set(rng.sample(elig, k)) if k > 0 else set()
            rr = mo_phong_ban_mot_ma(
                bars, ctx, None, cfg, tu_ngay=tu_ngay, den_ngay=den_ngay, allowed_sell_indices=picked
            )
            rand_res_list.append(rr)
            rand_trades.extend(rr["trades"])

    dates, eq_curve = gop_duong_von_deu(res_list, cfg.von_ban_dau)
    ret_ew = round(eq_curve[-1] - 100.0, 2) if eq_curve else 0.0
    mdd_ew = tinh_max_drawdown(eq_curve)
    out = {
        "ten": sell_name,
        "so_ma": len(res_list),
        "so_tin_hieu": tong_tin_hieu,
        "so_giao_dich": len(all_trades),
        "loi_suat_ew_pct": ret_ew,
        "mdd_ew_pct": mdd_ew,
        "giao_dich": _tom_tat_giao_dich(all_trades),
        "dates": dates,
        "equity_curve": [round(v, 2) for v in eq_curve],
    }
    if tinh_ngau_nhien and rand_res_list:
        _, req = gop_duong_von_deu(rand_res_list, cfg.von_ban_dau)
        out["ngau_nhien"] = {
            "so_giao_dich": len(rand_trades),
            "loi_suat_ew_pct": round(req[-1] - 100.0, 2) if req else 0.0,
            "mdd_ew_pct": tinh_max_drawdown(req),
            "giao_dich": _tom_tat_giao_dich(rand_trades),
        }
    return out


def chay_backtest_mua(
    history: dict[str, list[dict]],
    contexts: dict[str, IndicatorContext],
    buy_name: str,
    buy_fn: Callable[[IndicatorContext, int], bool] | None,
    cfg: BacktestConfig,
    hold_days: int = 20,
    tu_ngay: str | None = None,
    den_ngay: str | None = None,
    seed: int = 42,
    regimes_by_date: dict[str, str] | None = None,
) -> dict:
    """Đánh giá quy tắc mua thêm: vào ở t+1, đóng ở t+1+hold_days, đã trừ phí/thuế."""
    rng = random.Random(seed)
    rets: list[float] = []
    rand_rets: list[float] = []
    by_regime: dict[str, list[float]] = {"tang": [], "di_ngang": [], "giam": []}
    so_tin_hieu = 0

    for sym in sorted(history):
        bars = history[sym]
        ctx = contexts[sym]
        n = len(bars)
        elig_indices: list[int] = []
        sym_sigs = 0

        for i in range(cfg.min_bars, n - 1 - hold_days):
            d = bars[i]["ngay"]
            if (tu_ngay is not None and d < tu_ngay) or (den_ngay is not None and d > den_ngay):
                continue
            elig_indices.append(i)
            hit = True if buy_fn is None else bool(buy_fn(ctx, i))
            if hit:
                sym_sigs += 1
                entry = gia_khop_phien(bars[i + 1], cfg.gia_khop)
                exit_p = float(bars[i + 1 + hold_days]["dong"])
                if entry > 0:
                    r_pct = lai_rong_sau_phi(entry, exit_p, cfg)
                    rets.append(r_pct)
                    if regimes_by_date and d in regimes_by_date:
                        by_regime[regimes_by_date[d]].append(r_pct)

        so_tin_hieu += sym_sigs
        if buy_fn is not None and sym_sigs > 0 and elig_indices:
            k = min(len(elig_indices), sym_sigs)
            for idx in rng.sample(elig_indices, k):
                entry = gia_khop_phien(bars[idx + 1], cfg.gia_khop)
                exit_p = float(bars[idx + 1 + hold_days]["dong"])
                if entry > 0:
                    rand_rets.append(lai_rong_sau_phi(entry, exit_p, cfg))

    out = {
        "ten": buy_name,
        "hold_days": hold_days,
        "so_tin_hieu": so_tin_hieu,
        "giao_dich": _tom_tat_giao_dich(rets),
    }
    if buy_fn is not None:
        out["ngau_nhien"] = _tom_tat_giao_dich(rand_rets)
    if regimes_by_date:
        out["theo_giai_doan"] = {k: _tom_tat_giao_dich(v) for k, v in by_regime.items()}
    return out


def phan_loai_giai_doan_thi_truong(history: dict[str, list[dict]], window: int = 60) -> dict[str, str]:
    """Xác định giai đoạn thị trường từng ngày dựa trên lợi suất trung bình EW 60 phiên."""
    by_date_ret: dict[str, list[float]] = {}
    for bars in history.values():
        for i in range(window, len(bars)):
            c0, c1 = bars[i - window]["dong"], bars[i]["dong"]
            if c0 > 0:
                by_date_ret.setdefault(bars[i]["ngay"], []).append(c1 / c0 - 1.0)
    out: dict[str, str] = {}
    for d, vals in by_date_ret.items():
        avg = sum(vals) / len(vals)
        if avg > 0.05:
            out[d] = "tang"
        elif avg < -0.05:
            out[d] = "giam"
        else:
            out[d] = "di_ngang"
    return out
