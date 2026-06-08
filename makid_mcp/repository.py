"""Data-access layer for MAKID.db.

Functions take an open ``sqlite3.Connection`` so the server (and tests) control
connection lifetime, backups, and transactions. Read functions expect a
read-only connection; write functions expect a connection already inside a
``write_transaction``.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import validators
from .db import assert_readonly_sql


class NotFoundError(ValueError):
    """A requested project / track / catalog entry does not exist."""


class AmbiguousError(ValueError):
    """An identifier (e.g. a project name) matched more than one row."""


# --- Resolution helpers -----------------------------------------------------

def resolve_project_id(conn: sqlite3.Connection, ident: str | int) -> int:
    """Resolve a project by numeric id or exact/unique name.

    Raises NotFoundError if nothing matches, AmbiguousError if a name matches
    multiple projects (names are not unique in MAKID; paths are).
    """
    if isinstance(ident, int) or (isinstance(ident, str) and ident.isdigit()):
        pid = int(ident)
        row = conn.execute("SELECT id FROM Project WHERE id = ?", (pid,)).fetchone()
        if row is None:
            raise NotFoundError(f"No project with id {pid}.")
        return pid

    rows = conn.execute(
        "SELECT id, name FROM Project WHERE name = ? ORDER BY id", (ident,)
    ).fetchall()
    if not rows:
        rows = conn.execute(
            "SELECT id, name FROM Project WHERE name LIKE ? ORDER BY id",
            (f"%{ident}%",),
        ).fetchall()
    if not rows:
        raise NotFoundError(f"No project matching {ident!r}.")
    if len(rows) > 1:
        matches = ", ".join(f"{r['name']} (id={r['id']})" for r in rows[:10])
        raise AmbiguousError(
            f"{ident!r} matched {len(rows)} projects: {matches}. "
            "Use the numeric id."
        )
    return int(rows[0]["id"])


def _project_track_ids(conn: sqlite3.Connection, project_id: int) -> list[int]:
    rows = conn.execute(
        "SELECT trackId FROM ProjectTracks WHERE projectId = ? ORDER BY trackId",
        (project_id,),
    ).fetchall()
    return [int(r["trackId"]) for r in rows]


def resolve_track_id(
    conn: sqlite3.Connection, project: str | int, track_id: int | None
) -> int:
    """Pick the track to act on for a project.

    If ``track_id`` is given it is verified to belong to the project. Otherwise
    the project's primary track is used, falling back to its sole track. Raises
    AmbiguousError listing track ids when a project has several and none is
    primary.
    """
    project_id = resolve_project_id(conn, project)
    track_ids = _project_track_ids(conn, project_id)
    if track_id is not None:
        if track_id not in track_ids:
            raise NotFoundError(
                f"Track {track_id} does not belong to project id {project_id}."
            )
        return track_id
    primary = conn.execute(
        "SELECT primaryTrackId FROM Project WHERE id = ?", (project_id,)
    ).fetchone()["primaryTrackId"]
    if primary is not None:
        return int(primary)
    if len(track_ids) == 1:
        return track_ids[0]
    if not track_ids:
        raise NotFoundError(f"Project id {project_id} has no tracks.")
    raise AmbiguousError(
        f"Project id {project_id} has {len(track_ids)} tracks and no primary "
        f"track: {track_ids}. Pass track_id explicitly."
    )


def _get_or_create(
    conn: sqlite3.Connection, table: str, name: str, *, color: str | None = None
) -> tuple[int, bool]:
    """Get an id for a unique-named catalog row, creating it if absent."""
    row = conn.execute(f'SELECT id FROM "{table}" WHERE name = ?', (name,)).fetchone()
    if row is not None:
        return int(row["id"]), False
    now = validators.iso_now()
    if table == "Tag":
        cur = conn.execute(
            'INSERT INTO "Tag" (name, color, createdAt, updatedAt) VALUES (?, ?, ?, ?)',
            (name, color, now, now),
        )
    else:
        cur = conn.execute(
            f'INSERT INTO "{table}" (name, createdAt, updatedAt) VALUES (?, ?, ?)',
            (name, now, now),
        )
    return int(cur.lastrowid), True


# --- Association fetch (bulk, avoids N+1) -----------------------------------

def _associations(
    conn: sqlite3.Connection, project_ids: list[int]
) -> dict[int, dict[str, list]]:
    out: dict[int, dict[str, list]] = {
        pid: {"genres": [], "tags": [], "statuses": []} for pid in project_ids
    }
    if not project_ids:
        return out
    placeholders = ",".join("?" * len(project_ids))

    for r in conn.execute(
        f"SELECT pg.projectId AS pid, g.name AS name FROM ProjectGenres pg "
        f"JOIN Genre g ON g.id = pg.genreId WHERE pg.projectId IN ({placeholders}) "
        f"ORDER BY g.name",
        project_ids,
    ):
        out[r["pid"]]["genres"].append(r["name"])

    for r in conn.execute(
        f"SELECT pt.projectId AS pid, t.name AS name, t.color AS color FROM ProjectTags pt "
        f"JOIN Tag t ON t.id = pt.tagId WHERE pt.projectId IN ({placeholders}) "
        f"ORDER BY t.name",
        project_ids,
    ):
        out[r["pid"]]["tags"].append({"name": r["name"], "color": r["color"]})

    for r in conn.execute(
        f"SELECT ps.projectId AS pid, s.name AS name FROM ProjectStatuses ps "
        f"JOIN Status s ON s.id = ps.statusId WHERE ps.projectId IN ({placeholders}) "
        f"ORDER BY s.name",
        project_ids,
    ):
        out[r["pid"]]["statuses"].append(r["name"])

    return out


# --- Read queries -----------------------------------------------------------

def list_projects(
    conn: sqlite3.Connection,
    *,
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
) -> list[dict[str, Any]]:
    where: list[str] = []
    params: list[Any] = []
    if genre:
        where.append(
            "EXISTS (SELECT 1 FROM ProjectGenres pg JOIN Genre g ON g.id = pg.genreId "
            "WHERE pg.projectId = p.id AND g.name = ?)"
        )
        params.append(validators.normalize_genre(genre))
    if tag:
        where.append(
            "EXISTS (SELECT 1 FROM ProjectTags pt JOIN Tag t ON t.id = pt.tagId "
            "WHERE pt.projectId = p.id AND t.name = ?)"
        )
        params.append(validators.normalize_tag(tag))
    if status:
        where.append(
            "EXISTS (SELECT 1 FROM ProjectStatuses ps JOIN Status s ON s.id = ps.statusId "
            "WHERE ps.projectId = p.id AND s.name = ?)"
        )
        params.append(validators.normalize_status(status))
    if tier:
        where.append("p.tier = ?")
        params.append(validators.validate_tier(tier))
    if progress:
        where.append("p.progress = ?")
        params.append(validators.validate_progress(progress))
    if key or bpm_min is not None or bpm_max is not None:
        track_cond = ["pt2.projectId = p.id"]
        if key:
            track_cond.append("tr.key = ?")
            params.append(validators.validate_key(key))
        if bpm_min is not None:
            track_cond.append("tr.tempo >= ?")
            params.append(bpm_min)
        if bpm_max is not None:
            track_cond.append("tr.tempo <= ?")
            params.append(bpm_max)
        where.append(
            "EXISTS (SELECT 1 FROM ProjectTracks pt2 JOIN Track tr ON tr.id = pt2.trackId "
            f"WHERE {' AND '.join(track_cond)})"
        )
    if name_contains:
        where.append("p.name LIKE ?")
        params.append(f"%{name_contains}%")

    sql = "SELECT p.id, p.name, p.tier, p.progress, p.archived, p.missing FROM Project p"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY p.name LIMIT ?"
    params.append(int(limit))

    rows = conn.execute(sql, params).fetchall()
    project_ids = [int(r["id"]) for r in rows]
    assoc = _associations(conn, project_ids)
    result = []
    for r in rows:
        pid = int(r["id"])
        result.append(
            {
                "id": pid,
                "name": r["name"],
                "tier": r["tier"],
                "progress": r["progress"],
                "archived": bool(r["archived"]),
                "missing": bool(r["missing"]),
                "genres": assoc[pid]["genres"],
                "tags": assoc[pid]["tags"],
                "statuses": assoc[pid]["statuses"],
            }
        )
    return result


def get_project(conn: sqlite3.Connection, ident: str | int) -> dict[str, Any]:
    project_id = resolve_project_id(conn, ident)
    p = conn.execute(
        "SELECT id, name, tier, progress, path, archived, missing, "
        "editorNotes, primaryTrackId, createdAt, updatedAt "
        "FROM Project WHERE id = ?",
        (project_id,),
    ).fetchone()

    tracks = []
    for tr in conn.execute(
        "SELECT t.id, t.name, t.key, t.tempo, t.numScenes, t.numTracks, "
        "a.abletonMajorVersion AS major, a.abletonMinorVersion AS minor "
        "FROM ProjectTracks ptk JOIN Track t ON t.id = ptk.trackId "
        "LEFT JOIN Ableton a ON a.trackId = t.id "
        "WHERE ptk.projectId = ? ORDER BY t.id",
        (project_id,),
    ):
        live = None
        if tr["major"] is not None:
            live = f"{tr['major']}.{tr['minor']}"
        tracks.append(
            {
                "id": int(tr["id"]),
                "name": tr["name"],
                "key": tr["key"],
                "tempo": tr["tempo"],
                "num_scenes": tr["numScenes"],
                "num_tracks": tr["numTracks"],
                "live_version": live,
            }
        )

    assoc = _associations(conn, [project_id])[project_id]
    return {
        "id": project_id,
        "name": p["name"],
        "tier": p["tier"],
        "progress": p["progress"],
        "path": p["path"],
        "archived": bool(p["archived"]),
        "missing": bool(p["missing"]),
        "editor_notes": p["editorNotes"],
        "primary_track_id": p["primaryTrackId"],
        "created_at": p["createdAt"],
        "updated_at": p["updatedAt"],
        "tracks": tracks,
        "genres": assoc["genres"],
        "tags": assoc["tags"],
        "statuses": assoc["statuses"],
    }


def _catalog_with_counts(
    conn: sqlite3.Connection, table: str, join_table: str, fk: str, extra: str = ""
) -> list[dict[str, Any]]:
    cols = "c.id, c.name" + (f", {extra}" if extra else "")
    rows = conn.execute(
        f'SELECT {cols}, COUNT(j.projectId) AS usage '
        f'FROM "{table}" c LEFT JOIN "{join_table}" j ON j.{fk} = c.id '
        f"GROUP BY c.id ORDER BY usage DESC, c.name"
    ).fetchall()
    return [dict(r) for r in rows]


def list_genres(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return _catalog_with_counts(conn, "Genre", "ProjectGenres", "genreId")


def list_tags(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return _catalog_with_counts(conn, "Tag", "ProjectTags", "tagId", extra="c.color")


def list_statuses(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return _catalog_with_counts(conn, "Status", "ProjectStatuses", "statusId")


def stats(conn: sqlite3.Connection) -> dict[str, Any]:
    def scalar(sql: str) -> int:
        return int(conn.execute(sql).fetchone()[0])

    total = scalar("SELECT COUNT(*) FROM Project")
    untagged = scalar(
        "SELECT COUNT(*) FROM Project p WHERE NOT EXISTS "
        "(SELECT 1 FROM ProjectTags pt WHERE pt.projectId = p.id)"
    )
    ungenred = scalar(
        "SELECT COUNT(*) FROM Project p WHERE NOT EXISTS "
        "(SELECT 1 FROM ProjectGenres pg WHERE pg.projectId = p.id)"
    )
    keyless = scalar(
        "SELECT COUNT(*) FROM Project p WHERE NOT EXISTS "
        "(SELECT 1 FROM ProjectTracks ptk JOIN Track t ON t.id = ptk.trackId "
        "WHERE ptk.projectId = p.id AND t.key IS NOT NULL)"
    )
    tier_dist = {
        (r["tier"] or "(none)"): int(r["n"])
        for r in conn.execute(
            "SELECT tier, COUNT(*) AS n FROM Project GROUP BY tier ORDER BY n DESC"
        )
    }
    progress_dist = {
        (r["progress"] or "(none)"): int(r["n"])
        for r in conn.execute(
            "SELECT progress, COUNT(*) AS n FROM Project GROUP BY progress ORDER BY n DESC"
        )
    }
    key_dist = {
        r["key"]: int(r["n"])
        for r in conn.execute(
            "SELECT key, COUNT(*) AS n FROM Track WHERE key IS NOT NULL "
            "GROUP BY key ORDER BY n DESC"
        )
    }
    return {
        "projects": total,
        "tracks": scalar("SELECT COUNT(*) FROM Track"),
        "genres": scalar("SELECT COUNT(*) FROM Genre"),
        "tags": scalar("SELECT COUNT(*) FROM Tag"),
        "statuses": scalar("SELECT COUNT(*) FROM Status"),
        "untagged_projects": untagged,
        "ungenred_projects": ungenred,
        "keyless_projects": keyless,
        "tier_distribution": tier_dist,
        "progress_distribution": progress_dist,
        "key_distribution": key_dist,
    }


def query_sql(conn: sqlite3.Connection, sql: str, *, limit: int = 500) -> dict[str, Any]:
    statement = assert_readonly_sql(sql)
    cur = conn.execute(statement)
    columns = [d[0] for d in cur.description] if cur.description else []
    rows = cur.fetchmany(limit)
    return {"columns": columns, "rows": [dict(r) for r in rows], "truncated_at": limit}


# --- Write operations (require a write transaction) -------------------------

def assign_genre(conn: sqlite3.Connection, project: str | int, genre: str) -> dict[str, Any]:
    project_id = resolve_project_id(conn, project)
    name = validators.normalize_genre(genre)
    genre_id, created = _get_or_create(conn, "Genre", name)
    cur = conn.execute(
        "INSERT OR IGNORE INTO ProjectGenres (projectId, genreId, createdAt) VALUES (?, ?, ?)",
        (project_id, genre_id, validators.iso_now()),
    )
    return {
        "project_id": project_id,
        "genre": name,
        "genre_created": created,
        "newly_assigned": cur.rowcount > 0,
    }


def remove_genre(conn: sqlite3.Connection, project: str | int, genre: str) -> dict[str, Any]:
    project_id = resolve_project_id(conn, project)
    name = validators.normalize_genre(genre)
    cur = conn.execute(
        "DELETE FROM ProjectGenres WHERE projectId = ? AND genreId = "
        "(SELECT id FROM Genre WHERE name = ?)",
        (project_id, name),
    )
    return {"project_id": project_id, "genre": name, "removed": cur.rowcount > 0}


def rename_genre(conn: sqlite3.Connection, name: str, new_name: str) -> dict[str, Any]:
    """Rename a genre, merging into an existing target if one already exists.

    The source is matched by its name exactly as stored (so a mis-cased genre
    such as ``Synthwave`` can be found); the target is normalized to lowercase.
    If a genre with the normalized ``new_name`` already exists, the old genre's
    project memberships are repointed to it and the old genre is deleted (a
    merge); otherwise the row is renamed in place.
    """
    lookup = name.strip()
    new = validators.normalize_genre(new_name)
    src = conn.execute("SELECT id FROM Genre WHERE name = ?", (lookup,)).fetchone()
    if src is None:
        raise NotFoundError(f"No genre named {lookup!r}.")
    src_id = int(src["id"])
    if lookup == new:
        return {"genre": new, "renamed": False, "merged": False}
    dst = conn.execute("SELECT id FROM Genre WHERE name = ?", (new,)).fetchone()
    if dst is None:
        conn.execute(
            "UPDATE Genre SET name = ?, updatedAt = ? WHERE id = ?",
            (new, validators.iso_now(), src_id),
        )
        return {"genre": new, "renamed": True, "merged": False}
    dst_id = int(dst["id"])
    conn.execute(
        "INSERT OR IGNORE INTO ProjectGenres (projectId, genreId, createdAt) "
        "SELECT projectId, ?, createdAt FROM ProjectGenres WHERE genreId = ?",
        (dst_id, src_id),
    )
    conn.execute("DELETE FROM Genre WHERE id = ?", (src_id,))
    return {"genre": new, "renamed": True, "merged": True}


def delete_unused_genre(conn: sqlite3.Connection, name: str) -> dict[str, Any]:
    """Delete a genre from the catalog. Refuses if any project still uses it."""
    genre = validators.normalize_genre(name)
    row = conn.execute("SELECT id FROM Genre WHERE name = ?", (genre,)).fetchone()
    if row is None:
        raise NotFoundError(f"No genre named {genre!r}.")
    genre_id = int(row["id"])
    in_use = conn.execute(
        "SELECT COUNT(*) FROM ProjectGenres WHERE genreId = ?", (genre_id,)
    ).fetchone()[0]
    if in_use:
        raise ValueError(
            f"Genre {genre!r} is still assigned to {in_use} project(s); refusing to delete."
        )
    conn.execute("DELETE FROM Genre WHERE id = ?", (genre_id,))
    return {"genre": genre, "deleted": True}


def assign_tag(
    conn: sqlite3.Connection, project: str | int, tag: str, color: str | None = None
) -> dict[str, Any]:
    project_id = resolve_project_id(conn, project)
    name = validators.normalize_tag(tag)
    hexcolor = validators.validate_color(color) if color else None
    tag_id, created = _get_or_create(conn, "Tag", name, color=hexcolor)
    cur = conn.execute(
        "INSERT OR IGNORE INTO ProjectTags (projectId, tagId, createdAt) VALUES (?, ?, ?)",
        (project_id, tag_id, validators.iso_now()),
    )
    return {
        "project_id": project_id,
        "tag": name,
        "color": hexcolor,
        "tag_created": created,
        "newly_assigned": cur.rowcount > 0,
    }


def remove_tag(conn: sqlite3.Connection, project: str | int, tag: str) -> dict[str, Any]:
    project_id = resolve_project_id(conn, project)
    name = validators.normalize_tag(tag)
    cur = conn.execute(
        "DELETE FROM ProjectTags WHERE projectId = ? AND tagId = "
        "(SELECT id FROM Tag WHERE name = ?)",
        (project_id, name),
    )
    return {"project_id": project_id, "tag": name, "removed": cur.rowcount > 0}


def assign_status(conn: sqlite3.Connection, project: str | int, status: str) -> dict[str, Any]:
    project_id = resolve_project_id(conn, project)
    name = validators.normalize_status(status)
    status_id, created = _get_or_create(conn, "Status", name)
    cur = conn.execute(
        "INSERT OR IGNORE INTO ProjectStatuses (projectId, statusId, createdAt) VALUES (?, ?, ?)",
        (project_id, status_id, validators.iso_now()),
    )
    return {
        "project_id": project_id,
        "status": name,
        "status_created": created,
        "newly_assigned": cur.rowcount > 0,
    }


def remove_status(conn: sqlite3.Connection, project: str | int, status: str) -> dict[str, Any]:
    project_id = resolve_project_id(conn, project)
    name = validators.normalize_status(status)
    cur = conn.execute(
        "DELETE FROM ProjectStatuses WHERE projectId = ? AND statusId = "
        "(SELECT id FROM Status WHERE name = ?)",
        (project_id, name),
    )
    return {"project_id": project_id, "status": name, "removed": cur.rowcount > 0}


def set_key(
    conn: sqlite3.Connection, project: str | int, key: str, track_id: int | None = None
) -> dict[str, Any]:
    valid_key = validators.validate_key(key)
    tid = resolve_track_id(conn, project, track_id)
    conn.execute(
        "UPDATE Track SET key = ?, updatedAt = ? WHERE id = ?",
        (valid_key, validators.iso_now(), tid),
    )
    return {"track_id": tid, "key": valid_key}


_PROJECT_FIELD_SETTERS = {
    "tier": validators.validate_tier,
    "progress": validators.validate_progress,
    "editorNotes": lambda v: v,
}


def set_project_field(
    conn: sqlite3.Connection, project: str | int, field: str, value: str
) -> dict[str, Any]:
    if field not in _PROJECT_FIELD_SETTERS:
        raise ValueError(
            f"Field {field!r} is not editable. Allowed: {', '.join(_PROJECT_FIELD_SETTERS)}."
        )
    project_id = resolve_project_id(conn, project)
    normalized = _PROJECT_FIELD_SETTERS[field](value)
    conn.execute(
        f'UPDATE Project SET "{field}" = ?, updatedAt = ? WHERE id = ?',
        (normalized, validators.iso_now(), project_id),
    )
    return {"project_id": project_id, "field": field, "value": normalized}


def create_tag(conn: sqlite3.Connection, name: str, color: str | None = None) -> dict[str, Any]:
    tag_name = validators.normalize_tag(name)
    hexcolor = validators.validate_color(color) if color else None
    tag_id, created = _get_or_create(conn, "Tag", tag_name, color=hexcolor)
    return {"tag_id": tag_id, "tag": tag_name, "color": hexcolor, "created": created}


def recolor_tag(conn: sqlite3.Connection, name: str, color: str) -> dict[str, Any]:
    tag_name = validators.normalize_tag(name)
    hexcolor = validators.validate_color(color)
    cur = conn.execute(
        "UPDATE Tag SET color = ?, updatedAt = ? WHERE name = ?",
        (hexcolor, validators.iso_now(), tag_name),
    )
    if cur.rowcount == 0:
        raise NotFoundError(f"No tag named {tag_name!r}.")
    return {"tag": tag_name, "color": hexcolor}


def delete_unused_tag(conn: sqlite3.Connection, name: str) -> dict[str, Any]:
    tag_name = validators.normalize_tag(name)
    row = conn.execute("SELECT id FROM Tag WHERE name = ?", (tag_name,)).fetchone()
    if row is None:
        raise NotFoundError(f"No tag named {tag_name!r}.")
    tag_id = int(row["id"])
    in_use = conn.execute(
        "SELECT COUNT(*) FROM ProjectTags WHERE tagId = ?", (tag_id,)
    ).fetchone()[0]
    if in_use:
        raise ValueError(
            f"Tag {tag_name!r} is still assigned to {in_use} project(s); refusing to delete."
        )
    conn.execute("DELETE FROM Tag WHERE id = ?", (tag_id,))
    return {"tag": tag_name, "deleted": True}
