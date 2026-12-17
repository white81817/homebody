"""Platform controls: security headers, production gate, encryption at rest,
rate limits, PII-free audit log, deletion and retention, privacy notice."""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import sqlite3

import pytest
from apiutil import client_for, make_settings, new_project, png_bytes, save_calibrated_sample, upload
from test_reconstruction import wait_job

from app import maintenance
from app.config import Settings
from app.main import create_app
from app.security.crypto import DecryptionError, EnvelopeCipher

KEY_A = base64.b64encode(b"A" * 32).decode()
KEY_B = base64.b64encode(b"B" * 32).decode()


# --- headers ----------------------------------------------------------------------


def test_security_headers_on_api_and_errors(tmp_path):
    with client_for(make_settings(tmp_path)) as c:
        for r in (c.get("/api/health"), c.get("/api/projects/nope1234", headers={"X-Edit-Token": "x"})):
            h = r.headers
            csp = h["content-security-policy"]
            assert "default-src 'self'" in csp and "script-src 'self'" in csp
            assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
            assert (
                "unsafe-eval" not in csp and "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
            )
            assert "https://sandbox-api.payuni.com.tw" in csp  # hosted checkout form-action only
            assert h["x-content-type-options"] == "nosniff"
            assert h["x-frame-options"] == "DENY"
            assert h["referrer-policy"] == "no-referrer"
            assert "geolocation=()" in h["permissions-policy"] and "microphone=()" in h["permissions-policy"]
            assert h["cache-control"].endswith("no-store")
            assert "strict-transport-security" not in h  # plain http: no HSTS
        assert "set-cookie" not in c.get("/api/config").headers


def test_hsts_only_over_https(tmp_path):
    app = create_app(make_settings(tmp_path))
    from fastapi.testclient import TestClient

    with TestClient(app, base_url="https://testserver") as c:
        assert c.get("/api/health").headers["strict-transport-security"].startswith("max-age=31536000")


def test_chunked_body_without_length_is_capped(tmp_path):
    with client_for(make_settings(tmp_path, max_plan_bytes=1000)) as c:
        pid, h = new_project(c)
        r = c.put(f"/api/projects/{pid}", headers={**h, "Content-Type": "application/json"},
                  content=iter([b"{" + b" " * 2000 + b"}"]))  # fmt: skip
        assert r.status_code == 413 and r.json()["error"]["code"] == "BODY_TOO_LARGE"


# --- production gate ----------------------------------------------------------------


def prod(tmp_path, **kw):
    base = dict(app_env="production", homebody_signing_key="k" * 40, public_base_url="https://hb.example")
    base.update(kw)
    return make_settings(tmp_path, **base)


def test_production_refuses_unsafe_config(tmp_path):
    for bad in (
        dict(homebody_signing_key=None),
        dict(homebody_signing_key="short"),
        dict(public_base_url="http://hb.example"),
        dict(mock_fallback_sample=True),
    ):
        with pytest.raises(RuntimeError, match="refusing to start"):
            create_app(prod(tmp_path, **bad))
    with client_for(prod(tmp_path)) as c:
        assert c.get("/api/docs").status_code == 404
        assert c.get("/api/openapi.json").status_code == 404


def test_blender_needs_declared_sandbox_in_production(tmp_path):
    blender = tmp_path / "blender"
    assert not prod(tmp_path, blender_bin=blender).blender_allowed
    assert prod(tmp_path, blender_bin=blender, blender_sandbox="container").blender_allowed
    assert make_settings(tmp_path, blender_bin=blender).blender_allowed  # development
    assert not make_settings(tmp_path).blender_allowed  # off unless BLENDER_BIN is set


# --- encryption at rest --------------------------------------------------------------


def test_files_are_encrypted_at_rest_and_bound_to_their_path(tmp_path):
    s = make_settings(tmp_path, homebody_data_key=KEY_A, mock_fallback_sample=True)
    with client_for(s) as c:
        pid, h = new_project(c)
        assert upload(c, pid, h).status_code == 200
        files = list((tmp_path / "data" / "images" / pid).iterdir())
        assert len(files) == 1
        blob = files[0].read_bytes()
        assert blob.startswith(b"HBENC1\0") and b"\x89PNG" not in blob and b"IHDR" not in blob
        assert c.get(f"/api/projects/{pid}/image", headers=h).content.startswith(b"\x89PNG")
        assert oct(files[0].stat().st_mode & 0o777) == "0o600"
        assert oct(files[0].parent.stat().st_mode & 0o777) == "0o700"
        # A ciphertext moved to another project/name does not decrypt (AAD = path).
        pid2, h2 = new_project(c)
        upload(c, pid2, h2, png_bytes(50, 50))
        (f2,) = (tmp_path / "data" / "images" / pid2).iterdir()
        f2.write_bytes(blob)
        with pytest.raises(DecryptionError):
            c.app.state.storage.get(pid2, f2.name)


def test_key_rotation_and_reencrypt(tmp_path):
    with client_for(make_settings(tmp_path)) as c:  # plaintext first (no key configured)
        pid, h = new_project(c)
        upload(c, pid, h)
    s = make_settings(tmp_path, homebody_data_key=KEY_A)
    assert maintenance.main(["reencrypt"], settings=s) == 0
    (f,) = (tmp_path / "data" / "images" / pid).iterdir()
    assert f.read_bytes().startswith(b"HBENC1\0")
    rotated = make_settings(tmp_path, homebody_data_key=KEY_B, homebody_data_key_previous=KEY_A)
    with client_for(rotated) as c:
        assert c.get(f"/api/projects/{pid}/image", headers=h).content.startswith(b"\x89PNG")
    maintenance.main(["reencrypt"], settings=rotated)
    with client_for(make_settings(tmp_path, homebody_data_key=KEY_B)) as c:  # old key retired
        assert c.get(f"/api/projects/{pid}/image", headers=h).status_code == 200
    with pytest.raises(DecryptionError):
        EnvelopeCipher(b"A" * 32).decrypt(f.read_bytes(), f"{pid}/{f.name}".encode())
    with pytest.raises(ValueError):
        create_app(make_settings(tmp_path, homebody_data_key="not-base64!"))


# --- rate limits ---------------------------------------------------------------------


def test_upload_and_ai_rate_limits(tmp_path):
    s = make_settings(
        tmp_path, upload_rate_per_hour_per_project=2, ai_rate_per_hour_per_ip=2, mock_fallback_sample=True
    )
    with client_for(s) as c:
        pid, h = new_project(c)
        assert upload(c, pid, h).status_code == 200
        assert upload(c, pid, h).status_code == 200
        r = upload(c, pid, h)
        assert r.status_code == 429 and r.json()["error"]["code"] == "RATE_LIMITED"
        assert r.headers["retry-after"]
        assert c.post(f"/api/projects/{pid}/extract", headers=h).status_code == 200
        assert c.post(f"/api/projects/{pid}/extract", headers=h).status_code == 200  # cached: still counted
        assert c.post(f"/api/projects/{pid}/extract", headers=h).status_code == 429
        r = c.post(f"/api/projects/{pid}/model3d", headers=h)
        assert r.status_code == 429  # same per-IP AI budget


def test_account_creation_limits_and_daily_signup_grant_cap(tmp_path):
    s = make_settings(
        tmp_path, billing_enabled=True, create_accounts_per_hour_per_ip=3, daily_signup_grants=1
    )
    with client_for(s) as c:
        first = c.post("/api/accounts").json()
        second = c.post("/api/accounts").json()
        assert first["balance"] == 80  # 60 signup + 20 monthly
        assert second["balance"] == 20  # over the daily signup-grant cap: monthly credits only
        c.post("/api/accounts")
        assert c.post("/api/accounts").status_code == 429


# --- audit log -----------------------------------------------------------------------


def test_audit_log_has_no_personal_data(tmp_path):
    s = make_settings(tmp_path, mock_fallback_sample=True)
    with client_for(s) as c:
        pid, h = new_project(c, name="王小明的家")
        upload(c, pid, h)
        c.post(f"/api/projects/{pid}/extract", headers=h)
        files = [("files", ("王小明-客廳.jpg", png_bytes(64, 48, fmt="JPEG"), "image/jpeg"))]
        job = c.post(f"/api/projects/{pid}/reconstructions", headers=h, files=files,
                     data={"roomName": "王小明房間"}).json()  # fmt: skip
        wait_job(c, pid, h, job["id"])
        c.get("/api/projects/nope12345", headers={"X-Edit-Token": "guess"})
        c.post(f"/api/projects/{pid}/token", headers=h)
        c.delete(f"/api/projects/{pid}", headers={"X-Edit-Token": "wrong"})
    con = sqlite3.connect(tmp_path / "data" / "homebody.sqlite3")
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM audit_log")]
    events = {r["event"] for r in rows}
    assert {
        "project.create",
        "image.upload",
        "ai.extract",
        "ai.job",
        "auth.project",
        "project.token_rotate",
    } <= events
    dump = json.dumps(rows, ensure_ascii=False)
    for secret in (pid, h["X-Edit-Token"], "testclient", "王小明", ".jpg", "客廳"):
        assert secret not in dump, secret
    assert all(r["project"] is None or len(r["project"]) == 16 for r in rows)


# --- deletion and retention ----------------------------------------------------------


def _db_bytes(tmp_path) -> bytes:
    return b"".join(p.read_bytes() for p in (tmp_path / "data").glob("homebody.sqlite3*"))


def test_delete_removes_every_trace(tmp_path):
    """Image, extraction (+cache), scan-derived plan, 3D job + assets, counters and files."""
    s = make_settings(tmp_path, mock_fallback_sample=True)
    marker = "秘密專案XYZ"
    with client_for(s) as c:
        pid, h = new_project(c, name=marker)
        upload(c, pid, h)
        assert c.post(f"/api/projects/{pid}/extract", headers=h).status_code == 200
        files = [("files", ("a.jpg", png_bytes(64, 48, fmt="JPEG"), "image/jpeg"))]
        job = c.post(f"/api/projects/{pid}/reconstructions", headers=h, files=files).json()
        assert wait_job(c, pid, h, job["id"])["status"] == "succeeded"
        save_calibrated_sample(c, pid, h)
        m = c.post(f"/api/projects/{pid}/model3d", headers=h).json()
        wait_job(c, pid, h, m["id"])
        assert any((tmp_path / "data" / "images" / pid).iterdir())
        assert c.delete(f"/api/projects/{pid}", headers=h).status_code == 204
        assert c.get(f"/api/projects/{pid}", headers=h).status_code == 404
        con = sqlite3.connect(tmp_path / "data" / "homebody.sqlite3")
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for t in tables:
            if t in ("credit_ledger", "credit_reservations", "audit_log"):
                continue  # financial records (none here: billing off) and pseudonymised audit
            for row in con.execute(f"SELECT * FROM {t}"):
                assert pid not in json.dumps(list(row), default=str), t
        con.close()
    assert not (tmp_path / "data" / "images" / pid).exists()
    db = _db_bytes(tmp_path)
    assert marker.encode() not in db and pid.encode() not in db  # secure_delete + WAL checkpoint


def test_retention_purges_inactive_projects_only(tmp_path, capsys):
    s = make_settings(tmp_path, retention_days=30, account_retention_days=365, billing_enabled=True)
    with client_for(s) as c:
        old, h_old = new_project(c)
        upload(c, old, h_old)
        acct = c.post("/api/accounts").json()
        owned = c.post("/api/projects", json={"name": "x"},
                       headers={"X-Account-Token": acct["accountToken"]}).json()["id"]  # fmt: skip
        (tmp_path / "data" / "images" / "orphan00000000").mkdir()
        state = c.app.state
    from app.retention import purge

    now = dt.datetime.now(dt.UTC)
    report = purge(state, now=now + dt.timedelta(days=10))
    assert report.projects == [] and report.orphan_dirs == ["orphan00000000"]
    assert maintenance.main(["purge", "--dry-run"], settings=s) == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {"projects": 0, "orphanDirs": 0, "auditRows": 0, "dryRun": True}
    report = purge(state, now=now + dt.timedelta(days=31))
    assert report.projects == [old]
    assert state.db.get_project(old) is None and not (tmp_path / "data" / "images" / old).exists()
    assert state.db.get_project(owned) is not None  # account-owned: 365 days
    assert purge(state, now=now + dt.timedelta(days=366)).projects == [owned]
    assert old not in capsys.readouterr().out


def test_privacy_notice_endpoint(tmp_path):
    with client_for(make_settings(tmp_path, retention_days=14)) as c:
        body = c.get("/api/privacy").json()
    assert body["retentionDays"] == 14 and body["accountRetentionDays"] == 365
    assert body["aiProviders"] == []  # mock only: nothing leaves the server
    md = body["markdown"]
    assert "個人資料保護法" in md and "刪除" in md and "OpenAI" in md


def test_privacy_lists_real_ai_providers(tmp_path, monkeypatch):
    s = make_settings(tmp_path, vision_provider="openai", openai_api_key="sk-test-not-real", openai_model="m")
    with client_for(s) as c:
        assert c.get("/api/privacy").json()["aiProviders"] == ["openai", "openai_astra"]


def test_settings_never_read_secrets_from_files_other_than_env():
    # Secrets are SecretStr: never rendered in repr/logs.
    s = Settings(_env_file=None, homebody_signing_key="x" * 40, openai_api_key="sk-abc")
    assert "sk-abc" not in repr(s) and "x" * 40 not in repr(s)
    assert os.environ.get("HOMEBODY_SIGNING_KEY") is None  # test isolation (conftest)


def test_cors_dev_origin_is_not_trusted_in_production(tmp_path):
    origin = {"Origin": "http://localhost:5173", "Access-Control-Request-Method": "PUT"}
    with client_for(make_settings(tmp_path)) as c:
        assert c.options("/api/projects/x", headers=origin).headers.get("access-control-allow-origin")
    with client_for(prod(tmp_path)) as c:
        assert "access-control-allow-origin" not in c.options("/api/projects/x", headers=origin).headers
