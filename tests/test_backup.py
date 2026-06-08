from makid_mcp import backup


def test_create_backup_copies_and_returns_path(db_path, tmp_path):
    backup_dir = tmp_path / "backups"
    dest = backup.create_backup(db_path, backup_dir, keep=10)
    assert dest.exists()
    assert dest.read_bytes() == db_path.read_bytes()
    assert ".bak-" in dest.name


def test_retention_keeps_only_newest(db_path, tmp_path):
    backup_dir = tmp_path / "backups"
    # Simulate 5 historical backups with sortable names.
    for stamp in ["20260101-000001", "20260101-000002", "20260101-000003", "20260101-000004"]:
        (backup_dir).mkdir(exist_ok=True)
        (backup_dir / f"{db_path.name}.bak-{stamp}").write_bytes(b"old")
    backup.create_backup(db_path, backup_dir, keep=2)
    remaining = backup.list_backups(db_path, backup_dir)
    assert len(remaining) == 2
    # Newest retained is the one just created (today > 2026-01-01).
    assert remaining[0].read_bytes() == db_path.read_bytes()


def test_list_backups_newest_first(db_path, tmp_path):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    for stamp in ["20260101-000001", "20260301-120000", "20260201-090000"]:
        (backup_dir / f"{db_path.name}.bak-{stamp}").write_bytes(b"x")
    names = [p.name for p in backup.list_backups(db_path, backup_dir)]
    assert names[0].endswith("20260301-120000")
    assert names[-1].endswith("20260101-000001")
