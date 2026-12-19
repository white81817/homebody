"""Credits ledger, metering of AI endpoints, entitlements and payment webhooks (no network)."""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
import urllib.parse

import pytest
from apiutil import CountingProvider, client_for, make_settings, new_project, upload

from app.billing.ledger import CreditStore, IdempotencyConflict, InsufficientCredits
from app.billing.payments import (
    CheckoutRequest,
    ECPayProvider,
    PaymentEvent,
    PayuniProvider,
    StripeProvider,
    WebhookRejected,
)
from app.billing.plans import default_config, load_config
from app.db import Database
from app.vision.base import ProviderError

PAYUNI_KEY = "k" * 32
PAYUNI_IV = "i" * 16


# --- ledger -------------------------------------------------------------------


@pytest.fixture
def store(tmp_path):
    s = CreditStore(Database(tmp_path / "db.sqlite3"))
    s.create_account("acct_testtest1", "x", "2026-12-17T00:00:00Z")
    return s


def test_credit_is_idempotent_and_conflicting_reuse_fails(store) -> None:
    _, created = store.credit("acct_testtest1", 100, "grant", "g1")
    _, again = store.credit("acct_testtest1", 100, "grant", "g1")
    assert created and not again
    assert store.balance("acct_testtest1") == 100
    with pytest.raises(IdempotencyConflict):
        store.credit("acct_testtest1", 50, "grant", "g1")


def test_reserve_commit_refund_lifecycle(store) -> None:
    store.credit("acct_testtest1", 100, "grant", "g1")
    r1 = store.reserve("acct_testtest1", "photo_to_3d", 60, "k1")
    assert store.balance("acct_testtest1") == 40
    # same idempotency key: same reservation, no second hold
    assert store.reserve("acct_testtest1", "photo_to_3d", 60, "k1").id == r1.id
    assert store.balance("acct_testtest1") == 40
    with pytest.raises(InsufficientCredits) as e:
        store.reserve("acct_testtest1", "photo_to_3d", 60, "k2")
    assert (e.value.balance, e.value.needed) == (40, 60)
    assert store.commit(r1.id) and not store.commit(r1.id)
    assert not store.refund(r1.id, "late")  # committed: refund impossible
    r2 = store.reserve("acct_testtest1", "hq_render", 25, "k3")
    assert store.refund(r2.id, "failed") and not store.refund(r2.id, "failed")
    assert not store.commit(r2.id)
    assert store.balance("acct_testtest1") == 40
    kinds = [e["kind"] for e in store.entries("acct_testtest1")]
    assert kinds == ["refund", "hold", "hold", "grant"]
    assert store.audit("acct_testtest1")


def test_ledger_is_append_only(store, tmp_path) -> None:
    store.credit("acct_testtest1", 10, "grant", "g1")
    c = sqlite3.connect(tmp_path / "db.sqlite3")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        c.execute("UPDATE credit_ledger SET delta = 1000")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        c.execute("DELETE FROM credit_ledger")
    c.close()


def test_entitlements_config_and_override(tmp_path) -> None:
    cfg = default_config()
    assert cfg.cost("free", "export_elevation_dxf") == 5
    assert cfg.cost("pro", "export_elevation_dxf") == 0
    assert cfg.cost("unknown-plan", "photo_to_3d") == cfg.feature_costs["photo_to_3d"]
    data = cfg.model_dump(by_alias=True)
    data["featureCosts"]["photo_to_3d"] = 999
    path = tmp_path / "ent.json"
    path.write_text(json.dumps(data))
    assert load_config(path).cost("free", "photo_to_3d") == 999
    del data["plans"]["free"]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_config(path)


# --- API: accounts and metering -------------------------------------------------


def billing_client(tmp_path, **kw):
    return client_for(make_settings(tmp_path, billing_enabled=True, **kw.pop("settings", {})), **kw)


def new_account(client) -> tuple[str, dict]:
    r = client.post("/api/accounts")
    assert r.status_code == 201, r.text
    body = r.json()
    return body["id"], {"X-Account-Token": body["accountToken"]}


def test_account_signup_grants_and_pricing(tmp_path) -> None:
    with billing_client(tmp_path) as client:
        r = client.post("/api/accounts")
        body = r.json()
        assert body["plan"] == "free" and body["balance"] == 80  # 60 signup + 20 monthly
        assert body["accountToken"].startswith(body["id"] + ".")
        me = client.get("/api/accounts/me", headers={"X-Account-Token": body["accountToken"]}).json()
        assert me["balance"] == 80 and me["entitlements"]["maxConcurrentJobs"] == 1
        assert me["featureCosts"]["floorplan_extract"] == 20
        # monthly grant is idempotent within the month
        me = client.get("/api/accounts/me", headers={"X-Account-Token": body["accountToken"]}).json()
        assert me["balance"] == 80
        assert client.get("/api/accounts/me").status_code == 401
        bad = body["accountToken"][:-2] + "xx"
        assert client.get("/api/accounts/me", headers={"X-Account-Token": bad}).status_code == 401
        pricing = client.get("/api/billing/pricing").json()
        assert pricing["billingEnabled"] is True and pricing["currency"] == "TWD"
        assert {p["id"] for p in pricing["plans"]} == {"free", "plus", "pro", "developer"}
        assert client.get("/api/config").json()["billingEnabled"] is True


def test_extract_is_metered_refunded_on_cache_hit_and_requires_account(tmp_path) -> None:
    with billing_client(tmp_path) as client:
        _acct, ah = new_account(client)
        pid, h = new_project(client)
        upload(client, pid, h)
        r = client.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 401 and r.json()["error"]["code"] == "ACCOUNT_REQUIRED"
        r = client.post(f"/api/projects/{pid}/extract", headers={**h, **ah})
        assert r.status_code == 200, r.text
        assert r.json()["charge"] == {
            "feature": "floorplan_extract",
            "credits": 20,
            "status": "committed",
            "balance": 60,
        }
        r = client.post(f"/api/projects/{pid}/extract", headers={**h, **ah})
        assert r.json()["cached"] is True and r.json()["charge"]["status"] == "refunded"
        assert r.json()["charge"]["balance"] == 60
        # calibration replay: free, no charge object
        body = {"calibration": {"a": {"x": 0, "y": 0}, "b": {"x": 300, "y": 0}, "lengthMm": 3000}}
        r = client.post(f"/api/projects/{pid}/extract", headers={**h, **ah}, json=body)
        assert r.status_code == 200 and "charge" not in r.json()


def test_extract_insufficient_credits_and_failure_refund(tmp_path) -> None:
    provider = CountingProvider(responses=[ProviderError("PROVIDER_UNAVAILABLE", "x"), *([None] * 0)])
    with billing_client(tmp_path, settings={"signup_credits": 0}, provider=provider) as client:
        _acct, ah = new_account(client)  # 20 monthly credits only
        pid, h = new_project(client)
        upload(client, pid, h)
        r = client.post(f"/api/projects/{pid}/extract", headers={**h, **ah})
        assert r.status_code == 502
        assert client.get("/api/accounts/me", headers=ah).json()["balance"] == 20  # refunded
        assert client.post(f"/api/projects/{pid}/extract", headers={**h, **ah}).status_code == 200
        pid2, h2 = new_project(client)
        upload(client, pid2, h2, data=_other_png())
        r = client.post(f"/api/projects/{pid2}/extract", headers={**h2, **ah})
        assert r.status_code == 402 and r.json()["error"]["code"] == "INSUFFICIENT_CREDITS"
        assert r.json()["error"]["needed"] == 20 and r.json()["error"]["balance"] == 0


def _other_png() -> bytes:
    from apiutil import png_bytes

    return png_bytes(300, 200, (250, 250, 250))


def test_extract_idempotency_key_never_double_charges(tmp_path) -> None:
    with billing_client(tmp_path) as client:
        _, ah = new_account(client)
        pid, h = new_project(client)
        upload(client, pid, h)
        hdr = {**h, **ah, "Idempotency-Key": "extract-0001"}
        assert client.post(f"/api/projects/{pid}/extract", headers=hdr).json()["charge"]["balance"] == 60
        r = client.post(f"/api/projects/{pid}/extract", headers=hdr)
        assert r.status_code == 200 and "charge" not in r.json()
        assert client.get("/api/accounts/me", headers=ah).json()["balance"] == 60
        bad = {**h, **ah, "Idempotency-Key": "x"}
        assert client.post(f"/api/projects/{pid}/extract", headers=bad).status_code == 422


def test_billing_disabled_needs_no_account(tmp_path) -> None:
    with client_for(make_settings(tmp_path)) as client:
        pid, h = new_project(client)
        upload(client, pid, h)
        r = client.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 200 and "charge" not in r.json()


def test_project_can_be_owned_by_an_account(tmp_path) -> None:
    with billing_client(tmp_path) as client:
        acct, ah = new_account(client)
        r = client.post("/api/projects", json={"name": "x"}, headers=ah)
        assert r.status_code == 201
        row = client.app.state.db.get_project(r.json()["id"])
        assert row["account_id"] == acct


# --- payments ---------------------------------------------------------------------


def payuni() -> PayuniProvider:
    return PayuniProvider("MER123", PAYUNI_KEY, PAYUNI_IV, "sandbox")


def payuni_notify(p: PayuniProvider, order_id: str, amount: int, *, status="SUCCESS", trade_no="T1") -> bytes:
    info = p.encrypt(
        {"Status": status, "MerID": "MER123", "MerTradeNo": order_id, "TradeNo": trade_no,
         "TradeAmt": amount, "TradeStatus": "1" if status == "SUCCESS" else "0"}
    )  # fmt: skip
    form = {
        "Status": status,
        "MerID": "MER123",
        "Version": "1.0",
        "EncryptInfo": info,
        "HashInfo": p.hash_info(info),
    }
    return urllib.parse.urlencode(form).encode()


def test_payuni_signing_round_trip_and_tamper_detection() -> None:
    p = payuni()
    co = p.create_checkout(
        CheckoutRequest(
            "HBORDER1", 450, "homebody 500 點", "https://x/r", "https://x/n", timestamp=1_700_000_000
        )
    )
    assert co.action_url == "https://sandbox-api.payuni.com.tw/api/upp" and co.method == "POST_FORM"
    assert set(co.fields) == {"MerID", "Version", "EncryptInfo", "HashInfo"}
    assert (
        co.fields["HashInfo"]
        == hashlib.sha256((PAYUNI_KEY + co.fields["EncryptInfo"] + PAYUNI_IV).encode()).hexdigest().upper()
    )
    params = p.decrypt(co.fields["EncryptInfo"])
    assert params["MerTradeNo"] == "HBORDER1" and params["TradeAmt"] == "450"
    assert params["NotifyURL"] == "https://x/n" and params["Timestamp"] == "1700000000"
    assert bytes.fromhex(co.fields["EncryptInfo"]).count(b":::") == 1

    event = p.parse_webhook({}, payuni_notify(p, "HBORDER1", 450))
    assert (event.order_id, event.status, event.amount_twd, event.txn_id) == ("HBORDER1", "paid", 450, "T1")
    form = dict(urllib.parse.parse_qsl(payuni_notify(p, "HBORDER1", 450).decode()))
    form["HashInfo"] = "0" * 64
    with pytest.raises(WebhookRejected):
        p.parse_webhook({}, urllib.parse.urlencode(form).encode())
    form = dict(urllib.parse.parse_qsl(payuni_notify(p, "HBORDER1", 450).decode()))
    other = PayuniProvider("MER123", "z" * 32, PAYUNI_IV)
    form["HashInfo"] = p.hash_info(form["EncryptInfo"])
    with pytest.raises(WebhookRejected):
        other.parse_webhook({}, urllib.parse.urlencode(form).encode())


def test_payuni_unconfigured_is_a_safe_503() -> None:
    from app.errors import ApiError

    with pytest.raises(ApiError) as e:
        PayuniProvider(None, None, None).create_checkout(CheckoutRequest("HB1", 1, "x", "r", "n"))
    assert e.value.status == 503 and e.value.code == "PAYMENT_NOT_CONFIGURED"


def test_ecpay_check_mac_round_trip() -> None:
    p = ECPayProvider("2000132", "5294y06JbISpM5x9", "v77hoKGq4kWxNNIS")
    co = p.create_checkout(
        CheckoutRequest("HBORDER2", 150, "homebody 150 點", "https://x/r", "https://x/n", 1)
    )
    assert co.fields["MerchantTradeDate"] == "1970/01/01 08:00:01"  # Asia/Taipei
    assert co.fields["CheckMacValue"] == p.check_mac(co.fields) and len(co.fields["CheckMacValue"]) == 64
    notify = {"MerchantID": "2000132", "MerchantTradeNo": "HBORDER2", "RtnCode": "1", "TradeAmt": "150",
              "TradeNo": "E1", "RtnMsg": "交易成功"}  # fmt: skip
    notify["CheckMacValue"] = p.check_mac(notify)
    event = p.parse_webhook({}, urllib.parse.urlencode(notify).encode())
    assert (event.status, event.amount_twd) == ("paid", 150)
    simulated = {**notify, "SimulatePaid": "1"}
    simulated["CheckMacValue"] = p.check_mac(simulated)
    with pytest.raises(WebhookRejected):
        p.parse_webhook({}, urllib.parse.urlencode(simulated).encode())
    notify["TradeAmt"] = "15"
    with pytest.raises(WebhookRejected):
        p.parse_webhook({}, urllib.parse.urlencode(notify).encode())


def test_stripe_webhook_signature() -> None:
    p = StripeProvider(None, "whsec_test")
    body = json.dumps(
        {"id": "evt_1", "type": "checkout.session.completed",
         "data": {"object": {"client_reference_id": "HB3", "amount_total": 15000,
                             "currency": "twd", "payment_status": "paid"}}}
    ).encode()  # fmt: skip
    ts = int(time.time())
    sig = hmac.new(b"whsec_test", f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    event = p.parse_webhook({"stripe-signature": f"t={ts},v1={sig}"}, body)
    assert (event.order_id, event.amount_twd, event.status) == ("HB3", 150, "paid")
    with pytest.raises(WebhookRejected):
        p.parse_webhook({"stripe-signature": f"t={ts},v1={'0' * 64}"}, body)
    with pytest.raises(WebhookRejected):
        p.parse_webhook({"stripe-signature": f"t={ts - 1000},v1={sig}"}, body)


class FakePayments:
    """Signs notifications with an HMAC so tests can forge valid and invalid webhooks."""

    name = "fake"
    ack_body = "OK"

    def __init__(self):
        self.secret = b"fake-secret"

    def create_checkout(self, req):
        from app.billing.payments import Checkout

        return Checkout("fake", "REDIRECT", f"https://pay.example/{req.order_id}", {})

    def sign(self, payload: dict) -> bytes:
        body = json.dumps(payload).encode()
        return body

    def headers(self, body: bytes) -> dict:
        return {"X-Fake-Signature": hmac.new(self.secret, body, hashlib.sha256).hexdigest()}

    def parse_webhook(self, headers, body):
        if not hmac.compare_digest(
            headers.get("x-fake-signature", ""), hmac.new(self.secret, body, hashlib.sha256).hexdigest()
        ):
            raise WebhookRejected("sig")
        d = json.loads(body)
        return PaymentEvent("fake", d["event"], d["order"], d["status"], d["amount"], d.get("txn"))


def test_checkout_and_webhook_credit_ledger_idempotently(tmp_path) -> None:
    fake = FakePayments()
    with billing_client(tmp_path, payment_providers={"fake": fake, "payuni": payuni()}) as client:
        acct, ah = new_account(client)
        r = client.post(
            "/api/billing/checkout", json={"productId": "credits_500", "provider": "fake"}, headers=ah
        )
        assert r.status_code == 201, r.text
        order = r.json()["orderId"]
        assert r.json()["amountTwd"] == 450 and len(order) <= 20 and order.isalnum()

        def hook(payload, headers=None):
            body = json.dumps(payload).encode()
            return client.post(
                "/api/payments/webhook/fake", content=body, headers=headers or fake.headers(body)
            )

        paid = {"event": "e1", "order": order, "status": "paid", "amount": 450, "txn": "t1"}
        assert hook(paid, {"X-Fake-Signature": "bad"}).status_code == 400
        assert hook({**paid, "amount": 1}).status_code == 400  # amount mismatch
        assert client.get("/api/accounts/me", headers=ah).json()["balance"] == 80
        r = hook(paid)
        assert r.status_code == 200 and r.text == "OK"
        assert hook(paid).status_code == 200  # redelivery
        assert hook({**paid, "event": "e2"}).status_code == 200  # a different event for the same order
        me = client.get("/api/accounts/me", headers=ah).json()
        assert me["balance"] == 580 and me["recent"][0]["kind"] == "purchase"
        o = client.get(f"/api/billing/orders/{order}", headers=ah).json()
        assert o["status"] == "paid" and o["credits"] == 500
        assert hook({**paid, "order": "HBNOPE"}).status_code == 404
        assert client.app.state.meter.store.audit(acct)

        # PAYUNi end to end through the real signature scheme
        r = client.post("/api/billing/checkout", json={"productId": "credits_150"}, headers=ah)
        assert r.json()["provider"] == "payuni" and "EncryptInfo" in r.json()["fields"]
        order2 = r.json()["orderId"]
        body = payuni_notify(payuni(), order2, 150)
        hdr = {"Content-Type": "application/x-www-form-urlencoded"}
        r = client.post("/api/payments/webhook/payuni", content=body, headers=hdr)
        assert r.status_code == 200 and r.text == "SUCCESS"
        client.post("/api/payments/webhook/payuni", content=body, headers=hdr)
        assert client.get("/api/accounts/me", headers=ah).json()["balance"] == 730


def test_subscription_purchase_upgrades_plan_and_grants_monthly_credits(tmp_path) -> None:
    fake = FakePayments()
    with billing_client(tmp_path, payment_providers={"fake": fake}) as client:
        _acct, ah = new_account(client)
        r = client.post(
            "/api/billing/checkout", json={"productId": "pro_30d", "provider": "fake"}, headers=ah
        )
        order = r.json()["orderId"]
        body = json.dumps({"event": "e", "order": order, "status": "paid", "amount": 990}).encode()
        assert (
            client.post("/api/payments/webhook/fake", content=body, headers=fake.headers(body)).status_code
            == 200
        )
        me = client.get("/api/accounts/me", headers=ah).json()
        assert me["plan"] == "pro" and me["planExpiresAt"]
        assert me["balance"] == 80 + 1500 and me["featureCosts"]["export_elevation_dxf"] == 0
        failed = client.post(
            "/api/billing/checkout", json={"productId": "plus_30d", "provider": "fake"}, headers=ah
        )
        o2 = failed.json()["orderId"]
        body = json.dumps({"event": "f", "order": o2, "status": "failed", "amount": 190}).encode()
        client.post("/api/payments/webhook/fake", content=body, headers=fake.headers(body))
        assert client.get(f"/api/billing/orders/{o2}", headers=ah).json()["status"] == "failed"
        assert client.get("/api/accounts/me", headers=ah).json()["plan"] == "pro"


def test_checkout_errors(tmp_path) -> None:
    with billing_client(tmp_path) as client:
        _, ah = new_account(client)
        assert client.post("/api/billing/checkout", json={"productId": "nope"}, headers=ah).status_code == 404
        r = client.post("/api/billing/checkout", json={"productId": "credits_150"}, headers=ah)
        assert r.status_code == 503 and r.json()["error"]["code"] == "PAYMENT_NOT_CONFIGURED"
        r = client.post(
            "/api/billing/checkout", json={"productId": "credits_150", "provider": "stripe"}, headers=ah
        )
        assert r.status_code == 501
        assert client.post("/api/billing/checkout", json={"productId": "credits_150"}).status_code == 401
        assert client.post("/api/payments/webhook/nope", content=b"x").status_code == 404
