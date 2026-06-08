"""Pre-write snapshots of MAKID.db with retention.

Backups use the same ``.bak-YYYYMMDD-HHMMSS`` naming the MAKID install already
uses, so they sort and prune predictably.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path

_BACKUP_RE = re.compile(r"\.bak-\d{8}-\d{6}$")


def backup_name(db_path: Path, when: datetime) -> str:
    return f"{db_path.name}.bak-{when:%Y%m%d-%H%M%S}"


def create_backup(db_path: Path, backup_dir: Path, *, keep: int) -> Path:
    """Copy ``db_path`` into ``backup_dir`` and prune to ``keep`` newest.

    Returns the path of the backup just created.
    """
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / backup_name(db_path, datetime.now())
    # If two writes land in the same second, disambiguate rather than clobber.
    if dest.exists():
        suffix = 1
        while (alt := dest.with_name(f"{dest.name}.{suffix}")).exists():
            suffix += 1
        dest = alt
    shutil.copy2(db_path, dest)
    prune_backups(db_path, backup_dir, keep=keep)
    return dest


def list_backups(db_path: Path, backup_dir: Path) -> list[Path]:
    """Backups for ``db_path``, newest first (by filename, which sorts by time)."""
    prefix = f"{db_path.name}.bak-"
    found = [p for p in backup_dir.glob(f"{db_path.name}.bak-*") if p.name.startswith(prefix)]
    return sorted(found, reverse=True)


def prune_backups(db_path: Path, backup_dir: Path, *, keep: int) -> list[Path]:
    """Delete all but the ``keep`` newest backups; return the deleted paths."""
    if keep < 0:
        return []
    backups = list_backups(db_path, backup_dir)
    stale = backups[keep:]
    for path in stale:
        path.unlink(missing_ok=True)
    return stale
