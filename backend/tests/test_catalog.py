import csv
import json

import pytest
from apiutil import client_for, make_settings, new_project
from import_catalog import main
from pydantic import ValidationError

from app.catalog import LEGACY, SEED, Catalog, CatalogItem
from app.db import Database
from app.plan.schema import FurnitureInstance

ROWS = json.loads(SEED.read_text())


@pytest.fixture
def client(tmp_path):
    with client_for(make_settings(tmp_path)) as c:
        yield c


def all_items(client):
    page = client.get("/api/catalog").json()
    assert page["limit"] == len(page["items"]) == 50
    for offset in range(50, page["total"], 50):
        page["items"].extend(client.get("/api/catalog", params={"offset": offset}).json()["items"])
    return page


def test_seed_facets_and_detail(client):
    page = all_items(client)
    assert 105 <= page["total"] == len(page["items"]) <= 115
    for key in ("id", "slug", "nameZh"):
        assert len({i[key] for i in page["items"]}) == page["total"]
    originals = [
        "sofa-2",
        "sofa-3",
        "sofa-l",
        "lounge-chair",
        "coffee-table",
        "tv-console",
        "dining-4",
        "dining-6",
        "dining-chair",
        "sideboard",
        "bed-single",
        "bed-double",
        "bed-queen",
        "nightstand",
        "wardrobe",
        "vanity-desk",
        "desk",
        "office-chair",
        "bookcase",
        "kitchen-counter",
        "island",
        "bar-stool",
        "fridge",
        "washer",
        "toilet",
        "basin",
        "shower",
        "bathtub",
        "shoe-cabinet",
        "storage",
    ]
    assert [i["id"] for i in page["items"][:30]] == originals
    for n, row in enumerate(ROWS, 1):
        item = CatalogItem.model_validate(row)
        assert item.slug == f"{n:02d}-{item.id}"
        assert item.model.primitive != "box"
        if n > 30:
            assert item.updated_at.isoformat() == "2026-12-19T12:00:00+08:00"
    for item in page["items"]:
        assert item["productUrl"] is item["price"] is item["brand"] is None
        assert item["model"]["kind"] == "parametric"
        assert item["currency"] == "TWD" and not item["priceVerified"] and not item["dimsVerified"]
    item = page["items"][0]
    assert client.get("/api/catalog/" + item["id"]).json() == item
    assert client.get("/api/catalog/missing").status_code == 404
    facets = client.get("/api/catalog/facets").json()
    assert facets["styles"] == ["侘寂風", "北歐無印", "奶油風", "現代簡約"]
    assert all(item["styleTags"] for item in page["items"])
    assert facets["roomGroups"] == ["客廳", "餐廳", "臥室", "書房", "廚房與家電", "衛浴", "玄關與收納"]
    assert [i["id"] for i in page["items"]] == [row["id"] for row in ROWS]
    assert facets["roomCounts"] == {
        room: sum(row["room_group"] == room for row in ROWS) for room in facets["roomGroups"]
    }
    assert {"shelf", "sofa", "bed", "chair"} <= set(facets["categories"])


def test_search_and_pagination(client):
    def page(**params):
        return client.get("/api/catalog", params=params).json()

    assert page(q="ikea")["total"] == 0
    # Generic names stay searchable beside the styled ones, and style is a keyword too.
    for q, item_id in [
        ("書櫃", "bookcase"),
        ("洞洞板", "bookcase"),
        ("洗手台", "basin"),
        ("高腳椅", "bar-stool"),
    ]:
        assert item_id in [i["id"] for i in page(q=q)["items"]]
    assert {"sofa-2", "lounge-chair", "bathtub"} <= {i["id"] for i in page(q="奶油風")["items"]}
    assert page(style="奶油風")["total"] == page(q="奶油風")["total"]
    assert page(room_group="衛浴")["total"] == page(q="衛浴")["total"] == 12
    assert page(q="tv_screen")["total"] == 3
    filters = dict(q="雙人床", category="bed", room_group="臥室")
    a, b = page(**filters, limit=1), page(**filters, limit=1, offset=1)
    assert a["total"] == b["total"] == 3
    assert [(p["items"][0]["widthMm"], p["items"][0]["depthMm"]) for p in (a, b)] == [
        (1580, 2000),
        (1880, 2000),
    ]
    assert page(**filters, min_price=0)["total"] == 0
    assert page(**filters, offset=3)["items"] == []
    assert page(q="沙發", style="工業風")["total"] == 0
    assert page(q="沙發")["total"] >= 8
    assert page(q="沙發", category="bed")["total"] == 0
    for bad in [dict(limit=101), dict(offset=-1), dict(min_price=100, max_price=1)]:
        assert client.get("/api/catalog", params=bad).status_code == 422


def test_snapshot_survives_upsert_and_restart(tmp_path):
    settings = make_settings(tmp_path)
    row = ROWS[0]
    with client_for(settings) as client:
        pid, h = new_project(client)
        path = "/api/projects/" + pid
        plan = client.get(path, headers=h).json()["plan"]
        plan["furniture"] = [
            dict(
                id="f1",
                catalogId="missing",
                at=dict(x=500, y=900),
                rotation=30,
                size=dict(w=row["width_mm"], d=row["depth_mm"], h=row["height_mm"]),
                elevation=0,
            )
        ]
        body = dict(plan=plan, version=1)
        assert client.put(path, headers=h, json=body).json()["error"]["code"] == "UNKNOWN_CATALOG_ID"
        plan["furniture"][0].update(catalogId=row["id"], color="#6F1710", material="leather")
        assert client.put(path, headers=h, json=body).status_code == 200
    incoming = dict(row, width_mm=780, id="different", price=2400, price_verified=True, style_tags=["北歐"])
    feed = tmp_path / "feed.json"
    feed.write_text(json.dumps([incoming]))
    assert main([str(feed), "--db", str(settings.db_path)]) == 0
    with client_for(settings) as client:
        item = client.get("/api/catalog/" + row["id"]).json()
        assert client.get("/api/catalog", params=dict(style="北歐", min_price=2400, max_price=2400)).json()[
            "items"
        ] == [item]
        assert item["priceVerified"] and item["widthMm"] == 780 and item["id"] == row["id"]
        assert client.get(path, headers=h).json()["plan"]["furniture"] == plan["furniture"]


def test_csv_import_and_validation_report(tmp_path, capsys):
    path = tmp_path / "feed.csv"
    db = tmp_path / "test.db"
    args = [str(path), "--db", str(db)]
    row = ROWS[0]
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=row.keys())
        writer.writeheader()
        writer.writerow({k: json.dumps(v) if k in {"style_tags", "model"} else v for k, v in row.items()})
    assert main([*args, "--dry-run"]) == 0
    catalog = Catalog(Database(db))
    assert not catalog.get(row["id"])
    assert main(args) == 0
    assert catalog.get(row["id"]) == CatalogItem.model_validate(row)
    capsys.readouterr()
    path = tmp_path / "bad.json"
    path.write_text(json.dumps([ROWS[1], dict(row, price=-1), dict(row, currency="USD")]))
    assert main([str(path), "--db", str(db)]) == 1
    errors = json.loads(capsys.readouterr().out)["errors"]
    assert len(errors) == 2 and "row 2 price" in errors[0] and "row 3 currency" in errors[1]
    assert not catalog.get(ROWS[1]["id"])


def test_identity_collision_rolls_back_batch(tmp_path):
    catalog = Catalog(Database(tmp_path / "db"))
    item = CatalogItem.model_validate(ROWS[0])
    for other in [item, item.model_copy(update={"external_id": "other"})]:
        with pytest.raises(ValueError, match="row 2"):
            catalog.upsert([item, other])
        assert not catalog.get(item.id)


def test_allowed_asset_requires_credit_and_https():
    asset = dict(kind="asset", license="CC-BY", url="https://example.com/seat.glb", attribution="Designer")
    item = dict(ROWS[0], model=asset)
    assert CatalogItem.model_validate(item).model.license == "CC-BY"
    for bad in [dict(attribution=" "), dict(license="restricted"), dict(url="file:///seat.glb")]:
        with pytest.raises(ValidationError):
            CatalogItem.model_validate(dict(item, model={**asset, **bad}))


def test_reserved_route_cannot_become_an_item():
    with pytest.raises(ValidationError, match="reserved"):
        CatalogItem.model_validate(dict(ROWS[0], id="facets"))


@pytest.mark.parametrize("upgrade", [True, False])
def test_legacy_projects_round_trip(tmp_path, upgrade):
    settings = make_settings(tmp_path)
    old = [CatalogItem.model_validate(i) for i in json.loads(LEGACY.read_text())]
    assert len(old) == 24
    if upgrade:
        db = Database(settings.db_path)
        Catalog(db).upsert(old)
        with db.conn() as conn:
            conn.execute("ALTER TABLE catalog DROP COLUMN retired")
    with client_for(settings) as c:
        pid, h = new_project(c)
        path = "/api/projects/" + pid
        plan = c.get(path, headers=h).json()["plan"]
        plan["furniture"] = [
            dict(
                id=f"f{n}",
                catalogId=i.id,
                at=dict(x=n * 1000, y=100),
                rotation=15,
                elevation=0,
                label=i.name_original,
                size=dict(w=i.width_mm + 1, d=i.depth_mm, h=i.height_mm),
            )
            for n, i in enumerate(old)
        ]
        assert c.put(path, headers=h, json=dict(plan=plan, version=1)).status_code == 200
    with client_for(settings) as c:
        assert c.get("/api/catalog").json()["total"] == len(ROWS)
        assert not any(i["id"].startswith("ikea-") for i in all_items(c)["items"])
        for i in old:
            assert c.get("/api/catalog/" + i.id).json()["model"]["primitive"] == i.model.primitive
        saved = c.get(path, headers=h).json()
        assert saved["plan"]["furniture"] == plan["furniture"]
        plan["furniture"][0]["rotation"] = 90
        assert c.put(path, headers=h, json=dict(plan=plan, version=saved["version"])).status_code == 200
        assert c.get(path, headers=h).json()["plan"]["furniture"] == plan["furniture"]


def test_restart_refreshes_stale_builtin_rows_in_place(tmp_path):
    """A database seeded with the previous generic menu gets the new names, sizes and order."""
    settings = make_settings(tmp_path)
    db = Database(settings.db_path)
    old = []
    for n, row in enumerate(r for r in reversed(ROWS) if r["id"] not in ("lounge-chair", "bar-stool")):
        model = dict(row["model"], params={})
        old.append(
            dict(
                row,
                slug=f"{n + 1:02d}-x",
                name_zh="舊名",
                model=model,
                updated_at="2026-12-18T00:00:00+08:00",
            )
        )
    Catalog(db).upsert([CatalogItem.model_validate(r) for r in old])
    with client_for(settings) as c:
        pid, h = new_project(c)
        path = "/api/projects/" + pid
        plan = c.get(path, headers=h).json()["plan"]
        plan["furniture"] = [
            dict(
                id="f1",
                catalogId="tv-console",
                at=dict(x=0, y=0),
                rotation=0,
                label="電視櫃",
                size=dict(w=1800, d=400, h=450),
            )
        ]
        assert c.put(path, headers=h, json=dict(plan=plan, version=1)).status_code == 200
        page = all_items(c)
        assert [(i["id"], i["slug"], i["nameZh"]) for i in page["items"]] == [
            (r["id"], r["slug"], r["name_zh"]) for r in ROWS
        ]
        assert c.get("/api/catalog/tv-console").json()["model"]["params"] == {"lift": 250}
        # The saved placement keeps its own label, size and floor position.
        saved = c.get(path, headers=h).json()["plan"]["furniture"][0]
        assert saved["label"] == "電視櫃" and saved["size"] == dict(w=1800, d=400, h=450)
        assert saved["elevation"] == 0


def test_instance_appearance():
    base = dict(
        id="f1",
        catalogId="sofa-2",
        at=dict(x=0, y=0),
        rotation=0,
        size=dict(w=1700, d=950, h=780),
        elevation=0,
    )
    plain = FurnitureInstance.model_validate(base)
    assert plain.color is plain.material is None
    assert plain.model_dump(exclude_none=True, by_alias=True) == base
    styled = FurnitureInstance(**base, color="#aA125F", material="wood_light")
    assert FurnitureInstance.model_validate_json(styled.model_dump_json()) == styled
    for invalid in [
        dict(color="#fff"),
        dict(color="#ZZZZZZ"),
        dict(color="012345"),
        dict(color="#12345678"),
        dict(material="plastic"),
    ]:
        with pytest.raises(ValidationError):
            FurnitureInstance(**base, **invalid)
