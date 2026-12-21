"""Gửi tin sang điện thoại qua `zdesk notify` (Phần A, repo ai-petserve).

Chưa có `zdesk notify` thì tin nằm trong hộp thư đi (notify_outbox.jsonl) và gửi lại lần chạy sau.
Không để số tài khoản, mật khẩu, OTP trong tin.
"""
from __future__ import annotations

import json
import shutil
import subprocess

from .config import outbox_path

NGUON = "z-stock"


def cat(s: str, n: int) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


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


def gui(tieu_de: str, noi_dung: str, gap: bool = False) -> bool:
    """True nếu đã gửi; False nếu xếp vào hộp thư đi."""
    tin = {"tieu_de": cat(tieu_de, 60), "noi_dung": cat(noi_dung, 300), "gap": gap}
    if _goi(tin):
        return True
    with outbox_path().open("a", encoding="utf-8") as f:
        f.write(json.dumps(tin, ensure_ascii=False) + "\n")
    return False


def gui_lai() -> int:
    p = outbox_path()
    if not p.exists():
        return 0
    tin_ds = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    con_lai = [t for t in tin_ds if not _goi(t)]
    if con_lai:
        p.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in con_lai), encoding="utf-8")
    else:
        p.unlink()
    return len(tin_ds) - len(con_lai)
