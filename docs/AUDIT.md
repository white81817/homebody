# homebody — Repository Audit

*Date: 2026-12-17 · Branch: `upgrade/ai-floorplan-mvp` @ `348dec6` · Machine: Apple Silicon macOS, Node 26.13.1 / npm 11.20.0, Python 3.15.2 (default) and 3.12.16 (Homebrew), no Docker.*

## TL;DR

- **What it is:** a general-purpose browser interior-design tool. Users draw walls by hand in a 2D SVG editor, view them in 3D (react-three-fiber), and drop furniture from a catalog. It ships a large backend stack for production: FastAPI, Postgres, Redis/Celery, MinIO (S3), Puppeteer and Blender render workers, nginx, and three docker-compose files. AI floor-plan recognition is a small add-on (one Claude vision endpoint).
- **What works:** the frontend type-checks and builds. The backend installs on Python 3.12 and imports cleanly. Auth and project CRUD behave correctly when exercised in-process (on SQLite with shims, see §4.3).
- **What's broken:** the frontend and backend have drifted apart. 6 API contract mismatches break the project list, rename, share view, render status, and uploads. Saving breaks after the first save (every later save returns 409). The render pipeline can't work end to end (5 independent defects). There are **zero tests**, CI runs a `tests/` directory that doesn't exist, there's no ESLint config, and the app can't start without Postgres.
- **Fit with the new product goal** (Taiwanese developer floor plan → elevations + walkable 3D): low. There's no elevation code at all. The AI extraction has no scale handling, no room names, and no dimension reading, and it's hard-wired to one provider. Units are cm, not mm. The valuable parts are the **2D editor, the geometry library, and the 3D wall meshing**.
- **Salvage verdict:** keep the frontend shell, 2D editor, geometry, and 3D (adapted to a new mm schema). Shrink the backend to a small FastAPI + SQLite + local files service. Replace the AI extraction. Delete the Celery/Redis/MinIO/Puppeteer/Blender/nginx/Docker layer for the MVP.

---

## 1. Inventory

128 tracked files, 2 commits (initial dump + `.gitignore` tweak). About 15k lines of frontend TS/TSX and about 3.5k lines of backend Python.

```
.
├── backend/                 FastAPI app (async SQLAlchemy/asyncpg), Alembic, Celery workers, Dockerfile, compose
│   ├── app/api/v1/          auth, projects, catalog, renders, uploads, floorplan_ai
│   ├── app/core/            config (pydantic-settings), database, security (JWT/bcrypt), storage (boto3/S3)
│   ├── app/models/          User, RefreshToken, Project, FurnitureItem, Material, RenderJob  (Postgres JSONB/UUID/ENUM)
│   ├── app/schemas/         Pydantic v2 request/response models
│   ├── app/services/        project_service, render_service
│   ├── app/workers/         celery_app, render_tier1 (Puppeteer), render_tier2 (Blender stub)
│   ├── alembic/versions/    001_initial.py
│   ├── scripts/download_assets.py   Poly Pizza / ambientCG CC0 downloader → MinIO
│   └── seed_catalog.py      33 furniture + 28 materials, Traditional Chinese names, cm dims
├── frontend/                Vite 5 + React 18 + TS + Tailwind + zustand/immer + R3F/drei + Radix
├── render-worker/           Puppeteer script + standalone three.js scene (unbuilt)
├── nginx/                   dev/prod reverse proxy configs
├── docker-compose.yml, docker-compose.prod.yml, backend/docker-compose.yml   (3 divergent compose files)
└── .github/workflows/ci.yml backend pytest (Postgres+Redis services), frontend tsc+build, docker build
```

### 1.1 Backend architecture

`app/main.py` → `create_app()` adds CORS, `TrustedHostMiddleware(allowed_hosts=["*"])`, and `/api/v1` routes. The lifespan hook runs `Base.metadata.create_all` against Postgres and tries to create a **public-read** MinIO bucket.

- **DB:** async SQLAlchemy 2.0 + asyncpg. The models use Postgres-only `JSONB`, `postgresql.UUID`, and named `ENUM`s. `get_db` commits after the handler returns.
- **Auth:** custom JWT. A 15-min access token is returned in the body, and a 30-day refresh token is set as an HttpOnly cookie, stored hashed and rotated. bcrypt via passlib. `fastapi-users` is in `requirements.txt` but **unused**.
- **Storage:** boto3 S3 client wrapped in `run_in_executor`. It issues presigned PUT URLs. The bucket policy is set to public `s3:GetObject`.
- **Workers:** Celery on Redis with queues `render_tier1` and `render_tier2`. Tier 1 writes JSON, shells out to `node render.js`, then uploads the PNG. Tier 2 raises `NotImplementedError`.

### 1.2 Endpoints (30 routes incl. docs)

| Method & path (`/api/v1`) | Auth | Notes |
|---|---|---|
| `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET/PATCH /auth/me` | mixed | Docstring says `DELETE /auth/logout`, but it's actually `POST` |
| `GET/POST /projects`, `GET/PUT/DELETE /projects/{id}`, `PATCH /projects/{id}/meta`, `POST /projects/{id}/duplicate`, `POST /projects/{id}/share`, `GET /projects/shared/{token}` | bearer (shared: none) | `PUT` = optimistic-locked save of the whole `floor_plan` JSON |
| `GET /catalog/furniture[/{id}]`, `GET /catalog/materials[/{id}]` | none | paginated, `ilike` search |
| `POST /catalog/furniture`, `POST /catalog/materials` | **none** (TODO admin guard) | anyone can write to the catalog |
| `POST /renders`, `GET /renders/{id}/status`, `GET /renders?project_id=` | bearer | enqueues Celery |
| `POST /uploads/presign` | bearer | presigned S3 PUT |
| `POST /floorplan/analyze` | bearer | Claude vision (`claude-sonnet-4-6` hard-coded), sync SDK call inside an async handler |

### 1.3 Frontend architecture

- **Routes (`App.tsx`):** `/login`, `/register`, `/shared/:shareToken`, `/projects` (protected), `/editor/:projectId` (protected, lazy-loaded `pages/EditorPage.tsx`).
- **State:** `floorplanStore` (zustand + immer: walls/openings/furniture/materials CRUD), `historyStore` (undo/redo snapshots), `uiStore`.
- **2D editor (`features/editor2d`):** SVG with a viewBox camera. Layers: grid, rooms, walls (miter joints), measurements, furniture footprints, draft, measure, wall handles, background image. Tools: wall, select/drag, opening (door/window), measure. Snapping: grid and endpoints. **Room auto-detection** comes from the wall graph (`lib/geometry.ts::detectRooms`).
- **3D (`features/editor3d`):** R3F `Canvas`, custom `FPSControls` (mouse look, pan, dolly, camera persisted to localStorage) plus `WASDControls`. Walls are built as BufferGeometry from `buildWallQuads`. Floor mesh. Furniture uses a GLB via `useGLTF` scaled to catalog dimensions, or falls back to a box.
- **Geometry lib (`lib/geometry.ts`, 436 lines):** cm↔canvas transforms, snapping, wall length/angle/normal, miter-joint computation, 3D wall quads, room detection. This is the most reusable code in the repo.
- **Data model (`types/floorplan.ts`):** units are **cm**. `Opening.position` is a 0–1 fraction along the wall. Rooms reference `wallIds`. There's no scale, source image, or room type.
- **AI import:** reachable only through `BackgroundImagePanel` (2D sidebar). It **applies walls only**: openings, thickness, and furniture from the AI result are dropped. A richer `AIImportModal` exists but is dead code (see below).
- **Dead or unrouted code:** `features/editor/{EditorPage,TopBar,LeftPanel,RightPanel,AIImportModal}.tsx` is a second, unused copy of the editor. Also unused: `components/layout/AppLayout.tsx`, `components/ui/{Toast,Input}.tsx`.

### 1.4 Render worker

`render-worker/scripts/render.js` launches Puppeteer, opens `file://…/renderer/index.html`, injects `window.__FLOOR_PLAN__`, and waits for a data URL. `renderer/src/scene.ts` is a standalone three.js scene (a duplicate of the frontend's 3D logic).

---

## 2. Commands run and results

All commands were run from the repo. The scratch venv for the Python 3.15 attempt lived in `/tmp/hb-audit/` (since removed). The working venv is `backend/.venv` (gitignored).

| # | Command | Result |
|---|---|---|
| 1 | `python3 -m venv … && pip install -r requirements.txt` (**Python 3.15.2**) | ❌ **FAIL** — `Failed to build 'Pillow'` (Pillow 10.3.0 sdist: `KeyError: '__version__'` in setup.py). Pinned deps predate 3.13+. |
| 2 | `python3.12 -m venv backend/.venv && pip install -r requirements.txt pytest pytest-asyncio ruff` | ✅ OK, `pip check`: no broken requirements. (Later I also installed `aiosqlite` into the venv for the smoke test.) |
| 3 | `python -c "import app.main"` | ✅ 30 routes. Warning: Pydantic `model_url` conflicts with the protected namespace `model_`. |
| 4 | `pytest -q` / `pytest tests/ -q` | ⚠️ `no tests ran`: **there is no `backend/tests/` directory**, though CI runs `pytest tests/ -v` (which would exit with code 5 → CI red). |
| 5 | `ruff check --isolated --select E9,F .` | ⚠️ 18 findings, **no real errors**: 11 unused imports, 1 unused variable, 1 redefinition (in `download_assets.py`), and 6 F821 that are SQLAlchemy string forward refs (benign). |
| 6 | `passlib` bcrypt hash/verify | ✅ works, but logs `AttributeError: module 'bcrypt' has no attribute '__about__'` (known passlib 1.7.4 + bcrypt ≥ 4.1 incompatibility; passlib is unmaintained). |
| 7 | `uvicorn app.main:app` (default config) | ❌ **Startup failed**: `ConnectionRefusedError` to Postgres :5432. No Postgres, Redis, or MinIO on this machine, and Docker isn't installed. |
| 8 | `DATABASE_URL=sqlite+aiosqlite:///… uvicorn app.main:app` | ❌ `TypeError: Invalid argument(s) 'pool_size','max_overflow'` (engine args are Postgres-only). Even with those removed, `JSONB` doesn't compile on SQLite. |
| 9 | In-process API smoke test (httpx ASGITransport, SQLite + shims for JSONB and pool args) | ✅ most CRUD works; ❌ contract breaks. See §4.3. |
| 10 | `npm ci` (frontend) | ✅ 400 packages in 25s. ⚠️ npm 11 **did not run install scripts** for `esbuild` and `fsevents` (`allowScripts`), but the build still worked. ⚠️ `npm audit`: 33 vulns total (2 critical, 10 high); **prod deps only: 10** (1 critical, 4 high), e.g. axios < 1.19 prototype-pollution advisories and `@remix-run/router`. All fixable via `npm audit fix`. |
| 11 | `npx tsc --noEmit` | ✅ exit 0, 0 errors (strict mode). |
| 12 | `npm run build` (`tsc && vite build`) | ✅ built in 2.2s. ⚠️ `EditorPage` chunk is **1,067 kB** (296 kB gzip), which is over the 500 kB warning. |
| 13 | `npm run lint` | ❌ `ESLint couldn't find a configuration file` (no `.eslintrc*` or `eslint.config.*`). `eslint` itself is installed only transitively via the TS-ESLint plugins. |
| 14 | Frontend tests | ❌ none: no vitest, jest, or Playwright, and no `test` script. |
| 15 | render-worker | Not installed or run. Its defects (§3.3) are clear from static reading, and it needs Chromium plus a renderer build that doesn't exist. |

---

## 3. What's broken (verified or read directly from the code)

### 3.1 Frontend ↔ backend contract drift (verified in §4.3)

| Frontend call (`src/lib/api.ts`) | Backend reality | Effect |
|---|---|---|
| `projectsApi.list()` expects `ProjectRead[]` | returns `{items,total,page,page_size}` | `projects.length` is `undefined`. **The project list always renders empty**: the header shows "共 個專案", and neither the empty state nor the list appears. |
| `updateMeta` → `PATCH /projects/{id}` | route is `PATCH /projects/{id}/meta` | **405**: renaming silently fails (`.catch(() => {})`) |
| `getShared` → `GET /api/v1/shared/{token}` | route is `/api/v1/projects/shared/{token}` | **404**: shared viewer page never loads |
| `uploadsApi` → `POST /uploads/presigned` | route is `/uploads/presign` | **404** |
| `rendersApi.getStatus` reads `res.data.status` as a job object | backend returns the job object itself | returns the string `"queued"` instead of a job |
| `RenderJobCard` checks `status === 'completed'`, `job.result_url`, `job.progress` | backend uses `done`, `output_url`, no `progress` | finished renders never display |

### 3.2 Save is broken after the first save

`pages/EditorPage.tsx` calls `projectsApi.save(projectId, plan, plan.version)`. `plan.version` is the floor-plan JSON's internal field, which is always `1`. The backend compares against the **project row's** `version`, which it increments on every save. Result: the first save succeeds (v1→v2), and **every later save returns 409**, including the 30-second autosave. The smoke test reproduces this: `PUT v1 → 200`, then `PUT v1 → 409`.

### 3.3 Render pipeline can't work (5 independent defects)

1. Root `docker-compose.yml` starts the worker with `-Q renders`, but tasks route to `render_tier1` and `render_tier2`, so **jobs are never consumed**. The root compose also omits `SYNC_DATABASE_URL`, so the worker would connect to `localhost`.
2. `render_tier1._resolve_render_script()` looks in `backend/render-worker/scripts/render.js`, but the folder is at the repo root. The backend Docker build context is `./backend`, so it's never copied in either.
3. The worker writes `{"floorPlan": …, "settings": …}`, but `render.js` treats the whole file as the floor plan, so `floorPlan.walls` is `undefined`.
4. `renderer/index.html` loads `./src/scene.ts` over `file://`. Browsers can't execute TypeScript, and the renderer is never built.
5. `POST /renders` enqueues the Celery task **before** the DB transaction commits (`get_db` commits after the handler returns). A fast worker can see "job not found".

Tier 2 (Blender) is a `NotImplementedError` stub.

### 3.4 Can't run locally or in CI as configured

- It hard-requires Postgres at startup, plus Redis for renders and MinIO for uploads. Docker isn't available here, and there are 3 compose files with different credentials and service names (`postgres` vs `db`, `backend` vs `api`).
- CI: `pytest tests/` points at a missing dir. The `docker-build` job builds the frontend `prod` target, but there's no frontend service in the root compose.
- Python pins don't install on 3.13+ (Pillow 10.3). Use 3.12.
- SQLite portability: `pool_size` args, `JSONB`, and timezone-aware comparisons (`/auth/refresh` raised `TypeError: can't compare offset-naive and offset-aware datetimes` on SQLite).

### 3.5 AI extraction: unfit for the new product goal

`floorplan_ai.py`:
- Hard-wired to the Anthropic SDK, with a **synchronous** `client.messages.create` inside an `async def` (blocks the event loop for the whole vision call). Model ID is hard-coded.
- The prompt asks the model to output **cm coordinates directly**, with "assume a typical room is 300–600 cm". It never reads dimension strings (e.g. `3,600`), never computes a px→mm scale, and returns no room names or types, no opening widths, and no door swing.
- No mock or fixture path; no tests. It returns 503 without a key, so it's unusable in dev or CI.
- Free-text JSON parsing with regex fallback; no schema-constrained output and no retry on validation failure.
- Error responses echo raw upstream exception text to clients.
- Frontend axios timeout is 30s, which vision calls on large plans can exceed.

### 3.6 Security and robustness notes (relevant if any of it is kept)

- `POST /catalog/*` has no auth.
- The S3 bucket is set **public-read** at startup.
- Default `SECRET_KEY` is in code.
- `TrustedHostMiddleware(["*"])` does nothing.
- Refresh cookie `secure=False`; access token in `localStorage`.
- No rate limiting on the paid AI endpoint.
- passlib is unmaintained.
- `.gitignore` ignores `*.png` globally, which would silently drop any test fixture images. Needs an exception.

---

## 4. What works

### 4.1 Frontend
Strict `tsc` passes, the production build passes, and the code is reasonably modular. The 2D editor (walls with miter joints, snapping, openings, measure, background reference image with opacity/scale), room auto-detection, undo/redo, and 3D wall meshing with first-person-ish controls are real, working foundations. The UI copy is already Traditional Chinese.

### 4.2 Backend
It's clean, idiomatic FastAPI/Pydantic v2 code. The auth flow (register/login/me, hashed rotating refresh tokens) and project CRUD with optimistic locking, share tokens, and duplication are correct in isolation. The seed catalog has 33 furniture items with zh-TW names and real dimensions, which is directly reusable as a static catalog.

### 4.3 In-process smoke test output (SQLite + shims)
```
201 POST /auth/register          200 POST /auth/login         200 GET /auth/me
EXC POST /auth/refresh           TypeError naive vs aware datetime (SQLite-only artifact)
201 POST /projects               200 GET /projects  → {"items":[…],"total":…}   (frontend expects array)
200 GET /projects/{id}           200 PUT v1 → version 2       409 PUT stale v1 (correct server behaviour)
200 PATCH /projects/{id}/meta    200 POST /share              200 GET /projects/shared/{token}
201 POST /duplicate              200 GET /catalog/furniture (empty: unseeded)
201 POST /catalog/furniture  ← unauthenticated write succeeded
200 POST /uploads/presign (URL generated locally; MinIO not running)
503 POST /floorplan/analyze  "missing ANTHROPIC_API_KEY"
--- paths the frontend actually calls ---
405 PATCH /projects/{id}         404 GET /shared/{token}      404 POST /uploads/presigned
```

---

## 5. Gap vs. the new product goal

| Needed for MVP | Present? |
|---|---|
| Upload a developer plan image, persist it, and show it as an overlay in the editor | Partial (client-only background image; never persisted) |
| Vision extraction to structured geometry in **mm**, with scale from dimension text, rooms with Chinese names, openings with widths | ❌ (cm guesses, walls-only in the reachable UI) |
| Deterministic mock provider and fixture for dev/tests | ❌ |
| 2D correction editor | ✅ base exists (cm, fraction-based openings) |
| 3D walkable model (first-person + orbit, openings cut) | Partial: walls and custom FPS controls exist. No collision, no pointer lock, no orbit mode. Opening cut-outs need verification. |
| **Per-wall elevation drawings (立面圖)** with dimensions, export SVG/PDF/DXF | ❌ nothing |
| Furniture catalog and placement | ✅ partial (API-backed catalog that's empty unless seeded; GLB pipeline depends on MinIO) |
| AI styled render | ❌ (the Puppeteer/Blender "render" is a different, broken feature) |
| Tests (unit/e2e) | ❌ none |

---

## 6. Salvage verdict per component

| Component | Verdict | Rationale |
|---|---|---|
| `frontend/` build setup (Vite, TS strict, Tailwind, zustand, Radix) | **Keep** | Builds clean. Add vitest, Playwright, ESLint flat config; `npm audit fix` prod deps. |
| `lib/geometry.ts` (miters, wall quads, snapping, `detectRooms`) | **Keep (port to mm, add tests)** | Highest-value code. Becomes the core of the 3D and elevation pipeline. |
| `features/editor2d/*` (SVG editor, tools, layers) | **Keep, adapt** | Move to the mm schema. Change openings from a 0–1 fraction to a mm offset. Add room naming, a calibration tool, and image overlay registration. |
| `features/editor3d/*` | **Simplify** | Keep wall meshing. Replace custom FPS/WASD with drei `PointerLockControls` + collision and `OrbitControls` ("dollhouse"). Drop GLB-from-S3 for now (use procedural furniture). |
| `store/floorplanStore.ts`, `historyStore.ts` | **Keep, adapt** | Same pattern; retype to schema v1. |
| `pages/EditorPage.tsx` (routed editor) | **Simplify** | Fix the save-version bug; split the 1 MB chunk (lazy-load 3D). |
| `features/editor/*` (unrouted duplicate editor + `AIImportModal`) | **Replace** (delete; reuse modal UX ideas) | Dead code. |
| `features/projects`, `pages/Login/Register`, auth in `api.ts` | **Simplify** | MVP uses anonymous projects with capability links (see plan). Revisit accounts after launch. |
| `features/catalog/*` | **Simplify** | Use a static zh-TW catalog JSON (from `seed_catalog.py`, converted to mm). No API. |
| `features/render/*` | **Replace** | Becomes the optional "AI styled render" panel (M8). |
| `backend/app/api/v1/floorplan_ai.py` | **Replace** | New `vision/` provider abstraction, px-space extraction, deterministic post-processing to mm. |
| `backend/app/api/v1/projects.py` + `project_service.py` | **Simplify** | Keep the optimistic-locking logic. Port to SQLite with a tiny schema (no users). |
| `backend/app/api/v1/auth.py`, `core/security.py`, `models/user.py` | **Park** (delete from MVP; recoverable from git) | Works, but not needed for anonymous MVP. passlib must be replaced if revived. |
| `backend/app/api/v1/catalog.py`, `models/catalog.py`, `seed_catalog.py` | **Replace** with static JSON | Data reused; endpoints dropped. |
| `backend/app/api/v1/uploads.py`, `core/storage.py` (S3/MinIO) | **Replace** | Local-disk storage behind a tiny interface (S3 later). |
| `backend/app/api/v1/renders.py`, `workers/*`, Celery/Redis | **Delete** | Broken, and not needed for MVP. |
| `render-worker/` (Puppeteer + duplicate three.js scene) | **Delete** | Defective; 3D happens client-side. |
| Blender tier 2 | **Delete** | Stub. |
| Alembic | **Delete for MVP** | SQLite with `create_all` plus a schema-version table. Reintroduce with Postgres. |
| `docker-compose*.yml` ×3, `nginx/`, Dockerfiles | **Replace** | One optional Dockerfile (FastAPI serves the built SPA) for deployment. Local dev without Docker. |
| `scripts/download_assets.py` | **Delete for MVP** | Asset pipeline deferred; licensing to re-check. |
| `.github/workflows/ci.yml` | **Replace** | No service containers: pytest, vitest, tsc, build, Playwright (mock provider). |
| `requirements.txt` | **Replace** | Pin to Python 3.12 (`.python-version`). Drop asyncpg, psycopg2, celery, redis, boto3, fastapi-users, passlib, python-jose, alembic. Bump FastAPI/Pydantic/Pillow. |

**Overall:** about 40% of the frontend is worth carrying forward. The backend is mostly scaffolding for features the MVP doesn't need. Upgrading this repo in place is still cheaper than starting from scratch, because the frontend editor and geometry are the hard parts and they work.
