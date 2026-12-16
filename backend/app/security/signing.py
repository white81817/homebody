"""Server keys derived from ``HOMEBODY_SIGNING_KEY``: short-lived signed download
URLs and keyed (non-reversible) hashes for the audit log.

A signed URL is bound to one project, one asset (or the project's current
image id) and an expiry; it carries no edit token, so a leaked link exposes one
file for at most ``SIGNED_URL_TTL_S`` seconds.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import time

from ..config import Settings

log = logging.getLogger(__name__)


def _derive(master: bytes, purpose: bytes) -> bytes:
    return hmac.new(master, b"homebody/" + purpose, hashlib.sha256).digest()


class Keys:
    def __init__(self, settings: Settings):
        secret = settings.homebody_signing_key.get_secret_value() if settings.homebody_signing_key else ""
        if secret:
            master = secret.encode()
        else:
            if settings.production:  # create_app refuses to start first; belt and braces
                raise RuntimeError("HOMEBODY_SIGNING_KEY is required in production")
            log.warning("HOMEBODY_SIGNING_KEY not set: using a per-process key (dev only)")
            master = secrets.token_bytes(32)
        self.url_key = _derive(master, b"signed-url/v1")
        self.audit_key = _derive(master, b"audit-hash/v1")

    # --- audit ---------------------------------------------------------------
    def pseudonym(self, value: str | None) -> str | None:
        """Keyed hash (16 hex chars) of an identifier or IP: linkable within the log, not reversible."""
        if not value:
            return None
        return hmac.new(self.audit_key, value.encode(), hashlib.sha256).hexdigest()[:16]

    # --- signed URLs -----------------------------------------------------------
    def _mac(self, project_id: str, object_id: str, exp: int) -> str:
        msg = f"v1\0{project_id}\0{object_id}\0{exp}".encode()
        digest = hmac.new(self.url_key, msg, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()

    def sign(self, project_id: str, object_id: str, ttl_s: int, now: float | None = None) -> tuple[str, int]:
        exp = int((now if now is not None else time.time()) + ttl_s)
        return self._mac(project_id, object_id, exp), exp

    def verify(
        self, project_id: str, object_id: str, exp: int, sig: str, max_ttl_s: int, now: float | None = None
    ) -> bool:
        t = now if now is not None else time.time()
        if not (t <= exp <= t + max_ttl_s + 5):  # expired, or a forged far-future expiry
            return False
        return hmac.compare_digest(self._mac(project_id, object_id, exp), sig)
