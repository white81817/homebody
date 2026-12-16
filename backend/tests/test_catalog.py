import csv
import json

import pytest
from apiutil import client_for, make_settings, new_project
from import_catalog import main
from pydantic import ValidationError

from app.catalog import SEED, Catalog, CatalogItem
from app.db import Database

ROWS = json.loads(SEED.read_text())


@pytest.fixture
def client(tmp_path):
    with client_for(make_settings(tmp_path)) as c:
        yield c


def test_seed_facets_and_detail(client):
    page = client.get("/api/catalog").json()
    assert 20 <= page["total"] == len(page["items"]) <= 30
    for item in page["items"]:
        assert item["productUrl"].startswith("https://www.ikea.com.tw/zh/products/")
        assert item["model"]["kind"] == "parametric"
        assert item["currency"] == "TWD" and not item["priceVerified"] and not item["dimsVerified"]
    item = page["items"][0]
    assert client.get("/api/catalog/" + item["id"]).json() == item
    assert client.get("/api/catalog/missing").status_code == 404
    facets = client.get("/api/catalog/facets").json()
    assert {"北歐", "奶油風", "日式無印", "工業風", "侘寂"} <= set(facets["styles"])
    assert {"shelf", "sofa", "bed", "chair"} <= set(facets["categories"])


def test_search_and_pagination(client):
    def page(**params):
        return client.get("/api/catalog", params=params).json()

    assert page(q="poang")["items"][0]["nameOriginal"] == "POÄNG"
    assert page(q="書櫃")["items"][0]["nameOriginal"] == "BILLY"
    filters = dict(q="kallax", category="shelf", style="北歐")
    a, b = page(**filters, limit=1), page(**filters, limit=1, offset=1)
    assert a["total"] == b["total"] == 2 and a["items"][0]["id"] != b["items"][0]["id"]
    price = a["items"][0]["price"]
    assert page(**filters, min_price=price, max_price=price)["items"] == a["items"]
    assert page(**filters, offset=2)["items"] == []
    assert page(q="kallax", style="工業風")["total"] == 0
    assert page(q="kallax", category="bed")["total"] == 0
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
        plan["furniture"][0]["catalogId"] = row["id"]
        assert client.put(path, headers=h, json=body).status_code == 200
    incoming = dict(row, width_mm=780, id="different", price_verified=True)
    feed = tmp_path / "feed.json"
    feed.write_text(json.dumps([incoming]))
    assert main([str(feed), "--db", str(settings.db_path)]) == 0
    with client_for(settings) as client:
        item = client.get("/api/catalog/" + row["id"]).json()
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
