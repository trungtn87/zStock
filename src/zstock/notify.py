"""Gửi tin cảnh báo qua hai kênh độc lập: `zdesk notify` và Discord webhook.

- Kênh `zdesk notify` (Phần A, repo ai-petserve): chưa có lệnh thì xếp vào `notify_outbox.jsonl`.
- Kênh Discord webhook (HTTP POST JSON, chỉ dùng `urllib`): đọc URL bí mật từ biến môi trường
  `ZSTOCK_DISCORD_WEBHOOK` hoặc file `discord.json` trong `data_dir()`. Không có URL thì tắt âm thầm.
  Gửi lỗi thì xếp vào `discord_outbox.jsonl` để thử lại lượt sau.
- Hai kênh tách biệt hoàn toàn: kênh này lỗi không chặn kênh kia.
- Tuyệt đối không để số tài khoản, mật khẩu, OTP, thông tin cá nhân hoặc URL webhook trong tin/log.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any

from .config import (
    discord_config_path,
    discord_outbox_path,
    notify_log_path,
    outbox_path,
    rate_limit_path,
)

log = logging.getLogger(__name__)

NGUON = "z-stock"
USER_AGENT = "ZStock/0.1 (personal-research; +https://github.com/trungtn87/zStock)"
DISCLAIMER = "Tín hiệu theo quy tắc, không phải khuyến nghị đầu tư."

MAX_TIN_MOI_GIO = 6
CUA_SO_GIOI_HAN_GIAY = 3600.0

DISCORD_MAX_LEN = 2000
DISCORD_TIMEOUT = 10.0
DISCORD_MAX_RETRIES = 2
DISCORD_MAX_RETRY_AFTER = 60.0


def _chuan_hoa_ts(now: float | datetime | None) -> float:
    if now is None:
        return time.time()
    if isinstance(now, datetime):
        return now.timestamp()
    return float(now)


def _doc_rate_limit(ts_now: float) -> dict[str, list[float]]:
    p = rate_limit_path()
    data: dict[str, list[float]] = {"zdesk": [], "discord": []}
    if not p.exists():
        return data
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            cutoff = ts_now - CUA_SO_GIOI_HAN_GIAY
            for k in ("zdesk", "discord"):
                vals = raw.get(k, [])
                if isinstance(vals, list):
                    data[k] = [float(v) for v in vals if isinstance(v, (int, float)) and float(v) > cutoff]
    except (OSError, ValueError, TypeError):
        return {"zdesk": [], "discord": []}
    return data


def _ghi_rate_limit(data: dict[str, list[float]]) -> None:
    try:
        p = rate_limit_path()
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        log.warning("Không ghi được file giới hạn tốc độ gửi tin.")


def _con_suat_gui(kenh: str, ts_now: float) -> bool:
    data = _doc_rate_limit(ts_now)
    return len(data.get(kenh, [])) < MAX_TIN_MOI_GIO


def _ghi_nhan_gui(kenh: str, ts_now: float) -> None:
    data = _doc_rate_limit(ts_now)
    data.setdefault(kenh, []).append(ts_now)
    _ghi_rate_limit(data)


def cat(s: str, n: int) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _an_bi_mat(text: str, url: str | None) -> str:
    """Ẩn URL webhook (và token nếu có) khỏi chuỗi log/lỗi."""
    if not text or not url:
        return text
    out = text.replace(url, "[DISCORD_WEBHOOK_REDACTED]")
    parts = [p for p in url.split("/") if len(p) >= 20]
    for p in parts:
        out = out.replace(p, "[REDACTED]")
    return out


def _doc_discord_webhook() -> str | None:
    """Đọc URL Discord webhook từ env `ZSTOCK_DISCORD_WEBHOOK` hoặc `discord.json` trong `data_dir()`."""
    env_url = os.environ.get("ZSTOCK_DISCORD_WEBHOOK", "").strip()
    if env_url:
        return env_url
    p = discord_config_path()
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            url = data.get("webhook_url", "")
            if isinstance(url, str) and url.strip():
                return url.strip()
    except (OSError, ValueError, TypeError):
        log.warning("Không đọc được file cấu hình Discord (discord.json).")
    return None


def _trung_hoa_mention(text: str) -> str:
    """Tránh kích hoạt @everyone/@here ngoài ý muốn (bổ sung cho allowed_mentions)."""
    return (
        text.replace("@everyone", "@\u200beveryone")
        .replace("@here", "@\u200bhere")
    )


def _dinh_dang_discord(tin: dict[str, Any]) -> str:
    """Định dạng tin Discord: tiêu đề in đậm, nội dung, dòng miễn trừ; <= 2000 ký tự."""
    tieu_de = _trung_hoa_mention(str(tin.get("tieu_de", "")).strip())
    noi_dung = _trung_hoa_mention(str(tin.get("noi_dung", "")).strip())
    if tin.get("gap"):
        header = f"⚠️ **[CẢNH BÁO] {tieu_de}**"
    else:
        header = f"**{tieu_de}**"
    footer = DISCLAIMER

    overhead = len(header) + len(footer) + 2  # hai dấu xuống dòng
    if overhead >= DISCORD_MAX_LEN:
        full = f"{header}\n{footer}"
        return full if len(full) <= DISCORD_MAX_LEN else full[: DISCORD_MAX_LEN - 1] + "…"

    con_lai = DISCORD_MAX_LEN - overhead
    if len(noi_dung) > con_lai:
        noi_dung = noi_dung[: max(0, con_lai - 1)] + "…" if con_lai > 0 else ""

    if noi_dung:
        return f"{header}\n{noi_dung}\n{footer}"
    return f"{header}\n{footer}"


def _doc_retry_after(err: urllib.error.HTTPError) -> float:
    """Đọc `retry_after` (giây) từ body JSON hoặc header `Retry-After` của HTTP 429."""
    try:
        raw = err.read()
        if raw:
            data = json.loads(raw.decode("utf-8", errors="replace"))
            if isinstance(data, dict) and "retry_after" in data:
                val = float(data["retry_after"])
                return max(0.0, min(val, DISCORD_MAX_RETRY_AFTER))
    except (OSError, ValueError, TypeError):
        pass
    try:
        hdr = err.headers.get("Retry-After") if err.headers else None
        if hdr:
            val = float(hdr)
            return max(0.0, min(val, DISCORD_MAX_RETRY_AFTER))
    except (ValueError, TypeError):
        pass
    return 1.0


def _goi(tin: dict) -> bool:
    exe = shutil.which("zdesk")
    if not exe:
        return False
    cmd = [exe, "notify", "--nguon", NGUON, "--tieu-de", tin["tieu_de"], "--noi-dung", tin["noi_dung"]]
    if tin.get("gap"):
        cmd.append("--gap")
    try:
        return subprocess.run(cmd, timeout=15, capture_output=True).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _ghi_outbox(path, tin: dict) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(tin, ensure_ascii=False) + "\n")


def _dem_dong_jsonl(path) -> int:
    if not path.exists():
        return 0
    try:
        return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    except OSError:
        return 0


def _ghi_nhat_ky(
    ts_now: float,
    tieu_de: str,
    zdesk: bool | None,
    discord: bool | None,
    gap: bool = False,
    loai: str = "gui",
) -> None:
    """Ghi metadata gửi thông báo (KHÔNG lưu nội dung nhạy cảm hay URL webhook)."""
    entry = {
        "thoi_gian": datetime.fromtimestamp(ts_now).isoformat(timespec="seconds"),
        "tieu_de": cat(_an_bi_mat(str(tieu_de), _doc_discord_webhook()), 120),
        "zdesk": zdesk,
        "discord": discord,
        "gap": bool(gap),
        "loai": loai,
    }
    try:
        with notify_log_path().open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        log.warning("Không ghi được nhật ký thông báo (notify_log.jsonl).")


def doc_nhat_ky(limit: int = 50) -> list[dict[str, Any]]:
    """Đọc nhật ký thông báo gần đây, mới nhất ở đầu."""
    p = notify_log_path()
    if not p.exists() or limit <= 0:
        return []
    items: list[dict[str, Any]] = []
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except ValueError:
            continue
        if isinstance(obj, dict):
            items.append(obj)
    return list(reversed(items[-limit:]))


def thong_ke_tran_gio(now: float | datetime | None = None) -> dict[str, Any]:
    """Thống kê trần gửi tin 6 tin/giờ cho từng kênh và số tin chờ gửi lại."""
    ts_now = _chuan_hoa_ts(now)
    data = _doc_rate_limit(ts_now)
    zd_sent = len(data.get("zdesk", []))
    dc_sent = len(data.get("discord", []))
    return {
        "gioi_han": MAX_TIN_MOI_GIO,
        "zdesk": {
            "da_gui": zd_sent,
            "con_lai": max(0, MAX_TIN_MOI_GIO - zd_sent),
            "cho_gui_lai": _dem_dong_jsonl(outbox_path()),
        },
        "discord": {
            "da_gui": dc_sent,
            "con_lai": max(0, MAX_TIN_MOI_GIO - dc_sent),
            "cho_gui_lai": _dem_dong_jsonl(discord_outbox_path()),
        },
        "discord_da_cau_hinh": bool(_doc_discord_webhook()),
    }


def _gui_discord_mot(tin: dict[str, Any], url: str) -> bool:
    """Gửi một tin tới Discord webhook. Xử lý 429 tối đa 2 lần thử lại, timeout 10s."""
    payload = {
        "content": _dinh_dang_discord(tin),
        "allowed_mentions": {"parse": []},
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": USER_AGENT,
    }

    for lan in range(DISCORD_MAX_RETRIES + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=DISCORD_TIMEOUT) as resp:
                status = getattr(resp, "status", 200)
                if 200 <= status < 300:
                    return True
                log.warning("Discord webhook trả về mã HTTP %s.", status)
                return False
        except urllib.error.HTTPError as e:
            if e.code == 429 and lan < DISCORD_MAX_RETRIES:
                delay = _doc_retry_after(e)
                time.sleep(delay)
                continue
            log.warning("Lỗi HTTP %s khi gửi Discord webhook.", e.code)
            return False
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            log.warning("Lỗi mạng khi gửi Discord webhook: %s", _an_bi_mat(str(e), url))
            return False
        except Exception as e:
            log.warning("Lỗi không xác định khi gửi Discord webhook: %s", _an_bi_mat(type(e).__name__, url))
            return False
    return False


def _dinh_dang_noi_dung_zdesk(noi_dung: str) -> str:
    """Gắn dòng miễn trừ vào nội dung Z Desk và giữ tổng độ dài <= 300 ký tự."""
    nd = " ".join(noi_dung.split())
    if DISCLAIMER in nd:
        return cat(nd, 300)
    max_body = 300 - len(DISCLAIMER) - 1
    if max_body <= 0:
        return cat(DISCLAIMER, 300)
    body = cat(nd, max_body)
    return f"{body} {DISCLAIMER}" if body else DISCLAIMER


def gui(
    tieu_de: str,
    noi_dung: str,
    gap: bool = False,
    noi_dung_discord: str | None = None,
    now: float | datetime | None = None,
) -> dict[str, bool | None]:
    """Gửi cảnh báo qua hai kênh độc lập: `zdesk notify` và Discord webhook.

    - Trần `MAX_TIN_MOI_GIO` (6 tin/giờ) tính RIÊNG cho từng kênh; vượt trần thì
      tạm hoãn vào outbox của kênh đó để gửi lại ở lượt sau khi còn suất.
    - `noi_dung_discord`: nội dung riêng cho Discord (ví dụ ẩn số lượng/tổng vốn).

    Trả về:
        `{"zdesk": True|False, "discord": True|False|None}`
        - `zdesk`: True nếu đã gửi; False nếu xếp vào `notify_outbox.jsonl`.
        - `discord`: True nếu đã gửi; False nếu lỗi/vượt trần và xếp vào `discord_outbox.jsonl`;
          None nếu chưa cấu hình webhook (tắt âm thầm).
    """
    ts_now = _chuan_hoa_ts(now)

    tin_zdesk = {"tieu_de": cat(tieu_de, 60), "noi_dung": _dinh_dang_noi_dung_zdesk(noi_dung), "gap": bool(gap)}
    zdesk_ok = False
    if _con_suat_gui("zdesk", ts_now):
        try:
            zdesk_ok = _goi(tin_zdesk)
        except Exception:
            log.warning("Lỗi không xác định khi gọi zdesk notify.")
            zdesk_ok = False
        if zdesk_ok:
            _ghi_nhan_gui("zdesk", ts_now)
    else:
        log.warning("Kênh Z Desk đã chạm trần %s tin/giờ — tạm xếp tin vào outbox.", MAX_TIN_MOI_GIO)
    if not zdesk_ok:
        try:
            _ghi_outbox(outbox_path(), tin_zdesk)
        except OSError:
            log.warning("Không ghi được vào notify_outbox.jsonl.")

    discord_ok: bool | None = None
    try:
        url = _doc_discord_webhook()
        if url:
            body_dc = noi_dung_discord if noi_dung_discord is not None else noi_dung
            tin_discord = {"tieu_de": str(tieu_de).strip(), "noi_dung": str(body_dc).strip(), "gap": bool(gap)}
            if _con_suat_gui("discord", ts_now):
                if _gui_discord_mot(tin_discord, url):
                    discord_ok = True
                    _ghi_nhan_gui("discord", ts_now)
                else:
                    discord_ok = False
                    _ghi_outbox(discord_outbox_path(), tin_discord)
            else:
                log.warning("Kênh Discord đã chạm trần %s tin/giờ — tạm xếp tin vào outbox.", MAX_TIN_MOI_GIO)
                discord_ok = False
                _ghi_outbox(discord_outbox_path(), tin_discord)
    except Exception as e:
        log.warning("Lỗi kênh Discord: %s", type(e).__name__)
        discord_ok = False

    _ghi_nhat_ky(ts_now, tieu_de, zdesk_ok, discord_ok, gap=bool(gap), loai="gui")
    return {"zdesk": zdesk_ok, "discord": discord_ok}


def _gui_lai_zdesk(ts_now: float) -> int:
    p = outbox_path()
    if not p.exists():
        return 0
    tin_ds = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    con_lai = []
    da_gui = 0
    for t in tin_ds:
        if _con_suat_gui("zdesk", ts_now) and _goi(t):
            _ghi_nhan_gui("zdesk", ts_now)
            _ghi_nhat_ky(ts_now, t.get("tieu_de", ""), zdesk=True, discord=None, gap=bool(t.get("gap")), loai="gui_lai")
            da_gui += 1
        else:
            con_lai.append(t)
    if con_lai:
        tmp = p.with_suffix(".jsonl.tmp")
        tmp.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in con_lai), encoding="utf-8")
        tmp.replace(p)
    else:
        p.unlink()
    return da_gui


def _gui_lai_discord(ts_now: float) -> int:
    p = discord_outbox_path()
    if not p.exists():
        return 0
    url = _doc_discord_webhook()
    if not url:
        return 0
    tin_ds = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    con_lai = []
    da_gui = 0
    for t in tin_ds:
        if _con_suat_gui("discord", ts_now) and _gui_discord_mot(t, url):
            _ghi_nhan_gui("discord", ts_now)
            _ghi_nhat_ky(ts_now, t.get("tieu_de", ""), zdesk=None, discord=True, gap=bool(t.get("gap")), loai="gui_lai")
            da_gui += 1
        else:
            con_lai.append(t)
    if con_lai:
        tmp = p.with_suffix(".jsonl.tmp")
        tmp.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in con_lai), encoding="utf-8")
        tmp.replace(p)
    else:
        p.unlink()
    return da_gui


def gui_lai(now: float | datetime | None = None) -> int:
    """Thử gửi lại tin tồn trong cả hai outbox (độc lập nhau). Trả về tổng số tin đã gửi."""
    ts_now = _chuan_hoa_ts(now)
    tong = 0
    try:
        tong += _gui_lai_zdesk(ts_now)
    except Exception:
        log.warning("Lỗi khi gửi lại outbox zdesk.")
    try:
        tong += _gui_lai_discord(ts_now)
    except Exception:
        log.warning("Lỗi khi gửi lại outbox Discord.")
    return tong


def bat_in_an_toan() -> None:
    """Chuyển stdout/stderr sang UTF-8 (replace) để không văng UnicodeEncodeError trên cp1252."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError, AttributeError):
            pass


def _in_an_toan(msg: str) -> None:
    """In tiếng Việt an toàn trên console cp1252 (không văng UnicodeEncodeError)."""
    bat_in_an_toan()
    try:
        print(msg)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(msg.encode(enc, errors="replace").decode(enc, errors="replace"))


class _SafeArgumentParser(argparse.ArgumentParser):
    """ArgumentParser không văng UnicodeEncodeError khi in tiếng Việt trên console cp1252."""

    def _print_message(self, message: str, file=None) -> None:
        if not message:
            return
        if file is None:
            file = sys.stderr
        try:
            file.write(message)
        except UnicodeEncodeError:
            enc = getattr(file, "encoding", None) or "ascii"
            file.write(message.encode(enc, errors="replace").decode(enc, errors="replace"))


def main(argv: list[str] | None = None) -> int:
    bat_in_an_toan()
    ap = _SafeArgumentParser(description="Gửi cảnh báo Z Stock (Z Desk + Discord)")
    ap.add_argument("--thu-discord", action="store_true", help="gửi một tin kiểm tra tới Discord webhook")
    args = ap.parse_args(argv)
    if args.thu_discord:
        url = _doc_discord_webhook()
        if not url:
            _in_an_toan("Chưa cấu hình Discord webhook (đặt ZSTOCK_DISCORD_WEBHOOK hoặc tạo discord.json trong data_dir).")
            return 1
        tin = {
            "tieu_de": "Kiểm tra kết nối Discord",
            "noi_dung": "Tin nhắn kiểm tra từ Z Stock.",
            "gap": False,
        }
        if _gui_discord_mot(tin, url):
            _in_an_toan("Đã gửi tin kiểm tra Discord thành công.")
            return 0
        _in_an_toan("Gửi tin kiểm tra Discord thất bại (xem log cảnh báo, không in URL).")
        return 1
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
