"""Security audit events without personal data.

Identifiers (project, account) and the client IP are stored only as keyed
hashes (:meth:`Keys.pseudonym`), so the log can link events for incident
response without revealing ids that grant access, and without storing IPs.
``detail`` accepts only small scalar values matching a strict pattern: no
filenames, room names, notes, image data or tokens can be logged by accident.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from typing import Any

from fastapi import Request

from ..db import Database
from .signing import Keys

log = logging.getLogger(__name__)
_EVENT = re.compile(r"^[a-z][a-z0-9_.]{1,40}$")
_SAFE_VALUE = re.compile(r"^[A-Za-z0-9_.:-]{0,40}$")


def _now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def clean_detail(detail: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in detail.items():
        if not _SAFE_VALUE.match(k) or v is None:
            continue
        if isinstance(v, bool | int | float) or (isinstance(v, str) and _SAFE_VALUE.match(v)):
            out[k] = v
    return out


class AuditLog:
    def __init__(self, db: Database, keys: Keys):
        self.db, self.keys = db, keys

    def record(
        self,
        event: str,
        outcome: str = "ok",
        *,
        request: Request | None = None,
        project_id: str | None = None,
        account_id: str | None = None,
        **detail: Any,
    ) -> None:
        if not _EVENT.match(event):
            raise ValueError(f"bad audit event name {event!r}")
        ip = request.client.host if request is not None and request.client else None
        row = {
            "at": _now(),
            "event": event,
            "outcome": outcome if _SAFE_VALUE.match(outcome) else "other",
            "project": self.keys.pseudonym(project_id),
            "account": self.keys.pseudonym(account_id),
            "ip": self.keys.pseudonym(ip),
            "request_id": getattr(request.state, "request_id", None) if request is not None else None,
            "detail": json.dumps(clean_detail(detail), separators=(",", ":")) if detail else None,
        }
        try:
            self.db.audit(row)
        except Exception:  # auditing must never break the request
            log.exception("audit write failed (%s)", event)
