"""Giao diện HTML/CSS thuần tiếng Việt cho web local Z Stock (chạy offline, không CDN)."""
from __future__ import annotations

import html
from typing import Any

from . import chia_co_phieu as chia, notify

NAV_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("/", "danh_muc", "Danh mục"),
    ("/vong-doi", "vong_doi", "Vòng đời"),
    ("/chia-co-phieu", "chia_co_phieu", "Chia cổ phiếu"),
    ("/giao-dich", "giao_dich", "Giao dịch"),
    ("/theo-doi", "theo_doi", "Theo dõi"),
    ("/canh-bao", "canh_bao", "Cảnh báo giá"),
    ("/chien-luoc", "chien_luoc", "Chiến lược"),
    ("/thong-bao", "thong_bao", "Thông báo & Lịch"),
    ("/nguon-du-lieu", "nguon_du_lieu", "Nguồn dữ liệu"),
)

_CSS = """
:root {
  --bg: #f3f5f9;
  --surface: #ffffff;
  --surface-alt: #f8fafc;
  --border: #dfe5ee;
  --text: #172033;
  --muted: #5a677d;
  --primary: #1d4ed8;
  --primary-hover: #1e40af;
  --primary-soft: #eff6ff;
  --pos: #0f766e;
  --pos-bg: #ecfdf5;
  --neg: #b91c1c;
  --neg-bg: #fef2f2;
  --warn: #9a3412;
  --warn-bg: #fff7ed;
  --warn-border: #fdba74;
  --neutral-bg: #f1f5f9;
  --radius: 10px;
}
* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--text);
  font-family: "Segoe UI", system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
  font-size: 14px;
  line-height: 1.5;
}
a { color: var(--primary); text-decoration: none; }
a:hover { text-decoration: underline; }
.layout {
  display: flex;
  min-height: 100vh;
}
.sidebar {
  overflow-y: auto;
  width: 232px;
  flex-shrink: 0;
  background: #10192b;
  color: #e2e8f0;
  display: flex;
  flex-direction: column;
  padding: 20px 14px;
  position: sticky;
  top: 0;
  height: 100vh;
}
.brand {
  padding: 4px 10px 16px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.1);
  margin-bottom: 14px;
}
.brand-title {
  font-size: 18px;
  font-weight: 700;
  color: #ffffff;
  letter-spacing: 0.2px;
}
.brand-sub {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 2px;
}
.nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex: 1;
}
.nav a {
  display: flex;
  align-items: center;
  padding: 9px 12px;
  border-radius: 8px;
  color: #cbd5e1;
  font-weight: 500;
  text-decoration: none;
  transition: background 0.15s, color 0.15s;
}
.nav a:hover {
  background: rgba(255, 255, 255, 0.08);
  color: #ffffff;
}
.nav a.active {
  background: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.sidebar-foot {
  margin-top: 16px;
  padding: 12px 10px 4px;
  border-top: 1px solid rgba(255, 255, 255, 0.1);
  font-size: 12px;
  color: #94a3b8;
}
.source-pill {
  display: inline-block;
  margin-top: 6px;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}
.source-pill.fake { background: #7c2d12; color: #ffedd5; }
.source-pill.real { background: #064e3b; color: #d1fae5; }
.main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.topbar {
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  padding: 16px 28px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}
.topbar h1 {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
}
.topbar-meta {
  font-size: 12px;
  color: var(--muted);
  text-align: right;
}
.content {
  padding: 22px 28px 32px;
  max-width: 1220px;
  width: 100%;
  flex: 1;
}
.banner {
  padding: 11px 14px;
  border-radius: var(--radius);
  margin-bottom: 16px;
  font-size: 13px;
  border: 1px solid transparent;
}
.banner-warn {
  background: var(--warn-bg);
  border-color: var(--warn-border);
  color: var(--warn);
}
.banner-ok {
  background: var(--pos-bg);
  border-color: #a7f3d0;
  color: var(--pos);
}
.banner-err {
  background: var(--neg-bg);
  border-color: #fecaca;
  color: var(--neg);
}
.banner-info {
  background: var(--primary-soft);
  border-color: #bfdbfe;
  color: #1e3a8a;
}
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 14px;
  margin-bottom: 18px;
}
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 16px 18px;
  margin-bottom: 16px;
}
.cards .card { margin-bottom: 0; }
.card-label {
  font-size: 12px;
  color: var(--muted);
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.3px;
}
.card-value {
  margin-top: 6px;
  font-size: 22px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.card-sub {
  margin-top: 4px;
  font-size: 12px;
  color: var(--muted);
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.card-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
}
.table-wrap { overflow-x: auto; }
.noi-dung-tin { white-space: pre-line; overflow-wrap: anywhere; min-width: 18em; }
.badge.trang-thai-tin { white-space: normal; min-width: 9em; }
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
th, td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border);
  text-align: left;
  vertical-align: middle;
}
th {
  background: var(--surface-alt);
  color: var(--muted);
  font-weight: 600;
  font-size: 12px;
  white-space: nowrap;
}
tbody tr:last-child td { border-bottom: none; }
tbody tr:hover { background: #f9fbff; }
.num {
  text-align: right;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.pos { color: var(--pos); font-weight: 600; }
.neg { color: var(--neg); font-weight: 600; }
.muted { color: var(--muted); }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; }
.badge {
  display: inline-block;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.badge-on { background: var(--pos-bg); color: var(--pos); border: 1px solid #a7f3d0; }
.badge-off { background: var(--neutral-bg); color: #475569; border: 1px solid var(--border); }
.badge-warn { background: var(--warn-bg); color: var(--warn); border: 1px solid var(--warn-border); }
.badge-err { background: var(--neg-bg); color: var(--neg); border: 1px solid #fecaca; }
.badge-info { background: var(--primary-soft); color: var(--primary); border: 1px solid #bfdbfe; }
.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
  gap: 12px;
  align-items: end;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.field label {
  font-size: 12px;
  font-weight: 600;
  color: #334155;
}
.field input, .field select, .field textarea {
  padding: 8px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  font-size: 13px;
  font-family: inherit;
  color: var(--text);
  background: #ffffff;
}
.field input:focus, .field select:focus, .field textarea:focus {
  outline: 2px solid #93c5fd;
  outline-offset: 0;
  border-color: var(--primary);
}
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 8px 15px;
  border-radius: 7px;
  font-size: 13px;
  font-weight: 600;
  border: 1px solid transparent;
  cursor: pointer;
  white-space: nowrap;
}
.btn-primary { background: var(--primary); color: #ffffff; }
.btn-primary:hover { background: var(--primary-hover); }
.btn-secondary { background: #ffffff; color: var(--text); border-color: #cbd5e1; text-decoration: none; }
.btn-secondary:hover { background: var(--surface-alt); text-decoration: none; }
.btn-danger { background: #ffffff; color: var(--neg); border-color: #fecaca; padding: 5px 10px; font-size: 12px; }
.btn-danger:hover { background: var(--neg-bg); text-decoration: none; }
.btn-danger-solid { background: var(--neg); color: #ffffff; border-color: var(--neg); }
.btn-danger-solid:hover { background: #991b1b; text-decoration: none; }
.btn-sm { padding: 5px 10px; font-size: 12px; }
.actions-cell { display: flex; justify-content: flex-end; gap: 6px; white-space: nowrap; }
.form-actions { display: flex; align-items: center; gap: 10px; margin-top: 14px; flex-wrap: wrap; }
.btn-toggle-on { background: var(--pos); color: #ffffff; }
.btn-toggle-off { background: #475569; color: #ffffff; }
.inline-form { display: inline; margin: 0; }
.dot-chia { font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.dot-chia .btn { white-space: normal; }
.dot-chia .check-row { flex-wrap: wrap; gap: 8px 24px; }
.dot-chia label { cursor: pointer; }
.dot-chia input { accent-color: var(--primary); }
@media (max-width: 720px) {
  .layout:has(.dot-chia) { display: block; }
  .layout:has(.dot-chia) .sidebar { position: static; width: 100%; height: auto; padding: 8px; }
  .layout:has(.dot-chia) .nav { flex-direction: row; overflow-x: auto; white-space: nowrap; }
  .layout:has(.dot-chia) .brand { display: none; }
  .layout:has(.dot-chia) .sidebar-foot { margin: 0; padding: 4px 12px; }
  .layout:has(.dot-chia) .content, .layout:has(.dot-chia) .topbar { padding: 12px; }
}
.vd-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.vd-stat {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 9px 11px;
}
.vd-stat .k { font-size: 11px; color: var(--muted); font-weight: 600; }
.vd-stat .v { font-size: 14px; font-weight: 700; margin-top: 2px; font-variant-numeric: tabular-nums; }
.check-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 12px 0;
  font-size: 13px;
}
.kv-table th { width: 250px; background: var(--surface-alt); }
.empty {
  padding: 20px;
  text-align: center;
  color: var(--muted);
  font-size: 13px;
}
.footer {
  padding: 14px 28px;
  border-top: 1px solid var(--border);
  background: var(--surface);
  font-size: 12px;
  color: var(--muted);
}
.meter {
  height: 8px;
  border-radius: 999px;
  background: #e2e8f0;
  overflow: hidden;
  margin-top: 8px;
}
.meter > span {
  display: block;
  height: 100%;
  background: var(--primary);
}
.meter.full > span { background: var(--neg); }
.help-text {
  font-size: 12px;
  color: var(--muted);
  margin-top: 4px;
}
"""


def _e(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _fmt_num(val: float | int | None, dec: int = 0) -> str:
    if val is None:
        return "—"
    return f"{val:,.{dec}f}"


def _fmt_vnd(val: float | int | None) -> str:
    if val is None:
        return "—"
    return f"{round(val):,} đ"


def _fmt_gia(val: float | None) -> str:
    if val is None:
        return "—"
    return f"{val:,.0f}" if val >= 1000 else f"{val:,.2f}"


def _fmt_pct(val: float | None, dau: bool = True) -> str:
    if val is None:
        return "—"
    prefix = "+" if dau and val > 0 else ""
    return f"{prefix}{val:.2f}%"


def _cls_pnl(val: float | int | None) -> str:
    if val is None or abs(val) < 1e-9:
        return ""
    return "pos" if val > 0 else "neg"


def _csrf_input(token: str) -> str:
    return f'<input type="hidden" name="csrf_token" value="{_e(token)}">'


def _nhan_buoc_hien_thi(buoc: str, so_phan: int, so_lan_toi_da: int | None) -> tuple[str, str]:
    if so_phan <= 0 or buoc == "da_ket_thuc":
        return "Đã kết thúc vòng đời", "badge-off"
    if so_lan_toi_da is not None:
        tong = 1 + so_lan_toi_da
        if so_phan == 1:
            return f"Giữ 1/{tong} phần", "badge-info"
        if so_phan - 1 >= so_lan_toi_da:
            return f"Hết mức mua thêm ({so_phan}/{tong})", "badge-err"
        return f"Mua thêm lần {so_phan - 1} ({so_phan}/{tong})", "badge-warn"
    if so_phan == 1:
        return "Giữ 1 phần", "badge-info"
    return f"Đã mua thêm {so_phan - 1} lần ({so_phan} phần)", "badge-warn"


def _nhan_tin_hieu(loai: str | None) -> str:
    if not loai:
        return "Chưa có"
    mapping = {
        "vong_doi:chot_het": "CHỐT HẾT",
        "vong_doi:ban_phan_cuoi": "BÁN PHẦN MỚI NHẤT (HOÀ VỐN)",
        "vong_doi:mua_them": "MUA THÊM",
        "vong_doi:het_muc_mua_them": "HẾT MỨC MUA THÊM",
    }
    return mapping.get(loai, loai)


def render_page(
    *,
    title: str,
    active_nav: str,
    body_html: str,
    nguon_mac_dinh: str,
    la_fake: bool,
    provider_env: str,
    msg_ok: str | None = None,
    msg_err: str | None = None,
    msg_warn: str | None = None,
) -> str:
    nav_links = []
    for href, key, label in NAV_ITEMS:
        cls = "active" if key == active_nav else ""
        nav_links.append(f'<a href="{_e(href)}" class="{cls}">{_e(label)}</a>')

    pill_cls = "fake" if la_fake else "real"
    pill_txt = "DỮ LIỆU GIẢ (fake)" if la_fake else f"Nguồn: {provider_env}"

    banners = []
    if la_fake:
        banners.append(
            '<div class="banner banner-warn">'
            f'<strong>CẢNH BÁO DỮ LIỆU GIẢ:</strong> Đang chạy với nguồn <code>{_e(nguon_mac_dinh)}</code> '
            f'(<code>ZSTOCK_PROVIDER={_e(provider_env)}</code>). Số giá hiển thị KHÔNG phải giá thật. '
            'Đặt <code>ZSTOCK_PROVIDER=ssi</code> để xem giá thị trường thật.'
            "</div>"
        )
    if msg_ok:
        banners.append(f'<div class="banner banner-ok">{_e(msg_ok)}</div>')
    if msg_warn:
        banners.append(f'<div class="banner banner-warn">{_e(msg_warn)}</div>')
    if msg_err:
        banners.append(f'<div class="banner banner-err">{_e(msg_err)}</div>')

    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_e(title)} — Z Stock</title>
  <style>{_CSS}</style>
</head>
<body>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-title">Z Stock</div>
        <div class="brand-sub">Web local trên PC (127.0.0.1)</div>
      </div>
      <nav class="nav">{"".join(nav_links)}</nav>
      <div class="sidebar-foot">
        <div>Chế độ chỉ xem &amp; ghi chép</div>
        <span class="source-pill {pill_cls}">{_e(pill_txt)}</span>
      </div>
    </aside>
    <div class="main">
      <header class="topbar">
        <h1>{_e(title)}</h1>
        <div class="topbar-meta">
          <div>Nguồn cấu hình: <strong>{_e(nguon_mac_dinh)}</strong></div>
          <div>Không nối môi giới · Không đặt lệnh</div>
        </div>
      </header>
      <main class="content">
        {"".join(banners)}
        {body_html}
      </main>
      <footer class="footer">
        Chỉ chạy cục bộ <code>127.0.0.1</code> — không đặt lệnh, không nối môi giới, không chuyển tiền.
        {_e(notify.DISCLAIMER)}
      </footer>
    </div>
  </div>
</body>
</html>"""


def _nhac_chia(data):
    ds = data.get("chia_cho")
    if not ds:
        return ""
    ma = ", ".join(sorted({d["ma"] for d in ds}))
    return (f'<div class="banner banner-warn"><strong>{len(ds)} đợt chia chờ xác nhận</strong> '
            f'({_e(ma)}). Tạm dừng tín hiệu vòng đời cho các mã này. '
            '<a href="/chia-co-phieu">Xem và xác nhận</a></div>')


def _dot_chia(d, token):
    cho = bool(d["hop_le"])
    da_chon = d["trang_thai"] != "cho_xac_nhan"
    trang_thai = {"da_ap_dung": "Đã áp dụng", "bo_qua": "Đã bỏ qua",
                  "cho_xac_nhan": "Chờ xác nhận" if cho else "Sắp tới"}[d["trang_thai"]]
    doi_chieu = "LỆCH" if d["lech"] else "Khớp" if len(d["nguon"]) == 2 else "Chỉ một nguồn"
    mau = "badge-on" if doi_chieu == "Khớp" else "badge-warn"
    html = [f"""
<form class="card dot-chia" method="post" action="/chia-co-phieu">
  {_csrf_input(token)}
  <input type="hidden" name="id" value="{d['id']}">
  <input type="hidden" name="phien_ban" value="{_e(d['cap_nhat_luc'])}">
  <div class="card-header">
    <h2 class="card-title">{_e(d['ma'])} · {chia.LOAI[d['loai']]} · {trang_thai}</h2>
    <span class="badge {mau}">{doi_chieu}</span>
  </div>"""]
    if d["canh_bao"]:
        html.append(f'<div class="banner banner-warn">{_e(d["canh_bao"])}</div>')

    def thay_doi(k):
        so = d["xem_truoc"][k]
        if not so:
            return '<span class="muted">Không giữ cổ phiếu trước ngày này.</span>'
        (sl, gv), (sl_moi, gv_moi) = so
        return (f'<span>Số lượng <strong>{sl:,} → {sl_moi:,}</strong></span>'
                f'<span>Giá vốn BQ <strong>{_fmt_gia(gv)} → {_fmt_gia(gv_moi)}</strong> đ/cp</span>')

    if d["lech"] and cho:
        html.append("<strong>Chọn nguồn để áp dụng</strong>")
    for k, so in d["nguon"].items():
        ten = f'{chia.NGUON[k]} · {_e(so["ngay"])} · {chia.phan_tram(so["ty_le"])}'
        if k == d["nguon_cu"]:
            ten += " (dữ liệu lần trước, nguồn đang lỗi)"
        if d["lech"] and cho:
            if k in d["hop_le"]:
                ten = f'<label><input type="radio" name="nguon" value="{k}" required> {ten}</label>'
            else:
                ten += " (chưa đủ điều kiện)"
        so_lieu = thay_doi(k) if k in d["xem_truoc"] else ""
        html.append(f'<div class="check-row">{ten}{so_lieu}</div>')
    if "" in d["xem_truoc"]:
        nhan = "Đã dùng" if d["trang_thai"] == "da_ap_dung" else "Nếu áp dụng"
        html.append(f'<div class="check-row"><strong>{nhan} {chia.phan_tram(d["ty_le"])} '
                    f'ngày {_e(d["ngay"])}</strong>{thay_doi("")}</div>')
    if cho:
        html.append("""
  <div class="form-actions">
    <button class="btn btn-primary" name="thao_tac" value="ap_dung">Áp dụng</button>
    <button class="btn btn-secondary" name="thao_tac" value="bo_qua" formnovalidate>Số tôi nhập đã gồm đợt này</button>
  </div>""")
    elif da_chon:
        html.append('<button class="btn btn-secondary" name="thao_tac" value="hoan_tac">Hoàn tác</button>')
    return "".join(html) + "</form>"


def render_chia_co_phieu(data, csrf_token):
    if data["co_tra"]:
        nut = (f'<form method="post" action="/chia-co-phieu">{_csrf_input(csrf_token)}'
               '<button class="btn btn-primary" name="thao_tac" value="kiem_tra">Kiểm tra ngay</button></form>')
    else:
        nut = '<span class="muted">Đặt ZSTOCK_PROVIDER=ssi để tra cứu.</span>'
    lich = []
    for ma, r in sorted(data["lich"].items()):
        ket_qua = "Đã tra" if r["thanh_cong"] else "Chưa tra được"
        lich.append(f'<p><strong>{_e(ma)}</strong> · {_e(r["tra_luc"].replace("T", " "))} · '
                    f'{ket_qua} từ {_e(r["tu"])} đến {_e(r["den"])}. {_e(r["loi"])}</p>')
    ds = "".join(_dot_chia(d, csrf_token) for d in data["cac_dot"])
    return f"""
<div class="card-header">
  <div>Đối chiếu Vietcap và VNDirect cho các mã đang giữ.</div>{nut}
</div>
<p>Số lượng và giá vốn tính tại đầu ngày giao dịch không hưởng quyền (GDKHQ).
Mua đúng ngày này không được hưởng. Áp dụng sẽ giữ nguyên lịch sử giao dịch và ngưỡng cảnh báo giá.</p>
{ds or '<div class="card empty">Chưa có đợt chia nào để hiển thị.</div>'}
<details class="card dot-chia" {'open' if any(r['loi'] for r in data['lich'].values()) else ''}>
  <summary>Lần kiểm tra gần nhất theo mã</summary>
  {''.join(lich) or '<p>Chưa kiểm tra mã nào.</p>'}
</details>"""


def render_danh_muc(data: dict[str, Any]) -> str:
    vi_the = data["vi_the"]
    tong_gia_tri = data["tong_gia_tri"]
    tong_von = data["tong_von"]
    tong_chua_chot = data["tong_chua_chot"]
    tong_chua_chot_pct = data["tong_chua_chot_pct"]
    tong_da_chot = data["tong_da_chot"]
    nguon_gia = data["nguon_gia"]
    loi_gia = data["loi_gia"]

    nhac_tin = ""
    if data.get("cho_gui"):
        nhac_tin = (
            f'<div class="banner banner-warn"><strong>{data["cho_gui"]} cảnh báo chưa gửi</strong> '
            'trong 24 giờ qua. <a href="/thong-bao">Xem nhật ký thông báo</a></div>'
        )

    err_note = ""
    if loi_gia:
        items = ", ".join(f"{_e(k)}: {_e(v)}" for k, v in loi_gia.items())
        err_note = f'<div class="banner banner-warn">Không lấy được giá cho một số mã: {items}</div>'

    if vi_the:
        rows = []
        for x in vi_the:
            pnl_cls = _cls_pnl(x["lai_lo_vnd"])
            rows.append(
                "<tr>"
                f'<td><strong>{_e(x["ma"])}</strong></td>'
                f'<td class="num">{_fmt_num(x["so_luong"])}</td>'
                f'<td class="num">{_fmt_gia(x["gia_von_tb"])}</td>'
                f'<td class="num">{_fmt_gia(x["gia_hien_tai"])}</td>'
                f'<td class="num">{_fmt_vnd(x["gia_tri"])}</td>'
                f'<td class="num {pnl_cls}">{_fmt_vnd(x["lai_lo_vnd"])}</td>'
                f'<td class="num {pnl_cls}">{_fmt_pct(x["lai_lo_pct"])}</td>'
                f'<td class="num">{_fmt_pct(x["ty_trong_pct"], dau=False)}</td>'
                f'<td class="muted">{_e(x["nguon"])}</td>'
                "</tr>"
            )
        table_html = (
            '<div class="table-wrap"><table>'
            "<thead><tr>"
            "<th>Mã</th><th class=\"num\">Số lượng</th><th class=\"num\">Giá vốn BQ</th>"
            "<th class=\"num\">Giá hiện tại</th><th class=\"num\">Giá trị</th>"
            "<th class=\"num\">Lãi/lỗ (VND)</th><th class=\"num\">Lãi/lỗ (%)</th>"
            "<th class=\"num\">Tỷ trọng</th><th>Nguồn giá</th>"
            "</tr></thead>"
            f'<tbody>{"".join(rows)}</tbody>'
            "</table></div>"
        )
    else:
        table_html = (
            '<div class="empty">Chưa có vị thế nào đang nắm giữ. '
            'Bạn có thể nhập giao dịch tại mục <a href="/giao-dich">Giao dịch</a>.</div>'
        )

    return f"""
{nhac_tin}
{_nhac_chia(data)}
{err_note}
<div class="cards">
  <div class="card">
    <div class="card-label">Tổng giá trị thị trường</div>
    <div class="card-value">{_fmt_vnd(tong_gia_tri)}</div>
    <div class="card-sub">Nguồn: {_e(nguon_gia)}</div>
  </div>
  <div class="card">
    <div class="card-label">Tổng giá vốn đang giữ</div>
    <div class="card-value">{_fmt_vnd(tong_von)}</div>
    <div class="card-sub">{len(vi_the)} mã đang nắm giữ</div>
  </div>
  <div class="card">
    <div class="card-label">Lãi/lỗ chưa chốt</div>
    <div class="card-value {_cls_pnl(tong_chua_chot)}">{_fmt_vnd(tong_chua_chot)}</div>
    <div class="card-sub {_cls_pnl(tong_chua_chot_pct)}">{_fmt_pct(tong_chua_chot_pct)} (chưa trừ phí/thuế)</div>
  </div>
  <div class="card">
    <div class="card-label">Lãi/lỗ đã chốt</div>
    <div class="card-value {_cls_pnl(tong_da_chot)}">{_fmt_vnd(tong_da_chot)}</div>
    <div class="card-sub">Từ các giao dịch bán (chưa trừ phí/thuế)</div>
  </div>
</div>
<div class="card">
  <div class="card-header">
    <h2 class="card-title">Vị thế đang nắm giữ</h2>
    <span class="muted">Tính bằng <code>db.replay()</code> · Chưa tính phí/thuế (xem <a href="/vong-doi">Vòng đời</a> để xem % sau phí/thuế)</span>
  </div>
  {table_html}
</div>
"""


def render_vong_doi(data: dict[str, Any]) -> str:
    dang_giu = data["dang_giu"]
    da_dong = data["da_dong"]
    cfg = data["cfg"]
    quy_tac_bat = data["quy_tac_bat"]
    ly_do_chua_cau_hinh = data["ly_do_chua_cau_hinh"]

    top_note = ""
    if cfg is None:
        top_note = (
            '<div class="banner banner-info">'
            f'<strong>Chưa có cấu hình chiến lược hợp lệ:</strong> {_e(ly_do_chua_cau_hinh)} '
            'Nên chưa tính % lãi/lỗ sau phí/thuế và các mốc chốt/hoà vốn/mua thêm. '
            'Bạn có thể thiết lập tại <a href="/chien-luoc">Cấu hình chiến lược</a>.'
            "</div>"
        )
    else:
        trang_thai_txt = "Đang BẬT" if quy_tac_bat else "Đang TẮT"
        badge_cls = "badge-on" if quy_tac_bat else "badge-off"
        if cfg.che_do_tin_hieu == "bb_rsi30":
            mo_ta_che_do = (
                f'Chế độ <code>bb_rsi30</code>: Chốt ≥ +{cfg.bb_lai_toi_thieu_pct:g}% &amp; BB({cfg.bb_chu_ky},{cfg.bb_do_lech:g}) '
                f'(trần +{cfg.chot_tran_pct:g}%) · Mua thêm ≤ -{cfg.rsi_lo_toi_thieu_pct:g}% &amp; RSI({cfg.rsi_chu_ky}) ≤ {cfg.rsi_qua_ban:g}'
            )
        elif cfg.che_do_tin_hieu == "bb_add15":
            mo_ta_che_do = (
                f'Chế độ <code>bb_add15</code>: Chốt ≥ +{cfg.bb_lai_toi_thieu_pct:g}% &amp; BB({cfg.bb_chu_ky},{cfg.bb_do_lech:g}) '
                f'(trần +{cfg.chot_tran_pct:g}%) · Mua thêm -{cfg.muc_mua_them_pct:g}%'
            )
        else:
            mo_ta_che_do = f'Chế độ <code>co_dinh</code>: Chốt +{cfg.muc_chot_loi_pct:g}% · Mua thêm -{cfg.muc_mua_them_pct:g}%'
        top_note = (
            '<div class="banner banner-info">'
            f'Quy tắc <code>chien_luoc_vong_doi</code>: <span class="badge {badge_cls}">{trang_thai_txt}</span> · '
            f'{mo_ta_che_do} '
            f'(tối đa {cfg.so_lan_mua_them_toi_da} lần) · Cố định {cfg.so_luong_moi_phan:,} cp/phần · '
            f'Phí mua {cfg.phi_mua*100:.2f}%, phí bán {cfg.phi_ban*100:.2f}%, thuế bán {cfg.thue_ban*100:.2f}%.'
            "</div>"
        )

    blocks = []
    if not dang_giu:
        blocks.append(
            '<div class="card"><div class="empty">'
            'Chưa có mã nào đang trong vòng đời nắm giữ. '
            'Nhập giao dịch mua tại <a href="/giao-dich">Giao dịch</a> để bắt đầu theo dõi.'
            "</div></div>"
        )
    for item in dang_giu:
        so_lan_toi_da = cfg.so_lan_mua_them_toi_da if cfg else None
        nhan_buoc, b_cls = _nhan_buoc_hien_thi(item["buoc"], item["so_phan"], so_lan_toi_da)
        pnl_pct = item["lai_lo_rong_pct"]
        pnl_str = _fmt_pct(pnl_pct) if cfg is not None else "Chưa cấu hình chiến lược"
        pnl_cls = _cls_pnl(pnl_pct) if cfg is not None else "muted"

        lot_rows = []
        for lt in item["lots"]:
            lot_rows.append(
                "<tr>"
                f'<td>Phần {lt["phan"]}</td>'
                f'<td>{_e(lt["ngay"])}</td>'
                f'<td class="num">{_fmt_num(lt["so_luong"])}</td>'
                f'<td class="num">{_fmt_gia(lt["gia_mua"])}</td>'
                f'<td class="num">{_fmt_vnd(lt["von_goc"])}</td>'
                "</tr>"
            )
        lots_html = (
            '<div class="table-wrap"><table>'
            "<thead><tr><th>Phần (lot)</th><th>Ngày mua</th><th class=\"num\">Số lượng</th>"
            "<th class=\"num\">Giá mua</th><th class=\"num\">Vốn gốc</th></tr></thead>"
            f'<tbody>{"".join(lot_rows)}</tbody>'
            "</table></div>"
            if lot_rows
            else '<div class="empty">Không có chi tiết lot.</div>'
        )

        ghi_chu_gia = f' ({_e(item["nguon"])})' if item.get("nguon") else ""
        if item.get("loi_gia"):
            ghi_chu_gia = f' (lỗi giá: {_e(item["loi_gia"])})'

        cap_nhat_txt = item["cap_nhat_luc"] or "Chưa đồng bộ bảng vong_doi"
        nhan_chot = "Mốc chốt lời"
        if cfg and cfg.che_do_tin_hieu != "co_dinh" and item.get("bb_tren") is None:
            nhan_chot += f" (mức trần +{cfg.chot_tran_pct:g}%, chưa có BB)"
        cb_extra = ""
        if item.get("bb_tren") is not None or item.get("rsi") is not None:
            bb_txt = _fmt_gia(item["bb_tren"]) if item.get("bb_tren") is not None else "—"
            rsi_txt = f"{item['rsi']:.1f}" if item.get("rsi") is not None else "—"
            cb_extra = f' · BB trên: <strong>{bb_txt}</strong> · RSI: <strong>{rsi_txt}</strong>'
        blocks.append(
            f"""
<div class="card">
  <div class="card-header">
    <div>
      <h2 class="card-title">{_e(item["ma"])} — <span class="badge {b_cls}">{_e(nhan_buoc)}</span></h2>
      <div class="help-text">
        Số lần đã mua thêm: <strong>{item["so_lan_mua_them"]}</strong>{cb_extra} ·
        Tín hiệu cuối: <strong>{_e(_nhan_tin_hieu(item["tin_hieu_cuoi"]))}</strong> ·
        Cập nhật bảng <code>vong_doi</code>: {_e(cap_nhat_txt)}
      </div>
    </div>
    <div class="num">
      <div class="muted" style="font-size:12px;">Lãi/lỗ ròng sau phí/thuế</div>
      <div class="{pnl_cls}" style="font-size:20px;font-weight:700;">{_e(pnl_str)}</div>
    </div>
  </div>
  <div class="vd-grid">
    <div class="vd-stat"><div class="k">Số lượng (replay)</div><div class="v">{_fmt_num(item["so_luong"])}</div></div>
    <div class="vd-stat"><div class="k">Giá vốn BQ</div><div class="v">{_fmt_gia(item["gv_bq"])}</div></div>
    <div class="vd-stat"><div class="k">Giá hiện tại{ghi_chu_gia}</div><div class="v">{_fmt_gia(item["gia_hien_tai"])}</div></div>
    <div class="vd-stat"><div class="k">{nhan_chot}</div><div class="v pos">{_fmt_gia(item["moc_chot"])}</div></div>
    <div class="vd-stat"><div class="k">Mốc hoà vốn</div><div class="v">{_fmt_gia(item["moc_hoa_von"])}</div></div>
    <div class="vd-stat"><div class="k">Mốc mua thêm</div><div class="v neg">{_fmt_gia(item["moc_mua_them"])}</div></div>
  </div>
  {lots_html}
</div>
"""
        )

    closed_html = ""
    if da_dong:
        c_rows = []
        for c in da_dong:
            c_rows.append(
                "<tr>"
                f'<td><strong>{_e(c["ma"])}</strong></td>'
                f'<td>{_e(c["buoc"])}</td>'
                f'<td class="num {_cls_pnl(c["da_chot"])}">{_fmt_vnd(c["da_chot"])}</td>'
                f'<td>{_e(_nhan_tin_hieu(c["tin_hieu_cuoi"]))}</td>'
                f'<td class="muted">{_e(c["cap_nhat_luc"] or "—")}</td>'
                "</tr>"
            )
        closed_html = (
            '<div class="card">'
            '<div class="card-header"><h2 class="card-title">Mã đã kết thúc vòng đời</h2></div>'
            '<div class="table-wrap"><table>'
            "<thead><tr><th>Mã</th><th>Trạng thái</th><th class=\"num\">Lãi/lỗ đã chốt (chưa phí/thuế)</th>"
            "<th>Tín hiệu cuối</th><th>Cập nhật lúc</th></tr></thead>"
            f'<tbody>{"".join(c_rows)}</tbody></table></div></div>'
        )

    return _nhac_chia(data) + top_note + "".join(blocks) + closed_html


def render_giao_dich(data: dict[str, Any], csrf_token: str) -> str:
    form = data["form"]
    rows_gd = data["giao_dich"]

    sel_mua = "selected" if form.get("mua_ban", "mua") == "mua" else ""
    sel_ban = "selected" if form.get("mua_ban") == "ban" else ""

    if rows_gd:
        tr = []
        for r in rows_gd:
            loai_cls = "badge-on" if r["mua_ban"] == "mua" else "badge-warn"
            loai_txt = "MUA" if r["mua_ban"] == "mua" else "BÁN"
            tong = r["so_luong"] * r["gia"]
            tr.append(
                "<tr>"
                f'<td class="mono">{r["id"]}</td>'
                f'<td>{_e(r["ngay"])}</td>'
                f'<td><strong>{_e(r["ma"])}</strong></td>'
                f'<td><span class="badge {loai_cls}">{loai_txt}</span></td>'
                f'<td class="num">{_fmt_num(r["so_luong"])}</td>'
                f'<td class="num">{_fmt_gia(r["gia"])}</td>'
                f'<td class="num">{_fmt_vnd(tong)}</td>'
                f'<td class="muted">{_e(r["tao_luc"])}</td>'
                '<td class="num">'
                '<div class="actions-cell">'
                f'<a class="btn btn-secondary btn-sm" href="/giao-dich/sua?id={r["id"]}">Sửa</a>'
                f'<a class="btn btn-danger btn-sm" href="/giao-dich/xoa?id={r["id"]}">Xoá</a>'
                "</div></td>"
                "</tr>"
            )
        tbl = (
            '<div class="table-wrap"><table>'
            "<thead><tr><th>ID</th><th>Ngày</th><th>Mã</th><th>Loại</th>"
            "<th class=\"num\">Số lượng</th><th class=\"num\">Giá (VND)</th>"
            "<th class=\"num\">Thành tiền</th><th>Ghi lúc</th><th class=\"num\">Thao tác</th></tr></thead>"
            f'<tbody>{"".join(tr)}</tbody></table></div>'
        )
    else:
        tbl = '<div class="empty">Chưa có giao dịch nào được ghi.</div>'

    return f"""
<div class="card">
  <div class="card-header">
    <h2 class="card-title">Ghi giao dịch đã khớp</h2>
    <span class="muted">Chỉ ghi lại lịch sử do bạn tự nhập — KHÔNG đặt lệnh thật</span>
  </div>
  <form method="post" action="/giao-dich">
    {_csrf_input(csrf_token)}
    <div class="form-grid">
      <div class="field">
        <label for="mua_ban">Loại giao dịch</label>
        <select id="mua_ban" name="mua_ban">
          <option value="mua" {sel_mua}>Mua</option>
          <option value="ban" {sel_ban}>Bán</option>
        </select>
      </div>
      <div class="field">
        <label for="ma">Mã cổ phiếu</label>
        <input id="ma" name="ma" type="text" required placeholder="VD: FPT" value="{_e(form.get("ma", ""))}">
      </div>
      <div class="field">
        <label for="so_luong">Số lượng</label>
        <input id="so_luong" name="so_luong" type="number" min="1" step="1" required placeholder="100" value="{_e(form.get("so_luong", ""))}">
      </div>
      <div class="field">
        <label for="gia">Giá khớp (VND/cp)</label>
        <input id="gia" name="gia" type="number" min="0.01" step="any" required placeholder="95000" value="{_e(form.get("gia", ""))}">
      </div>
      <div class="field">
        <label for="ngay">Ngày giao dịch</label>
        <input id="ngay" name="ngay" type="date" required value="{_e(form.get("ngay", ""))}">
      </div>
      <div class="field">
        <button type="submit" class="btn btn-primary">Lưu giao dịch</button>
      </div>
    </div>
  </form>
  <p class="help-text">
    Hệ thống kiểm tra bằng đúng logic <code>db.replay()</code>: nếu bán quá số cổ phiếu đang giữ tại ngày đó sẽ bị từ chối và không ghi vào DB.
    Trước mỗi lần <strong>Sửa</strong> hoặc <strong>Xoá</strong>, hệ thống tự động sao lưu file DB vào thư mục <code>backups/</code>,
    kiểm tra lại toàn bộ chuỗi giao dịch, tính lại bảng <code>vong_doi</code> và đặt lại cờ chống lặp (không gửi thông báo).
  </p>
</div>
<div class="card">
  <div class="card-header">
    <h2 class="card-title">Lịch sử giao dịch gần đây ({len(rows_gd)})</h2>
  </div>
  {tbl}
</div>
"""


def render_sua_giao_dich(data: dict[str, Any], csrf_token: str) -> str:
    gd = data["gd"]
    form = data["form"]
    sel_mua = "selected" if form.get("mua_ban", gd["mua_ban"]) == "mua" else ""
    sel_ban = "selected" if form.get("mua_ban", gd["mua_ban"]) == "ban" else ""
    loai_goc = "MUA" if gd["mua_ban"] == "mua" else "BÁN"

    return f"""
<div class="card">
  <div class="card-header">
    <div>
      <h2 class="card-title">Sửa giao dịch #{gd["id"]}</h2>
      <div class="help-text">
        Bản gốc: <strong>{_e(gd["ma"])}</strong> · {loai_goc} ·
        {_fmt_num(gd["so_luong"])} cp · giá {_fmt_gia(gd["gia"])} · ngày {_e(gd["ngay"])}
      </div>
    </div>
    <a class="btn btn-secondary btn-sm" href="/giao-dich">Quay lại danh sách</a>
  </div>
  <form method="post" action="/giao-dich/sua">
    {_csrf_input(csrf_token)}
    <input type="hidden" name="id" value="{gd["id"]}">
    <div class="form-grid">
      <div class="field">
        <label for="mua_ban">Loại giao dịch</label>
        <select id="mua_ban" name="mua_ban">
          <option value="mua" {sel_mua}>Mua</option>
          <option value="ban" {sel_ban}>Bán</option>
        </select>
      </div>
      <div class="field">
        <label for="ma">Mã cổ phiếu</label>
        <input id="ma" name="ma" type="text" required value="{_e(form.get("ma", gd["ma"]))}">
      </div>
      <div class="field">
        <label for="so_luong">Số lượng</label>
        <input id="so_luong" name="so_luong" type="number" min="1" step="1" required value="{_e(form.get("so_luong", gd["so_luong"]))}">
      </div>
      <div class="field">
        <label for="gia">Giá khớp (VND/cp)</label>
        <input id="gia" name="gia" type="number" min="0.01" step="any" required value="{_e(form.get("gia", gd["gia"]))}">
      </div>
      <div class="field">
        <label for="ngay">Ngày giao dịch</label>
        <input id="ngay" name="ngay" type="date" required value="{_e(form.get("ngay", gd["ngay"]))}">
      </div>
    </div>
    <div class="form-actions">
      <button type="submit" class="btn btn-primary">Lưu thay đổi</button>
      <a class="btn btn-secondary" href="/giao-dich">Huỷ / Quay lại</a>
    </div>
  </form>
  <p class="help-text">
    Khi lưu: hệ thống tự sao lưu DB, kiểm tra lại <code>db.replay()</code> trên toàn bộ giao dịch sau khi sửa,
    tính lại <code>vong_doi</code> và xoá cờ chống lặp của các mã liên quan (kể cả mã cũ và mã mới nếu bạn đổi mã).
    Không gửi thông báo trong lúc sửa.
  </p>
</div>
"""


def render_xac_nhan_xoa_giao_dich(gd: dict[str, Any], csrf_token: str) -> str:
    loai_cls = "badge-on" if gd["mua_ban"] == "mua" else "badge-warn"
    loai_txt = "MUA" if gd["mua_ban"] == "mua" else "BÁN"
    thanh_tien = gd["so_luong"] * gd["gia"]

    return f"""
<div class="card">
  <div class="card-header">
    <h2 class="card-title">Xác nhận xoá giao dịch #{gd["id"]}</h2>
    <a class="btn btn-secondary btn-sm" href="/giao-dich">Quay lại danh sách</a>
  </div>
  <div class="banner banner-warn">
    <strong>Vui lòng kiểm tra kỹ trước khi xoá.</strong>
    Hệ thống sẽ tự động sao lưu file DB trước khi xoá, kiểm tra lại <code>db.replay()</code> (nếu làm các lệnh bán sau bị bán quá thì sẽ từ chối và không đổi gì),
    tính lại bảng <code>vong_doi</code> và xoá cờ chống lặp của mã <strong>{_e(gd["ma"])}</strong>.
  </div>
  <div class="table-wrap">
    <table class="kv-table">
      <tbody>
        <tr><th>ID giao dịch</th><td class="mono">#{gd["id"]}</td></tr>
        <tr><th>Mã cổ phiếu</th><td><strong>{_e(gd["ma"])}</strong></td></tr>
        <tr><th>Loại giao dịch</th><td><span class="badge {loai_cls}">{loai_txt}</span></td></tr>
        <tr><th>Số lượng</th><td><strong>{_fmt_num(gd["so_luong"])}</strong> cổ phiếu</td></tr>
        <tr><th>Giá khớp (VND/cp)</th><td><strong>{_fmt_gia(gd["gia"])}</strong></td></tr>
        <tr><th>Thành tiền</th><td>{_fmt_vnd(thanh_tien)}</td></tr>
        <tr><th>Ngày giao dịch</th><td><strong>{_e(gd["ngay"])}</strong></td></tr>
        <tr><th>Ghi lúc</th><td class="muted">{_e(gd.get("tao_luc") or "—")}</td></tr>
      </tbody>
    </table>
  </div>
  <form method="post" action="/giao-dich/xoa">
    {_csrf_input(csrf_token)}
    <input type="hidden" name="id" value="{gd["id"]}">
    <div class="form-actions">
      <button type="submit" class="btn btn-danger-solid">Xác nhận xoá giao dịch</button>
      <a class="btn btn-secondary" href="/giao-dich">Huỷ / Quay lại</a>
    </div>
  </form>
</div>
"""


def render_theo_doi(data: dict[str, Any], csrf_token: str) -> str:
    items = data["theo_doi"]
    form = data["form"]

    if items:
        rows = []
        for x in items:
            gia_txt = _fmt_gia(x["gia_hien_tai"]) if x["gia_hien_tai"] is not None else "—"
            nguon_txt = x["nguon"] or (f'Lỗi: {x["loi_gia"]}' if x.get("loi_gia") else "—")
            rows.append(
                "<tr>"
                f'<td><strong>{_e(x["ma"])}</strong></td>'
                f'<td>{_e(x["ngay_them"])}</td>'
                f'<td>{_e(x["ghi_chu"] or "—")}</td>'
                f'<td class="num">{_e(gia_txt)}</td>'
                f'<td class="muted">{_e(nguon_txt)}</td>'
                '<td class="num">'
                '<form class="inline-form" method="post" action="/theo-doi/xoa">'
                f'{_csrf_input(csrf_token)}'
                f'<input type="hidden" name="ma" value="{_e(x["ma"])}">'
                '<button type="submit" class="btn btn-danger">Xoá</button>'
                "</form></td>"
                "</tr>"
            )
        tbl = (
            '<div class="table-wrap"><table>'
            "<thead><tr><th>Mã</th><th>Ngày thêm</th><th>Ghi chú</th>"
            "<th class=\"num\">Giá hiện tại</th><th>Nguồn giá</th><th class=\"num\">Thao tác</th></tr></thead>"
            f'<tbody>{"".join(rows)}</tbody></table></div>'
        )
    else:
        tbl = '<div class="empty">Danh sách theo dõi đang trống.</div>'

    return f"""
<div class="card">
  <div class="card-header">
    <h2 class="card-title">Thêm mã vào danh sách theo dõi</h2>
    <span class="muted">Xác minh mã qua <code>them_theo_doi()</code> và nguồn giá hiện tại</span>
  </div>
  <form method="post" action="/theo-doi/them">
    {_csrf_input(csrf_token)}
    <div class="form-grid">
      <div class="field">
        <label for="ma">Mã cổ phiếu</label>
        <input id="ma" name="ma" type="text" required placeholder="VD: MWG" value="{_e(form.get("ma", ""))}">
      </div>
      <div class="field" style="grid-column: span 2;">
        <label for="ghi_chu">Ghi chú (tuỳ chọn)</label>
        <input id="ghi_chu" name="ghi_chu" type="text" placeholder="Quan sát vùng hỗ trợ..." value="{_e(form.get("ghi_chu", ""))}">
      </div>
      <div class="field">
        <button type="submit" class="btn btn-primary">Thêm theo dõi</button>
      </div>
    </div>
  </form>
</div>
<div class="card">
  <div class="card-header">
    <h2 class="card-title">Danh sách theo dõi ({len(items)} mã)</h2>
  </div>
  {tbl}
</div>
"""


def render_canh_bao(data: dict[str, Any], csrf_token: str) -> str:
    items = data["canh_bao"]
    form = data["form"]
    sel_tren = "selected" if form.get("huong", "tren") == "tren" else ""
    sel_duoi = "selected" if form.get("huong") == "duoi" else ""

    if items:
        rows = []
        for cb in items:
            huong_txt = "Lên trên (>=)" if cb["huong"] == "tren" else "Xuống dưới (<=)"
            da_bao_badge = (
                '<span class="badge badge-warn">Đã báo</span>'
                if cb["da_bao"]
                else '<span class="badge badge-info">Đang chờ</span>'
            )
            bat_badge = (
                '<span class="badge badge-on">Bật</span>'
                if cb["dang_bat"]
                else '<span class="badge badge-off">Tắt</span>'
            )
            rows.append(
                "<tr>"
                f'<td class="mono">{cb["id"]}</td>'
                f'<td><strong>{_e(cb["ma"])}</strong></td>'
                f'<td>{_e(huong_txt)}</td>'
                f'<td class="num">{_fmt_gia(cb["gia"])}</td>'
                f'<td>{bat_badge}</td>'
                f'<td>{da_bao_badge}</td>'
                '<td class="num">'
                '<form class="inline-form" method="post" action="/canh-bao/xoa">'
                f'{_csrf_input(csrf_token)}'
                f'<input type="hidden" name="id" value="{cb["id"]}">'
                '<button type="submit" class="btn btn-danger">Xoá</button>'
                "</form></td>"
                "</tr>"
            )
        tbl = (
            '<div class="table-wrap"><table>'
            "<thead><tr><th>ID</th><th>Mã</th><th>Điều kiện</th><th class=\"num\">Giá ngưỡng</th>"
            "<th>Trạng thái</th><th>Báo tin</th><th class=\"num\">Thao tác</th></tr></thead>"
            f'<tbody>{"".join(rows)}</tbody></table></div>'
        )
    else:
        tbl = '<div class="empty">Chưa có cảnh báo giá nào.</div>'

    return f"""
<div class="card">
  <div class="card-header">
    <h2 class="card-title">Đặt cảnh báo giá mới</h2>
    <span class="muted">Dùng đúng hàm <code>dat_canh_bao()</code> / <code>xoa_canh_bao()</code></span>
  </div>
  <form method="post" action="/canh-bao/them">
    {_csrf_input(csrf_token)}
    <div class="form-grid">
      <div class="field">
        <label for="ma">Mã cổ phiếu</label>
        <input id="ma" name="ma" type="text" required placeholder="VD: FPT" value="{_e(form.get("ma", ""))}">
      </div>
      <div class="field">
        <label for="huong">Hướng chạm ngưỡng</label>
        <select id="huong" name="huong">
          <option value="tren" {sel_tren}>Trên (giá &gt;= ngưỡng)</option>
          <option value="duoi" {sel_duoi}>Dưới (giá &lt;= ngưỡng)</option>
        </select>
      </div>
      <div class="field">
        <label for="gia">Giá ngưỡng (VND)</label>
        <input id="gia" name="gia" type="number" min="0.01" step="any" required placeholder="105000" value="{_e(form.get("gia", ""))}">
      </div>
      <div class="field">
        <button type="submit" class="btn btn-primary">Thêm cảnh báo</button>
      </div>
    </div>
  </form>
</div>
<div class="card">
  <div class="card-header">
    <h2 class="card-title">Cảnh báo giá đang lưu ({len(items)})</h2>
  </div>
  {tbl}
</div>
"""


def render_chien_luoc(data: dict[str, Any], csrf_token: str) -> str:
    dang_bat = data["dang_bat"]
    cfg_valid = data["cfg_valid"]
    ly_do_loi = data["ly_do_loi"]
    form = data["form"]
    file_ton_tai = data["file_ton_tai"]
    duong_dan_chien_luoc = data["duong_dan_chien_luoc"]
    duong_dan_quy_tac = data["duong_dan_quy_tac"]
    quy_tac_khac = data["quy_tac_khac"]

    status_badge = (
        '<span class="badge badge-on">Đang BẬT</span>'
        if dang_bat
        else '<span class="badge badge-off">Đang TẮT</span>'
    )
    toggle_val = "0" if dang_bat else "1"
    toggle_label = "Tắt quy tắc vòng đời" if dang_bat else "Bật quy tắc vòng đời"
    toggle_cls = "btn-toggle-off" if dang_bat else "btn-toggle-on"

    warn_html = ""
    if dang_bat and not cfg_valid:
        warn_html = (
            '<div class="banner banner-warn">'
            f'<strong>CẢNH BÁO:</strong> Quy tắc <code>chien_luoc_vong_doi</code> đang BẬT trong <code>quy_tac.json</code> '
            f'nhưng cấu hình <code>chien_luoc.json</code> chưa hợp lệ: {_e(ly_do_loi)} '
            "Bộ theo dõi 5 phút sẽ KHÔNG chạy quy tắc này cho đến khi cấu hình hợp lệ."
            "</div>"
        )
    elif not file_ton_tai:
        warn_html = (
            '<div class="banner banner-info">'
            "Chưa có file <code>chien_luoc.json</code>. Hệ thống không tự tạo file và không tự đặt giá trị thay bạn. "
            "Hãy tự điền đầy đủ tham số bên dưới nếu muốn lưu cấu hình."
            "</div>"
        )

    other_txt = ", ".join(quy_tac_khac) if quy_tac_khac else "Không có"
    da_xac_nhan_checked = "checked" if str(form.get("da_xac_nhan", "")).lower() in ("1", "true", "on") else ""

    return f"""
{warn_html}
<div class="card">
  <div class="card-header">
    <div>
      <h2 class="card-title">Trạng thái quy tắc <code>chien_luoc_vong_doi</code> {status_badge}</h2>
      <div class="help-text">
        File công tắc: <code>{_e(duong_dan_quy_tac)}</code> · Quy tắc khác đang bật: {_e(other_txt)}
      </div>
    </div>
    <form class="inline-form" method="post" action="/chien-luoc/bat-tat">
      {_csrf_input(csrf_token)}
      <input type="hidden" name="bat" value="{toggle_val}">
      <button type="submit" class="btn {toggle_cls}">{_e(toggle_label)}</button>
    </form>
  </div>
</div>

<div class="card">
  <div class="card-header">
    <div>
      <h2 class="card-title">Cấu hình <code>chien_luoc.json</code></h2>
      <div class="help-text">Đường dẫn: <code>{_e(duong_dan_chien_luoc)}</code></div>
    </div>
  </div>
  <div class="banner banner-info">
    <strong>Cập nhật chế độ chỉ báo mặc định:</strong>
    Mặc định mới dùng <code>bb_rsi30</code> (chốt khi lãi ≥ +3% &amp; chạm BB trên, mua thêm khi lỗ ≤ -5% &amp; RSI14 ≤ 30).
    Có thể chuyển sang <code>bb_add15</code> (chốt BB trên, mua thêm -15%) hoặc <code>co_dinh</code> (khoá cứng %).
    Vẫn giữ cố định theo <strong>số cổ phiếu mỗi phần</strong> (<code>so_luong_moi_phan</code>, ví dụ 100 cp lô tối thiểu).
  </div>
  <form method="post" action="/chien-luoc/luu">
    {_csrf_input(csrf_token)}
    <div class="form-grid">
      <div class="field">
        <label for="che_do_tin_hieu">Chế độ tín hiệu</label>
        <select id="che_do_tin_hieu" name="che_do_tin_hieu">
          <option value="bb_rsi30" {"selected" if form.get("che_do_tin_hieu", "bb_rsi30") == "bb_rsi30" else ""}>bb_rsi30 (BB trên + quá bán RSI)</option>
          <option value="bb_add15" {"selected" if form.get("che_do_tin_hieu") == "bb_add15" else ""}>bb_add15 (BB trên + mua thêm -%)</option>
          <option value="co_dinh" {"selected" if form.get("che_do_tin_hieu") == "co_dinh" else ""}>co_dinh (khoá cứng % cũ)</option>
        </select>
      </div>
      <div class="field">
        <label for="muc_chot_loi_pct">Mốc chốt lời (% — chế độ co_dinh)</label>
        <input id="muc_chot_loi_pct" name="muc_chot_loi_pct" type="number" step="any" min="0.01" required placeholder="VD: 10" value="{_e(form.get("muc_chot_loi_pct", ""))}">
      </div>
      <div class="field">
        <label for="muc_mua_them_pct">Mốc mua thêm (% giảm — co_dinh / bb_add15)</label>
        <input id="muc_mua_them_pct" name="muc_mua_them_pct" type="number" step="any" min="0.01" required placeholder="VD: 15" value="{_e(form.get("muc_mua_them_pct", ""))}">
      </div>
      <div class="field">
        <label for="dung_sai_hoa_von_pct">Dung sai hoà vốn (%)</label>
        <input id="dung_sai_hoa_von_pct" name="dung_sai_hoa_von_pct" type="number" step="any" min="0" required placeholder="VD: 0" value="{_e(form.get("dung_sai_hoa_von_pct", ""))}">
      </div>
      <div class="field">
        <label for="so_lan_mua_them_toi_da">Số lần mua thêm tối đa</label>
        <input id="so_lan_mua_them_toi_da" name="so_lan_mua_them_toi_da" type="number" step="1" min="0" required placeholder="VD: 2" value="{_e(form.get("so_lan_mua_them_toi_da", ""))}">
      </div>
      <div class="field">
        <label for="so_luong_moi_phan">Số cổ phiếu mỗi phần</label>
        <input id="so_luong_moi_phan" name="so_luong_moi_phan" type="number" step="1" min="1" required placeholder="VD: 100" value="{_e(form.get("so_luong_moi_phan", ""))}">
      </div>
      <div class="field">
        <label for="bb_chu_ky">Chu kỳ Bollinger Bands</label>
        <input id="bb_chu_ky" name="bb_chu_ky" type="number" step="1" min="2" placeholder="20" value="{_e(form.get("bb_chu_ky", "20"))}">
      </div>
      <div class="field">
        <label for="bb_do_lech">Độ lệch chuẩn BB</label>
        <input id="bb_do_lech" name="bb_do_lech" type="number" step="any" min="0.1" placeholder="2.0" value="{_e(form.get("bb_do_lech", "2.0"))}">
      </div>
      <div class="field">
        <label for="bb_lai_toi_thieu_pct">Lãi tối thiểu chốt BB (%)</label>
        <input id="bb_lai_toi_thieu_pct" name="bb_lai_toi_thieu_pct" type="number" step="any" min="0" placeholder="3.0" value="{_e(form.get("bb_lai_toi_thieu_pct", "3.0"))}">
      </div>
      <div class="field">
        <label for="chot_tran_pct">Trần chốt lời (%)</label>
        <input id="chot_tran_pct" name="chot_tran_pct" type="number" step="any" min="0.01" placeholder="25.0" value="{_e(form.get("chot_tran_pct", "25.0"))}">
      </div>
      <div class="field">
        <label for="rsi_chu_ky">Chu kỳ RSI</label>
        <input id="rsi_chu_ky" name="rsi_chu_ky" type="number" step="1" min="2" placeholder="14" value="{_e(form.get("rsi_chu_ky", "14"))}">
      </div>
      <div class="field">
        <label for="rsi_qua_ban">Ngưỡng RSI quá bán</label>
        <input id="rsi_qua_ban" name="rsi_qua_ban" type="number" step="any" min="1" max="99" placeholder="30.0" value="{_e(form.get("rsi_qua_ban", "30.0"))}">
      </div>
      <div class="field">
        <label for="rsi_lo_toi_thieu_pct">Lỗ tối thiểu mua thêm RSI (%)</label>
        <input id="rsi_lo_toi_thieu_pct" name="rsi_lo_toi_thieu_pct" type="number" step="any" min="0" placeholder="5.0" value="{_e(form.get("rsi_lo_toi_thieu_pct", "5.0"))}">
      </div>
      <div class="field">
        <label for="decay_ngay_phien">Hạ TP về +1.5% sau N phiên (0 = tắt)</label>
        <input id="decay_ngay_phien" name="decay_ngay_phien" type="number" step="1" min="0" placeholder="0" value="{_e(form.get("decay_ngay_phien", "0"))}">
      </div>
      <div class="field">
        <label for="kieu_gia_von_sau_ban">Kiểu giá vốn sau bán</label>
        <select id="kieu_gia_von_sau_ban" name="kieu_gia_von_sau_ban">
          <option value="binh_quan" selected>binh_quan (bình quân gia quyền)</option>
        </select>
      </div>
      <div class="field">
        <label for="phi_mua">Phí mua (tỷ lệ thập phân)</label>
        <input id="phi_mua" name="phi_mua" type="number" step="any" min="0" max="0.99" required placeholder="VD: 0.0015" value="{_e(form.get("phi_mua", ""))}">
      </div>
      <div class="field">
        <label for="phi_ban">Phí bán (tỷ lệ thập phân)</label>
        <input id="phi_ban" name="phi_ban" type="number" step="any" min="0" max="0.99" required placeholder="VD: 0.0015" value="{_e(form.get("phi_ban", ""))}">
      </div>
      <div class="field">
        <label for="thue_ban">Thuế bán (tỷ lệ thập phân)</label>
        <input id="thue_ban" name="thue_ban" type="number" step="any" min="0" max="0.99" required placeholder="VD: 0.001" value="{_e(form.get("thue_ban", ""))}">
      </div>
    </div>
    <label class="check-row">
      <input type="checkbox" name="da_xac_nhan" value="1" {da_xac_nhan_checked}>
      <span>Tôi xác nhận các tham số trên là do tôi tự chọn (<code>chua_xac_nhan = false</code>).</span>
    </label>
    <button type="submit" class="btn btn-primary">Lưu cấu hình chiến lược</button>
    <p class="help-text">
      Sau khi lưu hợp lệ, bảng <code>vong_doi</code> sẽ được đồng bộ lại các mốc giá theo cấu hình mới.
      Nếu chưa tick xác nhận, quy tắc vẫn ở trạng thái chờ (<code>chua_xac_nhan = true</code>) và chưa phát tín hiệu.
    </p>
  </form>
</div>
"""


def _trang_thai_tin(entry: dict) -> str:
    # Nhật ký cũ chỉ có kết quả gửi, không ghi nguyên nhân.
    if entry.get("discord") is True:
        mau, nhan = "on", "đã gửi"
    elif entry.get("loai") == "qua_han":
        mau, nhan = "off", "quá hạn, không gửi"
    else:
        mau, nhan = "warn", "chưa gửi"
    return f'<span class="badge badge-{mau} trang-thai-tin">{_e(entry.get("trang_thai", nhan))}</span>'


def render_thong_bao(data: dict[str, Any]) -> str:
    tk = data["tran_gio"]
    gioi_han = tk["gioi_han"]
    dc = tk["discord"]
    dc_cfg = tk["discord_da_cau_hinh"]
    nhat_ky = data["nhat_ky"]
    lich = data["lich_chay"]

    dc_badge = (
        '<span class="badge badge-on">Discord: Đã cấu hình</span>'
        if dc_cfg
        else '<span class="badge badge-off">Discord: Chưa cấu hình</span>'
    )

    dc_pct = min(100, int(round((dc["da_gui"] / gioi_han) * 100))) if gioi_han else 0

    lich_rows = []
    for t in lich:
        lich_rows.append(
            "<tr>"
            f'<td><strong>{_e(t["ten"])}</strong></td>'
            f'<td>{_e(t["trang_thai"])}</td>'
            f'<td>{_e(t["lan_chay_cuoi"])}</td>'
            f'<td>{_e(t["ket_qua"])}</td>'
            f'<td>{_e(t["lan_ke_tiep"])}</td>'
            "</tr>"
        )

    if nhat_ky:
        log_rows = []
        for entry in nhat_ky:
            lan_gui = "Gửi lại" if entry.get("loai") == "gui_lai" else ""
            muc_txt = (
                '<span class="badge badge-err">Gấp</span>'
                if entry.get("gap")
                else '<span class="badge badge-info">Thường</span>'
            )
            log_rows.append(
                "<tr>"
                f'<td class="mono">{_e(entry.get("thoi_gian", "—"))}<br>{lan_gui}</td>'
                f'<td class="noi-dung-tin"><strong>{_e(entry.get("tieu_de", ""))}</strong>'
                f'<br>{_e(entry.get("noi_dung", ""))}</td>'
                f'<td>{muc_txt}</td>'
                f'<td>{_trang_thai_tin(entry)}</td>'
                "</tr>"
            )
        log_tbl = (
            '<div class="table-wrap"><table>'
            "<thead><tr><th>Thời gian</th><th>Nội dung cảnh báo</th><th>Mức độ</th>"
            "<th>Discord</th></tr></thead>"
            f'<tbody>{"".join(log_rows)}</tbody></table></div>'
        )
    else:
        log_tbl = '<div class="empty">Chưa có nhật ký gửi thông báo nào trong <code>notify_log.jsonl</code>.</div>'

    return f"""
<div class="cards">
  <div class="card">
    <div class="card-label">Trần Discord (1 giờ gần nhất)</div>
    <div class="card-value">{dc["da_gui"]} / {gioi_han}</div>
    <div class="meter {"full" if dc["con_lai"] == 0 else ""}"><span style="width:{dc_pct}%"></span></div>
    <div class="card-sub">Còn lại: {dc["con_lai"]} suất · Chờ gửi: {dc["cho_gui_lai"]}</div>
  </div>
  <div class="card">
    <div class="card-label">Kênh Discord Webhook</div>
    <div style="margin-top:10px;">{dc_badge}</div>
    <div class="card-sub" style="margin-top:10px;">Không hiển thị URL webhook vì lý do bảo mật.</div>
  </div>
</div>

<div class="card">
  <div class="card-header">
    <h2 class="card-title">Trạng thái lịch chạy (Windows Task Scheduler)</h2>
    <span class="muted">Đọc từ <code>Get-ScheduledTaskInfo</code></span>
  </div>
  <div class="table-wrap"><table>
    <thead><tr><th>Tác vụ</th><th>Trạng thái</th><th>Lần chạy cuối</th><th>Kết quả</th><th>Lần chạy kế tiếp</th></tr></thead>
    <tbody>{"".join(lich_rows)}</tbody>
  </table></div>
</div>

<div class="card">
  <div class="card-header">
    <h2 class="card-title">Nhật ký thông báo</h2>
    <span class="muted">Tin quá 24 giờ hoặc thiếu thời điểm phát sinh sẽ không được gửi lại.</span>
  </div>
  {log_tbl}
</div>
"""


def render_nguon_du_lieu(data: dict[str, Any]) -> str:
    state = data["state"]
    nguon_hien_tai = data["nguon_cau_hinh"]
    provider_env = data["provider_env"]
    la_fake = data["la_fake"]
    nguong_loi = data["nguong_loi"]
    discord_da_cau_hinh = data["discord_da_cau_hinh"]
    db_path = data["db_path"]
    state_path = data["state_path"]

    nguon_gan_nhat = state.get("nguon_gan_nhat") or "Chưa ghi nhận"
    if state.get("dung_du_phong"):
        che_do_badge = '<span class="badge badge-warn">Đang dùng dự phòng (VNDirect)</span>'
    elif "ssi" in str(nguon_gan_nhat).lower():
        che_do_badge = '<span class="badge badge-on">Nguồn chính (SSI)</span>'
    elif la_fake:
        che_do_badge = '<span class="badge badge-warn">Dữ liệu giả (fake)</span>'
    else:
        che_do_badge = '<span class="badge badge-off">Chưa xác định</span>'

    loi_lt = int(state.get("loi_lien_tiep", 0))
    loi_cls = "badge-err" if loi_lt >= nguong_loi else ("badge-warn" if loi_lt > 0 else "badge-on")
    da_bao_mat = (
        '<span class="badge badge-err">Đã báo mất nguồn</span>'
        if state.get("da_bao_mat_nguon")
        else '<span class="badge badge-on">Chưa báo mất nguồn</span>'
    )
    dc_txt = "Đã cấu hình" if discord_da_cau_hinh else "Chưa cấu hình"

    return f"""
<div class="cards">
  <div class="card">
    <div class="card-label">Nguồn cấu hình (ZSTOCK_PROVIDER)</div>
    <div class="card-value" style="font-size:18px;">{_e(provider_env)}</div>
    <div class="card-sub">{_e(nguon_hien_tai)}</div>
  </div>
  <div class="card">
    <div class="card-label">Nguồn thực tế gần nhất</div>
    <div style="margin-top:8px;">{che_do_badge}</div>
    <div class="card-sub" style="margin-top:8px;">{_e(nguon_gan_nhat)}</div>
  </div>
  <div class="card">
    <div class="card-label">Lỗi liên tiếp</div>
    <div style="margin-top:8px;"><span class="badge {loi_cls}">{loi_lt} / {nguong_loi} lượt</span></div>
    <div class="card-sub" style="margin-top:8px;">Ngưỡng báo mất nguồn: {nguong_loi} lượt</div>
  </div>
  <div class="card">
    <div class="card-label">Cảnh báo mất nguồn</div>
    <div style="margin-top:8px;">{da_bao_mat}</div>
    <div class="card-sub" style="margin-top:8px;">Đọc từ <code>theo_doi_state.json</code></div>
  </div>
</div>

<div class="card">
  <div class="card-header">
    <h2 class="card-title">Chi tiết trạng thái nguồn &amp; cấu hình cục bộ</h2>
  </div>
  <div class="table-wrap">
    <table class="kv-table">
      <tbody>
        <tr><th>Lần lấy giá thành công gần nhất</th><td>{_e(state.get("lan_lay_gia_gan_nhat") or "Chưa ghi nhận")}</td></tr>
        <tr><th>Lần chạy bộ theo dõi gần nhất</th><td>{_e(state.get("lan_chay_gan_nhat") or "Chưa ghi nhận")}</td></tr>
        <tr><th>Nguồn giá gần nhất</th><td>{_e(nguon_gan_nhat)}</td></tr>
        <tr><th>Dùng dự phòng VNDirect</th><td>{"Có" if state.get("dung_du_phong") else "Không"}</td></tr>
        <tr><th>Bộ đếm lỗi liên tiếp</th><td>{loi_lt}</td></tr>
        <tr><th>Trạng thái đã báo mất nguồn</th><td>{"Đã báo" if state.get("da_bao_mat_nguon") else "Chưa báo"}</td></tr>
        <tr><th>Discord webhook</th><td>{_e(dc_txt)} (không hiển thị URL)</td></tr>
        <tr><th>File trạng thái</th><td class="mono">{_e(state_path)}</td></tr>
        <tr><th>File cơ sở dữ liệu</th><td class="mono">{_e(db_path)}</td></tr>
      </tbody>
    </table>
  </div>
</div>
"""


def render_error_page(status_code: int, message: str) -> str:
    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <title>Lỗi {status_code} — Z Stock</title>
  <style>{_CSS}</style>
</head>
<body>
  <div class="content" style="max-width:640px;margin:64px auto;">
    <div class="card">
      <h1 style="margin-top:0;font-size:20px;">Lỗi {status_code}</h1>
      <div class="banner banner-err">{_e(message)}</div>
      <a href="/" class="btn btn-primary">Quay về Danh mục</a>
    </div>
  </div>
</body>
</html>"""
