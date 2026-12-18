"""SQLite persistence (stdlib sqlite3, WAL). Short transactions only.

Tables
- catalog           furniture records with stable source identity
- projects          one row per project; plan JSON + optimistic version
- extraction_cache  raw provider output keyed by (project, pixel sha, provider, model, prompt)
- usage_counters    persistent spend counters (survive restarts)
- jobs, assets      async reconstruction / 3D model jobs and their stored files
- accounts, credit_ledger (append-only), credit_reservations, payment_orders,
  payment_events    wallets and credits (see app/billing)
- audit_log         security events with keyed-hash identifiers only (no PII, names or files)
"""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS custom_furniture (
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL, name_zh TEXT NOT NULL,
 room_group TEXT NOT NULL, category TEXT NOT NULL, width_mm INTEGER NOT NULL,
 depth_mm INTEGER NOT NULL, height_mm INTEGER NOT NULL, color_hex TEXT, material TEXT,
 glb_key TEXT NOT NULL, thumb_key TEXT NOT NULL, model_used TEXT, vertex_count INTEGER,
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS custom_project ON custom_furniture(project_id);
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
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    account_id TEXT,
    reservation_id TEXT,
    idempotency_key TEXT,
    plan_version INTEGER,
    input_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(project_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS jobs_project ON jobs(project_id, created_at);
CREATE INDEX IF NOT EXISTS jobs_account_status ON jobs(account_id, status);
CREATE TABLE IF NOT EXISTS assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    job_id TEXT,
    kind TEXT NOT NULL,
    filename TEXT NOT NULL,
    content_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS assets_project ON assets(project_id);
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL,
    plan TEXT NOT NULL DEFAULT 'free',
    plan_expires_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS credit_ledger (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL,
    delta INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    kind TEXT NOT NULL,
    feature TEXT,
    ref TEXT,
    idempotency_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS credit_ledger_account ON credit_ledger(account_id, seq);
CREATE TRIGGER IF NOT EXISTS credit_ledger_no_update BEFORE UPDATE ON credit_ledger
BEGIN SELECT RAISE(ABORT, 'credit_ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS credit_ledger_no_delete BEFORE DELETE ON credit_ledger
BEGIN SELECT RAISE(ABORT, 'credit_ledger is append-only'); END;
CREATE TABLE IF NOT EXISTS credit_reservations (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    feature TEXT NOT NULL,
    credits INTEGER NOT NULL,
    status TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    ref TEXT,
    reason TEXT,
    created_at TEXT NOT NULL,
    settled_at TEXT
);
CREATE TABLE IF NOT EXISTS payment_orders (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    product_id TEXT NOT NULL,
    credits INTEGER NOT NULL,
    amount_twd INTEGER NOT NULL,
    status TEXT NOT NULL,
    provider_txn_id TEXT,
    created_at TEXT NOT NULL,
    paid_at TEXT
);
CREATE TABLE IF NOT EXISTS payment_events (
    provider TEXT NOT NULL,
    event_key TEXT NOT NULL,
    order_id TEXT,
    outcome TEXT NOT NULL,
    received_at TEXT NOT NULL,
    PRIMARY KEY (provider, event_key)
);
CREATE TABLE IF NOT EXISTS audit_log (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    event TEXT NOT NULL,
    outcome TEXT NOT NULL,
    project TEXT,
    account TEXT,
    ip TEXT,
    request_id TEXT,
    detail TEXT
);
CREATE INDEX IF NOT EXISTS audit_log_at ON audit_log(at);
"""

MIGRATIONS = [
    # (table, column, DDL) — additive only; applied when the column is missing.
    ("catalog", "retired", "ALTER TABLE catalog ADD COLUMN retired INTEGER NOT NULL DEFAULT 0"),
    ("projects", "account_id", "ALTER TABLE projects ADD COLUMN account_id TEXT"),
    ("projects", "last_access_at", "ALTER TABLE projects ADD COLUMN last_access_at TEXT"),
]

ACTIVE_JOB_STATES = ("queued", "running")


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=True)
        path.chmod(0o600)
        with self.conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
            for table, column, ddl in MIGRATIONS:
                cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
                if column not in cols:
                    c.execute(ddl)

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=10000")
        c.execute("PRAGMA secure_delete=ON")  # deleted plans/room names are zeroed, not left in free pages
        try:
            yield c
        finally:
            c.close()

    def create_custom_furniture(self, row):
        with self.conn() as c:
            c.execute(
                """INSERT INTO custom_furniture SELECT :id,:project_id,:name_zh,:room_group,:category,
             :width_mm,:depth_mm,:height_mm,:color_hex,:material,:glb_key,:thumb_key,:model_used,
             :vertex_count,:created_at WHERE EXISTS(SELECT 1 FROM projects WHERE id=:project_id)""",
                row,
            )

    def list_custom_furniture(self, project_id):
        with self.conn() as c:
            return [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM custom_furniture WHERE project_id=? ORDER BY created_at DESC",
                    (project_id,),
                )
            ]

    def get_custom_furniture(self, project_id, item_id):
        with self.conn() as c:
            r = c.execute(
                "SELECT * FROM custom_furniture WHERE project_id=? AND id=?", (project_id, item_id)
            ).fetchone()
            return dict(r) if r else None

    def delete_custom_furniture(self, project_id, item_id):
        with self.conn() as c:
            return c.execute(
                "DELETE FROM custom_furniture WHERE project_id=? AND id=?", (project_id, item_id)
            ).rowcount

    def count_photo3d_jobs_today(self):
        with self.conn() as c:
            return c.execute(
                "SELECT COUNT(*) FROM jobs WHERE kind='photo3d' AND date(created_at)=date('now')"
            ).fetchone()[0]

    def count_photo3d_jobs_project(self, project_id):
        with self.conn() as c:
            return c.execute(
                "SELECT COUNT(*) FROM jobs WHERE kind='photo3d' AND project_id=?", (project_id,)
            ).fetchone()[0]

    def ping(self) -> bool:
        try:
            with self.conn() as c:
                c.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    # --- projects ----------------------------------------------------------
    def create_project(
        self, pid: str, name: str, token_hash: str, plan_json: str, now: str, account_id: str | None = None
    ) -> None:
        with self.conn() as c:
            c.execute(
                "INSERT INTO projects (id, name, edit_token_hash, version, plan_json, created_at,"
                " updated_at, account_id) VALUES (?, ?, ?, 1, ?, ?, ?, ?)",
                (pid, name, token_hash, plan_json, now, now, account_id),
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

    def set_token_hash(self, pid: str, old_hash: str, new_hash: str) -> bool:
        """Compare-and-swap the edit token hash (rotation revokes the old token)."""
        with self.conn() as c:
            cur = c.execute(
                "UPDATE projects SET edit_token_hash = ? WHERE id = ? AND edit_token_hash = ?",
                (new_hash, pid, old_hash),
            )
        return cur.rowcount == 1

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

    def publish_extraction(
        self,
        pid: str,
        image_sha: str,
        record: str,
        key: str,
        provider: str,
        model: str,
        local_raw: str,
        now: str,
        reservation_id: str | None,
    ) -> bool | None:
        """Publish only usable results. The first successful waiter pays once.
        Return True for a cache hit, None for a deleted or replaced image.
        """
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            cur = c.execute(
                "UPDATE projects SET raw_json = ? WHERE id = ? AND image_sha256 = ?",
                (record, pid, image_sha),
            )
            if cur.rowcount != 1:
                c.execute("ROLLBACK")
                return None
            cached = (
                c.execute(
                    "INSERT INTO extraction_cache (key, project_id, provider, model, raw_json, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(key) DO NOTHING",
                    (key, pid, provider, model, local_raw, now),
                ).rowcount
                == 0
            )
            if not cached and reservation_id is not None:
                settled = c.execute(
                    "UPDATE credit_reservations SET status='committed', settled_at=?"
                    " WHERE id=? AND ref=? AND status='held' AND feature='floorplan_extract'",
                    (now, reservation_id, pid),
                )
                if settled.rowcount != 1:
                    raise RuntimeError("Missing extraction reservation")
            c.execute("COMMIT")
            return cached

    def delete_project(self, pid: str, *, inactive_before: tuple[str, str] | None = None) -> bool:
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if inactive_before is not None:
                # Recheck in the delete transaction: the selection may be stale.
                eligible = c.execute(
                    "SELECT 1 FROM projects WHERE id=? AND MAX(updated_at, COALESCE(last_access_at,''))"
                    " < CASE WHEN account_id IS NULL THEN ? ELSE ? END"
                    " AND NOT EXISTS (SELECT 1 FROM jobs WHERE project_id=?"
                    " AND status IN ('queued','running'))",
                    (pid, *inactive_before, pid),
                ).fetchone()
                if not eligible:
                    c.execute("ROLLBACK")
                    return False
            c.execute("DELETE FROM custom_furniture WHERE project_id=?", (pid,))
            cur = c.execute("DELETE FROM projects WHERE id = ?", (pid,))
            c.execute("DELETE FROM extraction_cache WHERE project_id = ?", (pid,))
            c.execute(
                "DELETE FROM usage_counters WHERE scope IN ('project', 'recon_project', 'layout_project')"
                " AND key = ?",
                (pid,),
            )
            c.execute("DELETE FROM assets WHERE project_id = ?", (pid,))
            c.execute("DELETE FROM jobs WHERE project_id = ?", (pid,))
            c.execute("COMMIT")
            # Old page images of the deleted rows also live in the WAL until a checkpoint.
            with contextlib.suppress(sqlite3.Error):
                c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return cur.rowcount == 1

    # --- extraction cache --------------------------------------------------
    def cache_get(self, key: str) -> str | None:
        with self.conn() as c:
            row = c.execute("SELECT raw_json FROM extraction_cache WHERE key = ?", (key,)).fetchone()
        return row["raw_json"] if row else None

    # --- spend counters ----------------------------------------------------
    def reserve_extraction(
        self, project_id: str, day: str, project_limit: int, daily_limit: int
    ) -> str | None:
        """Atomically reserve one provider call. Returns the exhausted scope, or None if ok."""
        return self.reserve_usage([("project", project_id, project_limit), ("day", day, daily_limit)])

    def reserve_usage(self, limits: list[tuple[str, str, int]]) -> str | None:
        """Atomically increment every ``(scope, key)`` counter, or none of them.

        Returns the first scope whose ``limit`` is already reached, or None on success.
        """
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                for scope, key, limit in limits:
                    if (
                        scope in ("project", "recon_project", "layout_project")
                        and not c.execute("SELECT 1 FROM projects WHERE id=?", (key,)).fetchone()
                    ):
                        c.execute("ROLLBACK")
                        return "deleted"
                    row = c.execute(
                        "SELECT count FROM usage_counters WHERE scope = ? AND key = ?", (scope, key)
                    ).fetchone()
                    if limit <= 0 or (row and row["count"] >= limit):
                        c.execute("ROLLBACK")
                        return scope
                for scope, key, _ in limits:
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

    # --- jobs ----------------------------------------------------------------
    def create_job(self, job: dict[str, Any]) -> dict[str, Any]:
        """Insert a job; with an idempotency key already used on this project, return that job."""
        cols = ", ".join(job)
        marks = ", ".join("?" for _ in job)
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM projects WHERE id=?", (job["project_id"],)).fetchone():
                raise KeyError("project deleted")
            try:
                c.execute(f"INSERT INTO jobs ({cols}) VALUES ({marks})", tuple(job.values()))
            except sqlite3.IntegrityError:
                row = c.execute(
                    "SELECT * FROM jobs WHERE project_id = ? AND idempotency_key = ?",
                    (job["project_id"], job.get("idempotency_key")),
                ).fetchone()
                if row is None:
                    raise
                return {**dict(row), "existing": True}
            row = c.execute("SELECT * FROM jobs WHERE id = ?", (job["id"],)).fetchone()
            c.execute("COMMIT")
        return {**dict(row), "existing": False}

    def get_job(self, project_id: str, job_id: str) -> dict[str, Any] | None:
        with self.conn() as c:
            row = c.execute(
                "SELECT * FROM jobs WHERE id = ? AND project_id = ?", (job_id, project_id)
            ).fetchone()
        return dict(row) if row else None

    def get_job_by_key(self, project_id: str, key: str) -> dict[str, Any] | None:
        with self.conn() as c:
            row = c.execute(
                "SELECT * FROM jobs WHERE project_id = ? AND idempotency_key = ?", (project_id, key)
            ).fetchone()
        return dict(row) if row else None

    def job_assets(self, job_id: str) -> list[dict[str, Any]]:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM assets WHERE job_id = ? ORDER BY rowid", (job_id,)).fetchall()
        return [dict(r) for r in rows]

    def list_jobs(self, project_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM jobs WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def update_job(self, job_id: str, now: str, *, only_if: tuple[str, ...] = (), **fields: Any) -> bool:
        sets = ", ".join(f"{k} = ?" for k in fields)
        sql = f"UPDATE jobs SET {sets}, updated_at = ? WHERE id = ?"
        args: list[Any] = [*fields.values(), now, job_id]
        if only_if:
            sql += f" AND status IN ({', '.join('?' for _ in only_if)})"
            args.extend(only_if)
        with self.conn() as c:
            return c.execute(sql, args).rowcount == 1

    def complete_job(self, job_id: str, rid: str | None, result_json: str, now: str) -> bool:
        """Publish a completed job and settle its exact hold in the same transaction."""
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            updated = c.execute(
                "UPDATE jobs SET status='succeeded', result_json=?, updated_at=?"
                " WHERE id=? AND status='running' AND reservation_id IS ?",
                (result_json, now, job_id, rid),
            )
            if updated.rowcount != 1:
                c.execute("ROLLBACK")
                return False
            if rid is not None:
                settled = c.execute(
                    "UPDATE credit_reservations SET status='committed', settled_at=?"
                    " WHERE id=? AND status='held' AND ref=(SELECT project_id FROM jobs WHERE id=?)",
                    (now, rid, job_id),
                )
                if settled.rowcount != 1:
                    c.execute("ROLLBACK")
                    raise RuntimeError("Missing job reservation")
            c.execute("COMMIT")
            return True

    def active_jobs(self, account_id: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM jobs WHERE status IN ('queued', 'running')"
        args: tuple = ()
        if account_id is not None:
            sql += " AND account_id = ?"
            args = (account_id,)
        with self.conn() as c:
            return [dict(r) for r in c.execute(sql, args).fetchall()]

    # --- assets --------------------------------------------------------------
    def add_asset(self, asset: dict[str, Any]) -> None:
        cols = ", ".join(asset)
        with self.conn() as c:
            c.execute(
                f"INSERT INTO assets ({cols}) SELECT {', '.join('?' for _ in asset)}"
                " WHERE EXISTS (SELECT 1 FROM projects WHERE id=?)",
                (*asset.values(), asset["project_id"]),
            )

    def get_asset(self, project_id: str, asset_id: str) -> dict[str, Any] | None:
        with self.conn() as c:
            row = c.execute(
                "SELECT * FROM assets WHERE id = ? AND project_id = ?", (asset_id, project_id)
            ).fetchone()
        return dict(row) if row else None

    # --- retention -------------------------------------------------------------
    def touch_project(self, pid: str, now: str, older_than: str) -> None:
        """Record access (throttled: only when the last mark is older than ``older_than``)."""
        with self.conn() as c:
            c.execute(
                "UPDATE projects SET last_access_at = ? WHERE id = ?"
                " AND (last_access_at IS NULL OR last_access_at < ?)",
                (now, pid, older_than),
            )

    def inactive_projects(self, anonymous_before: str, owned_before: str, limit: int = 1000) -> list[str]:
        """Projects whose last activity (access or save) predates the cutoff for their kind."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT id FROM projects WHERE"
                " MAX(updated_at, COALESCE(last_access_at, '')) <"
                " CASE WHEN account_id IS NULL THEN ? ELSE ? END"
                " AND NOT EXISTS (SELECT 1 FROM jobs WHERE project_id=projects.id"
                " AND status IN ('queued', 'running')) ORDER BY updated_at LIMIT ?",
                (anonymous_before, owned_before, limit),
            ).fetchall()
        return [r["id"] for r in rows]

    def all_project_ids(self) -> set[str]:
        with self.conn() as c:
            return {r["id"] for r in c.execute("SELECT id FROM projects").fetchall()}

    def project_footprint(self, pid: str) -> dict[str, int]:
        """Row counts that reference a project (used by deletion tests and the purge report)."""
        with self.conn() as c:
            return {
                "projects": c.execute("SELECT COUNT(*) FROM projects WHERE id = ?", (pid,)).fetchone()[0],
                "jobs": c.execute("SELECT COUNT(*) FROM jobs WHERE project_id = ?", (pid,)).fetchone()[0],
                "assets": c.execute("SELECT COUNT(*) FROM assets WHERE project_id = ?", (pid,)).fetchone()[0],
                "extraction_cache": c.execute(
                    "SELECT COUNT(*) FROM extraction_cache WHERE project_id = ?", (pid,)
                ).fetchone()[0],
                "usage_counters": c.execute(
                    "SELECT COUNT(*) FROM usage_counters WHERE key = ?", (pid,)
                ).fetchone()[0],
            }

    # --- audit -------------------------------------------------------------------
    def audit(self, row: dict[str, Any]) -> None:
        with self.conn() as c:
            c.execute(
                f"INSERT INTO audit_log ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
                tuple(row.values()),
            )

    def audit_events(self, limit: int = 1000) -> list[dict[str, Any]]:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM audit_log ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def purge_audit(self, before: str) -> int:
        with self.conn() as c:
            return c.execute("DELETE FROM audit_log WHERE at < ?", (before,)).rowcount

    def project_exists(self, pid: str) -> bool:
        with self.conn() as c:
            return c.execute("SELECT 1 FROM projects WHERE id = ?", (pid,)).fetchone() is not None
