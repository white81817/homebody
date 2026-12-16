"""Metering hooks for AI endpoints: wallet resolution, entitlement checks and
credit reserve → commit / refund around a provider call.

Ordering with the existing spend guard (app/extraction.py): kill switch →
credit reservation (this module) → usage counters / concurrency → provider.
Any failure after the reservation refunds it; cache hits and replays are
refunded as ``cache_hit`` (free, as in the spend guard).

With ``BILLING_ENABLED=false`` (pilot default) nothing is charged and no
account is required; the hooks return ``None`` reservations.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import logging
import re
import secrets
from typing import Any

from ..config import Settings
from ..errors import ApiError
from .ledger import CreditStore, IdempotencyConflict, InsufficientCredits, Reservation, now_iso
from .plans import BillingConfig, Feature, PlanEntitlements

log = logging.getLogger(__name__)
_ACCOUNT_ID = re.compile(r"^acct_[A-Za-z0-9_-]{8,40}$")
_IDEM = re.compile(r"^[A-Za-z0-9_.:-]{8,100}$")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def month_key(now: dt.datetime | None = None) -> str:
    return (now or dt.datetime.now(dt.UTC)).strftime("%Y-%m")


class Meter:
    def __init__(self, settings: Settings, store: CreditStore, config: BillingConfig):
        self.settings = settings
        self.store = store
        self.config = config

    @property
    def enabled(self) -> bool:
        return self.settings.billing_enabled

    # --- accounts -----------------------------------------------------------
    def create_account(self, *, signup_credits: bool = True) -> tuple[str, str]:
        """Returns ``(accountId, accountToken)``; the token is shown once and stored hashed."""
        account_id = "acct_" + secrets.token_urlsafe(16)
        secret = secrets.token_urlsafe(32)
        self.store.create_account(account_id, token_hash(secret), now_iso())
        if signup_credits and self.settings.signup_credits > 0:
            self.store.credit(account_id, self.settings.signup_credits, "grant", f"signup:{account_id}")
        self.ensure_monthly_grant(account_id)
        return account_id, f"{account_id}.{secret}"

    def authenticate(self, token: str | None) -> dict[str, Any] | None:
        """``X-Account-Token`` is ``<accountId>.<secret>``; None when absent."""
        if not token:
            return None
        account_id, _, secret = token.partition(".")
        if not _ACCOUNT_ID.match(account_id) or not secret:
            raise ApiError(401, "ACCOUNT_INVALID", "帳戶權杖無效。")
        row = self.store.get_account(account_id)
        if row is None or not hmac.compare_digest(row["token_hash"], token_hash(secret)):
            raise ApiError(401, "ACCOUNT_INVALID", "帳戶權杖無效。")
        return row

    def effective_plan(self, account: dict[str, Any]) -> PlanEntitlements:
        expires = account.get("plan_expires_at")
        if account["plan"] != "free" and expires and expires < dt.datetime.now(dt.UTC).isoformat():
            return self.config.plan("free")
        return self.config.plan(account["plan"])

    def ensure_monthly_grant(self, account_id: str) -> None:
        account = self.store.get_account(account_id)
        if account is None:
            return
        plan = self.effective_plan(account)
        if plan.monthly_credits > 0:
            self.store.credit(
                account_id, plan.monthly_credits, "grant", f"monthly:{account_id}:{plan.id}:{month_key()}"
            )

    def require_account(self, token: str | None) -> dict[str, Any] | None:
        """For AI endpoints: the paying account, or None when billing is off."""
        account = self.authenticate(token) if token or self.enabled else None
        if self.enabled and account is None:
            raise ApiError(401, "ACCOUNT_REQUIRED", "請先登入或建立帳戶以使用 AI 功能（需扣點）。")
        return account if self.enabled else None

    # --- metering -----------------------------------------------------------
    def reserve(
        self,
        account: dict[str, Any] | None,
        feature: Feature,
        *,
        idempotency_key: str | None,
        ref: str | None = None,
    ) -> Reservation | None:
        if not self.enabled or account is None:
            return None
        plan = self.effective_plan(account)
        if feature not in plan.features:
            raise ApiError(403, "FEATURE_NOT_IN_PLAN", "您目前的方案不包含此功能，請升級方案。")
        self.ensure_monthly_grant(account["id"])
        cost = self.config.cost(plan.id, feature)
        if idempotency_key is not None and not _IDEM.match(idempotency_key):
            raise ApiError(422, "INVALID_IDEMPOTENCY_KEY", "Idempotency-Key 格式不正確。")
        key = f"{account['id']}:{feature}:{idempotency_key or secrets.token_hex(12)}"
        try:
            return self.store.reserve(account["id"], feature, cost, key, ref=ref)
        except InsufficientCredits as e:
            raise ApiError(
                402,
                "INSUFFICIENT_CREDITS",
                f"點數不足：此功能需要 {e.needed} 點，目前餘額 {e.balance} 點。",
                extra={"needed": e.needed, "balance": e.balance},
            ) from None
        except IdempotencyConflict:
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key 已用於其他操作。") from None

    def commit(self, res: Reservation | None, reason: str | None = None) -> None:
        if res is not None:
            self.store.commit(res.id, reason)

    def refund(self, res: Reservation | None, reason: str) -> None:
        if res is not None and self.store.refund(res.id, reason):
            log.info("refunded reservation %s (%s)", res.id, reason)

    def refund_id(self, rid: str | None, reason: str) -> None:
        if rid:
            self.store.refund(rid, reason)

    def commit_id(self, rid: str | None, reason: str | None = None) -> None:
        if rid:
            self.store.commit(rid, reason)

    def check_concurrency(self, account: dict[str, Any] | None, active: int) -> None:
        if account is None:
            return
        plan = self.effective_plan(account)
        if active >= plan.max_concurrent_jobs:
            raise ApiError(
                429,
                "TOO_MANY_JOBS",
                f"您的方案同時最多執行 {plan.max_concurrent_jobs} 個 3D 工作，請等待目前的工作完成。",
                retry_after=60,
            )
