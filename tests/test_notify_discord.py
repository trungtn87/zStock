"""Kiểm thử cảnh báo Discord, hàng chờ và nhật ký cục bộ."""
from __future__ import annotations

import io
import json
import logging
import urllib.error
import urllib.request
from datetime import datetime, timedelta

import pytest

from zstock import config, notify

FAKE_WEBHOOK = "https://discord.example.invalid/api/webhooks/000000000000000000/FAKE_TOKEN_DO_NOT_USE_123456"


class _FakeResponse:
    def __init__(self, status: int = 204):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _http_429(retry_after: float = 0.5) -> urllib.error.HTTPError:
    body = json.dumps({"retry_after": retry_after}).encode("utf-8")
    return urllib.error.HTTPError(
        url=FAKE_WEBHOOK,
        code=429,
        msg="Too Many Requests",
        hdrs={},
        fp=io.BytesIO(body),
    )


def _doc_discord_outbox() -> list[dict]:
    p = config.discord_outbox_path()
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_khong_co_url_van_ghi_nhat_ky_va_cho_gui(monkeypatch):
    called = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: called.append(a))

    res = notify.gui("FPT chạm 100,000", "FPT lên tới 100,000 (ngưỡng 100,000).")
    assert res == {"discord": None}
    assert called == []
    tin, = _doc_discord_outbox()
    assert tin["noi_dung"] == "FPT lên tới 100,000 (ngưỡng 100,000)."
    dong, = notify.doc_nhat_ky()
    assert dong["discord"] is None and dong["noi_dung"] == tin["noi_dung"]
    assert dong["trang_thai"] == "chưa gửi (chưa cấu hình Discord)"
    assert notify.thong_ke_tran_gio()["discord"]["cho_gui_lai"] == 1


def test_gui_discord_thanh_cong_va_dinh_dang(monkeypatch):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        captured["timeout"] = timeout
        captured["ua"] = req.get_header("User-agent")
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return _FakeResponse(204)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    res = notify.gui("FPT chạm 100,000", "FPT lên tới 101,000 (ngưỡng 100,000).", gap=False)

    assert res == {"discord": True}
    assert captured["url"] == FAKE_WEBHOOK
    assert captured["method"] == "POST"
    assert captured["timeout"] == 10.0
    assert "ZStock/" in (captured["ua"] or "")
    payload = captured["payload"]
    assert payload["allowed_mentions"] == {"parse": []}
    content = payload["content"]
    assert content.startswith("**FPT chạm 100,000**\n")
    assert "FPT lên tới 101,000 (ngưỡng 100,000)." in content
    assert content.endswith(notify.DISCLAIMER)
    assert not config.discord_outbox_path().exists()


def test_gui_discord_gap_co_tien_to_canh_bao(monkeypatch):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return _FakeResponse(204)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    res = notify.gui("Z Stock mất nguồn giá", "Lỗi 3 lượt liên tiếp.", gap=True)

    assert res["discord"] is True
    content = captured["payload"]["content"]
    assert "⚠️ **[CẢNH BÁO] Z Stock mất nguồn giá**" in content
    assert content.endswith(notify.DISCLAIMER)


def test_gui_discord_429_roi_thanh_cong(monkeypatch):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    attempts = {"n": 0}
    slept = []

    def fake_urlopen(req, timeout=None):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise _http_429(retry_after=0.25)
        return _FakeResponse(204)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(notify.time, "sleep", lambda s: slept.append(s))

    res = notify.gui("HPG chạm 25,000", "HPG xuống tới 24,900.")
    assert res["discord"] is True
    assert attempts["n"] == 2
    assert slept == [0.25]
    assert not config.discord_outbox_path().exists()


def test_gui_discord_429_het_luot_thu_vao_outbox(monkeypatch):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    attempts = {"n": 0}
    slept = []

    def fake_urlopen(req, timeout=None):
        attempts["n"] += 1
        raise _http_429(retry_after=0.1)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(notify.time, "sleep", lambda s: slept.append(s))

    res = notify.gui("VCB chạm 90,000", "VCB lên tới 90,500.")
    assert res["discord"] is False
    assert attempts["n"] == 3  # 1 lần đầu + 2 lần thử lại
    assert len(slept) == 2
    assert len(_doc_discord_outbox()) == 1


def test_loi_mang_vao_outbox_va_gui_lai_khong_lap(monkeypatch, caplog):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)

    def fail_urlopen(req, timeout=None):
        raise urllib.error.URLError(f"cannot connect to {FAKE_WEBHOOK}")

    monkeypatch.setattr(urllib.request, "urlopen", fail_urlopen)
    with caplog.at_level(logging.WARNING):
        res = notify.gui("VNM chạm 70,000", "VNM xuống tới 69,500.")

    assert res["discord"] is False
    assert len(_doc_discord_outbox()) == 1
    assert FAKE_WEBHOOK not in caplog.text
    assert "FAKE_TOKEN_DO_NOT_USE" not in caplog.text

    # Khi không có URL, gui_lai không xóa outbox
    monkeypatch.delenv("ZSTOCK_DISCORD_WEBHOOK", raising=False)
    assert notify.gui_lai() == 0
    assert len(_doc_discord_outbox()) == 1

    # Khi có URL và mạng ổn, gui_lai gửi đúng 1 lần và xóa outbox
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    sent = []

    def ok_urlopen(req, timeout=None):
        sent.append(json.loads(req.data.decode("utf-8")))
        return _FakeResponse(204)

    monkeypatch.setattr(urllib.request, "urlopen", ok_urlopen)
    assert notify.gui_lai() == 1
    assert len(sent) == 1
    assert not config.discord_outbox_path().exists()
    # Gọi lại lần nữa không gửi lặp
    assert notify.gui_lai() == 0
    assert len(sent) == 1


def test_noi_dung_dai_bi_cat_va_khong_mention(monkeypatch):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return _FakeResponse(204)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    long_body = "@everyone @here " + ("A" * 3000)
    res = notify.gui("Tiêu đề @everyone", long_body, gap=True)

    assert res["discord"] is True
    payload = captured["payload"]
    content = payload["content"]
    assert payload["allowed_mentions"] == {"parse": []}
    assert len(content) <= 2000
    assert "@everyone" not in content
    assert "@here" not in content
    assert content.endswith(notify.DISCLAIMER)


def test_doc_url_tu_discord_json_va_uu_tien_env(monkeypatch):
    cfg = config.discord_config_path()
    file_url = "https://discord.example.invalid/api/webhooks/111111111111111111/FILE_TOKEN_123456"
    cfg.write_text(json.dumps({"webhook_url": file_url}), encoding="utf-8")

    assert notify._doc_discord_webhook() == file_url

    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    assert notify._doc_discord_webhook() == FAKE_WEBHOOK


def test_loi_bat_ngo_van_xep_hang_va_ghi_nhat_ky(monkeypatch):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)

    def discord_boom(req, timeout=None):
        raise RuntimeError(f"boom {FAKE_WEBHOOK}")

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None: _FakeResponse(204))
    assert notify.gui("FPT chạm 100,000", "FPT lên tới 100,000.") == {"discord": True}
    monkeypatch.setattr(urllib.request, "urlopen", discord_boom)
    assert notify.gui("HPG chạm 25,000", "HPG xuống tới 25,000.") == {"discord": False}
    assert len(_doc_discord_outbox()) == 1
    assert [d["discord"] for d in notify.doc_nhat_ky()] == [False, True]


def test_gui_muon_giu_gio_phat_sinh_ke_ca_khi_thu_lai_loi(monkeypatch):
    t0 = datetime(2026, 12, 21, 9, 15, 23)
    assert notify.gui("FPT", "Giá 105,000", gap=True, now=t0) == {"discord": None}
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    sent = []

    def fake_urlopen(req, timeout=None):
        sent.append(json.loads(req.data)["content"])
        return _FakeResponse(500 if len(sent) == 1 else 204)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert notify.gui_lai(t0 + timedelta(hours=2)) == 0
    assert notify.gui_lai(t0 + timedelta(hours=24)) == 1
    assert len(sent) == 2 and sent[0] == sent[1]
    assert "2026-12-21 09:15:23" in sent[1] and "Giá 105,000" in sent[1]
    assert "[CẢNH BÁO]" in sent[1] and sent[1].endswith(notify.DISCLAIMER)
    assert notify.doc_nhat_ky()[0]["loai"] == "gui_lai"
    assert not config.discord_outbox_path().exists()


@pytest.mark.parametrize("co_url", [True, False])
def test_qua_24_gio_bo_va_ghi_nhat_ky_ke_ca_khi_chua_cau_hinh(monkeypatch, co_url):
    t0 = datetime(2026, 12, 21, 9)
    notify.gui("Giá cũ", "HPG 25,000", now=t0)
    if co_url:
        monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: pytest.fail("Gửi giá đã cũ"))
    now = t0 + timedelta(days=1, seconds=1)
    assert notify.gui_lai(now) == 0
    assert _doc_discord_outbox() == []
    assert notify.gui_lai(now) == 0
    het_han, ban_dau = notify.doc_nhat_ky()
    assert het_han["trang_thai"] == "quá hạn, không gửi" and het_han["noi_dung"] == "HPG 25,000"
    assert ban_dau["discord"] is None


def test_gui_lai_bo_qua_file_cu_va_dong_hong(monkeypatch, tmp_path):
    t0 = datetime(2026, 12, 21, 9)
    cu = tmp_path / "notify_outbox.jsonl"
    cu.write_bytes(b'{"tieu_de":"A","noi_dung":"B"}\n')
    config.notify_log_path().write_bytes(
        b'{"tieu_de":"Tin cu","zdesk":true,"discord":null}\n[]\n{\n\xff\n{"dang_do":'
    )
    config.rate_limit_path().write_text(json.dumps({
        "zdesk": [t0.timestamp()] * 6, "discord": [t0.timestamp(), None, "loi"],
    }))
    config.discord_outbox_path().write_bytes(
        b'{"tieu_de":"\\ud800","noi_dung":"loi"}\n'
        b'{\nnull\n\xff\n{"tieu_de":"C","noi_dung":"D","gap":false}\n'
        b'{"tieu_de":"E","noi_dung":"F","phat_sinh":"?"}\n{"dang_do":'
    )
    notify.gui("HPG", "Tin mới", now=t0)
    assert notify.thong_ke_tran_gio(t0)["discord"]["da_gui"] == 1
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    sent = []

    def fake_urlopen(req, timeout=None):
        sent.append(json.loads(req.data)["content"])
        return _FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert notify.gui_lai(t0) == 1
    assert len(sent) == 1 and "Tin mới" in sent[0]
    assert _doc_discord_outbox() == []
    assert config.discord_outbox_path().exists()  # giữ file cũ, đã loại tin quá hạn
    assert cu.read_bytes() == b'{"tieu_de":"A","noi_dung":"B"}\n'
    assert notify.thong_ke_tran_gio(t0)["discord"]["da_gui"] == 2
    ds = notify.doc_nhat_ky()
    assert ds[-1]["tieu_de"] == "Tin cu"
    assert any(d["tieu_de"] == "HPG" and d["discord"] is None for d in ds)
    assert {d["tieu_de"] for d in ds if d.get("trang_thai") == "quá hạn, không gửi"} == {"C", "E"}


def test_khong_lo_so_luong_tong_von_va_webhook_khi_chua_cau_hinh():
    notify.gui(f"FPT {FAKE_WEBHOOK}", f"345 cp, tổng vốn 34,500,000\n{FAKE_WEBHOOK}\nGiá 105,000", now=123000)
    for path in (config.notify_log_path(), config.discord_outbox_path()):
        raw = path.read_text(encoding="utf-8")
        assert "345" not in raw and "34,500,000" not in raw
        assert "FAKE_TOKEN" not in raw and "https://" not in raw
        assert "Giá 105,000" in raw


def test_loi_trong_luc_gui_khong_lam_mat_canh_bao(monkeypatch, caplog):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)

    def loi(tin, url):
        raise RuntimeError(url)

    monkeypatch.setattr(notify, "_gui_discord_mot", loi)
    assert notify.gui("FPT", "Giá 100,000") == {"discord": False}
    assert notify.gui_lai() == 0
    assert len(_doc_discord_outbox()) == 1 and notify.doc_nhat_ky()[0]["discord"] is False
    assert FAKE_WEBHOOK not in caplog.text


def test_webhook_sai_dinh_dang_khong_mat_tin(monkeypatch, caplog):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", "URL_KHONG_HOP_LE")
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: pytest.fail("URL sai"))
    assert notify.gui("HPG", "Giá 25,000") == {"discord": False}
    assert notify.gui_lai() == 0
    assert len(_doc_discord_outbox()) == 1
    assert notify.doc_nhat_ky()[0]["discord"] is False
    assert "URL_KHONG_HOP_LE" not in caplog.text


def test_tieu_de_dai_van_con_gio_phat_sinh_va_mien_tru(monkeypatch):
    now = datetime(2026, 12, 21, 9)
    notify.gui("FPT " * 600, "Giá 100,000", now=now)
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    sent = []

    def fake_urlopen(req, timeout=None):
        sent.append(json.loads(req.data)["content"])
        return _FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert notify.gui_lai(now + timedelta(minutes=10)) == 1
    msg, = sent
    assert "2026-12-21 09:00:00" in msg and msg.endswith(notify.DISCLAIMER)
    assert len(msg) <= 2000


def test_cli_thu_discord_chua_cau_hinh(capsys):
    rc = notify.main(["--thu-discord"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "ZSTOCK_DISCORD_WEBHOOK" in out
