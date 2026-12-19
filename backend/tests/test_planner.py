from apiutil import client_for, make_settings, new_project
from pydantic import TypeAdapter

from app.catalog import SEED, CatalogItem
from app.plan.schema import FurnitureInstance, Opening, Room, Wall, empty_plan
from app.planner.audit import audit_plan, autofix_plan

items = {i.id: i for i in TypeAdapter(list[CatalogItem]).validate_json(SEED.read_bytes())}


def chair(key, x, y=2000, w=500):
    return FurnitureInstance(
        id=key, catalog_id=key, at=dict(x=x, y=y), rotation=0, size=dict(w=w, d=500, h=600)
    )


def home(*fs):
    p = empty_plan("project", "家", "now")
    p.rooms = [
        Room(
            id="r",
            type="living",
            name="客廳",
            polygon=[dict(x=x, y=y) for x, y in [(0, 0), (6000, 0), (6000, 5000), (0, 5000)]],
        )
    ]
    p.walls = [Wall(id="wall", a=dict(x=0, y=0), b=dict(x=6000, y=0), kind="interior", thickness=100)]
    p.openings = [Opening(id="door", wall_id="wall", offset=500, width=900, height=2000, sill=0, type="door")]
    p.furniture = list(fs)
    return p


def test_rules():
    result = audit_plan(home(chair("sofa-2", 100), chair("rug-large", 300), chair("tv-low", 1100)), items)
    assert {i.code for i in result.issues} == {"wall_overlap", "narrow_walkway", "tv_distance"}
    assert result.score == 68
    bed = home(chair("bed-double", 3000, w=1500), chair("nightstand", 1800), chair("nightstand-low", 4200))
    assert [i.code for i in audit_plan(bed, items).issues] == ["bed_clearance"]


def blocked():
    return home(chair("desk", 1000, 500), chair("storage", 1000, 500))


def test_fix():
    p = blocked()
    assert {i.code for i in audit_plan(p, items).issues} == {"door_blocked", "furniture_overlap"}
    fixed, changes, result = autofix_plan(p, items)
    assert changes and fixed != p and result.score == 100


def test_routes(tmp_path):
    with client_for(make_settings(tmp_path, daily_planner_limit=2)) as client:
        pid, h = new_project(client)
        p = blocked()
        p.id = pid
        root = f"/api/projects/{pid}/planner/"

        def post(path, plan=p, **kw):
            return client.post(root + path, headers=h, json=dict(plan=plan.model_dump(mode="json"), **kw))

        assert post("audit").json()["criticalCount"] == 3
        assert post("autofix").json()["audit"]["score"] == 100
        assert post("chat", message="").status_code == 422
        drafts = post("chat", message="親子宅", mode="propose").json()["proposals"]
        assert 2 <= len(drafts) <= 3
        for d in drafts:
            plan = type(p).model_validate(d["plan"])
            assert all(f.catalog_id in items for f in plan.furniture)
            assert audit_plan(plan, items).critical_count == 0
        changed = post("chat", plan, message="換暖沙色", mode="refine").json()["proposals"][0]
        assert changed["plan"]["furniture"][0]["color"] != plan.furniture[0].color
        assert post("chat", message="規劃").status_code == 429


def test_refine_walkway(tmp_path):
    with client_for(make_settings(tmp_path)) as client:
        pid, h = new_project(client)
        p = home(chair("desk", 1000), chair("storage", 2200))
        p.id = pid
        url = f"/api/projects/{pid}/planner/chat"
        payload = dict(
            message="客廳走道留寬一點", history=[dict(role="user", content="親子宅")], plan=p.model_dump()
        )
        assert client.post(url, json=payload).status_code == 401
        response = client.post(url, headers=h, json=payload).json()
        (proposal,) = response["proposals"]
        result = type(p).model_validate(proposal["plan"])
        assert [i.id for i in result.furniture] == ["desk", "storage"]
        assert result.furniture != p.furniture
        assert proposal["auditSummary"]["score"] == 100


def test_sample_and_project_isolation(tmp_path):
    from apiutil import save_calibrated_sample, upload

    with client_for(make_settings(tmp_path)) as client:
        pid, h = new_project(client)
        _, other = new_project(client)
        upload(client, pid, h)
        plan = save_calibrated_sample(client, pid, h)
        root = f"/api/projects/{pid}/planner/"
        for endpoint in ["audit", "chat", "autofix"]:
            payload = dict(plan=plan)
            if endpoint == "chat":
                payload["message"] = "兩大一小親子宅（大鞋櫃＋寬敞客廳）"
            assert client.post(root + endpoint, headers=other, json=payload).status_code == 404
            response = client.post(root + endpoint, headers=h, json=payload)
            assert response.status_code == 200
            if endpoint == "chat":
                first = response.json()["proposals"][0]
                assert first["auditSummary"]["criticalCount"] == 0
                plan = first["plan"]
                f = next(x for x in plan["furniture"] if x["catalogId"] == "desk")
                plan["furniture"].append({**f, "id": "clone", "at": {k: v + 200 for k, v in f["at"].items()}})
            if endpoint == "autofix":
                assert response.json()["changes"]
                assert response.json()["audit"]["criticalCount"] == 0
