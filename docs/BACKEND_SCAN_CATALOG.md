# Renter scans and furniture catalog

Run the API with the [backend setup](../README.md#backend-run-locally). Existing virtual environments need `.venv/bin/pip install -r requirements-dev.txt` for NumPy and multipart support. All examples run from `backend/` with the API on port 8000. These paths work offline.

## Import a scan

**`POST /api/projects/{id}/scan?version=1` replaces the saved plan**, including any placements. Use a new project for a separate design. Send the project's `X-Edit-Token` header. The version query should be the last version the editor read. If omitted, the server uses the version it saw when authorizing this request. This only protects against overlapping writes.

Use the project ID and token from `POST /api/projects`. The following commands demonstrate alternative uploads to a fresh project.

```bash
curl -X POST "http://localhost:8000/api/projects/$ID/scan?version=1" \
  -H "X-Edit-Token: $TOKEN" -F file=@fixtures/roomplan_2r.json

curl -X POST "http://localhost:8000/api/projects/$ID/scan?version=1" \
  -H "X-Edit-Token: $TOKEN" -H "Content-Type: model/gltf-binary" \
  --data-binary @fixtures/box.glb
```

Send one multipart field named `file`, or send bytes directly as `application/octet-stream`, `application/json`, `model/vnd.usdz+zip`, `application/zip`, `model/gltf-binary`, `model/obj` or `text/plain`. The streamed byte cap from `GET /api/config` applies to the entire request, including multipart framing (15 MiB by default). The derived plan also has the normal save limit (5 MiB by default).

A 200 response contains `{version, plan, warnings, issues}` (generated type `ScanResponse`). Use that version on the next save. No follow-up PUT is needed. The project ID, name and creation time survive. The scan file is discarded, no provider runs, and no vision quota is spent. A previously uploaded project image and its replay data remain available independently. Display an underlay only when the plan has an image `source`.

| Input | What gets imported | Limits and assumptions |
|---|---|---|
| [RoomPlan](https://developer.apple.com/documentation/roomplan/capturedroom/surface/dimensions) JSON | One Codable CapturedRoom object. Read walls, doors, windows and openings in metres with upright column-major transforms (16 numbers or four columns). | Single storey, up to 300 walls and 500 openings combined, 4 MiB JSON. Ignore scanned objects and floors. |
| USDZ | Look for a valid CapturedRoom JSON member anywhere in the archive, without extracting files to disk. | Up to 32 JSON members totalling 4 MiB uncompressed. No USDA or USDC scene parsing. If only the model is present, export the structured JSON separately. |
| [GLB 2](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html) | Selected scene and node transforms, float VEC3 positions, optionally indexed triangles in one embedded buffer. | No required extensions, external buffers, compressed geometry or sparse accessors. JSON chunk up to 2 MiB. |
| OBJ | Plain vertices and polygon faces, including negative indices. Materials and textures are ignored. | Metres, Y up. Up to 400,000 vertices and 400,000 triangles. |
| Hand-drawn and rental-plan photos | Use `PUT /api/projects/{id}/image` then `POST /api/projects/{id}/extract`. | Same calibration and draft-save workflow as developer drawings. |

RoomPlan maps world X and Z to plan X and Y in mm, with the minimum wall coordinates translated to zero. The geometry pipeline snaps wall nodes and opening intervals to 10 mm, splits junctions and derives clear rooms. Measured wall heights survive splits. Wall thickness defaults to 120 mm when unavailable or outside 50–600 mm. Sills use the median wall bottom as floor level. Both jambs must fit the nearest compatible wall. Check `plan.scan.unplacedOpenings` for unmatched jambs, height and sill in mm.

**GLB and OBJ are approximate.** Look for `plan.scan.approximate`, the persisted `SCAN_APPROXIMATE` warning and wall confidence 0.4. Orient a single storey along X/Z before export. The importer takes a horizontal slice 1.2 m above the lowest vertex and groups near-axis-aligned segments into runs of at least 600 mm. Height comes from vertical extent (1.5–6 m). Furniture, holes, noisy floors and double wall surfaces can create false or missing walls. Check measurements and add openings manually. A draft can save with issues such as `NO_ROOMS` that block elevations and walk mode.

Failures preserve the prior plan. Errors use the standard `error.{code,message,requestId}` envelope. Missing token returns 401, wrong token or missing project 404, empty or malformed form 400, stale version 409 with `currentVersion`, oversized upload or plan 413, unsupported content type 415, and unusable scan 422 (`INVALID_SCAN` or `SCAN_UNSUPPORTED` for USDZ without readable room data).

## Browse furniture

These public routes are read-only.

| GET path | Result |
|---|---|
| `/api/catalog` | `{items, total, limit, offset}` ordered by slug. Combine exact `room_group`, `style` and `category`, substring `q`, and inclusive integer TWD `min_price` and `max_price`. Default `limit=50` (1–100), `offset=0`. Invalid ranges return 422. |
| `/api/catalog/facets` | `{styles, categories, roomGroups}` for visible items, with room groups in menu order. |
| `/api/catalog/{id}` | One `CatalogItem` by stable ID, or 404. |

```bash
curl -G http://localhost:8000/api/catalog --data-urlencode room_group=書房 \
  -d category=shelf --data-urlencode q=書櫃 -d limit=10
curl http://localhost:8000/api/catalog/bookcase
```

Search ignores case and accents across names, tags, brand, retailer, category, slug and external ID. The [30 built-in items](FURNITURE.md) are current popular styles, one per use, with style tags, editable reference dimensions and no prices or store links. Generic names stay searchable through `name_original`. Wall-hung items carry `model.params.lift` (mm), which becomes the placement's floor elevation. Price filters exclude unpriced items. The 24 retired records remain available by ID for existing plans. No retailer photos or meshes are included.

## Save placements

Pass the optional `plan.furniture` array through the existing `PUT /api/projects/{id}` with `{version, plan}`. Existing v1 plans may omit it. Each instance ID must be unique across the plan. Unknown catalog IDs return 422 `UNKNOWN_CATALOG_ID`.

```json
{
  "id": "f1",
  "catalogId": "bookcase",
  "at": {"x": 1800, "y": 255},
  "rotation": 0,
  "size": {"w": 800, "d": 350, "h": 1800},
  "elevation": 0,
  "label": "洞洞板開放層架"
}
```

Copy `widthMm/depthMm/heightMm` into `size` at placement. The saved snapshot drives footprints, 3D and dimensioned elevation outlines even after a catalog change. Coordinates refer to the footprint centre. Elevation is the bottom above floor level in mm. Rotation is clockwise in degrees, with the back facing −Y at zero. The editor owns 15° snapping and wall snapping. Free rotations within ±360° are valid.

## Catalog import

Use the seed as a complete JSON example. CSV uses the same column names, with JSON arrays in `style_tags` and JSON objects in `model` (quote these cells with a CSV writer). Use UTF-8. The importer accepts snake_case or API camelCase. Supply an ISO timestamp with time zone in `updated_at`, positive integer mm dimensions and stable source identifiers. Brand, retailer, integer TWD price and HTTPS product URL are optional. Use an empty array for untagged styles. Keep external IDs as strings so leading zeroes survive.

```bash
.venv/bin/python scripts/import_catalog.py fixtures/catalog.json --dry-run
.venv/bin/python scripts/import_catalog.py path/to/feed.csv --db data/homebody.sqlite3
```

The default database is `$DATA_DIR/homebody.sqlite3` or `backend/data/homebody.sqlite3`. Pass `--db` for paths configured only in an env file. Startup inserts missing seed entries and preserves imported updates. Each feed is atomic. Validation errors include row numbers (first data record is 1) and return a nonzero exit status. A repeated `(source, external_id)` within one batch fails. Subsequent imports update that pair while retaining its original catalog ID. IDs and slugs must be unique. Dry runs check conflicts and roll back item changes. The JSON report contains `dryRun`, `inserted`, `updated` and `errors`.

Parametric models use `kind: "parametric"`, a `primitive` (box, sofa, bed, shelf, table, chair, wardrobe, desk or lamp) and optional scalar `params`. Asset references require `kind: "asset"`, an HTTPS `url`, `license` of CC0 or CC-BY and nonempty `attribution`. Display credit when using an asset. The importer never downloads content or scrapes retailers.
