import sqlite3

import pytest

from makid_mcp.db import DatabaseError, read_connection, verify_schema


def test_verify_schema_accepts_fixture(read_conn):
    verify_schema(read_conn)  # should not raise


def test_read_connection_rejects_non_makid_db(tmp_path):
    bogus = tmp_path / "not-makid.db"
    conn = sqlite3.connect(bogus)
    conn.execute("CREATE TABLE something (id INTEGER)")
    conn.commit()
    conn.close()
    with pytest.raises(DatabaseError, match="does not look like a MAKID"):
        with read_connection(bogus):
            pass


def test_read_connection_missing_file(tmp_path):
    with pytest.raises(DatabaseError, match="not found"):
        with read_connection(tmp_path / "absent.db"):
            pass
