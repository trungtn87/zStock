"""Mô phỏng "chiến lược vòng đời" theo từng phần (lot) cho backtest 10 năm VN100.

Chỉ phục vụ nghiên cứu, không bật quy tắc mặc định, không khuyến nghị đầu tư.
"""
from __future__ import annotations

import random
import statistics
from dataclasses import dataclass

from .engine import BacktestConfig, gia_khop_phien, phi_thue_ban, tinh_max_drawdown


@dataclass
class VongDoiConfig:
    muc_chot_loi_pct: float = 10.0       # chốt lời hết khi lãi >= mức này so với GV BQ
    muc_mua_them_pct: float = 10.0       # mua thêm khi lỗ >= mức này so với GV BQ
    dung_sai_hoa_von_pct: float = 0.0    # khi đang có >= 2 phần, bán phần mới nhất khi lãi >= mức này (0 = hoà vốn ròng)
    so_lan_mua_them_toi_da: int = 2      # số lần mua thêm tối đa (0 = chỉ chốt +X%, không mua thêm)
    ty_le_von_moi_phan: float = 1.0      # tỷ lệ vốn mỗi phần mua thêm so với phần 1 (1.0 = bằng nhau)
    kieu_gia_von_sau_ban: str = "binh_quan"  # "binh_quan" (theo replay Z Stock) | "lifo" (giữ giá vốn gốc từng phần)
    phi_mua: float = 0.0015
    phi_ban: float = 0.0015
    thue_ban: float = 0.0010
    gia_khop: str = "mo"                 # khớp lệnh ở phiên t+1 ("mo" hoặc "dong")
    von_mot_phan: float = 10_000_000.0


def _avg_cost_of_lots(lots: list[dict], kieu: str) -> tuple[float, float]:
    """Trả về `(tong_sl, gv_bq_sau_phi_mua)` theo kiểu tính giá vốn."""
    tot_qty = sum(lt["qty"] for lt in lots)
    if tot_qty <= 0:
        return 0.0, 0.0
    tot_cost = sum(lt["cost"] for lt in lots)
    return tot_qty, tot_cost / tot_qty


def _buoc_tu_lots(so_phan: int, so_lan_mua_them: int, da_ket_thuc: bool) -> str:
    if da_ket_thuc:
        return "da_ket_thuc"
    if so_phan <= 1:
        return "giu_1_phan"
    return f"mua_them_{so_lan_mua_them}_lan"


def mo_phong_mot_vong_doi(
    bars: list[dict],
    start_idx: int,
    cfg: VongDoiConfig,
    end_idx: int | None = None,
) -> dict:
    """Mô phỏng MỘT vòng đời bắt đầu từ phiên `start_idx` (mua phần 1 ở `start_idx`).

    - Tín hiệu tính ở cuối phiên `t`, lệnh giả khớp ở phiên `t+1` (`cfg.gia_khop`).
    - Không nhìn trước tương lai.
    - Theo dõi chính xác: vốn tối đa chiếm dụng, lỗ chưa chốt tồi nhất, thời gian vòng đời,
      trạng thái "kẹt" (đã mua thêm tối đa mà giá vẫn dưới vốn bình quân khi hết dữ liệu).
    """
    n = len(bars)
    stop = n if end_idx is None else min(n, end_idx + 1)
    if start_idx < 0 or start_idx >= stop:
        raise ValueError("start_idx nằm ngoài khoảng dữ liệu")

    p0 = gia_khop_phien(bars[start_idx], cfg.gia_khop)
    if p0 <= 0:
        raise ValueError("Giá mua phần 1 không hợp lệ")

    bt_cfg = BacktestConfig(phi_mua=cfg.phi_mua, phi_ban=cfg.phi_ban, thue_ban=cfg.thue_ban)
    # Khởi tạo phần 1
    lot1_qty = cfg.von_mot_phan / (p0 * (1.0 + cfg.phi_mua))
    lots: list[dict] = [{"qty": lot1_qty, "cost": cfg.von_mot_phan, "entry_price": p0}]
    tong_tien_chi = cfg.von_mot_phan
    tong_tien_thu = 0.0
    von_cam_ket_max = cfg.von_mot_phan
    von_dang_giu_max = cfg.von_mot_phan
    so_phan_max = 1
    so_lan_mua_them_tong = 0  # tổng số lần từng mua thêm trong vòng đời
    worst_unrealized_pct = 0.0

    pending: str | None = None  # "chot_het" | "ban_phan_cuoi" | "mua_them"
    ket_thuc = False
    ly_do_ket_thuc = "het_du_lieu"
    ket_thuc_idx = stop - 1

    # Quy đổi ngưỡng giá vốn sau phí/thuế bán
    ban_net_factor = 1.0 - cfg.phi_ban - cfg.thue_ban
    eps = 1e-9

    for i in range(start_idx, stop):
        exec_p = gia_khop_phien(bars[i], cfg.gia_khop)
        if i > start_idx and pending is not None and exec_p > 0:
            if pending == "chot_het" and lots:
                tot_qty = sum(lt["qty"] for lt in lots)
                gross = tot_qty * exec_p
                tong_tien_thu += gross - phi_thue_ban(gross, bt_cfg)
                lots.clear()
                ket_thuc = True
                ly_do_ket_thuc = "chot_loi"
                ket_thuc_idx = i
                pending = None
                break
            elif pending == "ban_phan_cuoi" and len(lots) >= 2:
                last_lot = lots.pop()
                gross = last_lot["qty"] * exec_p
                net = gross - phi_thue_ban(gross, bt_cfg)
                tong_tien_thu += net
                if cfg.kieu_gia_von_sau_ban == "binh_quan":
                    # Cập nhật lại cost của các lot còn lại theo nguyên tắc bình quân gia quyền replay():
                    # vốn còn lại = tổng cost cũ * (qty_moi / qty_cu)
                    tot_qty_before = sum(lt["qty"] for lt in lots) + last_lot["qty"]
                    tot_cost_before = sum(lt["cost"] for lt in lots) + last_lot["cost"]
                    rem_qty = sum(lt["qty"] for lt in lots)
                    if rem_qty > 0 and tot_qty_before > 0:
                        avg_c = tot_cost_before / tot_qty_before
                        for lt in lots:
                            lt["cost"] = lt["qty"] * avg_c
                pending = None
            elif pending == "mua_them":
                add_cost = cfg.von_mot_phan * cfg.ty_le_von_moi_phan
                add_qty = add_cost / (exec_p * (1.0 + cfg.phi_mua))
                lots.append({"qty": add_qty, "cost": add_cost, "entry_price": exec_p})
                tong_tien_chi += add_cost
                so_lan_mua_them_tong += 1
                von_dang_giu_now = sum(lt["cost"] for lt in lots)
                if von_dang_giu_now > von_dang_giu_max:
                    von_dang_giu_max = von_dang_giu_now
                if tong_tien_chi > von_cam_ket_max:
                    von_cam_ket_max = tong_tien_chi
                if len(lots) > so_phan_max:
                    so_phan_max = len(lots)
                pending = None
            else:
                pending = None

        if not lots:
            break

        close_p = float(bars[i]["dong"])
        tot_qty, avg_cost = _avg_cost_of_lots(lots, cfg.kieu_gia_von_sau_ban)
        if tot_qty <= 0 or avg_cost <= 0:
            break

        # Lãi/lỗ chưa chốt ròng (%) so với giá vốn bình quân hiện tại (sau phí/thuế bán)
        lai_lo_pct = (close_p * ban_net_factor / avg_cost - 1.0) * 100.0
        if lai_lo_pct < worst_unrealized_pct:
            worst_unrealized_pct = lai_lo_pct

        if i + 1 >= stop:
            continue

        # Quy tắc quyết định cuối phiên i cho phiên i+1
        if len(lots) == 1:
            if lai_lo_pct >= cfg.muc_chot_loi_pct - eps:
                pending = "chot_het"
            elif lai_lo_pct <= -cfg.muc_mua_them_pct + eps and cfg.so_lan_mua_them_toi_da >= 1:
                pending = "mua_them"
        else:
            # Đang giữ >= 2 phần:
            # - Nếu giá về hoà vốn (hoặc hơi lãi <= dung sai) -> bán phần mới nhất
            # - Nếu giá vọt thẳng lên chốt lời -> bán hết luôn (bảo vệ trường hợp nhảy gap)
            # - Nếu giá tiếp tục giảm thêm -muc_mua_them_pct so với GV BQ và chưa chạm trần -> mua thêm
            if lai_lo_pct >= cfg.muc_chot_loi_pct - eps:
                pending = "chot_het"
            elif lai_lo_pct >= cfg.dung_sai_hoa_von_pct - eps:
                pending = "ban_phan_cuoi"
            elif (
                lai_lo_pct <= -cfg.muc_mua_them_pct + eps
                and (len(lots) - 1) < cfg.so_lan_mua_them_toi_da
            ):
                pending = "mua_them"

    # Đánh giá kết thúc khi hết dữ liệu
    so_phan_cuoi = len(lots)
    da_ket_thuc_gia_tri = tong_tien_thu
    if lots:
        last_close = float(bars[stop - 1]["dong"])
        tot_qty, avg_cost = _avg_cost_of_lots(lots, cfg.kieu_gia_von_sau_ban)
        gia_tri_con_lai_rong = tot_qty * last_close * ban_net_factor
        da_ket_thuc_gia_tri += gia_tri_con_lai_rong
        dang_lo_cuoi = last_close * ban_net_factor < avg_cost
        da_max_phan = (len(lots) - 1) >= cfg.so_lan_mua_them_toi_da
        ket_xe = (not ket_thuc) and da_max_phan and dang_lo_cuoi
    else:
        ket_xe = False

    if ket_xe:
        ly_do_ket_thuc = "ket_max_phan"

    pnl_vnd = da_ket_thuc_gia_tri - tong_tien_chi
    # Lợi suất trên vốn tối đa chiếm dụng (để so sánh công bằng với B&H 1 phần)
    von_max_du_tinh = cfg.von_mot_phan * (1.0 + cfg.so_lan_mua_them_toi_da * cfg.ty_le_von_moi_phan)
    roi_tren_von_max_pct = (pnl_vnd / von_max_du_tinh) * 100.0
    roi_tren_tong_chi_pct = (pnl_vnd / tong_tien_chi) * 100.0 if tong_tien_chi > 0 else 0.0
    so_phien = max(1, ket_thuc_idx - start_idx + 1)

    return {
        "start_ngay": bars[start_idx]["ngay"],
        "end_ngay": bars[ket_thuc_idx]["ngay"],
        "so_phien": so_phien,
        "ket_thuc": ket_thuc,
        "ket_xe": ket_xe,
        "ly_do": ly_do_ket_thuc,
        "pnl_vnd": pnl_vnd,
        "co_lai": pnl_vnd > 0,
        "roi_tren_von_max_pct": roi_tren_von_max_pct,
        "roi_tren_tong_chi_pct": roi_tren_tong_chi_pct,
        "so_phan_max": so_phan_max,
        "so_phan_cuoi": so_phan_cuoi,
        "so_lan_mua_them_tong": so_lan_mua_them_tong,
        "von_dang_giu_max_x": von_dang_giu_max / cfg.von_mot_phan,
        "worst_unrealized_pct": worst_unrealized_pct,
    }


def _chon_diem_vao_dau_thang(bars: list[dict], tu_ngay: str | None = None, den_ngay: str | None = None) -> list[int]:
    """Ngày giao dịch đầu tiên của mỗi tháng."""
    out: list[int] = []
    last_ym = ""
    for i, b in enumerate(bars[:-2]):
        d = b["ngay"]
        if (tu_ngay is not None and d < tu_ngay) or (den_ngay is not None and d > den_ngay):
            continue
        ym = d[:7]
        if ym != last_ym:
            last_ym = ym
            out.append(i)
    return out


def _chon_diem_vao_ngau_nhien(
    bars: list[dict],
    so_diem: int,
    rng: random.Random,
    tu_ngay: str | None = None,
    den_ngay: str | None = None,
) -> list[int]:
    elig = [
        i
        for i, b in enumerate(bars[:-2])
        if (tu_ngay is None or b["ngay"] >= tu_ngay) and (den_ngay is None or b["ngay"] <= den_ngay)
    ]
    if not elig:
        return []
    k = min(len(elig), so_diem)
    return sorted(rng.sample(elig, k))


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    pos = (len(sorted_vals) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def chay_backtest_vong_doi(
    history: dict[str, list[dict]],
    cfg: VongDoiConfig,
    kieu_vao: str = "dau_thang",  # "dau_thang" | "ngau_nhien"
    so_diem_ngau_nhien: int = 40,
    tu_ngay: str | None = None,
    den_ngay: str | None = None,
    seed: int = 42,
    regimes_by_date: dict[str, str] | None = None,
) -> dict:
    """Chạy thống kê vòng đời trên toàn bộ rổ mã (mỗi điểm vào = 1 vòng đời độc lập)."""
    rng = random.Random(seed)
    all_res: list[dict] = []
    by_regime: dict[str, list[dict]] = {"tang": [], "di_ngang": [], "giam": []}

    for sym in sorted(history):
        bars = history[sym]
        if len(bars) < 30:
            continue
        end_idx = len(bars) - 1
        if den_ngay is not None:
            valid = [i for i, b in enumerate(bars) if b["ngay"] <= den_ngay]
            if not valid:
                continue
            end_idx = valid[-1]
        if kieu_vao == "dau_thang":
            starts = _chon_diem_vao_dau_thang(bars, tu_ngay=tu_ngay, den_ngay=den_ngay)
        else:
            starts = _chon_diem_vao_ngau_nhien(bars, so_diem_ngau_nhien, rng, tu_ngay=tu_ngay, den_ngay=den_ngay)

        for st in starts:
            if st >= end_idx:
                continue
            r = mo_phong_mot_vong_doi(bars, st, cfg, end_idx=end_idx)
            all_res.append(r)
            if regimes_by_date and r["start_ngay"] in regimes_by_date:
                by_regime[regimes_by_date[r["start_ngay"]]].append(r)

    if not all_res:
        return {"so_vong_doi": 0}

    n = len(all_res)
    durs = sorted(r["so_phien"] for r in all_res)
    rois_max = [r["roi_tren_von_max_pct"] for r in all_res]
    rois_chi = [r["roi_tren_tong_chi_pct"] for r in all_res]
    wdd = sorted(r["worst_unrealized_pct"] for r in all_res)
    max_cap_x = [r["von_dang_giu_max_x"] for r in all_res]
    cham_tran = sum(1 for r in all_res if (r["so_phan_max"] - 1) >= cfg.so_lan_mua_them_toi_da and cfg.so_lan_mua_them_toi_da > 0)

    def _tom_tat_nhom(items: list[dict]) -> dict:
        if not items:
            return {"n": 0}
        m = len(items)
        return {
            "n": m,
            "ket_thuc_pct": round(sum(1 for x in items if x["ket_thuc"]) / m * 100.0, 1),
            "co_lai_pct": round(sum(1 for x in items if x["co_lai"]) / m * 100.0, 1),
            "ket_xe_pct": round(sum(1 for x in items if x["ket_xe"]) / m * 100.0, 1),
            "roi_von_max_tb_pct": round(statistics.mean(x["roi_tren_von_max_pct"] for x in items), 2),
            "phien_trung_vi": round(statistics.median(x["so_phien"] for x in items), 1),
        }

    out = {
        "kieu_vao": kieu_vao,
        "so_vong_doi": n,
        "da_ket_thuc_pct": round(sum(1 for r in all_res if r["ket_thuc"]) / n * 100.0, 1),
        "co_lai_pct": round(sum(1 for r in all_res if r["co_lai"]) / n * 100.0, 1),
        "ket_xe_pct": round(sum(1 for r in all_res if r["ket_xe"]) / n * 100.0, 1),
        "cham_tran_von_pct": round(cham_tran / n * 100.0, 1),
        "von_max_tb_x": round(statistics.mean(max_cap_x), 2),
        "phien_trung_vi": round(_percentile(durs, 0.5), 1),
        "phien_p75": round(_percentile(durs, 0.75), 1),
        "phien_p90": round(_percentile(durs, 0.90), 1),
        "phien_dai_nhat": int(durs[-1]),
        "roi_von_max_tb_pct": round(statistics.mean(rois_max), 2),
        "roi_von_max_trung_vi_pct": round(statistics.median(rois_max), 2),
        "roi_tong_chi_tb_pct": round(statistics.mean(rois_chi), 2),
        "lo_chua_chot_trung_vi_pct": round(_percentile(wdd, 0.5), 2),
        "lo_chua_chot_p10_pct": round(_percentile(wdd, 0.10), 2),
        "lo_chua_chot_te_nhat_pct": round(wdd[0], 2),
    }
    if regimes_by_date:
        out["theo_giai_doan"] = {k: _tom_tat_nhom(v) for k, v in by_regime.items()}
    return out


def mo_phong_danh_muc_tuan_tu(
    history: dict[str, list[dict]],
    cfg: VongDoiConfig,
    giu_den_cuoi: bool = False,
    tu_ngay: str | None = None,
    den_ngay: str | None = None,
) -> dict:
    """Mô phỏng danh mục tuần tự 1 slot/mã (vốn phân bổ đều cho 100 mã, mỗi mã dự phòng `1 + K` phần).

    Khi một vòng đời kết thúc bằng chốt lời -> phiên sau tự mở lại vòng đời mới từ phần 1.
    Dùng để đo: đường vốn danh mục, Max Drawdown danh mục, và % vốn tối đa bị chiếm dụng cùng lúc.
    """
    von_du_phong_ma = cfg.von_mot_phan * (1.0 + cfg.so_lan_mua_them_toi_da * cfg.ty_le_von_moi_phan)
    ban_net_factor = 1.0 - cfg.phi_ban - cfg.thue_ban
    by_date_eq: dict[str, float] = {}
    by_date_occ: dict[str, float] = {}
    by_date_cnt: dict[str, int] = {}
    tong_vong = 0
    tong_chot = 0
    tong_ket = 0

    for sym in sorted(history):
        bars = history[sym]
        if len(bars) < 30:
            continue
        cash = von_du_phong_ma
        lots: list[dict] = []
        pending: str | None = None  # "mua_1" | "mua_them" | "ban_phan_cuoi" | "chot_het"
        started = False
        sym_vong = 0
        sym_chot = 0

        for i, b in enumerate(bars):
            d = b["ngay"]
            if (tu_ngay is not None and d < tu_ngay) or (den_ngay is not None and d > den_ngay):
                continue
            exec_p = gia_khop_phien(b, cfg.gia_khop)
            if not started and exec_p > 0:
                # Mở vòng đời đầu tiên tại ngày bắt đầu đoạn
                started = True
                sym_vong += 1
                alloc = min(cash, cfg.von_mot_phan)
                qty = alloc / (exec_p * (1.0 + cfg.phi_mua))
                lots.append({"qty": qty, "cost": alloc})
                cash -= alloc
            elif pending is not None and exec_p > 0:
                if pending == "mua_1" and not lots and cash > 0:
                    sym_vong += 1
                    alloc = min(cash, cfg.von_mot_phan)
                    qty = alloc / (exec_p * (1.0 + cfg.phi_mua))
                    lots.append({"qty": qty, "cost": alloc})
                    cash -= alloc
                elif pending == "mua_them" and cash > 0:
                    alloc = min(cash, cfg.von_mot_phan * cfg.ty_le_von_moi_phan)
                    if alloc > 0:
                        qty = alloc / (exec_p * (1.0 + cfg.phi_mua))
                        lots.append({"qty": qty, "cost": alloc})
                        cash -= alloc
                elif pending == "ban_phan_cuoi" and len(lots) >= 2:
                    last_lot = lots.pop()
                    gross = last_lot["qty"] * exec_p
                    cash += gross * ban_net_factor
                    if cfg.kieu_gia_von_sau_ban == "binh_quan":
                        tot_q_before = sum(lt["qty"] for lt in lots) + last_lot["qty"]
                        tot_c_before = sum(lt["cost"] for lt in lots) + last_lot["cost"]
                        if tot_q_before > 0:
                            avg_c = tot_c_before / tot_q_before
                            for lt in lots:
                                lt["cost"] = lt["qty"] * avg_c
                elif pending == "chot_het" and lots:
                    tot_q = sum(lt["qty"] for lt in lots)
                    cash += tot_q * exec_p * ban_net_factor
                    lots.clear()
                    sym_chot += 1
                pending = None

            close_p = float(b["dong"])
            tot_q, avg_cost = _avg_cost_of_lots(lots, cfg.kieu_gia_von_sau_ban)
            eq_val = cash + tot_q * close_p
            occ_val = sum(lt["cost"] for lt in lots)
            by_date_eq[d] = by_date_eq.get(d, 0.0) + eq_val
            by_date_occ[d] = by_date_occ.get(d, 0.0) + occ_val
            by_date_cnt[d] = by_date_cnt.get(d, 0) + 1

            if giu_den_cuoi or i + 1 >= len(bars):
                continue
            if not lots:
                pending = "mua_1"
                continue
            lai_lo_pct = (close_p * ban_net_factor / avg_cost - 1.0) * 100.0 if avg_cost > 0 else 0.0
            if len(lots) == 1:
                if lai_lo_pct >= cfg.muc_chot_loi_pct - 1e-9:
                    pending = "chot_het"
                elif lai_lo_pct <= -cfg.muc_mua_them_pct + 1e-9 and cfg.so_lan_mua_them_toi_da >= 1:
                    pending = "mua_them"
            else:
                if lai_lo_pct >= cfg.muc_chot_loi_pct - 1e-9:
                    pending = "chot_het"
                elif lai_lo_pct >= cfg.dung_sai_hoa_von_pct - 1e-9:
                    pending = "ban_phan_cuoi"
                elif lai_lo_pct <= -cfg.muc_mua_them_pct + 1e-9 and (len(lots) - 1) < cfg.so_lan_mua_them_toi_da:
                    pending = "mua_them"

        tong_vong += sym_vong
        tong_chot += sym_chot
        if lots:
            tot_q, avg_cost = _avg_cost_of_lots(lots, cfg.kieu_gia_von_sau_ban)
            last_close = float(bars[-1]["dong"])
            if (len(lots) - 1) >= cfg.so_lan_mua_them_toi_da and last_close * ban_net_factor < avg_cost:
                tong_ket += 1

    dates = sorted(by_date_eq)
    eq_curve = [by_date_eq[d] / (by_date_cnt[d] * von_du_phong_ma) * 100.0 for d in dates]
    occ_curve = [by_date_occ[d] / (by_date_cnt[d] * von_du_phong_ma) * 100.0 for d in dates]
    return {
        "dates": dates,
        "equity_curve": [round(v, 2) for v in eq_curve],
        "loi_suat_ew_pct": round(eq_curve[-1] - 100.0, 2) if eq_curve else 0.0,
        "mdd_ew_pct": tinh_max_drawdown(eq_curve),
        "von_chiem_dung_tb_pct": round(statistics.mean(occ_curve), 1) if occ_curve else 0.0,
        "von_chiem_dung_max_pct": round(max(occ_curve), 1) if occ_curve else 0.0,
        "tong_vong": tong_vong,
        "tong_chot": tong_chot,
        "so_ma_ket_cuoi_ky": tong_ket,
    }
