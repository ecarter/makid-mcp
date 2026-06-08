# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] — 2026-06-08

Initial release.

### Added

- MCP server (Python + FastMCP) for the MAKID catalog database.
- **Read tools:** `list_projects` (filter by genre/tag/status/tier/progress/key/BPM/name),
  `get_project`, `list_genres`, `list_tags`, `list_statuses`, `stats`, and a read-only
  `query_sql`.
- **Write tools:** `assign_genre`/`remove_genre`, `rename_genre` (merge-aware),
  `delete_unused_genre`, `assign_tag`/`remove_tag`, `assign_status`/`remove_status`,
  `set_key`, `set_project_field`, `create_tag`/`recolor_tag`/`delete_unused_tag`,
  `list_backups`/`restore_backup`.
- Prisma-compatible writes: ISO-8601 timestamps, lowercase genres, Capitalized tags,
  validated 24-value keys, idempotent join rows.
- Safety: automatic pre-write backups with retention, single-transaction writes with
  foreign-key enforcement, a MAKID-schema guard, a SELECT-only raw-query guard, and a
  warning (or hard block via `MAKID_BLOCK_WHEN_RUNNING`) when MAKID is running.

[0.1.0]: https://github.com/ecarter/makid-mcp/releases/tag/v0.1.0
