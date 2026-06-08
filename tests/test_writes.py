import re

import pytest

from makid_mcp import repository
from makid_mcp.db import read_connection, write_transaction

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")


def _do(db_path, fn):
    with write_transaction(db_path) as conn:
        return fn(conn)


def test_assign_genre_creates_and_links(db_path):
    res = _do(db_path, lambda c: repository.assign_genre(c, "Crimson Tide", "Drum & Bass"))
    assert res["genre"] == "drum & bass"
    assert res["genre_created"] is True
    assert res["newly_assigned"] is True
    with read_connection(db_path) as c:
        proj = repository.get_project(c, "Crimson Tide")
    assert "drum & bass" in proj["genres"]


def test_assign_genre_is_idempotent(db_path):
    _do(db_path, lambda c: repository.assign_genre(c, "Aurora", "synthwave"))
    res = _do(db_path, lambda c: repository.assign_genre(c, "Aurora", "synthwave"))
    assert res["newly_assigned"] is False
    with read_connection(db_path) as c:
        rows = c.execute(
            "SELECT COUNT(*) FROM ProjectGenres pg JOIN Genre g ON g.id=pg.genreId "
            "WHERE pg.projectId=1 AND g.name='synthwave'"
        ).fetchone()[0]
    assert rows == 1  # no duplicate join row


def test_assign_tag_uses_iso_timestamp_and_color(db_path):
    res = _do(db_path, lambda c: repository.assign_tag(c, "Borealis", "moody", "abcdef"))
    assert res["tag"] == "Moody"
    assert res["color"] == "#ABCDEF"
    with read_connection(db_path) as c:
        ts = c.execute("SELECT createdAt FROM Tag WHERE name='Moody'").fetchone()[0]
        join_ts = c.execute(
            "SELECT createdAt FROM ProjectTags WHERE tagId=(SELECT id FROM Tag WHERE name='Moody')"
        ).fetchone()[0]
    assert ISO_RE.match(ts)
    assert ISO_RE.match(join_ts)


def test_set_key_validates(db_path):
    res = _do(db_path, lambda c: repository.set_key(c, "Borealis", "Am"))
    assert res["key"] == "Am"
    with read_connection(db_path) as c:
        assert c.execute("SELECT key FROM Track WHERE id=2").fetchone()[0] == "Am"
    with pytest.raises(ValueError):
        _do(db_path, lambda c: repository.set_key(c, "Borealis", "H minor"))


def test_set_key_requires_track_for_ambiguous_project(db_path):
    with pytest.raises(repository.AmbiguousError):
        _do(db_path, lambda c: repository.set_key(c, "Crimson Tide", "C"))
    res = _do(db_path, lambda c: repository.set_key(c, "Crimson Tide", "C", track_id=4))
    assert res["track_id"] == 4


def test_set_project_field_enum_and_whitelist(db_path):
    res = _do(db_path, lambda c: repository.set_project_field(c, "Aurora", "tier", "s"))
    assert res["value"] == "S"
    with pytest.raises(ValueError):
        _do(db_path, lambda c: repository.set_project_field(c, "Aurora", "path", "/x"))


def test_delete_unused_tag_refuses_when_in_use(db_path):
    with pytest.raises(ValueError, match="still assigned"):
        _do(db_path, lambda c: repository.delete_unused_tag(c, "Chill"))
    res = _do(db_path, lambda c: repository.delete_unused_tag(c, "Dark"))
    assert res["deleted"] is True


def test_delete_unused_genre(db_path):
    # 'metal' is used by Borealis → refuse; an unused genre deletes.
    with pytest.raises(ValueError, match="still assigned"):
        _do(db_path, lambda c: repository.delete_unused_genre(c, "metal"))
    _do(db_path, lambda c: repository.assign_genre(c, "Aurora", "Throwaway"))
    _do(db_path, lambda c: repository.remove_genre(c, "Aurora", "Throwaway"))
    res = _do(db_path, lambda c: repository.delete_unused_genre(c, "Throwaway"))
    assert res["deleted"] is True


def test_rename_genre_in_place(db_path):
    res = _do(db_path, lambda c: repository.rename_genre(c, "synthwave", "Chillwave"))
    assert res == {"genre": "chillwave", "renamed": True, "merged": False}
    with read_connection(db_path) as c:
        assert "chillwave" in repository.get_project(c, "Aurora")["genres"]


def test_rename_genre_finds_miscased_source(db_path):
    # Regression: a mis-cased genre must be matched by its stored name
    # (normalizing the source first would fail to find it).
    with write_transaction(db_path) as c:
        c.execute("INSERT INTO Genre (name, createdAt, updatedAt) VALUES ('Bigband', '', '')")
    res = _do(db_path, lambda c: repository.rename_genre(c, "Bigband", "bigband"))
    assert res == {"genre": "bigband", "renamed": True, "merged": False}
    with read_connection(db_path) as c:
        names = {r["name"] for r in c.execute("SELECT name FROM Genre")}
    assert "Bigband" not in names and "bigband" in names


def test_rename_genre_merges_into_existing(db_path):
    # Give Aurora a second genre, then merge 'synthwave' into 'metal'.
    res = _do(db_path, lambda c: repository.rename_genre(c, "synthwave", "Metal"))
    assert res["merged"] is True
    with read_connection(db_path) as c:
        # 'synthwave' is gone; Aurora now carries 'metal'; no duplicate join rows.
        assert c.execute("SELECT COUNT(*) FROM Genre WHERE name='synthwave'").fetchone()[0] == 0
        assert "metal" in repository.get_project(c, "Aurora")["genres"]
        dup = c.execute(
            "SELECT projectId, COUNT(*) c FROM ProjectGenres GROUP BY projectId, genreId "
            "HAVING c > 1"
        ).fetchall()
    assert dup == []


def test_recolor_tag(db_path):
    res = _do(db_path, lambda c: repository.recolor_tag(c, "Chill", "#000000"))
    assert res["color"] == "#000000"
    with pytest.raises(repository.NotFoundError):
        _do(db_path, lambda c: repository.recolor_tag(c, "Ghost", "#000000"))


def test_rollback_on_error_leaves_db_unchanged(db_path):
    with read_connection(db_path) as c:
        before = c.execute("SELECT COUNT(*) FROM Tag").fetchone()[0]

    def bad(conn):
        repository.assign_tag(conn, "Aurora", "WillRollback")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        _do(db_path, bad)
    with read_connection(db_path) as c:
        after = c.execute("SELECT COUNT(*) FROM Tag").fetchone()[0]
    assert before == after  # transaction rolled back the new tag
