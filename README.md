# homebody

From a Taiwanese developer floor plan (建商平面配置圖: Chinese labels, mm/cm dimension chains) to a corrected to-scale plan, per-wall elevations (立面圖) and a walkable 3D space. UI language: Traditional Chinese (zh-TW).

Plan and scope: [docs/MVP_PLAN.md](docs/MVP_PLAN.md). Its review and the item-by-item reconciliation are in [docs/MVP_PLAN_REVIEW.md](docs/MVP_PLAN_REVIEW.md) and §11 of the plan.

**Status (iteration I1):** the backend and import pipeline are done. The frontend under `frontend/` is still the legacy prototype. It doesn't talk to the new API yet; that's iteration I2.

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
    plan/                  homebody.plan/1 schema, validation, post-processing pipeline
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
| `POST /projects/{id}/extract` `{calibration?, units?}` | returns a draft plan and warnings, and doesn't save it. Passing calibration or units replays the stored pixel observations without a provider call |
| `DELETE /projects/{id}` | deletes the rows, files, jobs, assets and cache entries |
| `POST /projects/{id}/reconstructions` | photos or a short video → async 3D reconstruction job → editable draft plan |
| `POST /projects/{id}/model3d` | floor plan (+ plan JSON) → async high-quality 3D model job, cross-checked against the plan |
| `GET /projects/{id}/jobs[/{jobId}]`, `POST …/jobs/{jobId}/crosscheck` | job status/results; re-check a model against the saved plan |
| `GET /projects/{id}/assets/{assetId}` | stored GLB / .blend / Blender script / geometry JSON (private) |
| `POST /accounts`, `GET /accounts/me[/ledger]` | wallet account (`X-Account-Token`), balance, ledger |
| `GET /billing/pricing`, `POST /billing/checkout`, `GET /billing/orders/{id}` | plans, credit costs, products; hosted checkout (PAYUNi default) |
| `POST /payments/webhook/{provider}` | signed payment notifications → idempotent credit |

3D jobs, credits and payments: [docs/BACKEND_3D_BILLING.md](docs/BACKEND_3D_BILLING.md). Pricing and AI cost estimates (zh-TW, TWD): [docs/PRICING.md](docs/PRICING.md). Billing is off by default (`BILLING_ENABLED=false`); without `OPENAI_API_KEY` the reconstruction provider is a mock that returns a fixed demo room flagged `DEMO_RESULT`.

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

## Frontend (legacy prototype, being replaced in I2)

```bash
cd frontend && npm ci && npm run dev    # http://localhost:5173
```

It still targets the old `/api/v1` backend, which has been removed. Expect API calls to fail until I2.
