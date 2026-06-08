import pytest

from makid_mcp import repository
from makid_mcp.db import assert_readonly_sql


def test_list_projects_all(read_conn):
    projects = repository.list_projects(read_conn)
    names = {p["name"] for p in projects}
    assert {"Aurora", "Borealis", "Crimson Tide"} <= names


def test_list_projects_filter_by_genre(read_conn):
    projects = repository.list_projects(read_conn, genre="Synthwave")
    assert [p["name"] for p in projects] == ["Aurora"]


def test_list_projects_filter_by_key_and_bpm(read_conn):
    assert [p["name"] for p in repository.list_projects(read_conn, key="Cm")] == ["Aurora"]
    bpm = repository.list_projects(read_conn, bpm_min=130, bpm_max=150)
    assert [p["name"] for p in bpm] == ["Borealis"]


def test_get_project_inlines_associations(read_conn):
    proj = repository.get_project(read_conn, "Aurora")
    assert proj["genres"] == ["synthwave"]
    assert proj["tags"] == [{"name": "Chill", "color": "#6495ED"}]
    assert proj["statuses"] == ["COMPOSITION"]
    assert proj["tracks"][0]["key"] == "Cm"
    assert proj["tracks"][0]["live_version"] == "11.0"


def test_resolve_project_ambiguous_name(read_conn):
    with pytest.raises(repository.AmbiguousError):
        repository.resolve_project_id(read_conn, "Echo")


def test_resolve_project_not_found(read_conn):
    with pytest.raises(repository.NotFoundError):
        repository.resolve_project_id(read_conn, "Nonexistent")


def test_resolve_track_ambiguous_when_multi_track_no_primary(read_conn):
    with pytest.raises(repository.AmbiguousError):
        repository.resolve_track_id(read_conn, "Crimson Tide", None)


def test_catalog_counts(read_conn):
    genres = {g["name"]: g["usage"] for g in repository.list_genres(read_conn)}
    assert genres["synthwave"] == 1
    tags = {t["name"]: t for t in repository.list_tags(read_conn)}
    assert tags["Chill"]["color"] == "#6495ED"
    assert tags["Dark"]["usage"] == 0


def test_stats_counts(read_conn):
    s = repository.stats(read_conn)
    assert s["projects"] == 5
    assert s["ungenred_projects"] == 3  # Crimson, Echo, Echo
    assert s["key_distribution"] == {"Cm": 1}


def test_query_sql_returns_rows(read_conn):
    out = repository.query_sql(read_conn, "SELECT name FROM Genre ORDER BY name")
    assert out["columns"] == ["name"]
    assert {r["name"] for r in out["rows"]} == {"metal", "synthwave"}


@pytest.mark.parametrize(
    "bad",
    [
        "DELETE FROM Genre",
        "SELECT 1; DROP TABLE Genre",
        "UPDATE Tag SET color='#000000'",
        "PRAGMA table_info(Genre)",
        "",
    ],
)
def test_readonly_guard_rejects(bad):
    with pytest.raises(ValueError):
        assert_readonly_sql(bad)
