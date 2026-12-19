"""Authorization: IDOR matrix over every route, signed download links, edit-token handling.

The matrix enumerates the app's routes, so adding a route without classifying
it here fails the suite (every new project/asset/job route must be in the
matrix and prove it rejects other projects' tokens and anonymous callers).
"""

from __future__ import annotations

import time

import pytest
from apiutil import client_for, make_settings, new_project, save_calibrated_sample, upload
from test_reconstruction import wait_job

PUBLIC = {
    ("GET", "/api/photo3d/config"),
    ("GET", "/billing/return"),
    ("POST", "/billing/return"),
    ("GET", "/api/health"),
    ("GET", "/api/config"),
    ("GET", "/api/privacy"),
    ("GET", "/api/catalog"),
    ("GET", "/api/catalog/facets"),
    ("GET", "/api/catalog/{item_id}"),
    ("GET", "/api/billing/pricing"),
    ("POST", "/api/projects"),  # creates a new, separate project
    ("POST", "/api/accounts"),  # creates a new, separate wallet
}
ACCOUNT = {
    ("GET", "/api/accounts/me"),
    ("GET", "/api/accounts/me/ledger"),
    ("POST", "/api/billing/checkout"),
    ("GET", "/api/billing/orders/{order_id}"),
}
SIGNED = {("GET", "/api/files/{project_id}/{file_id}")}
WEBHOOK = {("POST", "/api/payments/webhook/{provider_name}")}  # signature-verified (test_security_payments)
PROJECT = {
    ("POST", "/api/projects/{project_id}/photo3d/prepare"),
    ("POST", "/api/projects/{project_id}/photo3d/generate"),
    ("GET", "/api/projects/{project_id}/photo3d/preps/{prep_id}/image"),
    ("GET", "/api/projects/{project_id}/custom-furniture"),
    ("DELETE", "/api/projects/{project_id}/custom-furniture/{item_id}"),
    ("GET", "/api/projects/{project_id}/custom-furniture/{item_id}/model.glb"),
    ("GET", "/api/projects/{project_id}/custom-furniture/{item_id}/thumbnail.png"),
    ("GET", "/api/projects/{project_id}"),
    ("PUT", "/api/projects/{project_id}"),
    ("DELETE", "/api/projects/{project_id}"),
    ("POST", "/api/projects/{project_id}/token"),
    ("POST", "/api/projects/{project_id}/links"),
    ("PUT", "/api/projects/{project_id}/image"),
    ("GET", "/api/projects/{project_id}/image"),
    ("POST", "/api/projects/{project_id}/extract"),
    ("POST", "/api/projects/{project_id}/autolayout"),
    ("POST", "/api/projects/{project_id}/planner/audit"),
    ("POST", "/api/projects/{project_id}/planner/autofix"),
    ("POST", "/api/projects/{project_id}/planner/chat"),
    ("POST", "/api/projects/{project_id}/scan"),
    ("POST", "/api/projects/{project_id}/reconstructions"),
    ("POST", "/api/projects/{project_id}/model3d"),
    ("GET", "/api/projects/{project_id}/jobs"),
    ("GET", "/api/projects/{project_id}/jobs/{job_id}"),
    ("POST", "/api/projects/{project_id}/jobs/{job_id}/crosscheck"),
    ("GET", "/api/projects/{project_id}/assets/{asset_id}"),
}


def routes(app) -> set[tuple[str, str]]:
    """Every API operation (all routes are in the OpenAPI document; none set include_in_schema=False)."""
    return {(m.upper(), path) for path, ops in app.openapi()["paths"].items() for m in ops}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("idor")
    with client_for(make_settings(tmp)) as c:
        projects = {}
        for name in ("a", "b"):
            pid, h = new_project(c, name)
            assert upload(c, pid, h).status_code == 200
            save_calibrated_sample(c, pid, h)
            job = c.post(f"/api/projects/{pid}/model3d", headers=h).json()
            job = wait_job(c, pid, h, job["id"])
            assert job["status"] == "succeeded", job
            projects[name] = {"id": pid, "h": h, "job": job["id"], "asset": job["result"]["assets"][0]["id"]}
        yield c, projects


def bodies(method: str, path: str, p: dict) -> dict:
    if path == "/api/projects/{project_id}" and method == "PUT":
        return {"json": {"version": 1, "plan": {"id": p["id"]}}}
    if path.endswith("/image") and method == "PUT":
        return {"content": b"\x89PNG\r\n\x1a\n", "headers": {"Content-Type": "image/png"}}
    if path.endswith("/scan"):
        return {"content": b"{}"}
    if path.endswith("/reconstructions"):
        return {"files": [("files", ("a.jpg", b"\xff\xd8\xff", "image/jpeg"))]}
    if path.endswith("/links"):
        return {"json": {}}
    return {}


def concrete(path: str, owner: dict, ids_from: dict) -> str:
    return (
        path.replace("{project_id}", owner["id"])
        .replace("{job_id}", ids_from["job"])
        .replace("{asset_id}", ids_from["asset"])
        .replace("{prep_id}", "prep_" + "a" * 24)
        .replace("{item_id}", "custom_0123456789ab")
    )


def call(c, method: str, url: str, headers: dict, extra: dict):
    extra = dict(extra)
    hdrs = {**extra.pop("headers", {}), **headers}
    return c.request(method, url, headers=hdrs, **extra)


def test_every_route_is_classified(world):
    c, _ = world
    assert routes(c.app) == PUBLIC | ACCOUNT | SIGNED | WEBHOOK | PROJECT


@pytest.mark.parametrize("method,path", sorted(PROJECT))
def test_idor_matrix(world, method, path):
    c, p = world
    a, b = p["a"], p["b"]
    extra = bodies(method, path, a)
    url_a = concrete(path, a, a)

    # 1. anonymous
    r = call(c, method, url_a, {}, extra)
    assert r.status_code == 401 and r.json()["error"]["code"] == "AUTH_REQUIRED", (path, r.text)
    # 2. another project's (valid) token on A's resources: indistinguishable from "missing"
    r = call(c, method, url_a, b["h"], extra)
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND", (path, r.text)
    # 3. garbage token
    r = call(c, method, url_a, {"X-Edit-Token": "x" * 43}, extra)
    assert r.status_code == 404
    # 4. token in the query string is never accepted
    token = a["h"]["X-Edit-Token"]
    r = call(c, method, url_a + f"?x_edit_token={token}&editToken={token}&token={token}", {}, extra)
    assert r.status_code == 401
    # 5. B's own project + token, but A's job/asset ids (cross-object reference)
    if "{job_id}" in path or "{asset_id}" in path:
        r = call(c, method, concrete(path, b, a), b["h"], extra)
        assert r.status_code == 404, (path, r.text)
    # A is untouched by all of the above
    assert c.get(f"/api/projects/{a['id']}", headers=a["h"]).json()["version"] == 2
    assert c.get(f"/api/projects/{a['id']}/assets/{a['asset']}", headers=a["h"]).status_code == 200


def test_missing_and_wrong_token_look_identical(world):
    c, p = world
    wrong = c.get(f"/api/projects/{p['a']['id']}", headers=p["b"]["h"]).json()["error"]
    missing = c.get("/api/projects/doesnotexist0000", headers=p["b"]["h"]).json()["error"]
    assert (wrong["code"], wrong["message"]) == (missing["code"], missing["message"])


def test_account_routes_need_their_own_token(tmp_path):
    with client_for(make_settings(tmp_path, billing_enabled=True)) as c:
        a = c.post("/api/accounts").json()
        b = c.post("/api/accounts").json()
        for method, path in sorted(ACCOUNT):
            url = path.replace("{order_id}", "HB0000000000000000")
            kw = {"json": {"productId": "credits_150"}} if method == "POST" else {}
            assert c.request(method, url, **kw).status_code == 401, path
            r = c.request(method, url, headers={"X-Account-Token": a["id"] + ".forged"}, **kw)
            assert r.status_code == 401, path
        # B can't read A's order (would 503 at checkout without a merchant; insert directly)
        c.app.state.meter.store.create_order(
            {"id": "HBAAAA", "account_id": a["id"], "provider": "payuni", "product_id": "credits_150",
             "credits": 150, "amount_twd": 150, "status": "pending", "created_at": "2026-12-17"}
        )  # fmt: skip
        ha, hb = {"X-Account-Token": a["accountToken"]}, {"X-Account-Token": b["accountToken"]}
        assert c.get("/api/billing/orders/HBAAAA", headers=ha).status_code == 200
        assert c.get("/api/billing/orders/HBAAAA", headers=hb).status_code == 404
        assert all(e["delta"] for e in c.get("/api/accounts/me/ledger", headers=hb).json())
        assert c.get("/api/accounts/me", headers=hb).json()["id"] == b["id"]


# --- signed links -------------------------------------------------------------------


def link(c, pid, h, asset=None):
    r = c.post(f"/api/projects/{pid}/links", headers=h, json={"assetId": asset} if asset else {})
    assert r.status_code == 201, r.text
    return r.json()


def test_signed_links_are_scoped_and_short_lived(world):
    c, p = world
    a, b = p["a"], p["b"]
    img = link(c, a["id"], a["h"])
    assert img["expiresAt"] - time.time() <= 300 + 2
    r = c.get(img["url"])  # no header needed
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content == c.get(f"/api/projects/{a['id']}/image", headers=a["h"]).content
    assert "no-store" in r.headers["cache-control"]
    glb = link(c, a["id"], a["h"], a["asset"])
    assert (
        c.get(glb["url"]).content
        == c.get(f"/api/projects/{a['id']}/assets/{a['asset']}", headers=a["h"]).content
    )

    path, query = img["url"].split("?")
    exp, sig = (kv.split("=", 1)[1] for kv in query.split("&"))
    bad = [
        f"{path}?exp={exp}&sig={'A' * 43}",  # forged signature
        f"{path}?exp={int(exp) + 1}&sig={sig}",  # tampered expiry
        f"{path}?exp={int(exp) + 86400}&sig={sig}",  # far-future
        img["url"].replace(a["id"], b["id"]),  # other project, same file id
        glb["url"].split("?")[0] + "?" + query,  # signature of another file
        f"{path}?exp={exp}",  # missing signature
        f"/api/files/{a['id']}/{b['asset']}?exp={exp}&sig={sig}",
    ]
    for url in bad:
        r = c.get(url)
        assert r.status_code in (403, 422), (url, r.status_code)
    # B cannot mint a link for A's asset
    r = c.post(f"/api/projects/{b['id']}/links", headers=b["h"], json={"assetId": a["asset"]})
    assert r.status_code == 404


def test_signed_link_expires(tmp_path):
    with client_for(make_settings(tmp_path, signed_url_ttl_s=10)) as c:
        pid, h = new_project(c)
        upload(c, pid, h)
        image_id = c.get(f"/api/projects/{pid}", headers=h).json()["image"]["id"]
        row = c.app.state.db.get_project(pid)
        sig, exp = c.app.state.keys.sign(
            pid, f"{image_id}\0{row['edit_token_hash']}", 10, now=time.time() - 60
        )
        assert c.get(f"/api/files/{pid}/{image_id}?exp={exp}&sig={sig}").status_code == 403
        sig, exp = c.app.state.keys.sign(pid, f"{image_id}\0{row['edit_token_hash']}", 10)
        assert c.get(f"/api/files/{pid}/{image_id}?exp={exp}&sig={sig}").status_code == 200


def test_rotation_revokes_token_and_links_and_replaced_image_link(tmp_path):
    with client_for(make_settings(tmp_path)) as c:
        pid, h = new_project(c)
        upload(c, pid, h)
        url = link(c, pid, h)["url"]
        r = c.post(f"/api/projects/{pid}/token", headers=h)
        assert r.status_code == 200
        new = {"X-Edit-Token": r.json()["editToken"]}
        assert new != h
        assert c.get(f"/api/projects/{pid}", headers=h).status_code == 404
        assert c.get(f"/api/projects/{pid}", headers=new).status_code == 200
        assert c.get(url).status_code == 403  # links die with the token
        url = link(c, pid, new)["url"]
        from apiutil import png_bytes

        upload(c, pid, new, png_bytes(300, 300))
        assert c.get(url).status_code == 404  # bound to the replaced image


def test_tokens_are_hashed_at_rest_and_ids_are_unguessable(tmp_path):
    with client_for(make_settings(tmp_path)) as c:
        pid, h = new_project(c)
        token = h["X-Edit-Token"]
        acct = c.post("/api/accounts").json()
        assert len(token) >= 43 and len(pid) >= 22  # 256-bit token, 128-bit project id
        db_bytes = b"".join(f.read_bytes() for f in (tmp_path / "data").glob("homebody.sqlite3*"))
        assert token.encode() not in db_bytes
        assert acct["accountToken"].split(".", 1)[1].encode() not in db_bytes
        ids = {new_project(c)[0] for _ in range(20)}
        assert len(ids) == 20


def test_no_cookies_anywhere(world):
    c, p = world
    a = p["a"]
    for r in (
        c.get("/api/config"),
        c.post("/api/projects", json={"name": "x"}),
        c.get(f"/api/projects/{a['id']}", headers=a["h"]),
        c.get(f"/api/projects/{a['id']}", headers=p["b"]["h"]),
        c.post("/api/accounts"),
    ):
        assert "set-cookie" not in r.headers
