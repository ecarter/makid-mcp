"""makid-mcp FastMCP server: tools for querying and safely editing MAKID.db."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import backup, repository, safety
from .config import Config
from .db import read_connection, write_transaction

mcp = FastMCP("makid-mcp")

TAG_RESYNC_NOTE = (
    "Tag changes may not appear until you right-click → Resync in MAKID, or "
    "restart the app (MAKID caches the tag palette). Genre changes appear live."
)


def _config() -> Config:
    return Config.from_env()


def _read(fn: Callable[[Any], Any]) -> Any:
    cfg = _config()
    with read_connection(cfg.db_path) as conn:
        return fn(conn)


def _write(fn: Callable[[Any], dict], *, tag_note: bool = False) -> dict:
    """Run a write: safety guard → backup → single transaction.

    The backup is created before the transaction so a failed write still
    leaves a clean pre-write snapshot.
    """
    cfg = _config()
    warning = safety.write_guard(block_when_running=cfg.block_when_running)
    snapshot = backup.create_backup(cfg.db_path, cfg.backup_dir, keep=cfg.backup_keep)
    with write_transaction(cfg.db_path) as conn:
        result = fn(conn)
    result["backup"] = str(snapshot)
    if warning:
        result["warning"] = warning
    if tag_note:
        result["note"] = TAG_RESYNC_NOTE
    return result


# --- Read tools -------------------------------------------------------------

@mcp.tool()
def list_projects(
    genre: str | None = None,
    tag: str | None = None,
    status: str | None = None,
    tier: str | None = None,
    progress: str | None = None,
    key: str | None = None,
    bpm_min: float | None = None,
    bpm_max: float | None = None,
    name_contains: str | None = None,
    limit: int = 200,
) -> list[dict]:
    """List projects with their genres, tags, and statuses, filtered by any
    combination of: genre, tag, status, tier (S/A/B/C/D/F), progress, musical
    key, BPM range, or a substring of the name."""
    return _read(
        lambda c: repository.list_projects(
            c,
            genre=genre,
            tag=tag,
            status=status,
            tier=tier,
            progress=progress,
            key=key,
            bpm_min=bpm_min,
            bpm_max=bpm_max,
            name_contains=name_contains,
            limit=limit,
        )
    )


@mcp.tool()
def get_project(id_or_name: str) -> dict:
    """Full detail for one project: fields, tracks (key/tempo/Live version),
    genres, tags, statuses. Accepts a numeric id or a project name."""
    return _read(lambda c: repository.get_project(c, id_or_name))


@mcp.tool()
def list_genres() -> list[dict]:
    """All genres with how many projects use each (most used first)."""
    return _read(repository.list_genres)


@mcp.tool()
def list_tags() -> list[dict]:
    """All tags with color and usage count (most used first)."""
    return _read(repository.list_tags)


@mcp.tool()
def list_statuses() -> list[dict]:
    """All statuses with usage count (most used first)."""
    return _read(repository.list_statuses)


@mcp.tool()
def stats() -> dict:
    """Catalog overview: totals, tier/progress/key distributions, and counts of
    untagged / un-genred / keyless projects (useful for a labeling pass)."""
    return _read(repository.stats)


@mcp.tool()
def query_sql(sql: str) -> dict:
    """Run a single read-only SELECT (or WITH ... SELECT) against MAKID.db.
    Writes and multi-statement input are rejected. Returns columns + rows."""
    return _read(lambda c: repository.query_sql(c, sql))


# --- Write tools ------------------------------------------------------------

@mcp.tool()
def assign_genre(project: str, genre: str) -> dict:
    """Assign a genre to a project (creates the genre, lowercased, if new)."""
    return _write(lambda c: repository.assign_genre(c, project, genre))


@mcp.tool()
def remove_genre(project: str, genre: str) -> dict:
    """Remove a genre from a project (leaves the genre in the catalog)."""
    return _write(lambda c: repository.remove_genre(c, project, genre))


@mcp.tool()
def rename_genre(name: str, new_name: str) -> dict:
    """Rename a genre. The source is matched as stored; the target is
    lowercased. If the target genre already exists, memberships are merged into
    it. Use to normalize a mis-cased genre, e.g. 'Synthwave' → 'synthwave'."""
    return _write(lambda c: repository.rename_genre(c, name, new_name))


@mcp.tool()
def delete_unused_genre(name: str) -> dict:
    """Delete a genre from the catalog. Refuses if any project still uses it."""
    return _write(lambda c: repository.delete_unused_genre(c, name))


@mcp.tool()
def assign_tag(project: str, tag: str, color: str | None = None) -> dict:
    """Assign a tag to a project (creates the tag, Capitalized, if new). An
    optional #RRGGBB color is applied only when the tag is created."""
    return _write(lambda c: repository.assign_tag(c, project, tag, color), tag_note=True)


@mcp.tool()
def remove_tag(project: str, tag: str) -> dict:
    """Remove a tag from a project (leaves the tag in the catalog)."""
    return _write(lambda c: repository.remove_tag(c, project, tag), tag_note=True)


@mcp.tool()
def assign_status(project: str, status: str) -> dict:
    """Assign a status to a project (creates the status if new)."""
    return _write(lambda c: repository.assign_status(c, project, status))


@mcp.tool()
def remove_status(project: str, status: str) -> dict:
    """Remove a status from a project."""
    return _write(lambda c: repository.remove_status(c, project, status))


@mcp.tool()
def set_key(project: str, key: str, track_id: int | None = None) -> dict:
    """Set a track's musical key to one of MAKID's 24 values (C..B major,
    Cm..Bm minor). Defaults to the project's primary track; pass track_id to
    target a specific track of a multi-track project."""
    return _write(lambda c: repository.set_key(c, project, key, track_id))


@mcp.tool()
def set_project_field(project: str, field: str, value: str) -> dict:
    """Edit a project field. Allowed fields: 'tier' (S/A/B/C/D/F),
    'progress' (IDEATION/IN_PROGRESS/NEEDS_REVISION/FINAL_TOUCHES/COMPLETED/
    ABANDONED), or 'editorNotes' (plain text)."""
    return _write(lambda c: repository.set_project_field(c, project, field, value))


@mcp.tool()
def create_tag(name: str, color: str | None = None) -> dict:
    """Create a tag in the catalog (no project assignment). Idempotent."""
    return _write(lambda c: repository.create_tag(c, name, color), tag_note=True)


@mcp.tool()
def recolor_tag(name: str, color: str) -> dict:
    """Change an existing tag's #RRGGBB color."""
    return _write(lambda c: repository.recolor_tag(c, name, color), tag_note=True)


@mcp.tool()
def delete_unused_tag(name: str) -> dict:
    """Delete a tag from the catalog. Refuses if any project still uses it."""
    return _write(lambda c: repository.delete_unused_tag(c, name), tag_note=True)


@mcp.tool()
def list_backups() -> list[str]:
    """List available pre-write backups of MAKID.db, newest first."""
    cfg = _config()
    return [str(p) for p in backup.list_backups(cfg.db_path, cfg.backup_dir)]


@mcp.tool()
def restore_backup(path: str | None = None) -> dict:
    """Restore MAKID.db from a backup (newest if no path given). Refuses while
    MAKID is running. Snapshots the current DB first so the restore is itself
    reversible."""
    import shutil

    cfg = _config()
    if safety.is_makid_running():
        raise safety.AppRunningError("Quit MAKID before restoring a backup.")
    backups = backup.list_backups(cfg.db_path, cfg.backup_dir)
    if path is None:
        if not backups:
            raise FileNotFoundError("No backups found to restore.")
        source = backups[0]
    else:
        from pathlib import Path

        source = Path(path).expanduser()
        if not source.exists():
            raise FileNotFoundError(f"Backup not found: {source}")
    pre_restore = backup.create_backup(cfg.db_path, cfg.backup_dir, keep=cfg.backup_keep)
    shutil.copy2(source, cfg.db_path)
    return {"restored_from": str(source), "pre_restore_backup": str(pre_restore)}


def main() -> None:
    """Entry point for the ``makid-mcp`` console script (stdio transport)."""
    mcp.run()


if __name__ == "__main__":
    main()
