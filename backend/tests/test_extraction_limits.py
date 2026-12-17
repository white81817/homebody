"""Spend / concurrency guard (review #10), using a counting fake provider."""

from __future__ import annotations

import asyncio
import copy

import httpx
import pytest
from apiutil import CountingProvider, client_for, make_settings, new_project, png_bytes, upload

from app.db import Database
from app.main import create_app
from app.vision.base import ProviderError


def _distinct_image(i: int) -> bytes:
    return png_bytes(1260, 1200, (255, 255, 255 - i))


def test_per_project_limit_persists_across_restart(tmp_path) -> None:
    settings = make_settings(tmp_path, project_extraction_limit=2)
    fake = CountingProvider()
    with client_for(settings, provider=fake) as c:
        pid, h = new_project(c)
        for i in range(2):
            upload(c, pid, h, _distinct_image(i))  # new pixels → cache miss
            assert c.post(f"/api/projects/{pid}/extract", headers=h).status_code == 200
        upload(c, pid, h, _distinct_image(2))
        r = c.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 429 and r.json()["error"]["code"] == "PROJECT_QUOTA"
        assert fake.calls == 2
    # restart: counters live in SQLite
    fake2 = CountingProvider()
    with client_for(settings, provider=fake2) as c:
        r = c.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 429
        assert fake2.calls == 0


def test_global_daily_limit(tmp_path) -> None:
    fake = CountingProvider()
    with client_for(make_settings(tmp_path, daily_extraction_limit=2), provider=fake) as c:
        for i in range(2):
            pid, h = new_project(c)
            upload(c, pid, h, _distinct_image(i))
            assert c.post(f"/api/projects/{pid}/extract", headers=h).status_code == 200
        pid, h = new_project(c)
        upload(c, pid, h, _distinct_image(5))
        r = c.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 429
        assert r.json()["error"]["code"] == "DAILY_QUOTA"
        assert int(r.headers["retry-after"]) > 0
        assert fake.calls == 2


def test_cache_hit_is_free_even_when_quota_exhausted(tmp_path) -> None:
    fake = CountingProvider()
    with client_for(make_settings(tmp_path, project_extraction_limit=1), provider=fake) as c:
        pid, h = new_project(c)
        upload(c, pid, h)
        assert c.post(f"/api/projects/{pid}/extract", headers=h).status_code == 200
        r = c.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 200 and r.json()["cached"] is True
        assert fake.calls == 1


def test_kill_switch_means_zero_calls(tmp_path) -> None:
    fake = CountingProvider()
    with client_for(make_settings(tmp_path, extraction_enabled=False), provider=fake) as c:
        pid, h = new_project(c)
        upload(c, pid, h)
        r = c.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 503 and r.json()["error"]["code"] == "EXTRACTION_DISABLED"
        assert c.get("/api/config").json()["extractionEnabled"] is False
        # manual editing still works
        plan = c.get(f"/api/projects/{pid}", headers=h).json()["plan"]
        assert c.put(f"/api/projects/{pid}", headers=h, json={"version": 1, "plan": plan}).status_code == 200
    assert fake.calls == 0


def test_repair_retry_charges_and_feeds_errors_back(tmp_path, sample_raw_dict) -> None:
    bad = copy.deepcopy(sample_raw_dict)
    bad["walls"][0]["a"] = {"x": 99999, "y": 150}  # outside the image
    fake = CountingProvider(responses=[bad, sample_raw_dict])
    settings = make_settings(tmp_path)
    with client_for(settings, provider=fake) as c:
        pid, h = new_project(c)
        upload(c, pid, h)
        r = c.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 200, r.text
    assert fake.calls == 2
    assert fake.hints[0] is None and "outside" in fake.hints[1]
    assert Database(settings.db_path).usage("project", pid) == 2


def test_invalid_twice_fails_safely(tmp_path) -> None:
    fake = CountingProvider(responses=[{"walls": "nope"}, {"walls": [{"a": 1}]}])
    with client_for(make_settings(tmp_path), provider=fake) as c:
        pid, h = new_project(c)
        upload(c, pid, h)
        r = c.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 502 and r.json()["error"]["code"] == "EXTRACTION_INVALID"
        assert "nope" not in r.text
    assert fake.calls == 2


def test_no_repair_when_budget_too_small(tmp_path) -> None:
    fake = CountingProvider(responses=[{"walls": "nope"}])
    settings = make_settings(tmp_path, extraction_timeout_s=5, min_repair_budget_s=10)
    with client_for(settings, provider=fake) as c:
        pid, h = new_project(c)
        upload(c, pid, h)
        assert c.post(f"/api/projects/{pid}/extract", headers=h).status_code == 502
    assert fake.calls == 1


def test_provider_error_is_mapped_without_upstream_text(tmp_path) -> None:
    err = ProviderError(
        "PROVIDER_RATE_LIMITED", "影像辨識服務暫時忙碌，請稍後再試。", status=503, retry_after=30
    )
    fake = CountingProvider(responses=[err])
    with client_for(make_settings(tmp_path), provider=fake) as c:
        pid, h = new_project(c)
        upload(c, pid, h)
        r = c.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 503 and r.headers["retry-after"] == "30"
        # a failed call is not cached; the next click retries
        assert c.post(f"/api/projects/{pid}/extract", headers=h).status_code == 200
    assert fake.calls == 2


def test_deadline_times_out(tmp_path) -> None:
    fake = CountingProvider(delay_s=2.0)
    with client_for(make_settings(tmp_path, extraction_timeout_s=0.3), provider=fake) as c:
        pid, h = new_project(c)
        upload(c, pid, h)
        r = c.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 504 and r.json()["error"]["code"] == "EXTRACTION_TIMEOUT"


@pytest.mark.anyio
@pytest.mark.parametrize("billing", [False, True])
async def test_duplicate_clicks_share_one_provider_call(tmp_path, billing) -> None:
    fake = CountingProvider(delay_s=0.2)
    app = create_app(make_settings(tmp_path, billing_enabled=billing, signup_credits=500), provider=fake)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            r = await c.post("/api/projects", json={})
            pid, tok = r.json()["id"], r.json()["editToken"]
            h = {"X-Edit-Token": tok}
            from conftest import SAMPLE_PNG

            await c.put(
                f"/api/projects/{pid}/image",
                content=SAMPLE_PNG.read_bytes(),
                headers={**h, "Content-Type": "image/png"},
            )
            if billing:
                h["X-Account-Token"] = (await c.post("/api/accounts")).json()["accountToken"]
            rs = await asyncio.gather(*[c.post(f"/api/projects/{pid}/extract", headers=h) for _ in range(5)])
            if billing:
                statuses = [r.json()["charge"]["status"] for r in rs]
                assert statuses.count("committed") == 1
                assert statuses.count("refunded") == 4
    assert [r.status_code for r in rs] == [200] * 5
    assert fake.calls == 1


@pytest.mark.anyio
async def test_global_concurrency_cap_and_busy(tmp_path) -> None:
    fake = CountingProvider(delay_s=0.5)
    settings = make_settings(tmp_path, max_concurrent_extractions=1, queue_wait_s=0.1)
    app = create_app(settings, provider=fake)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            projects = []
            for i in range(2):
                r = await c.post("/api/projects", json={})
                pid, h = r.json()["id"], {"X-Edit-Token": r.json()["editToken"]}
                await c.put(
                    f"/api/projects/{pid}/image",
                    content=_distinct_image(i),
                    headers={**h, "Content-Type": "image/png"},
                )
                projects.append((pid, h))
            rs = await asyncio.gather(
                *[c.post(f"/api/projects/{pid}/extract", headers=h) for pid, h in projects]
            )
    codes = sorted(r.status_code for r in rs)
    assert codes == [200, 503]
    busy = next(r for r in rs if r.status_code == 503)
    assert busy.json()["error"]["code"] == "BUSY" and busy.headers["retry-after"]
    assert fake.calls == 1
