"""Detect whether the MAKID app is running.

MAKID writes its own SQLite database, so concurrent edits are last-writer-wins.
The server warns on every write while MAKID is open, and can hard-block writes
when ``MAKID_BLOCK_WHEN_RUNNING`` is set.
"""

from __future__ import annotations

import shutil
import subprocess

PROCESS_NAME = "MAKID"


class AppRunningError(RuntimeError):
    """Raised when a write is blocked because MAKID is running."""


def is_makid_running() -> bool:
    """Best-effort check for a running MAKID process via ``pgrep``.

    Returns False if ``pgrep`` is unavailable rather than guessing.
    """
    pgrep = shutil.which("pgrep")
    if not pgrep:
        return False
    try:
        result = subprocess.run(
            [pgrep, "-x", PROCESS_NAME],
            capture_output=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


RUNNING_WARNING = (
    "⚠️ MAKID appears to be running. Writes are last-writer-wins against the app; "
    "edits you make in MAKID while this server writes may be lost. Consider quitting "
    "MAKID, or set MAKID_BLOCK_WHEN_RUNNING=1 to block writes entirely."
)


def write_guard(*, block_when_running: bool) -> str | None:
    """Return a warning string if MAKID is running, or raise if blocking.

    Returns None when MAKID is not running.
    """
    if not is_makid_running():
        return None
    if block_when_running:
        raise AppRunningError(
            "MAKID is running and MAKID_BLOCK_WHEN_RUNNING is set. "
            "Quit MAKID before writing."
        )
    return RUNNING_WARNING
