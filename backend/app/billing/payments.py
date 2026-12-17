"""Payment providers: build a hosted-checkout request and verify webhooks.

No provider makes network calls from this module: checkout is a browser form
POST (PAYUNi UNiPaypage / ECPay AIO) built server-side, and webhooks are
verified locally. Nothing here has been exercised against a live or sandbox
merchant account — field names follow the providers' public docs as best known
and must be verified in the sandbox before launch (see docs/PRICING.md).

- :class:`PayuniProvider` (preferred): UNiPaypage ``/api/upp``. ``EncryptInfo`` =
  hex(base64(AES-256-GCM ciphertext) + ":::" + base64(tag)) of the URL-encoded
  trade parameters, key = HashKey (32 bytes), nonce = HashIV (16 bytes);
  ``HashInfo`` = upper(sha256(HashKey + EncryptInfo + HashIV)).
- :class:`ECPayProvider` (stub): AIO ``CheckMacValue`` (sorted, .NET-style
  URL-encoded, lowercased, SHA-256, uppercased).
- :class:`StripeProvider` (stub): webhook ``Stripe-Signature`` verification only;
  checkout creation needs an API call and is not implemented.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import ClassVar, Literal, Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..config import Settings
from ..errors import ApiError


class WebhookRejected(Exception):
    """Signature or payload invalid. Never echo details to the caller."""


@dataclass(frozen=True)
class CheckoutRequest:
    order_id: str
    amount_twd: int
    description: str
    return_url: str
    notify_url: str
    timestamp: int = 0


@dataclass(frozen=True)
class Checkout:
    provider: str
    method: Literal["POST_FORM", "REDIRECT"]
    action_url: str
    fields: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class PaymentEvent:
    provider: str
    event_key: str
    """Unique per provider notification (dedupe key)."""
    order_id: str
    status: Literal["paid", "failed"]
    amount_twd: int
    txn_id: str | None


class PaymentProvider(Protocol):
    name: str
    ack_body: str

    def create_checkout(self, req: CheckoutRequest) -> Checkout: ...

    def parse_webhook(self, headers: Mapping[str, str], body: bytes) -> PaymentEvent: ...


def _not_configured(name: str) -> ApiError:
    return ApiError(503, "PAYMENT_NOT_CONFIGURED", f"金流服務（{name}）尚未設定完成。")


def _form(body: bytes) -> dict[str, str]:
    try:
        parsed = urllib.parse.parse_qs(
            body.decode("utf-8"), keep_blank_values=True, max_num_fields=128, errors="strict"
        )
    except ValueError as e:
        raise WebhookRejected("encoding") from e
    if any(len(v) != 1 for v in parsed.values()):
        raise WebhookRejected("duplicate field")
    return {k: v[0] for k, v in parsed.items()}


def _int(value: str | None) -> int:
    if not value or not value.isascii() or not value.isdigit() or len(value) > 15:
        raise WebhookRejected("amount")
    try:
        return int(value)
    except (TypeError, ValueError) as e:
        raise WebhookRejected("amount") from e


# --- PAYUNi -------------------------------------------------------------------


class PayuniProvider:
    name = "payuni"
    ack_body = "SUCCESS"
    URLS: ClassVar[dict[str, str]] = {
        "sandbox": "https://sandbox-api.payuni.com.tw/api/upp",
        "production": "https://api.payuni.com.tw/api/upp",
    }

    def __init__(self, mer_id: str | None, hash_key: str | None, hash_iv: str | None, env: str = "sandbox"):
        self.mer_id, self.hash_key, self.hash_iv = mer_id, hash_key, hash_iv
        self.action_url = self.URLS[env]

    @property
    def configured(self) -> bool:
        return bool(self.mer_id and self.hash_key and self.hash_iv)

    def _keys(self) -> tuple[bytes, bytes]:
        if not self.configured:
            raise _not_configured(self.name)
        key, iv = self.hash_key.encode(), self.hash_iv.encode()  # type: ignore[union-attr]
        if len(key) != 32 or len(iv) != 16:
            raise _not_configured(self.name)
        return key, iv

    def encrypt(self, params: Mapping[str, str | int]) -> str:
        key, iv = self._keys()
        plain = urllib.parse.urlencode(params).encode()
        sealed = AESGCM(key).encrypt(iv, plain, None)
        cipher, tag = sealed[:-16], sealed[-16:]
        joined = base64.b64encode(cipher) + b":::" + base64.b64encode(tag)
        return joined.hex()

    def decrypt(self, encrypt_info: str) -> dict[str, str]:
        key, iv = self._keys()
        try:
            joined = bytes.fromhex(encrypt_info)
            cipher_b64, sep, tag_b64 = joined.partition(b":::")
            if not sep:
                raise WebhookRejected("format")
            plain = AESGCM(key).decrypt(iv, base64.b64decode(cipher_b64) + base64.b64decode(tag_b64), None)
        except (ValueError, InvalidTag) as e:
            raise WebhookRejected("decrypt") from e
        return _form(plain)

    def hash_info(self, encrypt_info: str) -> str:
        key, iv = self._keys()
        return hashlib.sha256(key + encrypt_info.encode() + iv).hexdigest().upper()

    def create_checkout(self, req: CheckoutRequest) -> Checkout:
        params = {
            "MerID": self.mer_id or "",
            "MerTradeNo": req.order_id,
            "TradeAmt": req.amount_twd,
            "Timestamp": req.timestamp or int(time.time()),
            "ProdDesc": req.description[:100],
            "ReturnURL": req.return_url,
            "NotifyURL": req.notify_url,
        }
        info = self.encrypt(params)
        return Checkout(
            provider=self.name,
            method="POST_FORM",
            action_url=self.action_url,
            fields={
                "MerID": self.mer_id or "",
                "Version": "1.0",
                "EncryptInfo": info,
                "HashInfo": self.hash_info(info),
            },
        )

    def parse_webhook(self, headers: Mapping[str, str], body: bytes) -> PaymentEvent:
        form = _form(body)
        info, given = form.get("EncryptInfo", ""), form.get("HashInfo", "")
        if not info or not given or not given.isascii() or form.get("MerID") != self.mer_id:
            raise WebhookRejected("fields")
        if not hmac.compare_digest(self.hash_info(info), given.upper()):
            raise WebhookRejected("hash")
        data = self.decrypt(info)
        order_id = data.get("MerTradeNo")
        if not order_id:
            raise WebhookRejected("order")
        if data.get("MerID") != self.mer_id or not data.get("Status") or not data.get("TradeStatus"):
            raise WebhookRejected("notification")
        paid = data["Status"] == "SUCCESS" and data["TradeStatus"] == "1"
        if paid and not data.get("TradeNo"):
            raise WebhookRejected("transaction")
        txn = data.get("TradeNo")
        return PaymentEvent(
            provider=self.name,
            event_key=f"{order_id}:{txn or ''}:{data.get('Status')}:{data.get('TradeStatus', '')}",
            order_id=order_id,
            status="paid" if paid else "failed",
            amount_twd=_int(data.get("TradeAmt")),
            txn_id=txn,
        )


# --- ECPay (stub) ---------------------------------------------------------------


def ecpay_urlencode(text: str) -> str:
    """ECPay's .NET HttpUtility.UrlEncode flavour, lowercased."""
    encoded = urllib.parse.quote_plus(text).lower()
    for a, b in (
        ("%2d", "-"),
        ("%5f", "_"),
        ("%2e", "."),
        ("%21", "!"),
        ("%2a", "*"),
        ("%28", "("),
        ("%29", ")"),
    ):
        encoded = encoded.replace(a, b)
    return encoded


class ECPayProvider:
    name = "ecpay"
    ack_body = "1|OK"
    URLS: ClassVar[dict[str, str]] = {
        "sandbox": "https://payment-stage.ecpay.com.tw/Cashier/AioCheckOut/V5",
        "production": "https://payment.ecpay.com.tw/Cashier/AioCheckOut/V5",
    }

    def __init__(
        self, merchant_id: str | None, hash_key: str | None, hash_iv: str | None, env: str = "sandbox"
    ):
        self.merchant_id, self.hash_key, self.hash_iv = merchant_id, hash_key, hash_iv
        self.action_url = self.URLS[env]

    def check_mac(self, params: Mapping[str, str]) -> str:
        if not (self.merchant_id and self.hash_key and self.hash_iv):
            raise _not_configured(self.name)
        items = sorted(
            ((k, v) for k, v in params.items() if k != "CheckMacValue"), key=lambda kv: kv[0].lower()
        )
        raw = f"HashKey={self.hash_key}&" + "&".join(f"{k}={v}" for k, v in items) + f"&HashIV={self.hash_iv}"
        return hashlib.sha256(ecpay_urlencode(raw).encode()).hexdigest().upper()

    def create_checkout(self, req: CheckoutRequest) -> Checkout:
        ts = time.gmtime((req.timestamp or int(time.time())) + 8 * 3600)  # Asia/Taipei
        params = {
            "MerchantID": self.merchant_id or "",
            "MerchantTradeNo": req.order_id,
            "MerchantTradeDate": time.strftime("%Y/%m/%d %H:%M:%S", ts),
            "PaymentType": "aio",
            "TotalAmount": str(req.amount_twd),
            "TradeDesc": "homebody",
            "ItemName": req.description[:200],
            "ReturnURL": req.notify_url,
            "OrderResultURL": req.return_url,
            "ChoosePayment": "ALL",
            "EncryptType": "1",
        }
        params["CheckMacValue"] = self.check_mac(params)
        return Checkout(provider=self.name, method="POST_FORM", action_url=self.action_url, fields=params)

    def parse_webhook(self, headers: Mapping[str, str], body: bytes) -> PaymentEvent:
        form = _form(body)
        given = form.get("CheckMacValue", "")
        if not given or not given.isascii() or not hmac.compare_digest(self.check_mac(form), given.upper()):
            raise WebhookRejected("mac")
        order_id = form.get("MerchantTradeNo")
        if form.get("SimulatePaid", "0") != "0" or not form.get("RtnCode"):
            raise WebhookRejected("notification")
        if not order_id or form.get("MerchantID") != self.merchant_id:
            raise WebhookRejected("order")
        txn = form.get("TradeNo")
        return PaymentEvent(
            provider=self.name,
            event_key=f"{order_id}:{txn or ''}:{form.get('RtnCode')}",
            order_id=order_id,
            status="paid" if form.get("RtnCode") == "1" else "failed",
            amount_twd=_int(form.get("TradeAmt")),
            txn_id=txn,
        )


# --- Stripe (stub) ----------------------------------------------------------------


class StripeProvider:
    name = "stripe"
    ack_body = "ok"
    TOLERANCE_S = 300

    def __init__(self, secret_key: str | None, webhook_secret: str | None):
        self.secret_key, self.webhook_secret = secret_key, webhook_secret

    def create_checkout(self, req: CheckoutRequest) -> Checkout:
        # Creating a Checkout Session requires a server-side API call
        # (POST /v1/checkout/sessions, client_reference_id = order id). Not implemented.
        raise ApiError(501, "PAYMENT_PROVIDER_STUB", "此金流服務尚未開放。")

    def parse_webhook(
        self, headers: Mapping[str, str], body: bytes, *, now: float | None = None
    ) -> PaymentEvent:
        if not self.webhook_secret:
            raise _not_configured(self.name)
        header = headers.get("stripe-signature", "")
        parts = [p.split("=", 1) for p in header.split(",") if "=" in p]
        ts = next((v for k, v in parts if k == "t"), None)
        sigs = [v for k, v in parts if k == "v1"]
        if not ts or not sigs or len(ts) > 12 or not ts.isascii() or not ts.isdigit():
            raise WebhookRejected("header")
        if abs((now or time.time()) - int(ts)) > self.TOLERANCE_S:
            raise WebhookRejected("stale")
        expected = hmac.new(
            self.webhook_secret.encode(), f"{ts}.".encode() + body, hashlib.sha256
        ).hexdigest()
        if not any(s.isascii() and hmac.compare_digest(expected, s) for s in sigs):
            raise WebhookRejected("signature")
        try:
            event = json.loads(body)
            obj = event["data"]["object"]
            order_id = obj["client_reference_id"]
            # TWD is a two-decimal currency in Stripe's API (amounts in cents).
            if type(obj["amount_total"]) is not int:
                raise WebhookRejected("amount")
            amount, remainder = divmod(obj["amount_total"], 100)
            if remainder or obj.get("currency") != "twd":
                raise WebhookRejected("currency")
            paid = event["type"] == "checkout.session.completed" and obj.get("payment_status") == "paid"
            event_id = event["id"]
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError) as e:
            raise WebhookRejected("payload") from e
        return PaymentEvent(
            provider=self.name,
            event_key=str(event_id),
            order_id=str(order_id),
            status="paid" if paid else "failed",
            amount_twd=amount,
            txn_id=obj.get("payment_intent"),
        )


def _secret(v) -> str | None:
    return v.get_secret_value() if v is not None else None


def get_payment_providers(settings: Settings) -> dict[str, PaymentProvider]:
    return {
        "payuni": PayuniProvider(
            settings.payuni_mer_id,
            _secret(settings.payuni_hash_key),
            _secret(settings.payuni_hash_iv),
            settings.payuni_env,
        ),
        "ecpay": ECPayProvider(
            settings.ecpay_merchant_id,
            _secret(settings.ecpay_hash_key),
            _secret(settings.ecpay_hash_iv),
            settings.ecpay_env,
        ),
        "stripe": StripeProvider(
            _secret(settings.stripe_secret_key), _secret(settings.stripe_webhook_secret)
        ),
    }
