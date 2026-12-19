"""Wallets and the append-only credit ledger (SQLite).

- ``credit_ledger`` rows are never updated or deleted (enforced by triggers).
  Every row has a globally unique ``idempotency_key``; appending the same key
  twice returns the first row and changes nothing.
- The balance is ``balance_after`` of the account's newest row (equal to the
  sum of deltas; :meth:`CreditStore.audit` checks that).
- Reservations: ``reserve`` appends a negative ``hold`` row and records a
  reservation in state ``held``. ``commit`` flips it to ``committed`` (the hold
  stays as the charge). ``refund`` flips it to ``refunded`` and appends a
  positive ``refund`` row. Commit and refund are mutually exclusive and
  idempotent (conditional UPDATE … WHERE status = 'held').
"""

from __future__ import annotations

import datetime as dt
import secrets
import sqlite3
from dataclasses import dataclass
from typing import Any

from ..db import Database


class InsufficientCredits(Exception):
    def __init__(self, balance: int, needed: int):
        super().__init__("insufficient credits")
        self.balance = balance
        self.needed = needed


class IdempotencyConflict(Exception):
    """The key was already used for a different operation."""


@dataclass(frozen=True)
class Reservation:
    id: str
    account_id: str
    feature: str
    credits: int
    status: str
    existing: bool = False


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _balance(c: sqlite3.Connection, account_id: str) -> int:
    row = c.execute(
        "SELECT balance_after FROM credit_ledger WHERE account_id = ? ORDER BY seq DESC LIMIT 1",
        (account_id,),
    ).fetchone()
    return int(row["balance_after"]) if row else 0


class CreditStore:
    def __init__(self, db: Database):
        self.db = db

    # --- accounts -----------------------------------------------------------
    def create_account(self, account_id: str, token_hash: str, now: str) -> None:
        with self.db.conn() as c:
            c.execute(
                "INSERT INTO accounts (id, token_hash, plan, created_at) VALUES (?, ?, 'free', ?)",
                (account_id, token_hash, now),
            )

    def get_account(self, account_id: str) -> dict[str, Any] | None:
        with self.db.conn() as c:
            row = c.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        return dict(row) if row else None

    def set_plan(self, account_id: str, plan: str, expires_at: str | None) -> None:
        with self.db.conn() as c:
            c.execute(
                "UPDATE accounts SET plan = ?, plan_expires_at = ? WHERE id = ?",
                (plan, expires_at, account_id),
            )

    # --- ledger -------------------------------------------------------------
    def _append(
        self,
        c: sqlite3.Connection,
        account_id: str,
        delta: int,
        kind: str,
        key: str,
        *,
        feature: str | None = None,
        ref: str | None = None,
        allow_negative: bool = False,
    ) -> tuple[dict[str, Any], bool]:
        """Inside an open transaction. Returns (row, created)."""
        row = c.execute("SELECT * FROM credit_ledger WHERE idempotency_key = ?", (key,)).fetchone()
        if row is not None:
            if row["account_id"] != account_id or row["delta"] != delta or row["kind"] != kind:
                raise IdempotencyConflict(key)
            return dict(row), False
        balance = _balance(c, account_id)
        if delta < 0 and balance + delta < 0 and not allow_negative:
            raise InsufficientCredits(balance, -delta)
        now = now_iso()
        c.execute(
            "INSERT INTO credit_ledger (account_id, delta, balance_after, kind, feature, ref,"
            " idempotency_key, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (account_id, delta, balance + delta, kind, feature, ref, key, now),
        )
        new = c.execute("SELECT * FROM credit_ledger WHERE idempotency_key = ?", (key,)).fetchone()
        return dict(new), True

    def _tx(self):
        return self.db.conn()

    def credit(
        self, account_id: str, amount: int, kind: str, key: str, *, ref: str | None = None
    ) -> tuple[dict[str, Any], bool]:
        """Add credits (grant, purchase, adjustment). Idempotent on ``key``."""
        if amount < 0:
            raise ValueError("use reserve() to spend credits")
        with self._tx() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                result = self._append(c, account_id, amount, kind, key, ref=ref)
                c.execute("COMMIT")
                return result
            except BaseException:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                raise

    def balance(self, account_id: str) -> int:
        with self.db.conn() as c:
            return _balance(c, account_id)

    def entries(self, account_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self.db.conn() as c:
            rows = c.execute(
                "SELECT * FROM credit_ledger WHERE account_id = ? ORDER BY seq DESC LIMIT ?",
                (account_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def audit(self, account_id: str) -> bool:
        """Sum of deltas equals the running balance, and no running balance is negative."""
        with self.db.conn() as c:
            rows = c.execute(
                "SELECT delta, balance_after FROM credit_ledger WHERE account_id = ? ORDER BY seq",
                (account_id,),
            ).fetchall()
        total = 0
        for r in rows:
            total += r["delta"]
            if total != r["balance_after"] or total < 0:
                return False
        return True

    # --- reservations -------------------------------------------------------
    def reserve(
        self, account_id: str, feature: str, credits: int, idempotency_key: str, *, ref: str | None = None
    ) -> Reservation:
        with self._tx() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                row = c.execute(
                    "SELECT * FROM credit_reservations WHERE idempotency_key = ?", (idempotency_key,)
                ).fetchone()
                if row is not None:
                    c.execute("COMMIT")
                    if row["account_id"] != account_id or row["feature"] != feature or row["ref"] != ref:
                        raise IdempotencyConflict(idempotency_key)
                    return Reservation(
                        row["id"], row["account_id"], row["feature"], row["credits"], row["status"], True
                    )
                rid = "res_" + secrets.token_hex(8)
                if credits > 0:
                    self._append(c, account_id, -credits, "hold", f"hold:{rid}", feature=feature, ref=ref)
                c.execute(
                    "INSERT INTO credit_reservations (id, account_id, feature, credits, status,"
                    " idempotency_key, ref, created_at) VALUES (?, ?, ?, ?, 'held', ?, ?, ?)",
                    (rid, account_id, feature, credits, idempotency_key, ref, now_iso()),
                )
                c.execute("COMMIT")
                return Reservation(rid, account_id, feature, credits, "held")
            except BaseException:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                raise

    def refund_orphan_holds(self) -> None:
        with self.db.conn() as c:
            rows = c.execute(
                "SELECT id FROM credit_reservations AS r WHERE status='held'"
                " AND NOT EXISTS (SELECT 1 FROM jobs WHERE reservation_id=r.id)"
            ).fetchall()
        for row in rows:
            self.refund(row["id"], "interrupted")

    def get_reservation(self, rid: str) -> dict[str, Any] | None:
        with self.db.conn() as c:
            row = c.execute("SELECT * FROM credit_reservations WHERE id = ?", (rid,)).fetchone()
        return dict(row) if row else None

    def commit(self, rid: str, reason: str | None = None) -> bool:
        with self.db.conn() as c:
            cur = c.execute(
                "UPDATE credit_reservations SET status = 'committed', reason = ?, settled_at = ?"
                " WHERE id = ? AND status = 'held'",
                (reason, now_iso(), rid),
            )
        return cur.rowcount == 1

    def refund(self, rid: str, reason: str) -> bool:
        with self._tx() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                cur = c.execute(
                    "UPDATE credit_reservations SET status = 'refunded', reason = ?, settled_at = ?"
                    " WHERE id = ? AND status = 'held'",
                    (reason[:100], now_iso(), rid),
                )
                if cur.rowcount != 1:
                    c.execute("COMMIT")
                    return False
                row = c.execute("SELECT * FROM credit_reservations WHERE id = ?", (rid,)).fetchone()
                if row["credits"] > 0:
                    self._append(
                        c,
                        row["account_id"],
                        row["credits"],
                        "refund",
                        f"refund:{rid}",
                        feature=row["feature"],
                        ref=row["ref"],
                    )
                c.execute("COMMIT")
                return True
            except BaseException:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                raise

    # --- payment orders -----------------------------------------------------
    def create_order(self, order: dict[str, Any]) -> None:
        with self.db.conn() as c:
            c.execute(
                f"INSERT INTO payment_orders ({', '.join(order)}) VALUES ({', '.join('?' for _ in order)})",
                tuple(order.values()),
            )

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        with self.db.conn() as c:
            row = c.execute("SELECT * FROM payment_orders WHERE id = ?", (order_id,)).fetchone()
        return dict(row) if row else None

    def record_event(self, provider: str, event_key: str, order_id: str | None, outcome: str) -> bool:
        """Returns False if this provider event was already processed."""
        with self.db.conn() as c:
            try:
                c.execute(
                    "INSERT INTO payment_events (provider, event_key, order_id, outcome, received_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (provider, event_key, order_id, outcome, now_iso()),
                )
            except sqlite3.IntegrityError:
                return False
        return True

    def mark_order(self, order_id: str, status: str, txn_id: str | None) -> bool:
        """pending → failed, once (paid orders never go back)."""
        with self.db.conn() as c:
            cur = c.execute(
                "UPDATE payment_orders SET status = ?, provider_txn_id = ?, paid_at = ?"
                " WHERE id = ? AND status = 'pending'",
                (status, txn_id, now_iso() if status == "paid" else None, order_id),
            )
        return cur.rowcount == 1

    def apply_payment(self, order_id: str, txn_id: str | None, plan: str | None, period_days: int) -> bool:
        """Atomically: pending order → paid, purchase credits appended, plan period extended.

        Returns False (and changes nothing) if the order was already paid, so
        provider redeliveries are harmless. A ``failed`` order can still become
        paid: a declined first attempt followed by a successful retry on the
        hosted page must credit the buyer.
        """
        with self._tx() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                order = c.execute("SELECT * FROM payment_orders WHERE id = ?", (order_id,)).fetchone()
                if order is None or order["status"] not in ("pending", "failed"):
                    c.execute("COMMIT")
                    return False
                if order["credits"] > 0:
                    self._append(
                        c,
                        order["account_id"],
                        order["credits"],
                        "purchase",
                        f"payment:{order_id}",
                        ref=order_id,
                    )
                if plan is not None:
                    account = c.execute(
                        "SELECT plan, plan_expires_at FROM accounts WHERE id = ?", (order["account_id"],)
                    ).fetchone()
                    now = dt.datetime.now(dt.UTC)
                    start = now
                    if account and account["plan"] == plan and account["plan_expires_at"]:
                        start = max(now, dt.datetime.fromisoformat(account["plan_expires_at"]))
                    c.execute(
                        "UPDATE accounts SET plan = ?, plan_expires_at = ? WHERE id = ?",
                        (plan, (start + dt.timedelta(days=period_days)).isoformat(), order["account_id"]),
                    )
                c.execute(
                    "UPDATE payment_orders SET status = 'paid', provider_txn_id = ?, paid_at = ?"
                    " WHERE id = ?",
                    (txn_id, now_iso(), order_id),
                )
                c.execute("COMMIT")
                return True
            except BaseException:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                raise
