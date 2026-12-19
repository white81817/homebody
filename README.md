# homebody

From a Taiwanese developer floor plan (建商平面配置圖: Chinese labels, mm/cm dimension chains) to a corrected to-scale plan, per-wall elevations (立面圖) and a walkable 3D space. UI language: Traditional Chinese (zh-TW).

Plan and scope: [docs/MVP_PLAN.md](docs/MVP_PLAN.md). Its review and the item-by-item reconciliation are in [docs/MVP_PLAN_REVIEW.md](docs/MVP_PLAN_REVIEW.md) and §11 of the plan.

**Desktop pilot**. The Traditional Chinese frontend uses the FastAPI project, image, scan and catalog endpoints. Start with the built-in 範例平面圖 or upload a [supported scan](docs/BACKEND_SCAN_CATALOG.md). The image workflow in this build uses the mock provider only.

## Layout

```
backend/
  app/
    main.py, asgi.py       FastAPI app factory / ASGI entry (serves /api and frontend/dist)
    config.py              settings from env (see backend/.env.example)
    db.py, storage.py      SQLite (WAL) + atomic local file storage under DATA_DIR
    images.py              upload normalisation (sniff, pixel caps, EXIF, RGB, ≤2048 px, pixel SHA-256)
    extraction.py          spend/concurrency guard around the vision provider
    jobs.py                async job runner (photo/video → 3D, floor plan → 3D model)
    reconstruction/        ReconstructionProvider (openai astra + mock), media intake, Blender runner,
                           geometry → plan, model-vs-plan cross-check
    billing/               accounts, append-only credit ledger, metering, entitlements, payment providers
    errors.py              safe zh-TW JSON errors with request ids
    api/                   routes + request/response models
    plan/                  homebody.plan/1.1 schema (also reads /1), validation, post-processing pipeline
    vision/                RawExtraction model, prompt, anthropic/openai/gemini (HTTP) + mock
  fixtures/                committed sample: PNG, raw extraction, hand-specified expected plan
  scripts/                 gen_sample_plan.py, sample_spec.py, export_schema.py
  tests/                   pytest suite (no network)
shared/                    generated JSON Schemas (plan.v1, raw_extraction)
frontend/src/lib/plan/types.gen.ts   generated TS types for the plan + API
```

## Backend: run locally

Requires Python 3.12. Docker isn't needed.

```bash
cd backend
python3.12 -m venv .venv                       # once
.venv/bin/pip install -r requirements-dev.txt  # once
cp .env.example .env                           # optional; every setting has a default
.venv/bin/uvicorn app.asgi:app --reload --port 8000
```

- API docs: http://localhost:8000/api/docs
- Without any API key the **mock provider** is used. It recognises only the committed sample `backend/fixtures/sample_2r2l.png` and fails clearly on other images. For demos you can set `MOCK_FALLBACK_SAMPLE=true`.
- To use a real vision model, set one of `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` + `OPENAI_MODEL`, or `GEMINI_API_KEY` + `GEMINI_MODEL`. You can also set `VISION_PROVIDER` explicitly. Keys are read from the environment or `backend/.env` only.
- Data (SQLite and normalised images) goes to `backend/data/`, or to `DATA_DIR` if set. It is gitignored.
- If `frontend/dist` exists, the same process serves the SPA at `/`.

### Try the flow with curl

```bash
R=$(curl -s -X POST localhost:8000/api/projects -H 'content-type: application/json' -d '{"name":"範例"}')
ID=$(echo "$R" | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
TOKEN=$(echo "$R" | python3 -c 'import sys,json;print(json.load(sys.stdin)["editToken"])')
curl -s -X PUT localhost:8000/api/projects/$ID/image -H "X-Edit-Token: $TOKEN" \
     -H 'content-type: image/png' --data-binary @fixtures/sample_2r2l.png
curl -s -X POST localhost:8000/api/projects/$ID/extract -H "X-Edit-Token: $TOKEN" | python3 -m json.tool | head -40
```

### API summary (`/api`)

| Method & path | Purpose |
|---|---|
| `GET /health`, `GET /config` | readiness (DB and storage); provider, limits, kill switch |
| `POST /projects` | create a project and get `{id, editToken, version}` back. The token is shown once; send it as `X-Edit-Token` |
| `GET /projects/{id}` | plan, version, image info, output `issues` |
| `PUT /projects/{id}` `{version, plan}` | atomic optimistic save; returns `409 VERSION_CONFLICT` with `currentVersion` |
| `PUT /projects/{id}/image` | raw body, `Content-Type: image/png\|jpeg\|webp`, size and pixel limits |
| `GET /projects/{id}/image` | the normalised PNG (private, no-store) |
| `POST /projects/{id}/extract` `{calibration?, units?, crop?}` | returns a draft plan and warnings, and doesn't save it. Passing calibration or units replays the stored pixel observations without a provider call |
| `POST /projects/{id}/autolayout` | AI 自動配置. Suggest 1–3 furniture drafts for selected rooms of the saved, scale-confirmed plan |
| `POST /projects/{id}/scan?version=1` | import RoomPlan JSON, USDZ with embedded JSON, GLB or OBJ and persist the resulting plan |
| `GET /catalog`, `GET /catalog/facets`, `GET /catalog/{id}` | browse, filter and look up furniture |
| `DELETE /projects/{id}` | deletes the rows, files, jobs, assets and cache entries |
| `POST /projects/{id}/reconstructions` | photos or a short video → async 3D reconstruction job → editable draft plan |
| `POST /projects/{id}/model3d` | saved, scale-confirmed plan → async 3D model job with a dimension cross-check |
| `GET /projects/{id}/jobs[/{jobId}]`, `POST …/jobs/{jobId}/crosscheck` | job status/results; re-check a model against the saved plan |
| `GET /projects/{id}/assets/{assetId}` | stored GLB / .blend / Blender script / geometry JSON (private) |
| `POST /accounts`, `GET /accounts/me[/ledger]` | wallet account (`X-Account-Token`), balance, ledger |
| `GET /billing/pricing`, `POST /billing/checkout`, `GET /billing/orders/{id}` | plans, credit costs, products; hosted checkout (PAYUNi default) |
| `POST /payments/webhook/{provider}` | signed payment notifications → idempotent credit |

3D jobs, credits and payments: [docs/BACKEND_3D_BILLING.md](docs/BACKEND_3D_BILLING.md). Pricing and AI cost estimates (zh-TW, TWD): [docs/PRICING.md](docs/PRICING.md). Billing is off by default (`BILLING_ENABLED=false`); without `OPENAI_API_KEY` the reconstruction provider is a mock that returns a fixed demo room flagged `DEMO_RESULT`.

For `/extract`, `crop` is `{x, y, width, height}` in integer pixels of the original normalized image. Candidate boxes in `plan.extraction.unitCandidates` and calibration points use this same coordinate system. A calibration or units replay without a crop uses the last observations, including their crop. New image drafts require confirmation even with printed dimensions. The editor saves `source.scaleMethod` as `user_calibration` or `user_area` and clears `extraction.needsCalibration`. Plans without an image use `scaleConfirmation`. The optional `/model3d` draft override requires both the saved and submitted plans to have geometry and confirmed scale.

For `/autolayout`, send JSON like the following with the edit token. The editor also sends the saved version as a quoted `If-Match` value and a fresh `Idempotency-Key` per submission. Billing requires `X-Account-Token`.

```json
{
  "household": "couple",
  "style": "nordic",
  "needs": { "wfhDesk": true, "diningSeats": 4, "storage": "normal", "guestBed": false, "kidsRoom": false },
  "budgetTier": "mid",
  "replaceExisting": false,
  "variants": 3
}
```

Optional `roomIds` selects up to 50 rooms (default all, up to 50). Occupancy uses furniture centres. Each variant includes editable plan furniture, `replacedIds`, per-room counts and warnings. Only remove `replacedIds` when applying that variant. Rooms without a viable placement keep their originals. If all selected rooms are occupied and replacement is off, the server returns `skippedRooms` and an empty variant list for free. Save the chosen result via the normal versioned PUT. See [deployment](docs/DEPLOY.md) and [pricing](docs/PRICING.md).

Every `/projects/{id}` route requires the edit token. There are no public read links in the pilot.

## Tests, lint, generated files

```bash
cd backend
.venv/bin/pytest                               # full suite; mock provider, no network
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/python scripts/export_schema.py      # regenerate shared/*.json + frontend types (--check in CI)
.venv/bin/python scripts/gen_sample_plan.py    # regenerate the sample fixture (needs a CJK font, e.g. macOS STHeiti)
```

The expected plan in `fixtures/sample_2r2l.expected.json` comes from hand-computed values in `scripts/sample_spec.py`. It isn't produced by the post-processor, so the golden test actually checks the pipeline.

## Frontend

For development, use two terminals from the repo root after the Python setup above.

```bash
cd backend
VISION_PROVIDER=mock .venv/bin/uvicorn app.asgi:app --host 127.0.0.1 --port 8000 --reload
```

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open http://127.0.0.1:5173. Vite proxies `/api` to port 8000. Set `HOMEBODY_BACKEND` to use a different API origin.

For a single-process production build, stop the development servers and run from the repo root.

```bash
(cd frontend && npm ci && npm run build)
cd backend
VISION_PROVIDER=mock .venv/bin/uvicorn app.asgi:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. The browser stores each project's edit token in localStorage. Different origins (including port numbers) have separate project lists. Clearing site data loses access. On a version conflict, download the current draft before reloading the server copy.

- Choose **體驗範例** then **使用範例平面圖**. For a scan, choose **新增專案**. Mesh imports are approximate and require manual openings.
- If the image appears to contain multiple units, choose a proposed 戶別 or drag a rectangle around one unit, then confirm re-extraction. The server crops the stored normalized PNG. The original remains available. Each new crop uses the normal extraction limits and billing rules.
- Before viewing 3D or exporting elevations, confirm a known length, accept the suggested area-based scale, or enter 室內坪數. This applies to scans and photo drafts too. The estimate uses clear room polygons excluding balconies and 1 坪 = 3.305785 m². Check the implied area before accepting. 權狀坪數 can include common areas.
- In **平面校正**, click or drag two points for a wall or scale reference. Enter known lengths in mm. Calibration rescales the edited geometry and preserves furniture sizes. Review highlighted dashed partitions by selecting each wall to confirm or delete it. Select a 房間未分割 warning to inspect the room for missing walls. Select a room to rename it. Select furniture to rotate, or hold Shift while dragging to bypass snapping.
- In **3D 空間**, drag to orbit or move furniture. In **漫遊**, use WASD or arrow keys, drag to look, and press Esc to return. Furniture is visible and can be walked through.
- In **平面校正**, confirm the scale, choose **AI 自動配置**, set preferences and select rooms. **產生方案** shows drafts. **套用** adds editable furniture to the plan in one undo step, including any replacements. Check door access, clearances and actual furniture dimensions on site.
  - The model (or the offline rules) only picks catalog items and placement anchors per room. The local solver (`backend/app/plan/autolayout.py`) sets every coordinate: items stay inside the room polygon (L-shapes included) and off walls and columns, never overlap, keep door landings and swing arcs clear, keep tall items out of window fronts, keep 600 mm beside beds and in front of wardrobes/desks, and keep an 800 mm path from each door to every item. Items that do not fit are dropped with a zh-TW warning. Variants: 標準配置, 收納加強 (bed/sofa on another wall, more storage), 開闊空間 (essentials only).
  - `backend/.venv/bin/python backend/scripts/autolayout_report.py [plan.json]` re-checks the mock layout of the bundled sample plan independently and prints a per-room summary.
- In **立面圖**, choose a room and face. Download the current SVG or export one or all sheets as DXF or via the A3 landscape print dialog. Use the written measurements. Check all dimensions on site.

Run checks from `frontend/`.

```bash
npm run lint
npm test
npm run build
npm run test:e2e               # Playwright; needs backend/.venv and `npx playwright install chromium`
```

`npm run test:e2e` builds the frontend, then starts FastAPI with the mock provider (`.env` ignored, environment cleared), a temporary data directory and a free port, and serves the built SPA from it. The specs in `frontend/e2e/` cover the 範例平面圖 import, 2D correction and autosave, 3D orbit and walk, elevation SVG/DXF downloads, [furniture catalog](docs/FURNITURE.md) room filtering and placement (checked in 2D, in the three.js scene and on the elevation), and RoomPlan JSON / GLB scan imports. Chromium runs with SwiftShader so WebGL works headless. Each run refreshes the 1440×900 screenshots in [`docs/screenshots/`](docs/screenshots). Set `E2E_SKIP_BUILD=1` to reuse an existing `dist/`, or `HOMEBODY_PYTHON` to use another interpreter.

To exercise the DOM test against a running local mock API with the built frontend mounted, use `HOMEBODY_TEST_PORT=8000 npm test -- src/App.test.tsx`.
