"""Accounts (wallets), credits, pricing, checkout and payment webhooks.

Projects stay anonymous (edit token). An account is a separate wallet: create it
once, keep the ``accountToken`` and send it as ``X-Account-Token`` on AI calls.
"""

from __future__ import annotations

import logging
import re
import secrets
from typing import Annotated

from fastapi import APIRouter, Header, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..billing.ledger import now_iso
from ..billing.metering import Meter
from ..billing.payments import CheckoutRequest, WebhookRejected
from ..config import Settings
from ..errors import ApiError
from ..extraction import utc_day
from ..security.ratelimit import client_ip
from .models import (
    AccountResponse,
    CheckoutRequestBody,
    CheckoutResponse,
    CreateAccountResponse,
    LedgerEntry,
    OrderResponse,
    PricingResponse,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["billing"])
AccountToken = Annotated[str | None, Header()]


def billing_return(request: Request) -> RedirectResponse:
    """Browser navigation only. Never process a payment or reflect an arbitrary URL."""
    orders = request.query_params.getlist("order")
    path = "/billing/status"
    if len(orders) == 1 and re.fullmatch(r"HB[0-9A-F]{16}", orders[0]):
        path += "/" + orders[0]
    return RedirectResponse(path, status_code=303, headers={"Cache-Control": "no-store"})


def _meter(request: Request) -> Meter:
    return request.app.state.meter


def _account(request: Request, token: str | None) -> dict:
    account = _meter(request).authenticate(token)
    if account is None:
        raise ApiError(401, "ACCOUNT_REQUIRED", "需要帳戶權杖。")
    return account


def _ledger(rows: list[dict]) -> list[LedgerEntry]:
    return [
        LedgerEntry(
            seq=r["seq"],
            delta=r["delta"],
            balance_after=r["balance_after"],
            kind=r["kind"],
            feature=r["feature"],
            ref=r["ref"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


@router.post("/accounts", response_model=CreateAccountResponse, status_code=201)
def create_account(request: Request) -> CreateAccountResponse:
    if not request.app.state.limits.create_account.allow("ip:" + client_ip(request)):
        raise ApiError(429, "RATE_LIMITED", "建立帳戶過於頻繁，請稍後再試。", retry_after=600)
    meter = _meter(request)
    # Free signup credits are a ledger liability: cap how many accounts get them per UTC day
    # across all IPs (proxy/IP rotation). Over the cap the account is created without them.
    s = request.app.state.settings
    grant = request.app.state.db.reserve_usage([("signup_day", utc_day(), s.daily_signup_grants)]) is None
    account_id, token = meter.create_account(signup_credits=grant)
    request.app.state.audit.record(
        "account.create", request=request, account_id=account_id, signup_grant=grant
    )
    return CreateAccountResponse(
        id=account_id, account_token=token, plan="free", balance=meter.store.balance(account_id)
    )


@router.get("/accounts/me", response_model=AccountResponse, response_model_exclude_none=True)
def get_account(request: Request, x_account_token: AccountToken = None) -> AccountResponse:
    meter = _meter(request)
    account = _account(request, x_account_token)
    meter.ensure_monthly_grant(account["id"])
    plan = meter.effective_plan(account)
    return AccountResponse(
        id=account["id"],
        plan=plan.id,
        plan_expires_at=account["plan_expires_at"] if plan.id != "free" else None,
        balance=meter.store.balance(account["id"]),
        entitlements=plan,
        feature_costs={f: meter.config.cost(plan.id, f) for f in meter.config.feature_costs},
        recent=_ledger(meter.store.entries(account["id"], 20)),
    )


@router.get("/accounts/me/ledger", response_model=list[LedgerEntry], response_model_exclude_none=True)
def get_ledger(request: Request, x_account_token: AccountToken = None, limit: int = 100) -> list[LedgerEntry]:
    account = _account(request, x_account_token)
    return _ledger(_meter(request).store.entries(account["id"], max(1, min(limit, 500))))


@router.get("/billing/pricing", response_model=PricingResponse)
def pricing(request: Request) -> PricingResponse:
    meter = _meter(request)
    cfg = meter.config
    return PricingResponse(
        billing_enabled=meter.enabled,
        feature_costs=dict(cfg.feature_costs),
        plans=list(cfg.plans.values()),
        products=list(cfg.products.values()),
        payment_provider=request.app.state.settings.payment_provider,
    )


def _check_payment_environment(settings: Settings, provider: str) -> None:
    """Never mix sandbox credits with production wallets. Stripe checkout is still a stub."""
    if settings.production and (
        (provider == "payuni" and settings.payuni_env != "production")
        or (provider == "ecpay" and settings.ecpay_env != "production")
        or provider == "stripe"
    ):
        raise ApiError(503, "PAYMENT_NOT_CONFIGURED", "目前未開放此金流服務。")


@router.post("/billing/checkout", response_model=CheckoutResponse, status_code=201)
def checkout(
    body: CheckoutRequestBody, request: Request, x_account_token: AccountToken = None
) -> CheckoutResponse:
    account = _account(request, x_account_token)
    meter = _meter(request)
    if not meter.enabled:
        raise ApiError(403, "BILLING_DISABLED", "目前未開放購買。")
    settings = request.app.state.settings
    if settings.production and body.provider and body.provider != settings.payment_provider:
        raise ApiError(422, "UNKNOWN_PROVIDER", "不支援此金流服務。")
    if not request.app.state.limits.checkout.allow(account["id"]):
        raise ApiError(429, "RATE_LIMITED", "結帳過於頻繁，請稍後再試。", retry_after=600)
    product = meter.config.products.get(body.product_id)
    if product is None:
        raise ApiError(404, "UNKNOWN_PRODUCT", "找不到此商品。")
    provider_name = body.provider or request.app.state.settings.payment_provider
    provider = request.app.state.payments.get(provider_name)
    if provider is None:
        raise ApiError(422, "UNKNOWN_PROVIDER", "不支援此金流服務。")
    _check_payment_environment(settings, provider_name)
    # ≤ 20 alphanumerics: valid MerTradeNo for PAYUNi and MerchantTradeNo for ECPay.
    order_id = "HB" + secrets.token_hex(8).upper()
    base = request.app.state.settings.public_base_url.rstrip("/")
    co = provider.create_checkout(
        CheckoutRequest(
            order_id=order_id,
            amount_twd=product.amount_twd,
            description=f"homebody {product.name_zh}",
            return_url=f"{base}/billing/return?order={order_id}",
            notify_url=f"{base}/api/payments/webhook/{provider.name}",
        )
    )
    meter.store.create_order(
        {
            "id": order_id,
            "account_id": account["id"],
            "provider": provider.name,
            "product_id": product.id,
            "credits": product.credits,
            "amount_twd": product.amount_twd,
            "status": "pending",
            "created_at": now_iso(),
        }
    )
    return CheckoutResponse(
        order_id=order_id,
        provider=provider.name,
        amount_twd=product.amount_twd,
        method=co.method,
        action_url=co.action_url,
        fields=co.fields,
    )


@router.get("/billing/orders/{order_id}", response_model=OrderResponse, response_model_exclude_none=True)
def get_order(order_id: str, request: Request, x_account_token: AccountToken = None) -> OrderResponse:
    account = _account(request, x_account_token)
    order = _meter(request).store.get_order(order_id)
    if order is None or order["account_id"] != account["id"]:
        raise ApiError(404, "NOT_FOUND", "找不到此訂單。")
    return OrderResponse(
        id=order["id"],
        product_id=order["product_id"],
        provider=order["provider"],
        amount_twd=order["amount_twd"],
        credits=order["credits"],
        status=order["status"],
        created_at=order["created_at"],
        paid_at=order["paid_at"],
    )


@router.post("/payments/webhook/{provider_name}", response_class=PlainTextResponse)
async def payment_webhook(provider_name: str, request: Request) -> PlainTextResponse:
    provider = request.app.state.payments.get(provider_name)
    if provider is None:
        raise ApiError(404, "NOT_FOUND", "找不到資源。")
    _check_payment_environment(request.app.state.settings, provider_name)
    body = await request.body()
    if len(body) > 64 * 1024:
        raise ApiError(413, "BODY_TOO_LARGE", "資料過大。")
    headers = {k.lower(): v for k, v in request.headers.items()}
    audit = request.app.state.audit
    try:
        event = provider.parse_webhook(headers, body)
    except WebhookRejected as e:
        log.warning("rejected %s webhook (%s)", provider_name, e)
        audit.record("payment.webhook", "rejected", request=request, provider=provider.name)
        raise ApiError(400, "WEBHOOK_REJECTED", "通知驗證失敗。") from None
    meter = _meter(request)
    store = meter.store

    def apply() -> None:
        order = store.get_order(event.order_id)
        if order is None or order["provider"] != provider.name:
            log.warning("%s webhook for unknown order", provider_name)
            raise ApiError(404, "UNKNOWN_ORDER", "找不到此訂單。")
        if event.status == "paid" and event.amount_twd != order["amount_twd"]:
            store.record_event(provider.name, event.event_key, order["id"], "amount_mismatch")
            log.error("%s webhook amount mismatch for order %s", provider_name, order["id"])
            audit.record(
                "payment.webhook", "amount_mismatch", request=request, account_id=order["account_id"]
            )
            raise ApiError(400, "AMOUNT_MISMATCH", "付款金額不符。")
        # Replay protection: provider events are recorded under a unique key, and crediting is
        # idempotent per order (apply_payment), so a redelivered or replayed notification can
        # never credit twice. A duplicate "paid" still runs apply_payment, which is a no-op once
        # the order is paid but completes it if the first delivery failed half-way.
        fresh = store.record_event(provider.name, event.event_key, order["id"], event.status)
        audit.record(
            "payment.webhook",
            event.status if fresh else "replay",
            request=request,
            account_id=order["account_id"],
            provider=provider.name,
        )
        if event.status != "paid":
            store.mark_order(order["id"], "failed", event.txn_id)
            return
        product = meter.config.products.get(order["product_id"])
        plan = product.plan if product is not None else None
        # One transaction: credits + plan period + order → paid. Redeliveries are no-ops.
        if store.apply_payment(order["id"], event.txn_id, plan, product.period_days if product else 0):
            meter.ensure_monthly_grant(order["account_id"])

    await run_in_threadpool(apply)
    return PlainTextResponse(provider.ack_body)
