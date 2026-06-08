"""Synthetic MAKID-shaped SQLite fixture — contains NO personal data.

The schema mirrors the subset of MAKID's real tables that makid-mcp touches
(verified against MAKID 0.7.2), including the UNIQUE name indexes and foreign
keys that the write paths rely on.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

SCHEMA = """
CREATE TABLE "Project" (
    "id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "archived" BOOLEAN NOT NULL DEFAULT false,
    "missing" BOOLEAN NOT NULL DEFAULT false,
    "progress" TEXT,
    "name" TEXT NOT NULL,
    "tier" TEXT,
    "editorNotes" TEXT,
    "path" TEXT,
    "primaryTrackId" INTEGER
);
CREATE UNIQUE INDEX "Project_path_key" ON "Project"("path");

CREATE TABLE "Track" (
    "id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "tempo" REAL NOT NULL,
    "numScenes" INTEGER NOT NULL,
    "numTracks" INTEGER NOT NULL,
    "name" TEXT NOT NULL,
    "key" TEXT,
    "fileId" INTEGER
);

CREATE TABLE "Ableton" (
    "id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "abletonMinorVersion" TEXT NOT NULL,
    "abletonMajorVersion" TEXT NOT NULL,
    "abletonCreator" TEXT NOT NULL,
    "trackId" INTEGER NOT NULL,
    CONSTRAINT "Ableton_trackId_fkey" FOREIGN KEY ("trackId") REFERENCES "Track" ("id") ON DELETE CASCADE ON UPDATE CASCADE
);
CREATE UNIQUE INDEX "Ableton_trackId_key" ON "Ableton"("trackId");

CREATE TABLE "Genre" (
    "id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "name" TEXT NOT NULL
);
CREATE UNIQUE INDEX "Genre_name_key" ON "Genre"("name");

CREATE TABLE "Tag" (
    "id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "name" TEXT NOT NULL,
    "color" TEXT
);
CREATE UNIQUE INDEX "Tag_name_key" ON "Tag"("name");

CREATE TABLE "Status" (
    "id" INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "name" TEXT NOT NULL
);
CREATE UNIQUE INDEX "Status_name_key" ON "Status"("name");

CREATE TABLE "ProjectTracks" (
    "projectId" INTEGER NOT NULL,
    "trackId" INTEGER NOT NULL,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY ("projectId", "trackId"),
    CONSTRAINT fk_p FOREIGN KEY ("projectId") REFERENCES "Project" ("id") ON DELETE CASCADE,
    CONSTRAINT fk_t FOREIGN KEY ("trackId") REFERENCES "Track" ("id") ON DELETE CASCADE
);

CREATE TABLE "ProjectGenres" (
    "projectId" INTEGER NOT NULL,
    "genreId" INTEGER NOT NULL,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY ("projectId", "genreId"),
    CONSTRAINT fk_p FOREIGN KEY ("projectId") REFERENCES "Project" ("id") ON DELETE CASCADE,
    CONSTRAINT fk_g FOREIGN KEY ("genreId") REFERENCES "Genre" ("id") ON DELETE CASCADE
);

CREATE TABLE "ProjectTags" (
    "projectId" INTEGER NOT NULL,
    "tagId" INTEGER NOT NULL,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY ("projectId", "tagId"),
    CONSTRAINT fk_p FOREIGN KEY ("projectId") REFERENCES "Project" ("id") ON DELETE CASCADE,
    CONSTRAINT fk_t FOREIGN KEY ("tagId") REFERENCES "Tag" ("id") ON DELETE CASCADE
);

CREATE TABLE "ProjectStatuses" (
    "projectId" INTEGER NOT NULL,
    "statusId" INTEGER NOT NULL,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY ("projectId", "statusId"),
    CONSTRAINT fk_p FOREIGN KEY ("projectId") REFERENCES "Project" ("id") ON DELETE CASCADE,
    CONSTRAINT fk_s FOREIGN KEY ("statusId") REFERENCES "Status" ("id") ON DELETE CASCADE
);
"""

# Synthetic rows. Project 4/5 share a name to exercise ambiguous-name resolution;
# project 3 has two tracks and no primary to exercise ambiguous-track resolution.
SEED = """
INSERT INTO Genre (id, name) VALUES (1, 'synthwave'), (2, 'metal');
INSERT INTO Tag (id, name, color) VALUES (1, 'Chill', '#6495ED'), (2, 'Dark', '#8E7CC3');
INSERT INTO Status (id, name) VALUES (1, 'COMPOSITION'), (2, 'master');

INSERT INTO Track (id, tempo, numScenes, numTracks, name, key, fileId) VALUES
    (1, 120.0, 4, 8, 'aurora.als', 'Cm', 1),
    (2, 140.0, 2, 12, 'borealis.als', NULL, 2),
    (3, 90.0, 1, 4, 'crimson-a.als', NULL, 3),
    (4, 90.0, 1, 4, 'crimson-b.als', NULL, 4);

INSERT INTO Ableton (abletonMinorVersion, abletonMajorVersion, abletonCreator, trackId)
    VALUES ('0', '11', 'Ableton Live 11.0', 1);

INSERT INTO Project (id, name, tier, progress, path, primaryTrackId) VALUES
    (1, 'Aurora', 'A', 'IDEATION', '/synthetic/aurora', 1),
    (2, 'Borealis', 'B', 'COMPLETED', '/synthetic/borealis', 2),
    (3, 'Crimson Tide', 'C', 'IN_PROGRESS', '/synthetic/crimson', NULL),
    (4, 'Echo', NULL, NULL, '/synthetic/echo1', NULL),
    (5, 'Echo', NULL, NULL, '/synthetic/echo2', NULL);

INSERT INTO ProjectTracks (projectId, trackId) VALUES (1, 1), (2, 2), (3, 3), (3, 4);
INSERT INTO ProjectGenres (projectId, genreId) VALUES (1, 1), (2, 2);
INSERT INTO ProjectTags (projectId, tagId) VALUES (1, 1);
INSERT INTO ProjectStatuses (projectId, statusId) VALUES (1, 1);
"""


def build_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SCHEMA)
        conn.executescript(SEED)
        conn.commit()
    finally:
        conn.close()


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    """A fresh synthetic MAKID.db for each test."""
    path = tmp_path / "MAKID.db"
    build_db(path)
    return path


@pytest.fixture()
def read_conn(db_path: Path):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
