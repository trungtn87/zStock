"""Trang phiếu trên máy, chỉ nghe ở 127.0.0.1. Mọi thao tác ghi cần mã CSRF."""
from __future__ import annotations

import secrets
import threading
from datetime import date, datetime
from html import escape as e
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from . import chay as viec
from . import so
from .nguon import VN
from .tao import vnd

CSS = """
:root{--nen:#f4f6f5;--mat:#fff;--chu:#17211d;--phu:#56645e;--vien:#d5dcd8;--nhan:#0b6b50;--tot:#0b6b50;--xau:#a63a1e;--mo:#e6efeb}
@media(prefers-color-scheme:dark){:root{--nen:#111715;--mat:#1a2220;--chu:#e6ece9;--phu:#9daca5;--vien:#33403b;--nhan:#5cc7a2;--tot:#6fd0ad;--xau:#f0997e;--mo:#22312b}}
*{box-sizing:border-box}body{margin:0;background:var(--nen);color:var(--chu);font:16px/1.55 "Segoe UI",system-ui,sans-serif}
main,.dau{max-width:920px;margin:auto;padding:0 20px}header{background:var(--mat);border-bottom:1px solid var(--vien)}
.dau{display:flex;gap:24px;align-items:center;flex-wrap:wrap;padding-top:14px;padding-bottom:14px}.dau b{font-size:18px}
a{color:var(--nhan)}nav a{margin-right:16px;text-decoration:none;padding:4px 0}nav a[aria-current]{border-bottom:2px solid;font-weight:600}
h1{font-size:24px;margin:28px 0 4px}h2{font-size:22px;margin:0}h3{font-size:15px;margin:0 0 4px}.phu{color:var(--phu);font-size:14px}
.phieu{background:var(--mat);border:1px solid var(--vien);border-radius:8px;padding:20px;margin:18px 0}
.ten{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:baseline}.gia{font-size:20px;font-weight:600;font-variant-numeric:tabular-nums}
.hai{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin:16px 0}ul{margin:0;padding-left:19px}li{margin:3px 0}.nen h3{color:var(--tot)}.khong h3{color:var(--xau)}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:16px 0;padding:12px 0;border:solid var(--vien);border-width:1px 0}dt{color:var(--phu);font-size:13px}dd{margin:0;font-variant-numeric:tabular-nums}
.can{color:var(--xau);font-weight:600}form.chon{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px;padding-top:16px;border-top:1px solid var(--vien)}
input,button{font:inherit;padding:9px 13px;border-radius:6px;border:1px solid var(--vien);background:var(--mat);color:var(--chu)}input[name=ly_do]{flex:1 1 260px}
button{cursor:pointer;border-color:var(--nhan);color:var(--nhan);font-weight:600}button:hover{background:var(--mo)}:focus-visible{outline:3px solid var(--nhan);outline-offset:2px}
.thanh{display:flex;gap:10px;flex-wrap:wrap;margin:16px 0}.thanh form{display:flex;gap:8px}.bao{background:var(--mo);padding:10px 14px;border-radius:6px;margin:16px 0}
.cuon{overflow-x:auto}table{border-collapse:collapse;width:100%;background:var(--mat)}th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--vien);font-variant-numeric:tabular-nums}
details{margin-top:12px}summary{cursor:pointer}@media(max-width:640px){.hai{grid-template-columns:1fr}}
"""


def _ngay(s):
    return f"{date.fromisoformat(s[:10]):%d/%m/%Y}"


def _pt(x):
    return f"{x * 100:+.1f}%".replace(".", ",")


def _ds(xs):
    return "<ul>" + "".join(f"<li>{e(x)}</li>" for x in xs) + "</ul>" if xs else '<p class="phu">Không có mục nào.</p>'


def _tin(p):
    if p["loi_tin"]:
        return '<p class="can">Không tải được tin. Hãy tự kiểm tra trước khi quyết định.</p>'
    if not p["tin"]:
        return '<p class="phu">Không thấy tin nào trên CafeF trong 21 ngày.</p>'
    ds = sorted(p["tin"], key=lambda t: not t["can_doc"])
    dong = [f'<li>{"<span class=can>Cần đọc.</span> " if t["can_doc"] else ""}<a href="{e(t["link"])}" target="_blank" rel="noopener noreferrer">{e(t["tieu_de"])}</a> <span class="phu">{_ngay(t["luc"])}</span></li>' for t in ds]
    con = f'<details><summary>Xem thêm {len(dong) - 4} tin</summary><ul>{"".join(dong[4:])}</ul></details>' if len(dong) > 4 else ""
    return f'<ul>{"".join(dong[:4])}</ul>{con}'


def _phieu(p, csrf, luc):
    b, n = p["bctc"], p["ngoai20"]
    if n is None:
        ngoai = "Thiếu dữ liệu"
    else:
        ngoai = f"{'Mua' if n >= 0 else 'Bán'} ròng {abs(n) / 1e9:.1f} tỷ đồng".replace(".", ",")
    so_lieu = [("P/E", f"{p['pe']:.1f}".replace(".", ",") + f" (ngày {_ngay(p['pe_ngay'])[:5]})" if p["pe"] else "Thiếu"),
               ("Báo cáo đến", _ngay(b["quy"]) if b else "Thiếu"), ("Khối ngoại 20 phiên", ngoai),
               ("Đáo hạn phái sinh", _ngay(p["dao_han"])), ("Một lô 100 cổ phiếu", vnd(p["tien_lo"]) + " đồng"),
               ("Điểm quét", f"{p['diem']}/100" if p["diem"] is not None else "Ngoài rổ quét")]
    cuoi, dau = p["cuoi"], next((r for r in p["lua_chon"] if r["chon"] != "cho"), None)
    da = f'<p class="bao">Bạn đã chọn <b>{so.CHON[cuoi["chon"]].lower()}</b> lúc {datetime.fromisoformat(cuoi["luc"]):%H:%M %d/%m}. Lý do bạn ghi là “{e(cuoi["ly_do"])}”.</p>' if cuoi else ""
    mo = luc.date().isoformat() <= p["het_han"] and not (dau and luc >= so.khoa_luc(dau["luc"]))
    form = f'''<form class="chon" method="post" action="/chon"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="id" value="{p["id"]}">
<input name="ly_do" required maxlength="300" aria-label="Lý do cho {e(p["ma"])}" placeholder="Lý do của bạn, một dòng">{"".join(f'<button name="chon" value="{k}">{v}</button>' for k, v in so.CHON.items())}</form>''' if mo else ""
    return f'''<article class="phieu" id="p{p["id"]}"><div class="ten"><div><h2>{e(p["ma"])} <span class="phu">{e(p["ten"])}</span></h2>
<p class="phu" style="margin:2px 0">{e(p["nguon"])}. Phiếu ngày {_ngay(p["ngay"])}, hết hạn {_ngay(p["het_han"])}.</p></div>
<div style="text-align:right"><div class="gia">{vnd(p["gia"])} đồng</div><div class="phu">Không mua trên {vnd(p["gia_toi_da"])} đồng</div></div></div>
<div class="hai"><section class="nen"><h3>Lý do nên mua</h3>{_ds(p["nen"])}</section><section class="khong"><h3>Lý do không nên mua</h3>{_ds(p["khong"])}</section></div>
<dl>{"".join(f"<div><dt>{t}</dt><dd>{e(str(v))}</dd></div>" for t, v in so_lieu)}</dl>
<div class="hai"><section><h3>Tin 21 ngày gần nhất</h3>{_tin(p)}</section><section><h3>Coi là sai khi</h3>{_ds(p["sai_khi"])}</section></div>{da}{form}</article>'''


def trang(tieu_de, noi_dung, duong, bao=""):
    nav = "".join(f'<a href="{u}"{" aria-current=page" if u == duong else ""}>{t}</a>' for u, t in (("/", "Phiếu"), ("/ket-qua", "Kết quả")))
    return f'''<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(tieu_de)}</title><style>{CSS}</style>
<header><div class="dau"><b>Phiếu đề xuất</b><nav>{nav}</nav><span class="phu">Bản thử. Bạn là người quyết định.</span></div></header><main>{f'<p class="bao" role="status">{e(bao)}</p>' if bao else ""}{noi_dung}</main></html>'''


def trang_phieu(ds, csrf, luc, bao=""):
    nay = luc.date().isoformat()
    con = [p for p in ds if p["het_han"] >= nay]
    cho = [p for p in con if so.nhom(p) in ("khong_chon", "cho")]
    xong = [p for p in con if p not in cho]
    an = f'<input type="hidden" name="csrf" value="{csrf}">'
    dau = f'''<h1>{len(cho)} phiếu đang chờ bạn</h1><p class="phu">Các mốc trên phiếu lấy từ quy tắc mô phỏng, chưa được chứng minh là có lãi.</p>
<div class="thanh"><form method="post" action="/tao">{an}<button>Lấy phiếu mới</button></form>
<form method="post" action="/tao">{an}<input name="ma" required maxlength="3" size="8" aria-label="Mã cổ phiếu" placeholder="Mã, ví dụ FPT"><button>Tạo phiếu cho mã này</button></form></div>'''
    than = "".join(_phieu(p, csrf, luc) for p in cho) or '<p>Không còn phiếu nào chờ. Bấm “Lấy phiếu mới” sau khi Z Stock quét xong cuối ngày.</p>'
    if xong:
        than += f"<h1>Đã chọn, còn hạn</h1>{''.join(_phieu(p, csrf, luc) for p in xong)}"
    return trang("Phiếu đề xuất", dau + than, "/", bao)


def trang_ket_qua(ds, csrf, bao=""):
    tk = "".join(f"<tr><td>{r['nhom']}</td><td>{r['moc']}</td><td>{r['n']}</td>" + (
        f"<td>{_pt(r['tb'])}</td><td>{_pt(r['tv'])}</td><td>{r['ty_le'] * 100:.0f}%</td>" if r["du"]
        else f'<td colspan="3" class="phu">Cần thêm {so.TOI_THIEU - r["n"]} kết quả</td>') + "</tr>" for r in so.thong_ke(ds))

    def o(p, m):
        k = p["ket_qua"].get(m)
        return f"{_pt(k['lai'])} <span class=phu>VNINDEX {_pt(k['lai_vni'])}</span>" if k else '<span class="phu">Chưa đến hạn</span>'
    dong = "".join(f"<tr><td>{_ngay(p['ngay'])}</td><td><b>{e(p['ma'])}</b></td><td>{e(p['nguon'])}</td><td>{so.CHON.get(so.nhom(p), 'Không trả lời')}</td>"
                   f"<td>{e(p['cuoi']['ly_do']) if p['cuoi'] else ''}</td>{''.join(f'<td>{o(p, m)}</td>' for m in so.MOC)}</tr>" for p in ds)
    return trang("Kết quả", f'''<h1>Kết quả so với VNINDEX</h1><p class="phu">Tính từ giá mở cửa phiên sau khi bạn chọn, chưa trừ phí. Mã bạn bỏ qua cũng được chấm.
Chỉ hiện tỷ lệ khi một nhóm có ít nhất {so.TOI_THIEU} kết quả, vì ít hơn thì dễ do may rủi.</p>
<div class="thanh"><form method="post" action="/cham"><input type="hidden" name="csrf" value="{csrf}"><button>Chấm các phiếu đến hạn</button></form></div>
<div class="cuon"><table><tr><th>Nhóm</th><th>Số phiên</th><th>Số kết quả</th><th>Hơn chỉ số, trung bình</th><th>Hơn chỉ số, mức giữa</th><th>Tỷ lệ hơn chỉ số</th></tr>{tk}</table></div>
<h1>Từng phiếu</h1><div class="cuon"><table><tr><th>Ngày</th><th>Mã</th><th>Nguồn</th><th>Bạn chọn</th><th>Lý do</th>{"".join(f"<th>{m} phiên</th>" for m in so.MOC)}</tr>{dong}</table></div>''', "/ket-qua", bao)


class MayChu(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # trên Windows, bật cờ này cho phép hai trang cùng giữ một cổng

    def __init__(self, cong=0, tep=None):
        super().__init__(("127.0.0.1", cong), XuLy)
        self.csrf, self.tep, self.khoa = secrets.token_urlsafe(24), tep, threading.Lock()
        self.goc = {f"{h}:{self.server_port}" for h in ("127.0.0.1", "localhost")}


class XuLy(BaseHTTPRequestHandler):
    server: MayChu

    def log_message(self, *a):
        pass

    def gui(self, ma, html="", den=None):
        than = html.encode()
        self.send_response(ma)
        if den:
            self.send_header("Location", den)
        for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(than))), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "same-origin"),
                     ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(than)

    def hop_le(self):
        if (self.headers.get("Host") or "").lower() in self.server.goc:
            return True
        self.gui(403, trang("Từ chối", "<p>Địa chỉ không hợp lệ.</p>", ""))
        return False

    def do_GET(self):
        if not self.hop_le():
            return
        u = urlsplit(self.path)
        if u.path not in ("/", "/ket-qua"):
            return self.gui(404, trang("Không có trang", "<h1>Không có trang này</h1>", ""))
        bao = parse_qs(u.query).get("bao", [""])[0][:300]
        with so.mo(self.server.tep) as conn:
            ds = so.danh_sach(conn)
        self.gui(200, trang_phieu(ds, self.server.csrf, datetime.now(VN), bao) if u.path == "/" else trang_ket_qua(ds, self.server.csrf, bao))

    def do_POST(self):
        if not self.hop_le():
            return
        try:
            dai = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            dai = -1
        if not 0 <= dai <= 10_000:
            self.close_connection = True
            return self.gui(413, trang("Quá dài", "<p>Nội dung quá dài.</p>", ""))
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(dai).decode("utf-8", "replace")).items()}
        goc = self.headers.get("Origin")
        if (goc and goc.removeprefix("http://") not in self.server.goc) or not secrets.compare_digest(f.get("csrf", "").encode(), self.server.csrf.encode()):
            return self.gui(403, trang("Từ chối", "<p>Trang đã cũ. Hãy tải lại rồi thử lại.</p>", ""))
        ve, tep = "/", self.server.tep
        try:
            if self.path == "/chon":
                with so.mo(tep) as conn:
                    so.chon(conn, int(f.get("id", "0")), f.get("chon", ""), f.get("ly_do", ""), datetime.now(VN))
                bao = f"Đã ghi lựa chọn {so.CHON[f['chon']].lower()}."
            elif self.path in ("/tao", "/cham"):
                if not self.server.khoa.acquire(blocking=False):
                    raise ValueError("Đang tải dữ liệu. Hãy chờ một chút rồi tải lại trang.")
                try:
                    if self.path == "/cham":
                        ve, bao = "/ket-qua", f"Đã chấm thêm {viec.cham(tep)} kết quả."
                    elif f.get("ma"):
                        bao = "Đã tạo phiếu." if viec.tao_ma(f["ma"], tep) else "Phiếu này đã có."
                    else:
                        n = viec.tao_ngay(tep)
                        bao = f"Đã tạo {n} phiếu mới." if n else "Không có mã mới. Các mã phù hợp đều đang có phiếu còn hạn."
                finally:
                    self.server.khoa.release()
            else:
                return self.gui(404, trang("Không có trang", "<h1>Không có trang này</h1>", ""))
        except ValueError as loi:
            bao = f"Chưa làm được. {loi}"
        except (OSError, KeyError):
            bao = "Chưa tải được dữ liệu. Hãy thử lại sau ít phút."
        self.gui(303, den=ve + "?" + urlencode({"bao": bao}))


def chay(cong=8770):
    try:
        may = MayChu(cong)
    except OSError:
        print(f"Cổng {cong} đang được dùng, có thể trang phiếu đã mở sẵn.")
        return
    print(f"Mở http://127.0.0.1:{may.server_port} để xem phiếu. Nhấn Ctrl+C để dừng.", flush=True)
    try:
        may.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        may.server_close()
