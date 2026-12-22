"""Kiểm thử web local Z Stock (bao mật, route, vòng đời, chiến lược, thông báo, cp1252)."""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import subprocess
import sys
import threading
import urllib.parse
from datetime import datetime, timedelta

import pytest

from zstock import config, danh_muc, db, notify, quy_tac, theo_doi, vong_doi, web

FAKE_WEBHOOK = "https://discord.example.invalid/api/webhooks/111111111111111111/SUPER_SECRET_TOKEN_XYZ987654"

OWNER_PARAMS = {
    "chua_xac_nhan": False,
    "che_do_tin_hieu": "co_dinh",
    "kieu_gia_von_sau_ban": "binh_quan",
    "muc_chot_loi_pct": 10.0,
    "muc_mua_them_pct": 10.0,
    "dung_sai_hoa_von_pct": 0.0,
    "so_lan_mua_them_toi_da": 3,
    "so_luong_moi_phan": 100,
    "phi_mua": 0.0015,
    "phi_ban": 0.0015,
    "thue_ban": 0.0010,
}

ALL_WRITE_ROUTES = (
    "/chia-co-phieu",
    "/giao-dich",
    "/giao-dich/sua",
    "/giao-dich/xoa",
    "/canh-bao/them",
    "/canh-bao/xoa",
    "/theo-doi/them",
    "/theo-doi/xoa",
    "/chien-luoc/luu",
    "/chien-luoc/bat-tat",
)

ALL_GET_ROUTES = (
    "/chia-co-phieu",
    "/",
    "/vong-doi",
    "/giao-dich",
    "/theo-doi",
    "/canh-bao",
    "/chien-luoc",
    "/thong-bao",
    "/nguon-du-lieu",
)


def _fake_lich_chay() -> list[dict[str, str]]:
    return [
        {
            "ten": "Z Stock theo doi gia",
            "trang_thai": "Ready",
            "lan_chay_cuoi": "2026-12-22 10:00:00",
            "ket_qua": "Thành công (0)",
            "lan_ke_tiep": "2026-12-22 10:05:00",
        },
        {
            "ten": "Z Stock quy tac ky thuat",
            "trang_thai": "không xác định",
            "lan_chay_cuoi": "không xác định",
            "ket_qua": "không xác định",
            "lan_ke_tiep": "không xác định",
        },
    ]


@pytest.fixture
def web_srv():
    srv = web.tao_server(port=0, doc_lich_chay_fn=_fake_lich_chay)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)


def _req(
    srv: web.ZStockWebServer,
    method: str,
    path: str,
    *,
    body: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    host: str | None = "AUTO",
) -> tuple[int, dict[str, str], str]:
    conn = http.client.HTTPConnection("127.0.0.1", srv.bound_port, timeout=5)
    try:
        hdrs: dict[str, str] = {}
        if host == "AUTO":
            hdrs["Host"] = f"127.0.0.1:{srv.bound_port}"
        elif host is not None:
            hdrs["Host"] = host
        if headers:
            hdrs.update(headers)
        payload = None
        if body is not None:
            payload = urllib.parse.urlencode(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded; charset=utf-8")
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in hdrs.items():
            conn.putheader(k, v)
        if payload is not None:
            conn.putheader("Content-Length", str(len(payload)))
        conn.endheaders()
        if payload is not None:
            conn.send(payload)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", errors="replace")
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, text
    finally:
        conn.close()


def test_chi_bind_loopback_va_tu_choi_dia_chi_ngoai():
    with pytest.raises(ValueError, match="127.0.0.1"):
        web.tao_server(port=0, host="0.0.0.0")
    srv = web.tao_server(port=0, doc_lich_chay_fn=_fake_lich_chay)
    try:
        assert srv.server_address[0] == "127.0.0.1"
    finally:
        srv.server_close()


def test_bao_loi_ro_khi_cong_ban(capsys):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    busy_port = sock.getsockname()[1]
    try:
        code = web.main(["--port", str(busy_port)])
        out = capsys.readouterr().out
        assert code == 1
        assert str(busy_port) in out
        assert "bận" in out.lower() or "không mở được" in out.lower()
    finally:
        sock.close()


def test_chong_dns_rebinding_va_host_hop_le(web_srv):
    p = web_srv.bound_port
    for bad_host in ("evil.com", f"evil.com:{p}", f"192.168.1.5:{p}", None, ""):
        status, _, _ = _req(web_srv, "GET", "/", host=bad_host)
        assert status == 403, f"Host {bad_host!r} phải bị từ chối"

    for ok_host in (f"127.0.0.1:{p}", f"localhost:{p}"):
        status, hdrs, body = _req(web_srv, "GET", "/", host=ok_host)
        assert status == 200
        assert "Z Stock" in body
        assert hdrs.get("x-frame-options") == "DENY"
        assert hdrs.get("x-content-type-options") == "nosniff"
        assert "default-src 'none'" in hdrs.get("content-security-policy", "")


@pytest.mark.parametrize("route", ALL_WRITE_ROUTES)
def test_chong_csrf_va_origin_tren_moi_endpoint_ghi(web_srv, route):
    # 1. Thiếu token -> 403
    st1, _, _ = _req(web_srv, "POST", route, body={"ma": "FPT", "bat": "1"})
    assert st1 == 403

    # 2. Sai token -> 403
    st2, _, _ = _req(web_srv, "POST", route, body={"csrf_token": "sai-token", "ma": "FPT", "bat": "1"})
    assert st2 == 403

    # 3. Đúng token nhưng Origin lạ -> 403
    st3, _, _ = _req(
        web_srv,
        "POST",
        route,
        body={"csrf_token": web_srv.csrf_token, "ma": "FPT", "bat": "1"},
        headers={"Origin": "https://evil.example"},
    )
    assert st3 == 403

    # 4. Đúng token nhưng Referer lạ -> 403
    st4, _, _ = _req(
        web_srv,
        "POST",
        route,
        body={"csrf_token": web_srv.csrf_token, "ma": "FPT", "bat": "1"},
        headers={"Referer": "http://evil.example/page"},
    )
    assert st4 == 403

    # Không có gì được ghi vào DB / config
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM giao_dich").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM canh_bao").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM theo_doi").fetchone()[0] == 0
    assert not config.quy_tac_config_path().exists()
    assert not config.chien_luoc_config_path().exists()


def test_khong_co_cdn_va_url_ngoai_tren_moi_trang(web_srv):
    for route in ALL_GET_ROUTES:
        st, _, body = _req(web_srv, "GET", route)
        assert st == 200, f"Trang {route} lỗi HTTP {st}"
        assert not re.search(r"https?://", body), f"Trang {route} chứa URL ngoài (vi phạm offline)"


def test_web_chia_co_phieu(web_srv, monkeypatch):
    path = "/chia-co-phieu"
    goi = []

    class Nguon:
        nguon = "mẫu"

        def su_kien_chia(self, ma, tu, den):
            goi.append(ma)
            vc = {"ngay": "2026-05-25", "ty_le": "0.1"}
            vn = {"ngay": "2026-05-26", "ty_le": "0.15"}
            return {"su_kien": [dict(ma=ma, loai="thuong", **vc, vietcap=vc, vndirect=vn,
                                     doi_chieu="lech")], "loi": ""}

        def gia_hien_tai(self, ma):
            return {"gia": 90_909}

    def post(thao_tac, **kw):
        return _req(web_srv, "POST", path, body={"csrf_token": web_srv.csrf_token,
                    "thao_tac": thao_tac, "id": "1", **kw})[0]

    monkeypatch.setattr(web, "get_provider", Nguon)
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-01")
    assert "Kiểm tra ngay" in _req(web_srv, "GET", path)[2]
    assert not goi
    assert post("kiem_tra") == 303
    for trang in ("/", "/vong-doi"):
        assert "đợt chia chờ xác nhận" in _req(web_srv, "GET", trang)[2]
    html = _req(web_srv, "GET", path)[2]
    for chu in ("LỆCH", "Vietcap", "VNDirect", "10%", "15%", "100 → 110", "100,000 → 90,909",
                "100 → 115", "Số tôi nhập đã gồm đợt này", "Áp dụng"):
        assert chu in html
    assert goi == ["FPT"]
    assert post("ap_dung") == post("ap_dung", nguon="khac") == 400
    assert post("ap_dung", nguon="vietcap") == 303
    assert "Hoàn tác" in _req(web_srv, "GET", path)[2]
    assert "đợt chia chờ xác nhận" not in _req(web_srv, "GET", "/")[2]
    assert "90,909" in _req(web_srv, "GET", "/vong-doi")[2]
    danh_muc.ghi_giao_dich("FPT", "ban", 100, 90_000, "2026-05-25")
    assert post("hoan_tac") == 303
    for trang in ("/", "/vong-doi"):
        assert "đợt chia chờ xác nhận" not in _req(web_srv, "GET", trang)[2]
    html = _req(web_srv, "GET", path)[2]
    assert 'name="nguon" value="vietcap"' in html and 'name="nguon" value="vndirect"' not in html
    assert post("ap_dung", nguon="vndirect") == 400
    assert post("bo_qua") == post("hoan_tac") == 303
    assert post("ap_dung", nguon="vietcap") == 303
    assert danh_muc.xem_danh_muc()["vi_the"][0]["so_luong"] == 10
    assert len(goi) == 1


def test_danh_muc_va_giao_dich_va_tu_choi_ban_qua(web_srv, monkeypatch):
    class FakeP:
        nguon = "du-lieu-gia (khong phai gia that)"

        def gia_hien_tai(self, ma):
            return {"ma": ma, "gia": {"FPT": 110_000.0, "HPG": 25_000.0}[ma], "nguon": self.nguon}

    monkeypatch.setattr(web, "get_provider", lambda: FakeP())

    # Ghi mua FPT 100 @ 100,000
    st, hdrs, _ = _req(
        web_srv,
        "POST",
        "/giao-dich",
        body={
            "csrf_token": web_srv.csrf_token,
            "mua_ban": "mua",
            "ma": "fpt",
            "so_luong": "100",
            "gia": "100000",
            "ngay": "2026-01-02",
        },
        headers={"Origin": f"http://127.0.0.1:{web_srv.bound_port}"},
    )
    assert st == 303
    assert hdrs["location"].startswith("/giao-dich")

    # Ghi mua HPG 200 @ 25,000
    st, _, _ = _req(
        web_srv,
        "POST",
        "/giao-dich",
        body={
            "csrf_token": web_srv.csrf_token,
            "mua_ban": "mua",
            "ma": "HPG",
            "so_luong": "200",
            "gia": "25000",
            "ngay": "2026-01-03",
        },
    )
    assert st == 303

    # Bán quá số lượng -> 400 + không ghi DB
    st_err, _, body_err = _req(
        web_srv,
        "POST",
        "/giao-dich",
        body={
            "csrf_token": web_srv.csrf_token,
            "mua_ban": "ban",
            "ma": "FPT",
            "so_luong": "101",
            "gia": "105000",
            "ngay": "2026-01-05",
        },
    )
    assert st_err == 400
    assert "chỉ đang giữ 100" in body_err
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM giao_dich").fetchone()[0] == 2
        vd = conn.execute("SELECT * FROM vong_doi WHERE ma='FPT'").fetchone()
        assert vd is not None and vd["so_phan"] == 1 and vd["gv_bq"] == pytest.approx(100_000.0)

    # Kiểm tra trang Danh mục: FPT=11tr (68.75%), HPG=5tr (31.25%), lãi +1,000,000 (+10.00%)
    st_dm, _, body_dm = _req(web_srv, "GET", "/")
    assert st_dm == 200
    assert "FPT" in body_dm and "HPG" in body_dm
    assert "11,000,000" in body_dm
    assert "1,000,000" in body_dm
    assert "+10.00%" in body_dm
    assert "68.75%" in body_dm
    assert "31.25%" in body_dm
    assert "DỮ LIỆU GIẢ" in body_dm


@pytest.mark.parametrize("bang_cu", [False, True])
def test_vong_doi_hien_thi_mot_phan_cho_bon_lan_khop(web_srv, bang_cu):
    config.chien_luoc_config_path().write_text(json.dumps(OWNER_PARAMS), encoding="utf-8")
    for gia in (100_000, 99_000, 98_000, 97_000):
        danh_muc.ghi_giao_dich("FPT", "mua", 25, gia, "2026-01-02")
    if bang_cu:
        # Bảng lưu từ phiên bản đếm mỗi lần khớp là một phần, chưa đồng bộ lại.
        with db.connect() as conn:
            conn.execute(
                "UPDATE vong_doi SET so_phan = 4, so_lan_mua_them = 3, buoc = 'mua_them_3_lan', "
                "moc_hoa_von = 98895, moc_mua_them = NULL WHERE ma = 'FPT'"
            )

    st, _, body = _req(web_srv, "GET", "/vong-doi")
    assert st == 200 and "Giữ 1/4 phần" in body
    assert "Số lần đã mua thêm: <strong>0</strong>" in body
    assert body.count("<td>Phần ") == 1
    assert '<td>Phần 1</td><td>2026-01-02</td><td class="num">100</td><td class="num">98,500</td>' in body
    assert 'Mốc hoà vốn</div><div class="v">—</div>' in body


@pytest.mark.parametrize("co_cfg", [True, False])
def test_vong_doi_mua_cung_ngay_chua_dong_bo(co_cfg):
    path = config.chien_luoc_config_path()
    path.write_text(json.dumps(OWNER_PARAMS), encoding="utf-8")
    danh_muc.ghi_giao_dich("FPT", "mua", 50, 100_000, "2026-01-02")
    if not co_cfg:
        path.unlink()
        # Khi giá vốn và số phần vẫn khớp, có thể dùng mốc đã lưu.
        item = web._tai_du_lieu_vong_doi(web.get_provider())["dang_giu"][0]
        assert round(item["moc_chot"]) == 110_441

    with db.connect() as conn:
        conn.execute(
            "INSERT INTO giao_dich (ma, mua_ban, so_luong, gia, ngay) "
            "VALUES ('FPT', 'mua', 50, 80000, '2026-01-02')"
        )

    item = web._tai_du_lieu_vong_doi(web.get_provider())["dang_giu"][0]
    assert item["so_phan"] == 1 and item["gv_bq"] == 90_000
    if co_cfg:
        assert round(item["moc_chot"]) == 99_397
        assert round(item["moc_mua_them"]) == 81_325
    else:
        assert item["moc_chot"] is item["moc_mua_them"] is item["moc_hoa_von"] is None


def test_vong_doi_doi_muc_chot_loi_sau_khi_luu_moc():
    path = config.chien_luoc_config_path()
    path.write_text(json.dumps(OWNER_PARAMS), encoding="utf-8")
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    path.write_text(json.dumps({**OWNER_PARAMS, "muc_chot_loi_pct": 20.0}), encoding="utf-8")

    item = web._tai_du_lieu_vong_doi(web.get_provider())["dang_giu"][0]
    assert round(item["moc_chot"]) == 120_481


def test_cau_hinh_cu_giu_so_lan_mua_them_va_doi_che_do():
    cu = dict(OWNER_PARAMS)
    del cu["che_do_tin_hieu"]
    config.chien_luoc_config_path().write_text(json.dumps(cu), encoding="utf-8")
    cfg = vong_doi.doc_cau_hinh_chien_luoc()
    assert cfg.che_do_tin_hieu == "bb_rsi30"
    assert cfg.so_lan_mua_them_toi_da == 3 and cfg.muc_mua_them_pct == 10
    form = web._tai_du_lieu_chien_luoc()["form"]
    assert form["che_do_tin_hieu"] == "bb_rsi30" and form["so_lan_mua_them_toi_da"] == "3"
    web._luu_cau_hinh_chien_luoc({**form, "che_do_tin_hieu": "co_dinh"})
    cfg = vong_doi.doc_cau_hinh_chien_luoc()
    assert cfg.che_do_tin_hieu == "co_dinh" and cfg.so_lan_mua_them_toi_da == 3
    assert cfg.muc_chot_loi_pct == cfg.muc_mua_them_pct == 10


@pytest.mark.parametrize("che_do", ["bb_rsi30", "bb_add15"])
def test_web_tinh_lai_moc_bb_va_ghi_ro_tran_khi_loi_lich_su(che_do):
    params = {**OWNER_PARAMS, "che_do_tin_hieu": che_do}
    config.chien_luoc_config_path().write_text(json.dumps(params), encoding="utf-8")
    gd = danh_muc.ghi_giao_dich("FPT", "mua", 100, 99_000, "2026-01-02")
    db.sua_giao_dich(gd["id"], "FPT", "mua", 100, 100_000, "2026-01-02")
    with db.connect() as conn:
        assert round(conn.execute("SELECT moc_chot FROM vong_doi").fetchone()[0]) == 125_501

    class Nguon:
        nguon = "mẫu"

        def gia_hien_tai(self, ma):
            return {"gia": 110_000, "ngay": "2026-12-22"}

        def lich_su(self, ma, tu, den):
            return [{"ngay": f"2026-12-{i:02}", "dong": 100_000} for i in range(3, 23)]

    now = datetime(2026, 12, 22, 10)
    data = web._tai_du_lieu_vong_doi(Nguon(), now)
    item, = data["dang_giu"]
    assert item["gia_hien_tai"] == 110_000
    assert round(item["bb_tren"]) == round(item["moc_chot"]) == 104_859
    assert "chưa có BB" not in web.web_ui.render_vong_doi(data)

    class Loi(Nguon):
        def lich_su(self, ma, tu, den):
            raise RuntimeError("mất lịch sử")

    data = web._tai_du_lieu_vong_doi(Loi(), now)
    item, = data["dang_giu"]
    assert item["bb_tren"] is None and round(item["moc_chot"]) == 125_501
    assert "mức trần +25%, chưa có BB" in web.web_ui.render_vong_doi(data)


@pytest.mark.parametrize("now", [
    datetime(2026, 12, 19, 10), datetime(2026, 12, 20, 10), datetime(2026, 12, 21, 8, 59),
])
def test_web_giu_chi_bao_phien_cuoi_khi_chua_mo_cua(now):
    params = {**OWNER_PARAMS, "che_do_tin_hieu": "bb_rsi30"}
    config.chien_luoc_config_path().write_text(json.dumps(params), encoding="utf-8")
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")

    class Nguon:
        nguon = "mẫu"

        def gia_hien_tai(self, ma):
            return {"gia": 90_000}

        def lich_su(self, ma, tu, den):
            cuoi = datetime(2026, 12, 18).date()
            return [{"ngay": (cuoi - timedelta(days=i)).isoformat(), "dong": 100_000}
                    for i in range(27, -1, -1) if (cuoi - timedelta(days=i)).weekday() < 5]

    item, = web._tai_du_lieu_vong_doi(Nguon(), now)["dang_giu"]
    assert item["gia_hien_tai"] == 90_000
    assert item["bb_tren"] == 100_000 and item["rsi"] == 100


def test_vong_doi_hien_thi_dung_tu_bang_vong_doi_va_replay(web_srv, monkeypatch):
    config.chien_luoc_config_path().write_text(json.dumps(OWNER_PARAMS), encoding="utf-8")

    # FPT: 2 phần (GV BQ = 94,500)
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 89_000, "2026-01-05")
    # VCB: 4 phần (hết mức mua thêm)
    danh_muc.ghi_giao_dich("VCB", "mua", 100, 95_000, "2026-01-02")
    danh_muc.ghi_giao_dich("VCB", "mua", 100, 85_000, "2026-01-05")
    danh_muc.ghi_giao_dich("VCB", "mua", 100, 80_000, "2026-01-08")
    danh_muc.ghi_giao_dich("VCB", "mua", 100, 76_000, "2026-01-12")

    prices = {"FPT": 94_900.0, "VCB": 74_000.0}

    class FakeP:
        nguon = "ssi-test"

        def gia_hien_tai(self, ma):
            return {"ma": ma, "gia": prices[ma], "nguon": self.nguon}

    monkeypatch.setattr(web, "get_provider", lambda: FakeP())

    st, _, body = _req(web_srv, "GET", "/vong-doi")
    assert st == 200
    assert "FPT" in body and "Mua thêm lần 1 (2/4)" in body
    assert "94,500" in body
    assert "Phần 1" in body and "Phần 2" in body
    assert "VCB" in body and "Hết mức mua thêm (4/4)" in body
    assert "Phần 4" in body

    cfg = vong_doi.doc_cau_hinh_chien_luoc()
    fpt_pct = vong_doi.tinh_lai_lo_rong_pct(94_900.0, 94_500.0, cfg)
    assert f"{fpt_pct:.2f}%" in body


def test_theo_doi_va_canh_bao(web_srv, monkeypatch):
    class FakeP:
        nguon = "test-prov"

        def gia_hien_tai(self, ma):
            if ma == "SAI99":
                raise RuntimeError("Không tìm thấy mã")
            return {"ma": ma, "gia": 55_000.0, "nguon": self.nguon}

    monkeypatch.setattr(web, "get_provider", lambda: FakeP())
    monkeypatch.setattr(danh_muc, "get_provider", lambda: FakeP())

    # Thêm mã hợp lệ
    st1, _, _ = _req(
        web_srv,
        "POST",
        "/theo-doi/them",
        body={"csrf_token": web_srv.csrf_token, "ma": "mwg", "ghi_chu": "Bán lẻ"},
    )
    assert st1 == 303
    assert "MWG" in _req(web_srv, "GET", "/theo-doi")[2]

    # Thêm mã sai bị từ chối
    st2, _, body2 = _req(
        web_srv,
        "POST",
        "/theo-doi/them",
        body={"csrf_token": web_srv.csrf_token, "ma": "SAI99"},
    )
    assert st2 == 400 and "SAI99" in body2

    # Xoá mã
    st3, _, _ = _req(
        web_srv,
        "POST",
        "/theo-doi/xoa",
        body={"csrf_token": web_srv.csrf_token, "ma": "MWG"},
    )
    assert st3 == 303
    assert danh_muc.xem_theo_doi()["so_ma"] == 0

    # Cảnh báo giá: thêm, xem, xoá
    st4, _, _ = _req(
        web_srv,
        "POST",
        "/canh-bao/them",
        body={"csrf_token": web_srv.csrf_token, "ma": "hpg", "huong": "duoi", "gia": "24000"},
    )
    assert st4 == 303
    cbs = danh_muc.xem_canh_bao()["canh_bao"]
    assert len(cbs) == 1 and cbs[0]["ma"] == "HPG"
    assert "24,000" in _req(web_srv, "GET", "/canh-bao")[2]

    st5, _, _ = _req(
        web_srv,
        "POST",
        "/canh-bao/xoa",
        body={"csrf_token": web_srv.csrf_token, "id": str(cbs[0]["id"])},
    )
    assert st5 == 303
    assert danh_muc.xem_canh_bao()["canh_bao"] == []


def test_chien_luoc_mac_dinh_tat_luu_va_giu_quy_tac_khac(web_srv):
    # Mặc định Đang TẮT và không tự tạo file
    st, _, body = _req(web_srv, "GET", "/chien-luoc")
    assert st == 200
    assert "Đang TẮT" in body
    assert not config.chien_luoc_config_path().exists()

    # Sẵn một quy tắc khác trong quy_tac.json
    config.quy_tac_config_path().write_text(
        json.dumps({"quy_tac_bat": ["quy_tac_khac"]}),
        encoding="utf-8",
    )

    # Bật khi chưa có chien_luoc.json -> cảnh báo rõ
    st_on, hdrs_on, _ = _req(
        web_srv,
        "POST",
        "/chien-luoc/bat-tat",
        body={"csrf_token": web_srv.csrf_token, "bat": "1"},
    )
    assert st_on == 303
    _, _, body_warn = _req(web_srv, "GET", hdrs_on["location"])
    assert "Đang BẬT" in body_warn
    assert "CẢNH BÁO" in body_warn
    assert "quy_tac_khac" in quy_tac.doc_cau_hinh_quy_tac()

    # Lưu cấu hình thiếu tham số -> 400
    st_bad, _, _ = _req(
        web_srv,
        "POST",
        "/chien-luoc/luu",
        body={"csrf_token": web_srv.csrf_token, "muc_chot_loi_pct": "10"},
    )
    assert st_bad == 400

    # Lưu cấu hình hợp lệ (mặc định mới bb_rsi30, có thể đổi sang bb_add15)
    st_ok, _, _ = _req(
        web_srv,
        "POST",
        "/chien-luoc/luu",
        body={
            "csrf_token": web_srv.csrf_token,
            "che_do_tin_hieu": "bb_add15",
            "muc_chot_loi_pct": "10",
            "muc_mua_them_pct": "15",
            "dung_sai_hoa_von_pct": "0",
            "so_lan_mua_them_toi_da": "2",
            "so_luong_moi_phan": "100",
            "kieu_gia_von_sau_ban": "binh_quan",
            "phi_mua": "0.0015",
            "phi_ban": "0.0015",
            "thue_ban": "0.001",
            "da_xac_nhan": "1",
        },
    )
    assert st_ok == 303
    cfg = vong_doi.doc_cau_hinh_chien_luoc()
    assert cfg is not None and cfg.so_luong_moi_phan == 100
    assert cfg.che_do_tin_hieu == "bb_add15"
    assert cfg.muc_mua_them_pct == 15.0
    assert cfg.so_lan_mua_them_toi_da == 2

    # Tắt quy tắc vòng đời nhưng giữ nguyên quy_tac_khac
    st_off, _, _ = _req(
        web_srv,
        "POST",
        "/chien-luoc/bat-tat",
        body={"csrf_token": web_srv.csrf_token, "bat": "0"},
    )
    assert st_off == 303
    assert quy_tac.doc_cau_hinh_quy_tac() == ["quy_tac_khac"]


def test_thong_bao_nhat_ky_khong_lo_bi_mat_va_nguon_du_lieu(web_srv, monkeypatch):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    monkeypatch.setattr(notify, "_gui_discord_mot", lambda tin, url: True)

    t0 = datetime.now() - timedelta(minutes=5)
    notify.gui(
        "FPT chạm 105,000",
        f"Nội dung bí mật 345 cổ phiếu\nTổng vốn 34,500,000\nGiá 105,000 <script>alert(1)</script> {FAKE_WEBHOOK}",
        gap=False,
        now=t0,
    )

    # Nhật ký lưu phần an toàn, giao diện phải escape HTML.
    raw_log = config.notify_log_path().read_text(encoding="utf-8")
    assert "FPT chạm 105,000" in raw_log
    assert "Nội dung bí mật" not in raw_log
    assert "345 cổ phiếu" not in raw_log
    assert "34,500,000" not in raw_log and "Giá 105,000" in raw_log
    assert "<script>" not in raw_log
    assert "SUPER_SECRET_TOKEN" not in raw_log
    assert FAKE_WEBHOOK not in raw_log

    st_tb, _, body_tb = _req(web_srv, "GET", "/thong-bao")
    assert st_tb == 200
    assert "FPT chạm 105,000" in body_tb
    assert "Giá 105,000 &lt;script&gt;alert(1)&lt;/script&gt;" in body_tb
    assert "<script>" not in body_tb and "345 cổ phiếu" not in body_tb and "34,500,000" not in body_tb
    assert "1 / 6" in body_tb
    assert "Discord: Đã cấu hình" in body_tb
    assert "SUPER_SECRET_TOKEN" not in body_tb
    assert FAKE_WEBHOOK not in body_tb
    assert "Z Stock theo doi gia" in body_tb
    assert "Thành công (0)" in body_tb
    assert "không xác định" in body_tb

    # Kiểm tra trang Nguồn dữ liệu đọc đúng theo_doi_state.json
    theo_doi.state_path().write_text(
        json.dumps(
            {
                "loi_lien_tiep": 2,
                "da_bao_mat_nguon": False,
                "lan_lay_gia_gan_nhat": "2026-12-22 10:15:00",
                "lan_chay_gan_nhat": "2026-12-22 10:25:00",
                "nguon_gan_nhat": "vndirect (du phong)",
                "dung_du_phong": True,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    st_nd, _, body_nd = _req(web_srv, "GET", "/nguon-du-lieu")
    assert st_nd == 200
    assert "vndirect (du phong)" in body_nd
    assert "Đang dùng dự phòng" in body_nd
    assert "2026-12-22 10:15:00" in body_nd
    assert "2 / 3 lượt" in body_nd
    assert "Chưa báo mất nguồn" in body_nd
    assert "SUPER_SECRET_TOKEN" not in body_nd


def test_theo_doi_help_khong_loi_cp1252():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "cp1252"
    proc = subprocess.run(
        [sys.executable, "-m", "zstock.theo_doi", "--help"],
        capture_output=True,
        env=env,
        timeout=10,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")


def _dat_co_chong_lap(ma: str, loai: str = "vong_doi:mua_them") -> None:
    with db.connect() as conn:
        quy_tac.ghi_trang_thai_tin_hieu(conn, ma, loai, True, datetime(2026, 12, 22, 10, 0))


def _lay_backups() -> list:
    bdir = config.backup_dir()
    return sorted(bdir.glob("*.db"))


def test_sua_giao_dich_hop_le_sao_luu_va_tinh_lai_vong_doi(web_srv, monkeypatch):
    config.chien_luoc_config_path().write_text(json.dumps(OWNER_PARAMS), encoding="utf-8")
    g1 = danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    danh_muc.ghi_giao_dich("FPT", "mua", 100, 90_000, "2026-01-05")
    _dat_co_chong_lap("FPT", vong_doi.LOAI_MUA_THEM)

    gui_calls = []
    monkeypatch.setattr(notify, "gui", lambda *a, **kw: gui_calls.append((a, kw)))

    # Trang GET danh sách có nút Sửa / Xoá; GET trang sửa hoạt động
    st_list, _, body_list = _req(web_srv, "GET", "/giao-dich")
    assert st_list == 200
    assert f'/giao-dich/sua?id={g1["id"]}' in body_list
    assert f'/giao-dich/xoa?id={g1["id"]}' in body_list
    st_form, _, body_form = _req(web_srv, "GET", f'/giao-dich/sua?id={g1["id"]}')
    assert st_form == 200 and f"Sửa giao dịch #{g1['id']}" in body_form

    # Sửa giá lệnh mua 1 từ 100,000 -> 110,000 (GV BQ đổi từ 95,000 -> 100,000)
    st, hdrs, _ = _req(
        web_srv,
        "POST",
        "/giao-dich/sua",
        body={
            "csrf_token": web_srv.csrf_token,
            "id": str(g1["id"]),
            "mua_ban": "mua",
            "ma": "FPT",
            "so_luong": "100",
            "gia": "110000",
            "ngay": "2026-01-02",
        },
        headers={"Origin": f"http://127.0.0.1:{web_srv.bound_port}"},
    )
    assert st == 303 and hdrs["location"].startswith("/giao-dich?ok=")

    # Kiểm tra DB, vong_doi, cờ chống lặp, không gửi thông báo
    with db.connect() as conn:
        gd_after = dict(conn.execute("SELECT * FROM giao_dich WHERE id = ?", (g1["id"],)).fetchone())
        assert gd_after["gia"] == pytest.approx(110_000.0)
        vd = dict(conn.execute("SELECT * FROM vong_doi WHERE ma = 'FPT'").fetchone())
        assert vd["gv_bq"] == pytest.approx(100_000.0)
        assert vd["so_phan"] == 2
        assert conn.execute("SELECT COUNT(*) FROM trang_thai_quy_tac WHERE ma = 'FPT'").fetchone()[0] == 0

    assert gui_calls == []
    assert not config.notify_log_path().exists()
    assert not config.discord_outbox_path().exists()

    # Bản sao lưu chứa đúng giá TRƯỚC khi sửa (100,000)
    backups = _lay_backups()
    assert len(backups) == 1
    with db.connect(backups[0]) as bconn:
        gd_old = dict(bconn.execute("SELECT * FROM giao_dich WHERE id = ?", (g1["id"],)).fetchone())
        assert gd_old["gia"] == pytest.approx(100_000.0)


def test_doi_ma_giao_dich_cap_nhat_vong_doi_va_xoa_co_ca_hai_ma(web_srv):
    config.chien_luoc_config_path().write_text(json.dumps(OWNER_PARAMS), encoding="utf-8")
    g1 = danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    danh_muc.ghi_giao_dich("HPG", "mua", 100, 25_000, "2026-01-03")
    _dat_co_chong_lap("FPT", vong_doi.LOAI_MUA_THEM)
    _dat_co_chong_lap("HPG", vong_doi.LOAI_CHOT_HET)

    # Đổi mã FPT -> HPG
    st, _, _ = _req(
        web_srv,
        "POST",
        "/giao-dich/sua",
        body={
            "csrf_token": web_srv.csrf_token,
            "id": str(g1["id"]),
            "mua_ban": "mua",
            "ma": "hpg",
            "so_luong": "100",
            "gia": "35000",
            "ngay": "2026-01-02",
        },
    )
    assert st == 303

    with db.connect() as conn:
        assert conn.execute("SELECT * FROM vong_doi WHERE ma = 'FPT'").fetchone() is None
        vd_hpg = dict(conn.execute("SELECT * FROM vong_doi WHERE ma = 'HPG'").fetchone())
        assert vd_hpg["so_luong"] == 200
        assert vd_hpg["so_phan"] == 2
        assert vd_hpg["gv_bq"] == pytest.approx(30_000.0)
        assert conn.execute("SELECT COUNT(*) FROM trang_thai_quy_tac WHERE ma IN ('FPT', 'HPG')").fetchone()[0] == 0

    assert len(_lay_backups()) == 1


def test_xoa_giao_dich_can_xac_nhan_va_tinh_lai_vong_doi(web_srv, monkeypatch):
    config.chien_luoc_config_path().write_text(json.dumps(OWNER_PARAMS), encoding="utf-8")
    g1 = danh_muc.ghi_giao_dich("VCB", "mua", 100, 90_000, "2026-01-02")
    _dat_co_chong_lap("VCB", vong_doi.LOAI_CHOT_HET)

    gui_calls = []
    monkeypatch.setattr(notify, "gui", lambda *a, **kw: gui_calls.append((a, kw)))

    # GET trang xác nhận: hiện rõ mã, loại, số lượng, giá, ngày và KHÔNG xoá
    st_cf, _, body_cf = _req(web_srv, "GET", f'/giao-dich/xoa?id={g1["id"]}')
    assert st_cf == 200
    assert "VCB" in body_cf
    assert "MUA" in body_cf
    assert "100" in body_cf
    assert "90,000" in body_cf
    assert "2026-01-02" in body_cf
    assert db.lay_giao_dich(g1["id"]) is not None

    # POST xác nhận xoá -> xoá sạch, dọn vong_doi & cờ chống lặp, có backup
    st_del, hdrs_del, _ = _req(
        web_srv,
        "POST",
        "/giao-dich/xoa",
        body={"csrf_token": web_srv.csrf_token, "id": str(g1["id"])},
    )
    assert st_del == 303 and hdrs_del["location"].startswith("/giao-dich?ok=")
    assert db.lay_giao_dich(g1["id"]) is None
    with db.connect() as conn:
        assert conn.execute("SELECT * FROM vong_doi WHERE ma = 'VCB'").fetchone() is None
        assert conn.execute("SELECT COUNT(*) FROM trang_thai_quy_tac WHERE ma = 'VCB'").fetchone()[0] == 0
    assert gui_calls == []
    backups = _lay_backups()
    assert len(backups) == 1
    with db.connect(backups[0]) as bconn:
        assert bconn.execute("SELECT COUNT(*) FROM giao_dich").fetchone()[0] == 1


def test_xoa_hoac_sua_gay_ban_qua_bi_tu_choi_va_giu_nguyen_db(web_srv):
    config.chien_luoc_config_path().write_text(json.dumps(OWNER_PARAMS), encoding="utf-8")
    g_mua = danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    g_ban = danh_muc.ghi_giao_dich("FPT", "ban", 100, 110_000, "2026-01-10")
    _dat_co_chong_lap("FPT", vong_doi.LOAI_CHOT_HET)

    # 1. Xoá lệnh mua -> lệnh bán sau thành bán quá -> 400 + nêu giao dịch xung đột + không backup thừa
    st_del, _, body_del = _req(
        web_srv,
        "POST",
        "/giao-dich/xoa",
        body={"csrf_token": web_srv.csrf_token, "id": str(g_mua["id"])},
    )
    assert st_del == 400
    assert f"#{g_ban['id']}" in body_del
    assert "chỉ đang giữ 0" in body_del
    assert _lay_backups() == []

    # 2. Sửa giảm số lượng lệnh mua (100 -> 50) -> 400
    st_edit_sl, _, body_edit_sl = _req(
        web_srv,
        "POST",
        "/giao-dich/sua",
        body={
            "csrf_token": web_srv.csrf_token,
            "id": str(g_mua["id"]),
            "mua_ban": "mua",
            "ma": "FPT",
            "so_luong": "50",
            "gia": "100000",
            "ngay": "2026-01-02",
        },
    )
    assert st_edit_sl == 400
    assert f"#{g_ban['id']}" in body_edit_sl

    # 3. Đổi ngày lệnh mua sau ngày bán -> 400
    st_edit_d, _, body_edit_d = _req(
        web_srv,
        "POST",
        "/giao-dich/sua",
        body={
            "csrf_token": web_srv.csrf_token,
            "id": str(g_mua["id"]),
            "mua_ban": "mua",
            "ma": "FPT",
            "so_luong": "100",
            "gia": "100000",
            "ngay": "2026-01-15",
        },
    )
    assert st_edit_d == 400
    assert f"#{g_ban['id']}" in body_edit_d

    # DB, vong_doi và cờ chống lặp giữ nguyên vẹn
    assert db.lay_giao_dich(g_mua["id"])["so_luong"] == 100
    assert db.lay_giao_dich(g_mua["id"])["ngay"] == "2026-01-02"
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM giao_dich").fetchone()[0] == 2
        assert quy_tac.doc_trang_thai_tin_hieu(conn, "FPT", vong_doi.LOAI_CHOT_HET) is True
    assert _lay_backups() == []


def test_gioi_han_so_ban_sao_luu():
    g1 = danh_muc.ghi_giao_dich("FPT", "mua", 100, 100_000, "2026-01-02")
    for i in range(5):
        db.sua_giao_dich(g1["id"], "FPT", "mua", 100, 100_000 + i * 1000, "2026-01-02", giu_sao_luu=3)
    backups = _lay_backups()
    assert len(backups) == 3


def test_nhac_tin_chua_gui_trong_24_gio_va_het_nhac_khi_gui_lai(web_srv, monkeypatch):
    now = datetime.now()
    nhac = "cảnh báo chưa gửi"
    notify.gui("Tin cũ", "Giá hôm qua", now=now - timedelta(hours=25))
    assert nhac not in _req(web_srv, "GET", "/")[2]
    notify.gui("FPT <b>", "Giá mới & ngưỡng", now=now - timedelta(minutes=5))
    home = _req(web_srv, "GET", "/")[2]
    assert re.search(r'1 cảnh báo chưa gửi.*?href="/thong-bao"', home)
    log = _req(web_srv, "GET", "/thong-bao")[2]
    assert "chưa gửi (chưa cấu hình Discord)" in log
    assert "FPT &lt;b&gt;" in log and "Giá mới &amp; ngưỡng" in log
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    monkeypatch.setattr(notify, "_gui_discord_mot", lambda tin, url: True)
    assert notify.gui_lai(now) == 1
    assert nhac not in _req(web_srv, "GET", "/")[2]
    log = _req(web_srv, "GET", "/thong-bao")[2]
    assert "quá hạn, không gửi" in log and "Gửi lại" in log


def test_thong_bao_cu_thieu_noi_dung_va_dong_hong(web_srv):
    dong_cu = {"tieu_de": f"FPT <i> {FAKE_WEBHOOK}", "discord": True, "zdesk": False}
    config.notify_log_path().write_text(json.dumps(dong_cu) + '\nnull\n{"tieu_de":1}\n{', encoding="utf-8")
    config.rate_limit_path().write_text('{"discord": null}', encoding="utf-8")
    st, _, body = _req(web_srv, "GET", "/thong-bao")
    assert st == 200 and "FPT &lt;i&gt;" in body and "đã gửi" in body and "0 / 6" in body
    assert "SUPER_SECRET_TOKEN" not in body and "zdesk" not in body.lower()
