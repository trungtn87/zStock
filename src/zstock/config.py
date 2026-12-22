import os
from pathlib import Path


def data_dir() -> Path:
    base = os.environ.get("ZSTOCK_HOME")
    if base:
        p = Path(base)
    else:
        root = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
        p = Path(root) / "z-stock"
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path() -> Path:
    return Path(os.environ.get("ZSTOCK_DB") or data_dir() / "zstock.db")


def outbox_path() -> Path:
    return data_dir() / "notify_outbox.jsonl"


def discord_config_path() -> Path:
    return data_dir() / "discord.json"


def discord_outbox_path() -> Path:
    return data_dir() / "discord_outbox.jsonl"


def quy_tac_config_path() -> Path:
    return data_dir() / "quy_tac.json"


def chien_luoc_config_path() -> Path:
    return data_dir() / "chien_luoc.json"


def rate_limit_path() -> Path:
    return data_dir() / "notify_rate_limit.json"


def notify_log_path() -> Path:
    return data_dir() / "notify_log.jsonl"


def backup_dir() -> Path:
    p = data_dir() / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p
