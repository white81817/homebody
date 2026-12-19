"""Payments: no card data touches the server (hosted page only), webhook
signatures are verified, and replays/forgeries never credit."""

from __future__ import annotations

import re
import sqlite3
import urllib.parse

from apiutil import client_for, make_settings
from test_billing import payuni, payuni_notify

from app.billing.payments import PayuniProvider

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
CARD_WORDS = re.compile(r"(?i)\b(card|cardno|pan|cvv|cvc|cvn|expiry|exp_?date|security_?code)\b")


def setup(tmp_path):
    c = client_for(make_settings(tmp_path, billing_enabled=True), payment_providers={"payuni": payuni()})
    return c


def balance(c, ah):
    return c.get("/api/accounts/me", headers=ah).json()["balance"]


def checkout(c, ah, product="credits_150"):
    r = c.post("/api/billing/checkout", json={"productId": product}, headers=ah)
    assert r.status_code == 201, r.text
    return r.json()


def test_checkout_is_a_hosted_page_and_no_api_accepts_card_data(tmp_path):
    with setup(tmp_path) as c:
        acct = c.post("/api/accounts").json()
        ah = {"X-Account-Token": acct["accountToken"]}
        co = checkout(c, ah)
        assert co["method"] == "POST_FORM"
        assert co["actionUrl"].startswith("https://sandbox-api.payuni.com.tw/")
        assert set(co["fields"]) == {"MerID", "Version", "EncryptInfo", "HashInfo"}
        inner = payuni().decrypt(co["fields"]["EncryptInfo"])
        assert set(inner) == {
            "MerID",
            "MerTradeNo",
            "TradeAmt",
            "Timestamp",
            "ProdDesc",
            "ReturnURL",
            "NotifyURL",
        }
        spec = c.get("/api/openapi.json").json()
        props = set()
        for schema in spec["components"]["schemas"].values():
            props |= set(schema.get("properties", {}))
        assert not [
            p for p in props if CARD_WORDS.search(re.sub(r"([A-Z])", r"_\1", p).lower().replace("_", " "))
        ]


def test_webhook_forgeries_are_rejected_and_never_credit(tmp_path):
    with setup(tmp_path) as c:
        acct = c.post("/api/accounts").json()
        ah = {"X-Account-Token": acct["accountToken"]}
        start = balance(c, ah)
        order = checkout(c, ah)["orderId"]
        good = payuni_notify(payuni(), order, 150)
        form = dict(urllib.parse.parse_qsl(good.decode()))

        def post(body: bytes):
            return c.post("/api/payments/webhook/payuni", content=body, headers=FORM)

        # Wrong HashInfo, wrong MerID, re-encrypted with someone else's keys, garbage, missing fields.
        tampered = {**form, "HashInfo": "0" * 64}
        assert post(urllib.parse.urlencode(tampered).encode()).status_code == 400
        assert post(urllib.parse.urlencode({**form, "MerID": "OTHER"}).encode()).status_code == 400
        attacker = PayuniProvider("MER123", "a" * 32, "b" * 16)
        assert post(payuni_notify(attacker, order, 150)).status_code == 400
        assert post(b"EncryptInfo=zz&HashInfo=zz&MerID=MER123").status_code == 400
        assert post(b"\xff\xfe").status_code == 400
        assert post(b"").status_code == 400
        # Valid signature but wrong amount: rejected, not credited.
        assert post(payuni_notify(payuni(), order, 1)).status_code == 400
        assert balance(c, ah) == start
        assert c.post("/api/payments/webhook/nope", content=good, headers=FORM).status_code == 404
        assert (
            c.post("/api/payments/webhook/payuni", content=b"x" * (70 * 1024), headers=FORM).status_code
            == 413
        )
        assert balance(c, ah) == start


def test_webhook_replay_never_double_credits_and_paid_never_downgrades(tmp_path):
    with setup(tmp_path) as c:
        acct = c.post("/api/accounts").json()
        ah = {"X-Account-Token": acct["accountToken"]}
        start = balance(c, ah)
        order = checkout(c, ah)["orderId"]
        failed = payuni_notify(payuni(), order, 150, status="FAILED", trade_no="T0")
        paid = payuni_notify(payuni(), order, 150, trade_no="T1")

        def post(body):
            r = c.post("/api/payments/webhook/payuni", content=body, headers=FORM)
            assert r.status_code == 200 and r.text == "SUCCESS", r.text
            return r

        post(failed)  # declined first attempt
        assert c.get(f"/api/billing/orders/{order}", headers=ah).json()["status"] == "failed"
        post(paid)  # retry on the hosted page succeeds
        for _ in range(3):
            post(paid)  # provider redelivery / attacker replay of a captured notification
        post(failed)  # late or replayed failure must not downgrade
        assert balance(c, ah) == start + 150
        o = c.get(f"/api/billing/orders/{order}", headers=ah).json()
        assert o["status"] == "paid"
        # Replays are visible in the audit log (pseudonymised; no order or account ids).
        con = sqlite3.connect(tmp_path / "data" / "homebody.sqlite3")
        outcomes = [r[0] for r in con.execute("SELECT outcome FROM audit_log WHERE event='payment.webhook'")]
        assert outcomes.count("replay") >= 3
        dump = str(list(con.execute("SELECT * FROM audit_log")))
        assert order not in dump and acct["id"] not in dump


def test_orders_are_private_to_their_account(tmp_path):
    with setup(tmp_path) as c:
        a = {"X-Account-Token": c.post("/api/accounts").json()["accountToken"]}
        b = {"X-Account-Token": c.post("/api/accounts").json()["accountToken"]}
        order = checkout(c, a)["orderId"]
        assert c.get(f"/api/billing/orders/{order}", headers=a).status_code == 200
        assert c.get(f"/api/billing/orders/{order}", headers=b).status_code == 404
        assert c.get(f"/api/billing/orders/{order}").status_code == 401


def test_browser_return_only_redirects_to_local_status(tmp_path):
    with setup(tmp_path) as c:
        a = {"X-Account-Token": c.post("/api/accounts").json()["accountToken"]}
        co = checkout(c, a)
        oid = co["orderId"]
        start = balance(c, a)
        url = "/billing/return"
        for method in ("GET", "POST"):
            response = c.request(
                method,
                f"{url}?order={oid}&status=paid&next=//elsewhere",
                content=b"Status=SUCCESS",
                follow_redirects=False,
            )
            assert response.status_code == 303
            assert response.headers["location"] == "/billing/status/" + oid
            assert response.headers["cache-control"] == "no-store"
        for query in ("", "?order=//elsewhere", "?order=%0d%0a", f"?order={oid}&order={oid}"):
            assert c.get(url + query, follow_redirects=False).headers["location"] == "/billing/status"
        assert c.get("/api/billing/orders/" + oid, headers=a).json()["status"] == "pending"
        assert balance(c, a) == start


def test_notify_requires_explicit_trade_status_and_inner_merchant(tmp_path):
    with setup(tmp_path) as c:
        a = {"X-Account-Token": c.post("/api/accounts").json()["accountToken"]}
        co = checkout(c, a)
        oid = co["orderId"]
        url = "/api/payments/webhook/payuni"
        p = payuni()
        assert c.post(url, data=co["fields"]).status_code == 400
        fields = dict(MerID=p.mer_id, MerTradeNo=oid, TradeAmt=150, TradeNo="T1", Status="SUCCESS")
        for data in (
            fields,
            dict(fields, TradeStatus="1", MerID="other"),
            dict(fields, TradeStatus="1", TradeNo=""),
        ):
            info = p.encrypt(data)
            form = dict(MerID=p.mer_id, EncryptInfo=info, HashInfo=p.hash_info(info))
            assert c.post(url, data=form).status_code == 400
        assert c.post(url, data=dict(form, HashInfo="非")).status_code == 400
        assert c.post(url, content=payuni_notify(p, oid, 150) + b"&MerID=other").status_code == 400
        assert c.get("/api/billing/orders/" + oid, headers=a).json()["status"] == "pending"


def test_checkout_disabled_during_free_pilot(tmp_path):
    with client_for(make_settings(tmp_path), payment_providers={"payuni": payuni()}) as c:
        a = {"X-Account-Token": c.post("/api/accounts").json()["accountToken"]}
        assert (
            c.post("/api/billing/checkout", headers=a, json={"productId": "credits_150"}).status_code == 403
        )


def test_sandbox_payments_cannot_credit_production_wallets(tmp_path):
    with setup(tmp_path) as c:
        a = {"X-Account-Token": c.post("/api/accounts").json()["accountToken"]}
        oid = checkout(c, a)["orderId"]
        start = balance(c, a)
        # Simulate a test database copied to a production service with sandbox settings.
        c.app.state.settings.app_env = "production"
        product = {"productId": "credits_150"}
        url = "/api/billing/checkout"
        assert c.post(url, headers=a, json=product).status_code == 503
        assert c.post(url, headers=a, json={**product, "provider": "ecpay"}).status_code == 422
        notify = payuni_notify(payuni(), oid, 150)
        assert c.post("/api/payments/webhook/payuni", content=notify).status_code == 503
        assert balance(c, a) == start
        assert c.get("/api/billing/orders/" + oid, headers=a).json()["status"] == "pending"
