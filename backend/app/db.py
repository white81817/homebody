"""SQLite persistence (stdlib sqlite3, WAL). Short transactions only.

Tables
- catalog           furniture records with stable source identity
- projects          one row per project; plan JSON + optimistic version
- extraction_cache  raw provider output keyed by (pixel sha, provider, model, prompt)
- usage_counters    persistent spend counters (survive restarts)
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog (
    id TEXT PRIMARY KEY,
    slug TEXT UNIQUE NOT NULL,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    search_text TEXT NOT NULL,
    item_json TEXT NOT NULL,
    UNIQUE(source, external_id)
);
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    edit_token_hash TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    plan_json TEXT NOT NULL,
    image_id TEXT,
    image_sha256 TEXT,
    image_width INTEGER,
    image_height INTEGER,
    raw_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS extraction_cache (
    key TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS extraction_cache_project ON extraction_cache(project_id);
CREATE TABLE IF NOT EXISTS usage_counters (
    scope TEXT NOT NULL,
    key TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (scope, key)
);
"""


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=10000")
        try:
            yield c
        finally:
            c.close()

    def ping(self) -> bool:
        try:
            with self.conn() as c:
                c.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    # --- projects ----------------------------------------------------------
    def create_project(self, pid: str, name: str, token_hash: str, plan_json: str, now: str) -> None:
        with self.conn() as c:
            c.execute(
                "INSERT INTO projects (id, name, edit_token_hash, version, plan_json, created_at,"
                " updated_at) VALUES (?, ?, ?, 1, ?, ?, ?)",
                (pid, name, token_hash, plan_json, now, now),
            )

    def get_project(self, pid: str) -> dict[str, Any] | None:
        with self.conn() as c:
            row = c.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
        return dict(row) if row else None

    def save_plan(self, pid: str, expected_version: int, plan_json: str, name: str, now: str) -> int | None:
        """Atomic optimistic update. Returns the new version, or None on conflict."""
        with self.conn() as c:
            row = c.execute(
                "UPDATE projects SET plan_json = ?, name = ?, version = version + 1, updated_at = ?"
                " WHERE id = ? AND version = ? RETURNING version",
                (plan_json, name, now, pid, expected_version),
            ).fetchone()
        return int(row["version"]) if row else None

    def set_image(self, pid: str, image_id: str, sha: str, width: int, height: int, now: str) -> str | None:
        """Attach a new image; returns the previous image id. Clears stored observations."""
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT image_id FROM projects WHERE id = ?", (pid,)).fetchone()
            if row is None:
                c.execute("ROLLBACK")
                raise KeyError(pid)
            c.execute(
                "UPDATE projects SET image_id = ?, image_sha256 = ?, image_width = ?,"
                " image_height = ?, raw_json = NULL, updated_at = ? WHERE id = ?",
                (image_id, sha, width, height, now, pid),
            )
            c.execute("COMMIT")
        return row["image_id"]

    def set_raw(self, pid: str, image_sha: str, raw_json: str) -> bool:
        """Store observations only if the image hasn't changed meanwhile."""
        with self.conn() as c:
            cur = c.execute(
                "UPDATE projects SET raw_json = ? WHERE id = ? AND image_sha256 = ?",
                (raw_json, pid, image_sha),
            )
        return cur.rowcount == 1

    def delete_project(self, pid: str) -> bool:
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            cur = c.execute("DELETE FROM projects WHERE id = ?", (pid,))
            c.execute("DELETE FROM extraction_cache WHERE project_id = ?", (pid,))
            c.execute("DELETE FROM usage_counters WHERE scope = 'project' AND key = ?", (pid,))
            c.execute("COMMIT")
        return cur.rowcount == 1

    # --- extraction cache --------------------------------------------------
    def cache_get(self, key: str) -> str | None:
        with self.conn() as c:
            row = c.execute("SELECT raw_json FROM extraction_cache WHERE key = ?", (key,)).fetchone()
        return row["raw_json"] if row else None

    def cache_put(
        self, key: str, project_id: str, provider: str, model: str, raw_json: str, now: str
    ) -> None:
        with self.conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO extraction_cache (key, project_id, provider, model,"
                " raw_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (key, project_id, provider, model, raw_json, now),
            )

    # --- spend counters ----------------------------------------------------
    def reserve_extraction(
        self, project_id: str, day: str, project_limit: int, daily_limit: int
    ) -> str | None:
        """Atomically reserve one provider call. Returns the exhausted scope, or None if ok."""
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                proj = c.execute(
                    "SELECT count FROM usage_counters WHERE scope = 'project' AND key = ?",
                    (project_id,),
                ).fetchone()
                if proj and proj["count"] >= project_limit:
                    c.execute("ROLLBACK")
                    return "project"
                daily = c.execute(
                    "SELECT count FROM usage_counters WHERE scope = 'day' AND key = ?", (day,)
                ).fetchone()
                if daily and daily["count"] >= daily_limit:
                    c.execute("ROLLBACK")
                    return "day"
                for scope, key in (("project", project_id), ("day", day)):
                    c.execute(
                        "INSERT INTO usage_counters (scope, key, count) VALUES (?, ?, 1)"
                        " ON CONFLICT(scope, key) DO UPDATE SET count = count + 1",
                        (scope, key),
                    )
                c.execute("COMMIT")
                return None
            except BaseException:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                raise

    def usage(self, scope: str, key: str) -> int:
        with self.conn() as c:
            row = c.execute(
                "SELECT count FROM usage_counters WHERE scope = ? AND key = ?", (scope, key)
            ).fetchone()
        return int(row["count"]) if row else 0
