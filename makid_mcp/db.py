"""SQLite connection management for MAKID.db.

Provides read-only and read-write connection contexts, foreign-key
enforcement, and a guard that keeps the ``query_sql`` escape hatch to a single
read-only ``SELECT``/``WITH`` statement.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class DatabaseError(RuntimeError):
    """Raised for database access problems with a user-facing message."""


# Tables makid-mcp reads from / writes to. Their presence is a cheap proxy for
# "this is a MAKID-shaped database" — guards against pointing at the wrong file
# or a future MAKID release that renamed things.
REQUIRED_TABLES = frozenset(
    {
        "Project",
        "Track",
        "Genre",
        "Tag",
        "Status",
        "ProjectTracks",
        "ProjectGenres",
        "ProjectTags",
        "ProjectStatuses",
    }
)


def verify_schema(conn: sqlite3.Connection) -> None:
    """Raise DatabaseError if the database is not MAKID-shaped."""
    present = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    missing = REQUIRED_TABLES - present
    if missing:
        raise DatabaseError(
            "This database does not look like a MAKID catalog (missing tables: "
            f"{', '.join(sorted(missing))}). makid-mcp targets the MAKID 0.7.2 schema. "
            "Check MAKID_DB_PATH."
        )


def _connect(db_path: Path, *, read_only: bool) -> sqlite3.Connection:
    if not db_path.exists():
        raise DatabaseError(
            f"MAKID database not found at {db_path}. "
            "Set MAKID_DB_PATH if your install differs."
        )
    if read_only:
        uri = f"file:{db_path}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    else:
        conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    verify_schema(conn)
    return conn


@contextmanager
def read_connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a read-only connection (rejects writes at the SQLite layer)."""
    conn = _connect(db_path, read_only=True)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def write_transaction(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a read-write connection wrapped in a single transaction.

    Enables foreign-key enforcement. Commits on success; rolls back and
    re-raises on any exception.
    """
    conn = _connect(db_path, read_only=False)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("BEGIN")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# A single read-only statement: optional leading CTE then SELECT, no ; chaining.
_READONLY_RE = re.compile(r"^\s*(with|select)\b", re.IGNORECASE)
_FORBIDDEN_RE = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|"
    r"pragma|vacuum|reindex|begin|commit|rollback)\b",
    re.IGNORECASE,
)


def assert_readonly_sql(sql: str) -> str:
    """Validate that ``sql`` is a single read-only statement; return it trimmed.

    Raises ``ValueError`` otherwise. Defense-in-depth on top of the read-only
    connection used by ``query_sql``.
    """
    stripped = sql.strip().rstrip(";").strip()
    if not stripped:
        raise ValueError("Empty SQL statement.")
    if ";" in stripped:
        raise ValueError("Only a single statement is allowed (no ';' chaining).")
    if not _READONLY_RE.match(stripped):
        raise ValueError("Only SELECT (or WITH ... SELECT) statements are allowed.")
    if _FORBIDDEN_RE.search(stripped):
        raise ValueError("Statement contains a forbidden (non-read) keyword.")
    return stripped
