"""Kiểm thử gửi cảnh báo Discord webhook và tách biệt hai kênh (Z Desk + Discord)."""
from __future__ import annotations

import io
import json
import logging
import urllib.error
import urllib.request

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


def test_khong_co_url_thi_bo_qua_am_tham(monkeypatch):
    called = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: called.append(a))

    res = notify.gui("FPT chạm 100,000", "FPT lên tới 100,000 (ngưỡng 100,000).")
    assert res == {"zdesk": False, "discord": None}
    assert called == []
    assert not config.discord_outbox_path().exists()
    assert config.outbox_path().exists()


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

    assert res == {"zdesk": False, "discord": True}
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


def test_hai_kenh_doc_lap_kenh_nay_loi_khong_chan_kenh_kia(monkeypatch):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)

    # Z Desk ném lỗi -> Discord vẫn gửi thành công
    def zdesk_boom(tin):
        raise RuntimeError("zdesk lỗi")

    monkeypatch.setattr(notify, "_goi", zdesk_boom)
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None: _FakeResponse(204))
    r1 = notify.gui("FPT chạm 100,000", "FPT lên tới 100,000.")
    assert r1 == {"zdesk": False, "discord": True}

    # Discord ném lỗi -> Z Desk vẫn gửi thành công
    def discord_boom(req, timeout=None):
        raise RuntimeError(f"boom {FAKE_WEBHOOK}")

    monkeypatch.setattr(notify, "_goi", lambda tin: True)
    monkeypatch.setattr(urllib.request, "urlopen", discord_boom)
    r2 = notify.gui("HPG chạm 25,000", "HPG xuống tới 25,000.")
    assert r2 == {"zdesk": True, "discord": False}


def test_gui_lai_doc_lap_hai_outbox(monkeypatch):
    monkeypatch.setenv("ZSTOCK_DISCORD_WEBHOOK", FAKE_WEBHOOK)
    config.outbox_path().write_text(
        json.dumps({"tieu_de": "A", "noi_dung": "B", "gap": False}) + "\n",
        encoding="utf-8",
    )
    config.discord_outbox_path().write_text(
        json.dumps({"tieu_de": "C", "noi_dung": "D", "gap": False}) + "\n",
        encoding="utf-8",
    )

    def zdesk_fail(tin):
        raise RuntimeError("zdesk down")

    monkeypatch.setattr(notify, "_goi", zdesk_fail)
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None: _FakeResponse(204))

    assert notify.gui_lai() == 1
    assert config.outbox_path().exists()
    assert not config.discord_outbox_path().exists()


def test_cli_thu_discord_chua_cau_hinh(capsys):
    rc = notify.main(["--thu-discord"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "ZSTOCK_DISCORD_WEBHOOK" in out
