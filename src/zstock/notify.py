"""Ghi nhật ký cảnh báo cục bộ và gửi qua Discord webhook."""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import (
    discord_config_path,
    discord_outbox_path,
    notify_log_path,
    rate_limit_path,
)

log = logging.getLogger(__name__)

USER_AGENT = "ZStock/0.1 (personal-research; +https://github.com/trungtn87/zStock)"
DISCLAIMER = "Tín hiệu theo quy tắc, không phải khuyến nghị đầu tư."

MAX_TIN_MOI_GIO = 6
CUA_SO_GIOI_HAN_GIAY = 3600.0
HAN_GUI_GIAY = 24 * 3600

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


def _doc_rate_limit(ts_now: float) -> list[float]:
    try:
        raw = json.loads(rate_limit_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return []
    if not isinstance(raw, dict) or not isinstance(raw.get("discord"), list):
        return []
    cutoff = ts_now - CUA_SO_GIOI_HAN_GIAY
    return [v for v in raw["discord"] if type(v) in (int, float) and cutoff < v <= ts_now]


def _ghi_nhan_gui(da_gui: list[float], ts_now: float) -> None:
    da_gui.append(ts_now)
    try:
        p = rate_limit_path()
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"discord": da_gui}), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        log.warning("Không ghi được file giới hạn tốc độ gửi tin.")


def _an_bi_mat(text: str, url: str | None) -> str:
    """Ẩn URL webhook (và token nếu có) khỏi chuỗi log/lỗi."""
    if url:
        text = text.replace(url, "[DISCORD_WEBHOOK_REDACTED]")
        for part in url.split("/"):
            if len(part) >= 20:
                text = text.replace(part, "[REDACTED]")
    # URL cũ có thể khác cấu hình hiện tại hoặc cấu hình đã bị gỡ.
    return re.sub(r"https?://[^\s<>]+", "[URL]", text, flags=re.I)


_RIENG_TU = re.compile(
    r"\d\s*(?:cp|cổ phiếu)\b|\b(?:số lượng|so_luong|tổng vốn|tong_von|vốn đã dùng)\b",
    re.I,
)


def _an_toan(text: str, url: str | None) -> str:
    """Phòng khi tin cũ hoặc lỗi từ nguồn giá chứa dữ liệu riêng tư."""
    text = _an_bi_mat(text, url)
    return "\n".join(
        "[Đã ẩn thông tin riêng tư]" if _RIENG_TU.search(dong) else dong
        for dong in text.strip().splitlines()
    )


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
    except (OSError, ValueError, RecursionError):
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
    # Chừa chỗ cho giờ phát sinh khi gửi muộn và luôn giữ nguyên dòng miễn trừ.
    if len(tieu_de) > DISCORD_MAX_LEN // 2:
        tieu_de = tieu_de[: DISCORD_MAX_LEN // 2 - 1] + "…"
    header = f"⚠️ **[CẢNH BÁO] {tieu_de}**" if tin.get("gap") else f"**{tieu_de}**"
    con_lai = DISCORD_MAX_LEN - len(header) - len(DISCLAIMER) - 2
    if len(noi_dung) > con_lai:
        noi_dung = noi_dung[: con_lai - 1] + "…"
    return "\n".join(dong for dong in (header, noi_dung, DISCLAIMER) if dong)


def _doc_retry_after(err: urllib.error.HTTPError) -> float:
    """Đọc `retry_after` (giây) từ body JSON hoặc header `Retry-After` của HTTP 429."""
    try:
        raw = err.read()
        if raw:
            data = json.loads(raw.decode("utf-8", errors="replace"))
            if isinstance(data, dict) and "retry_after" in data:
                val = float(data["retry_after"])
                return max(0.0, min(val, DISCORD_MAX_RETRY_AFTER))
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        pass
    try:
        hdr = err.headers.get("Retry-After") if err.headers else None
        if hdr:
            val = float(hdr)
            return max(0.0, min(val, DISCORD_MAX_RETRY_AFTER))
    except (ValueError, TypeError):
        pass
    return 1.0


def _dong_jsonl(tin: dict) -> str:
    s = json.dumps(tin, ensure_ascii=False)
    return s.replace("<", r"\u003c").replace(">", r"\u003e") + "\n"


def _ghi_jsonl(path: Path, tin: dict) -> None:
    # Đừng nối tin mới vào dòng cuối bị cắt ngang khi lần ghi trước gián đoạn.
    with path.open("a+b") as f:
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")
        f.write(_dong_jsonl(tin).encode("utf-8"))


def _doc_jsonl(path: Path) -> Iterator[dict]:
    with path.open("rb") as f:
        for line in f:
            try:
                tin = json.loads(line.decode("utf-8"))
                if not isinstance(tin, dict) or not isinstance(tin.get("tieu_de"), str):
                    continue
                # json.loads chấp nhận cả ký tự Unicode lỗi viết dưới dạng escape.
                for value in tin.values():
                    if isinstance(value, str):
                        value.encode("utf-8")
            except (ValueError, RecursionError):
                continue
            yield tin


def _ghi_nhat_ky(ts_now: float, tin: dict, discord: bool | None, loai: str = "gui") -> None:
    trang_thai = {
        True: "đã gửi",
        False: "chưa gửi (lỗi hoặc chạm trần)",
        None: "chưa gửi (chưa cấu hình Discord)",
    }[discord]
    entry = {
        "thoi_gian": datetime.fromtimestamp(ts_now).isoformat(timespec="seconds"),
        "tieu_de": tin["tieu_de"],
        "noi_dung": tin["noi_dung"],
        "discord": discord,
        "gap": tin["gap"],
        "loai": loai,
        "trang_thai": "quá hạn, không gửi" if loai == "qua_han" else trang_thai,
    }
    try:
        _ghi_jsonl(notify_log_path(), entry)
    except OSError:
        log.warning("Không ghi được nhật ký thông báo (notify_log.jsonl).")


def doc_nhat_ky(limit: int = 50) -> list[dict[str, Any]]:
    """Đọc nhật ký thông báo gần đây, mới nhất ở đầu."""
    if limit <= 0:
        return []
    try:
        items = deque(_doc_jsonl(notify_log_path()), maxlen=limit)
    except OSError:
        return []
    url = _doc_discord_webhook()
    for tin in items:
        # Nhật ký cũ có thể thiếu nội dung hoặc chứa URL không còn trong cấu hình.
        for key in ("tieu_de", "noi_dung", "trang_thai", "thoi_gian"):
            if key in tin:
                tin[key] = _an_toan(str(tin[key]), url)
    return list(reversed(items))


def _con_han(tin: dict, ts_now: float) -> bool:
    ts = tin.get("phat_sinh")
    return type(ts) in (int, float) and ts_now - HAN_GUI_GIAY <= ts <= ts_now


def dem_cho_gui(now: float | datetime | None = None) -> int:
    """Chỉ đếm tin chưa gửi còn trong hạn 24 giờ, không thay đổi hàng chờ khi mở web."""
    ts_now = _chuan_hoa_ts(now)
    try:
        return sum(
            _con_han(t, ts_now) for t in _doc_jsonl(discord_outbox_path())
            if isinstance(t.get("noi_dung"), str)
        )
    except OSError:
        return 0


def thong_ke_tran_gio(now: float | datetime | None = None) -> dict[str, Any]:
    """Thống kê số tin Discord gửi trong giờ vừa qua và số tin còn chờ."""
    ts_now = _chuan_hoa_ts(now)
    da_gui = len(_doc_rate_limit(ts_now))
    return {
        "gioi_han": MAX_TIN_MOI_GIO,
        "discord": {
            "da_gui": da_gui,
            "con_lai": max(0, MAX_TIN_MOI_GIO - da_gui),
            "cho_gui_lai": dem_cho_gui(ts_now),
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
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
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


def _thu_gui(tin: dict, url: str, da_gui: list[float], ts_now: float) -> bool:
    if len(da_gui) >= MAX_TIN_MOI_GIO:
        return False
    try:
        ok = _gui_discord_mot(tin, url)
    except Exception as e:
        log.warning("Lỗi khi gửi Discord: %s", type(e).__name__)
        return False
    if ok:
        _ghi_nhan_gui(da_gui, ts_now)
    return ok


def gui(
    tieu_de: str,
    noi_dung: str,
    gap: bool = False,
    now: float | datetime | None = None,
) -> dict[str, bool | None]:
    """Discord trả True khi gửi được, False khi lỗi/chạm trần, None khi chưa cấu hình."""
    ts_now = _chuan_hoa_ts(now)
    url = _doc_discord_webhook()
    tin = {
        "tieu_de": _an_toan(tieu_de, url),
        "noi_dung": _an_toan(noi_dung, url),
        "gap": bool(gap),
        "phat_sinh": ts_now,
    }
    ok = _thu_gui(tin, url, _doc_rate_limit(ts_now), ts_now) if url else None
    if not ok:
        try:
            _ghi_jsonl(discord_outbox_path(), tin)
        except OSError:
            log.warning("Không ghi được hàng chờ Discord (discord_outbox.jsonl).")
    _ghi_nhat_ky(ts_now, tin, ok)
    return {"discord": ok}


def gui_lai(now: float | datetime | None = None) -> int:
    """Bỏ tin quá 24 giờ hoặc thiếu thời điểm, thử lại các tin còn hạn theo thứ tự."""
    ts_now = _chuan_hoa_ts(now)
    p = discord_outbox_path()
    if not p.exists():
        return 0
    url = _doc_discord_webhook()
    da_gui = _doc_rate_limit(ts_now)
    con_lai = []
    so_gui_lai = 0
    co_qua_han = False
    try:
        for tin in _doc_jsonl(p):
            if not isinstance(tin.get("noi_dung"), str):
                continue
            tin["tieu_de"] = _an_toan(tin["tieu_de"], url)
            tin["noi_dung"] = _an_toan(tin["noi_dung"], url)
            tin["gap"] = bool(tin.get("gap"))
            if not _con_han(tin, ts_now):
                co_qua_han = True
                _ghi_nhat_ky(ts_now, tin, False, "qua_han")
                continue
            if url:
                luc = datetime.fromtimestamp(tin["phat_sinh"]).isoformat(" ", timespec="seconds")
                muon = {**tin, "noi_dung": f"Phát sinh lúc {luc}\n{tin['noi_dung']}"}
                if _thu_gui(muon, url, da_gui, ts_now):
                    _ghi_nhat_ky(ts_now, muon, True, "gui_lai")
                    so_gui_lai += 1
                    continue
            con_lai.append(tin)

        if not co_qua_han and not so_gui_lai:
            return 0
        if con_lai or co_qua_han:  # Giữ file cũ ngay cả khi toàn bộ tin đã quá hạn.
            tmp = p.with_suffix(".jsonl.tmp")
            tmp.write_text("".join(_dong_jsonl(t) for t in con_lai), encoding="utf-8")
            tmp.replace(p)
        else:
            p.unlink()
    except OSError:
        log.warning("Không đọc hoặc cập nhật được hàng chờ Discord.")
    return so_gui_lai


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
    ap = _SafeArgumentParser(description="Gửi cảnh báo Z Stock qua Discord")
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
