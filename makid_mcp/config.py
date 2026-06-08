"""Environment-driven configuration for makid-mcp.

All settings have sensible defaults so the server works out of the box on a
standard macOS MAKID install. Override any of them via environment variables.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DB_PATH = "~/Library/Application Support/makid/MAKID.db"


def _expand(path: str) -> Path:
    return Path(path).expanduser()


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    """Resolved runtime configuration."""

    db_path: Path
    backup_dir: Path
    backup_keep: int
    block_when_running: bool

    @classmethod
    def from_env(cls) -> Config:
        db_path = _expand(os.environ.get("MAKID_DB_PATH", DEFAULT_DB_PATH))
        backup_dir_env = os.environ.get("MAKID_BACKUP_DIR")
        backup_dir = _expand(backup_dir_env) if backup_dir_env else db_path.parent
        return cls(
            db_path=db_path,
            backup_dir=backup_dir,
            backup_keep=_env_int("MAKID_BACKUP_KEEP", 10),
            block_when_running=_env_bool("MAKID_BLOCK_WHEN_RUNNING", False),
        )
