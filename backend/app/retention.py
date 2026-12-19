"""Retention: delete inactive projects and everything derived from them.

Default policy (``docs/PRIVACY_zh-TW.md``):

- projects without an account: deleted ``RETENTION_DAYS`` (30) days after the
  last save or authorised access;
- projects owned by an account: after ``ACCOUNT_RETENTION_DAYS`` (365);
- orphan storage directories (no project row, e.g. a crash mid-delete) are
  removed;
- audit log rows older than ``AUDIT_RETENTION_DAYS`` (400) are deleted.

Deletion is the same code path as ``DELETE /api/projects/{id}``: rows, image,
observations, extraction cache, usage counters, jobs, assets and files.
Runs in-process every ``RETENTION_SWEEP_HOURS`` and on demand with
``python -m app.maintenance purge [--dry-run]``.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


def _iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass
class PurgeReport:
    projects: list[str] = field(default_factory=list)
    orphan_dirs: list[str] = field(default_factory=list)
    audit_rows: int = 0
    dry_run: bool = False

    def summary(self) -> dict[str, int | bool]:
        return {
            "projects": len(self.projects),
            "orphanDirs": len(self.orphan_dirs),
            "auditRows": self.audit_rows,
            "dryRun": self.dry_run,
        }


def purge(state, *, now: dt.datetime | None = None, dry_run: bool = False) -> PurgeReport:
    """``state`` provides ``settings``, ``db``, ``storage`` and optionally ``audit`` and ``jobs``."""
    s, db, storage = state.settings, state.db, state.storage
    now = now or dt.datetime.now(dt.UTC)
    report = PurgeReport(dry_run=dry_run)
    cutoffs = (
        _iso(now - dt.timedelta(days=s.retention_days)),
        _iso(now - dt.timedelta(days=s.account_retention_days)),
    )
    report.projects = db.inactive_projects(*cutoffs)
    directories = storage.project_ids()
    live = db.all_project_ids()
    report.orphan_dirs = [pid for pid in directories if pid not in live]
    if dry_run:
        return report
    report.projects = [pid for pid in report.projects if db.delete_project(pid, inactive_before=cutoffs)]
    for pid in report.projects:
        storage.delete_project(pid)
    for pid in report.orphan_dirs:
        storage.delete_project(pid)
    report.audit_rows = db.purge_audit(_iso(now - dt.timedelta(days=s.audit_retention_days)))
    audit = getattr(state, "audit", None)
    if audit is not None and (report.projects or report.orphan_dirs):
        audit.record("retention.purge", projects=len(report.projects), orphans=len(report.orphan_dirs))
    if report.projects or report.orphan_dirs:
        log.info("retention purge: %s", report.summary())
    return report
