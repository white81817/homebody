# homebody MVP Plan — 建商平面圖 → 立面圖 + 3D walkthrough

*Companion to [AUDIT.md](./AUDIT.md). Date: 2026-12-17. Status: proposal.*

## 0. Goal and definition of done

A homeowner in Taiwan uploads the developer's floor plan (建商平面配置圖: JPG/PNG/PDF screenshot, Chinese room labels, dimension strings in mm or cm). Within about 2 minutes they have:

1. A **corrected, to-scale plan** (walls, doors, windows, rooms with 中文 names) that they reviewed in a 2D editor.
2. A **3D model** they can orbit ("dollhouse") and **walk through** in first person.
3. **Per-wall interior elevations (立面圖)** for every room, with dimensions, exportable as **SVG and PDF** (DXF as a stretch goal).
4. Furniture placed from a catalog, showing up in 2D, 3D, and elevations.
5. *(Optional)* An AI-styled render of a 3D viewpoint.

**MVP is "done" when** these hold, all on a single deployed instance:
- The Playwright e2e suite passes against the mock provider.
- On our real-plan eval set, the median scale error is ≤ 2% and a user can fix the remaining issues in under 5 minutes.
- A stranger can complete the full flow on desktop Chrome or Safari without help.

---

## 1. Architecture decision

### 1.1 Recommendation: shrink to "thin FastAPI + fat frontend"

| Concern | MVP choice | Dropped from current repo |
|---|---|---|
| API | **FastAPI** (Python 3.12, current FastAPI/Pydantic) | — |
| DB | **SQLite** (one file, SQLAlchemy sync, WAL mode) | Postgres, asyncpg, Alembic |
| Files | **Local disk** under `DATA_DIR`, behind a 3-method `Storage` interface (S3 later) | MinIO, boto3, presigned uploads |
| Jobs | **None.** Vision extraction is a synchronous request (≤ 120s) with a progress UI. Results are cached by image SHA-256. | Celery, Redis, render workers |
| Auth | **Anonymous projects with capability links**: unguessable `project_id` gives the read-only view; an `edit_token` (stored in localStorage, sent as a header) grants writes | JWT, refresh tokens, passlib, users table |
| Geometry, 3D, elevations, exports | **All client-side, in TypeScript**, as pure functions with unit tests | Puppeteer/Blender render workers |
| Serving | FastAPI serves the built SPA (`frontend/dist`) at `/`, with the API at `/api`, so there's **one process** | nginx, 3 compose files |
| Deploy | One small Dockerfile → Fly.io / Render / Railway with a persistent volume (SQLite + uploads). Docker is **not** needed for local dev. | — |

**Why not "frontend only"?** Vision API keys can't live in the browser, and share links need persistence. The backend is still small: about 6 endpoints plus the vision module.

**Why not keep the current stack?** Nothing in the MVP needs a queue. Postgres and S3 add operational load without helping the user, and Docker isn't even available on the dev machine. Both are easy to bring back: SQLAlchemy models carry over, and `Storage` gets an S3 implementation.

### 1.2 Target layout

```
backend/
  app/
    main.py            # app factory, static SPA mount, /api router
    config.py          # pydantic-settings: DATA_DIR, VISION_PROVIDER, *_API_KEY, VISION_MODEL, limits
    db.py              # SQLite engine, tables: projects, uploads, extraction_cache
    storage.py         # LocalStorage(put/get/delete); S3Storage later
    api/projects.py    # CRUD + optimistic lock (ported from project_service.py)
    api/extract.py     # POST /api/projects/{id}/extract
    plan/schema.py     # Pydantic models = SOURCE OF TRUTH for plan.v1
    plan/postprocess.py# px→mm, scale estimation, snapping, opening attach, room build, validation
    vision/base.py     # VisionProvider protocol, RawExtraction model, prompt builder
    vision/{anthropic,openai,gemini,mock}.py
  tests/
    fixtures/sample_spec.py      # single source of truth for the synthetic plan
    fixtures/gen_sample_plan.py  # draws PNG + writes expected plan + mock raw extraction
    fixtures/fonts/NotoSansTC-subset.otf   # OFL, subset to used glyphs (~60 KB)
    test_*.py
  scripts/export_schema.py  # writes shared/plan.v1.schema.json
  scripts/eval_extraction.py
shared/plan.v1.schema.json  # generated; consumed by frontend codegen + ajv
frontend/
  src/lib/plan/      # types (generated), units, geometry (ported), faces.ts, elevation.ts, legacy.ts
  src/lib/export/    # svg.ts, dxf.ts, print.css
  src/features/      # upload/, editor2d/, viewer3d/, elevations/, furniture/, styled-render/
  e2e/               # Playwright specs
```

---

## 2. Geometry JSON schema — `homebody.plan` v1 (units: **mm**)

### 2.1 Conventions
- **Units:** integer millimetres everywhere, rounded to 1 mm (the editor snaps to 10 mm). Angles are in degrees.
- **Plan coordinates:** origin at the top-left of the plan's bounding box. **+x right, +y down**, matching image orientation so overlay registration is just a scale and translation.
- **3D mapping:** `three.x = x/1000`, `three.z = y/1000`, `three.y = up` (metres). Viewed from above, this matches the plan with no mirroring.
- **Wall sides:** for wall `a→b`, `left` and `right` are as seen walking from `a` to `b` in plan view (y-down screen space).
- **Source of truth:** Pydantic models in `backend/app/plan/schema.py`. `scripts/export_schema.py` emits JSON Schema (draft 2020-12) to `shared/plan.v1.schema.json`, and `json-schema-to-typescript` generates `frontend/src/lib/plan/types.gen.ts`. CI fails if the generated files are stale. The frontend validates loaded plans with **ajv** against the same schema.
- **Versioning:** `schema` is a literal string. Breaking changes bump it to `homebody.plan/2` and add a migration function (`migrate_v1_to_v2`) in both Python and TS. `frontend/src/lib/plan/legacy.ts` converts old cm-based plans (×10, fraction→offset).

### 2.2 Definition (TypeScript notation of the generated types)

```ts
type Mm = number            // integer millimetres
type Pt = { x: Mm; y: Mm }
type Id = string            // short stable ids: "w1", "o3", "r2", "f7"

interface PlanV1 {
  schema: 'homebody.plan/1'
  id: Id
  name: string                                  // e.g. "遠雄XX 12F B戶"
  units: 'mm'
  defaults: { wallHeight: Mm; ceilingHeight: Mm; doorHeight: Mm }  // 3000 / 2800 / 2100
  source?: {
    imageId: string                             // uploads table key
    widthPx: number; heightPx: number
    // plan_mm = (px - originPx) * mmPerPx ; rotation not supported in v1 (deskew before)
    transform: { mmPerPx: number; originPx: { x: number; y: number } }
    scaleMethod: 'dimension_text' | 'user_calibration' | 'area_check' | 'assumed'
    scaleConfidence: number                     // 0..1
  }
  walls: Wall[]
  openings: Opening[]
  rooms: Room[]
  columns: Column[]                             // 柱: prominent on TW plans, affects elevations
  furniture: FurnitureInstance[]
  annotations: DimensionAnnotation[]            // dimension strings read from the image (for audit/UI)
  extraction?: {
    provider: 'anthropic' | 'openai' | 'gemini' | 'mock'
    model: string; at: string; imageSha256: string
    warnings: Warning[]
  }
  meta: { createdAt: string; updatedAt: string }
}

interface Wall {
  id: Id
  a: Pt; b: Pt                                  // centerline
  thickness: Mm                                 // TW typical: RC exterior 150–250, partition 100–120
  height?: Mm                                   // default defaults.wallHeight
  kind: 'exterior' | 'interior' | 'partition'
  confidence?: number
}

interface Opening {
  id: Id
  wallId: Id
  type: 'door' | 'sliding_door' | 'window' | 'opening'   // opening = 無門開口
  offset: Mm                                    // from wall.a along a→b to the opening's near edge
  width: Mm
  height: Mm                                    // door 2100; window e.g. 1200–1500
  sill: Mm                                      // 0 for doors; window e.g. 900–1000
  swing?: { hinge: 'a' | 'b'; side: 'left' | 'right' }   // which jamb + which wall side it opens toward
  label?: string                                // e.g. "D1", "W2", "落地窗"
  confidence?: number
}

interface Room {
  id: Id
  name: string                                  // as printed: "主臥室", "客廳", "衛浴2"
  type: 'living' | 'dining' | 'kitchen' | 'bedroom' | 'master_bedroom' | 'bathroom'
      | 'balcony' | 'entrance' | 'study' | 'storage' | 'utility' | 'corridor' | 'other'
  polygon: Pt[]                                 // INTERIOR face polygon, clockwise in y-down coords, no repeat of first pt
  ceilingHeight?: Mm
  labelAt?: Pt
  areaPing?: number                             // 坪 if printed on the plan (1 坪 = 3.3058 m²) — used as scale cross-check
  confidence?: number
}

interface Column { id: Id; polygon: Pt[]; confidence?: number }

interface FurnitureInstance {
  id: Id
  catalogId: string                             // key into static catalog
  at: Pt                                        // footprint centre
  rotation: number                              // degrees, 0 = "back" faces -y (toward top of plan)
  size: { w: Mm; d: Mm; h: Mm }                 // copied from catalog, user-overridable
  elevation: Mm                                 // bottom height above floor (0; wall cabinets e.g. 1500)
  label?: string
}

interface DimensionAnnotation {
  text: string                                  // raw, e.g. "3,600" or "360"
  valueMm: Mm                                   // after unit inference
  a: Pt; b: Pt                                  // extension-line endpoints in plan mm
  usedForScale: boolean
  residualPct?: number                          // disagreement with final scale
}

interface Warning {
  code: 'SCALE_ASSUMED' | 'SCALE_INCONSISTENT' | 'UNCLOSED_ROOM' | 'OPENING_UNATTACHED'
      | 'WALL_TOO_SHORT' | 'LOW_CONFIDENCE' | 'UNITS_AMBIGUOUS'
  message: string                               // zh-TW, shown in UI
  refs?: Id[]
}
```

### 2.3 Validation rules (Pydantic validators, mirrored by tests)
- Wall length ≥ 100 mm. `thickness` is between 50 and 600.
- `0 ≤ offset` and `offset + width ≤ wallLength`. `sill + height ≤ wall height`.
- Room polygon is simple (non-self-intersecting), has ≥ 3 vertices, and has area ≥ 0.5 m².
- All `wallId` references resolve, and ids are unique.

### 2.4 Example (excerpt of the sample fixture's expected output)
```json
{
  "schema": "homebody.plan/1", "id": "sample-2r2l", "name": "範例 兩房兩廳", "units": "mm",
  "defaults": { "wallHeight": 3000, "ceilingHeight": 2800, "doorHeight": 2100 },
  "walls": [
    { "id": "w1", "a": {"x": 0, "y": 0}, "b": {"x": 9600, "y": 0}, "thickness": 200, "kind": "exterior" }
  ],
  "openings": [
    { "id": "o1", "wallId": "w1", "type": "window", "offset": 1200, "width": 1800, "height": 1400, "sill": 900, "label": "W1" }
  ],
  "rooms": [
    { "id": "r1", "name": "主臥室", "type": "master_bedroom", "areaPing": 3.6,
      "polygon": [{"x":100,"y":100},{"x":3540,"y":100},{"x":3540,"y":3540},{"x":100,"y":3540}] }
  ],
  "columns": [], "furniture": [], "annotations": [], "meta": {"createdAt": "…", "updatedAt": "…"}
}
```

---

## 3. Extraction pipeline

The key design choice: **the LLM reports what it sees in pixel space. All metric conversion is done by deterministic, tested code.** LLMs are reasonably good at locating things and reading text, and unreliable at inventing millimetres.

```
upload ─► preprocess (Pillow) ─► VisionProvider.extract() ─► RawExtraction (px) ─► postprocess ─► PlanV1 draft + warnings ─► 2D editor
           EXIF-rotate, PDF p1→PNG    schema-constrained JSON        validated              │
           longest edge ≤ 2048 px     retry once with errors                                 └► scale: dimension text → median mm/px
           keep px↔orig mapping                                                                 fallback: 坪 area check → user calibration
```

### 3.1 `RawExtraction` (what the model must return, in **image pixels**)
```ts
interface RawExtraction {
  units_hint: 'mm' | 'cm' | 'unknown'
  walls: { a: [px, px]; b: [px, px]; thickness_px: number; kind: 'exterior'|'interior'|'partition' }[]
  openings: { type: 'door'|'sliding_door'|'window'|'opening'; a: [px,px]; b: [px,px];  // jamb-to-jamb
              hinge_at?: [px,px]; swing_toward?: [px,px]; label?: string }[]
  rooms: { name: string; label_at: [px,px]; area_ping?: number; type_guess?: string }[]
  dimensions: { text: string; a: [px,px]; b: [px,px] }[]          // extension-line endpoints
  columns: { polygon: [px,px][] }[]
  notes?: string
}
```

### 3.2 Post-processing (pure Python, ~400 lines, heavily unit-tested)
1. **Unit inference.** For each dimension text, parse the number (strip `,`, `.`, full-width digits; handle `3.6M`). If `units_hint` is `unknown`, pick mm or cm by plausibility: the median room span should be 2–8 m. Emit `UNITS_AMBIGUOUS` when both are plausible.
2. **Scale.** For each dimension, `mmPerPx_i = valueMm / |b−a|px`. Take the median and drop outliers more than 5% from it. Require ≥ 2 inliers, otherwise fall back. Cross-check with printed 坪 areas when present (`area_check`). With no usable dimensions, set `scaleMethod: 'assumed'` (exterior wall thickness of 200 mm) and raise `SCALE_ASSUMED`. The UI then **forces calibration** (click two points and type a length).
3. **Rectify.** Snap wall angles within 3° to 0°/90°. Snap endpoints within `max(thickness, 80 mm)` to shared nodes. Merge collinear overlapping walls, and split walls at T-junctions.
4. **Openings.** Project each opening's jamb points onto the nearest wall within `thickness + 100 mm`. This gives `offset` and `width`. Default `height`/`sill` come from type, and `swing` comes from `hinge_at`/`swing_toward`. Openings that can't be attached raise `OPENING_UNATTACHED`.
5. **Rooms.** Build interior face polygons from the rectified wall graph (Python port of `detectRooms`, offset by half-thickness). Assign each LLM room label to the polygon containing `label_at`, and map `type` from the name with a zh dictionary (客廳→living, 主臥→master_bedroom, 衛浴/浴室/廁所→bathroom, 陽台/工作陽台→balcony, 玄關→entrance, 和室/書房→study, …). Polygons with no label become `其他`.
6. **Round and validate.** Round to 10 mm and run Pydantic validation. Compute `annotations[].residualPct`, which shows the user which dimensions disagree.

### 3.3 Vision provider abstraction
```python
class VisionProvider(Protocol):
    name: str
    async def extract(self, image: PreparedImage, *, locale: str = "zh-TW") -> RawExtraction: ...

def get_provider(settings) -> VisionProvider:
    # VISION_PROVIDER = mock | anthropic | openai | gemini   (default: mock if no key configured)
```
- **Keys from env only:** `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`. Model via `VISION_MODEL`. Defaults: Anthropic `claude-opus-5-5` for accuracy, with `claude-sonnet-5-5` as the cheaper option to test in the eval. For OpenAI and Gemini, set the defaults at implementation time from their current docs.
- **Calls:** all providers use the official **async** SDKs, schema-constrained output (tool/function calling or native JSON-schema output with the `RawExtraction` schema), `timeout=110s`, and **one repair retry** that feeds the Pydantic validation errors back to the model.
- **Prompt:** one shared prompt module, in English instructions with a zh-TW vocabulary glossary. It asks for pixel coordinates, dimension strings verbatim, and room labels verbatim.
- **`MockProvider`:** deterministic and needs no network. It looks up `tests/fixtures/raw/<sha256>.json` by image hash and falls back to the sample fixture's raw extraction. It can inject a delay (`MOCK_DELAY_MS`) to exercise the progress UI.
- **Record mode:** `VISION_RECORD=1` saves real provider responses as new mock cassettes. This turns real plans into offline regression tests (stored in `tests/fixtures/private/`, which is gitignored, because real plans can be identifying).
- **Caching:** the `extraction_cache` table is keyed by `(sha256, provider, model, prompt_version)`.
- **Limits:** 15 MB per upload, rate limit 10 extractions/hour/IP and 3/project/hour. Errors are mapped to zh-TW messages; upstream exception text is never echoed.

### 3.4 Accuracy fallback (only if the M2 eval misses its targets)
Add a classical-CV assist: OpenCV morphology to find thick dark wall strokes, then snap LLM wall centerlines to detected stroke centerlines. This is a contained ~200-line module behind the same post-processing step.

---

## 4. Sample floor plan generation (tests and dev without a key)

`backend/tests/fixtures/sample_spec.py` is the **single source of truth**: a Python dict describing a 2房2廳1衛 unit in mm (walls, openings, rooms with names and 坪, dimension chains, a column, plus optional "marketing clutter" like furniture icons and hatching).

`gen_sample_plan.py --variant clean|noisy|cm|nodims --out DIR` writes three files from that one spec:

| Output | Content |
|---|---|
| `sample_<variant>.png` | Drawn with Pillow at a known `mmPerPx` (e.g. 1 px = 10 mm → ~1000×780 px). Thick black exterior walls, thinner partitions, door arcs, window triple-lines, dimension chains with ticks and `3,600`-style text, room labels (`客廳`, `餐廳`, `廚房`, `主臥室`, `臥室`, `衛浴`, `玄關`, `陽台`) with `(約 8.5 坪)` area labels. |
| `sample_<variant>.raw.json` | The `RawExtraction` a perfect model would return: spec × px scale, plus ±2 px seeded jitter for `noisy`. Consumed by `MockProvider`. |
| `sample_<variant>.expected.json` | The `PlanV1` that post-processing must produce. |

Variants:
- `clean`
- `noisy`: 0.4° rotation pre-deskew, JPEG q=60, Gaussian blur, furniture clutter
- `cm`: dimensions printed in cm
- `nodims`: no dimension strings, which must yield `SCALE_ASSUMED`

Details:
- **Font:** Noto Sans TC (SIL OFL), subset with `pyftsubset` to the glyphs in the spec and committed (~60 KB), so rendering is identical on macOS and Linux CI. Tests never pixel-diff the PNG. Assertions are on JSON, and pixel output only feeds the mock and e2e uploads.
- **Generation:** at test time (session fixture) and via `make fixtures` for e2e and dev. Add `!**/tests/fixtures/**/*.png` and `!frontend/e2e/fixtures/*.png` to `.gitignore`, because it currently ignores all PNGs.
- **Real providers:** the same generator produces the "synthetic" part of the eval set for real providers (§6.4).

Sample unit (outer 9600 × 7800 mm, exterior 200, partitions 120):
```
┌────────────┬───────┬──────────────┐
│ 主臥室      │ 衛浴   │ 臥室          │   y 0–3600
│ 3600×3600  │1800×  │ 3000×3600     │
├──D──┬──────┴──D────┴───D──────────┤
│ 玄關 │        客廳 / 餐廳           │   y 3600–7200
├─D───┘  (column at 4800,3600)  廚房 │
└═══════════ W 落地窗 ══════╤═ 陽台 ══┘   y 7200–7800 balcony strip
```

---

## 5. Frontend features

### 5.1 Upload → correct (`/new`, `/p/:id/edit`)
- Drag-and-drop or file picker; PDF first page rendered client-side with pdf.js. Progress states: 上傳中 → 辨識中 (with a cancel button) → 校正.
- The 2D editor shows the **source image underlaid** using `source.transform` (exact registration), at adjustable opacity.
- Warnings panel. Clicking a warning selects the referenced elements.
- Tools:
  - Select/move/delete walls and endpoints (existing).
  - Opening tool with mm offset/width fields.
  - Room tool: rename via a zh preset dropdown plus free text; set type and ceiling height.
  - **Calibrate**: pick two points and enter a mm value, which rescales everything.
  - Column tool.
  - Dimension-residual overlay: dimensions that disagree with the final scale are shown in red.
- Fix: save sends the server's project `version` (held in a store separate from the plan JSON), and handles 409 with a reload prompt. Autosave is debounced at 2 s.

### 5.2 3D (`/p/:id/3d`)
- Walls are extruded from the existing `buildWallQuads`, ported to mm with **opening cut-outs** (split each wall into solid segments around openings plus lintel and sill boxes). Simple door leaves and window glass. Per-room floor polygons; ceilings in walk mode only.
- **Orbit/dollhouse:** drei `OrbitControls`, ceilings hidden, top walls cut at 1.2 m optionally.
- **Walk:** drei `PointerLockControls` with WASD/arrows. Eye height 1600 mm, speed 1.4 m/s, **2D circle-vs-wall-segment collision** (radius 250 mm; doorways passable). Spawn at the 玄關 centroid or the largest room. On mobile, use a virtual joystick and touch-look (stretch).
- Lazy-load the 3D route so the editor chunk drops well under 500 kB. Expose `window.__hb.camera` in test builds for Playwright assertions.

### 5.3 Elevations (`/p/:id/elevations`, `/p/:id/print/elevations`)
**Wall-face derivation (`faces.ts`)**
- For each room polygon edge `e`, collect the walls parallel to `e` (within 1°) whose face lies within `thickness/2 + 20 mm` and overlaps in projection. Face width is `|e|` and face height is `room.ceilingHeight ?? defaults.ceilingHeight`.
- Columns intersecting the face show as protrusions.
- **Lettering:** per room, faces are labelled **A, B, C, D, …** clockwise, starting from the face whose inward normal points most toward +y (the viewer looks toward the top of the plan).
- **Drawing axis:** left→right is the viewer's left→right when standing in the room facing the wall. This is unit-tested on the sample plan.

**Elevation builder (`elevation.ts`)** produces a renderer-agnostic `ElevationDrawing { title, widthMm, heightMm, outlines[], openings[], furniture[], dims[], texts[] }`:
- Openings are projected onto face parameter `t`. Doors and windows are drawn with standard symbols (door: leaf outline plus a dashed swing triangle; window: frame plus sill line).
- Furniture whose back is within 300 mm of the face and whose rotation faces into the room is drawn as a front-elevation rectangle with its label.
- Dimension chains:
  1. Bottom chain: face ends plus every opening jamb.
  2. Overall width.
  3. Right side: ceiling height.
  4. Per opening: head height and sill height.
- Text is in mm with no unit suffix (the drawing convention in TW); the title block states `單位：mm`.

**Renderers**
- `svg.ts`: an SVG string at a 1:50 drawing scale on an A3-landscape `viewBox`. Font stack: `"Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif`. Title block: project, room, `立面 A`, scale, date.
- **Key plan:** each sheet has a small plan with an arrow marking the viewed face. The index page shows all rooms.
- **PDF:** the print route plus `@page { size: A3 landscape }`, one elevation per page, using the browser's "Save as PDF". This works with CJK out of the box. Later, a server-side PDF can be added by running the same route in headless Chromium.
- **SVG download:** per elevation, or a zip of all (JSZip).
- **DXF (stretch, M5b):** a hand-rolled ASCII DXF writer (~200 lines).
  - Format AC1015 with `$INSUNITS=4` (mm).
  - Layers `A-WALL`, `A-OPEN`, `A-FURN`, `A-DIMS`, `A-TEXT`.
  - LINE/LWPOLYLINE/TEXT entities.
  - Non-ASCII text as `\U+XXXX` escapes, with a TEXT style pointing at a CJK font name.
  - Dimensions drawn as exploded lines and text, not DIMENSION entities, to avoid dimstyle complexity.
  - Elevations are laid out side by side in model space.
  - Checked in tests with `dxf-parser` (vitest) and manually in LibreCAD and AutoCAD.

### 5.4 Furniture (`/p/:id/edit` furniture tab)
- Static `catalog.zh-TW.json`, generated from the existing `seed_catalog.py` (33 items, cm→mm). Fields: `id, name, category, w, d, h, elevationDefault, shape`.
- **Procedural 3D shapes** per `shape` (bed = base + headboard, sofa = seat + back + arms, cabinet = box + door lines, table = top + legs). No GLB pipeline in the MVP.
- Place, rotate 90°/free, snap the back to the nearest wall face, duplicate. Items show in 2D (footprint + label), 3D, and elevations.
- Add a few TW-specific built-ins: 系統衣櫃, 電視櫃, 鞋櫃, 吊櫃 (elevation 1500), 廚具 一字型.

### 5.5 Optional AI styled render (M8)
"Capture" grabs the current 3D view (`gl.domElement.toDataURL`) plus a depth/line pass. The user picks a style preset (北歐, 日式無印, 現代簡約, 工業風), then the backend `ImageStyleProvider` (same abstraction pattern, image-edit capable model, env key) returns an image. The mock provider applies a deterministic filter. This sits behind the `FEATURE_STYLED_RENDER` flag and has its own per-IP quota.

---

## 6. API (all under `/api`)

| Method & path | Purpose |
|---|---|
| `GET /health`, `GET /config` | liveness; active provider name, feature flags, limits |
| `POST /projects` (multipart: `image?`, `name?`) | create → `{id, editToken, version}` |
| `GET /projects/{id}` | plan + version + image URL (read-only, public by capability) |
| `PUT /projects/{id}` (header `X-Edit-Token`, body `{plan, version}`) | optimistic-locked save → 409 on mismatch |
| `POST /projects/{id}/extract` (`X-Edit-Token`) | run provider on the project image → `{plan, warnings}` (doesn't overwrite until the client saves) |
| `GET /projects/{id}/image` | original upload |
| `DELETE /projects/{id}` (`X-Edit-Token`) | delete project and files (privacy) |
| `POST /projects/{id}/styled-render` | M8 |

Storage: `edit_token` is stored as SHA-256. Projects untouched for 180 days are purged (stated on the upload page).

---

## 7. Testing strategy

| Layer | Tool | What |
|---|---|---|
| Backend unit | **pytest** | schema validators; units/number parsing (`3,600`, `３６００`, `360`, `3.6M`); scale estimation with outliers; rectify/snap; opening attach; room labelling; zh room-type mapping; mock provider; prompt/schema stays in sync with `RawExtraction` |
| Backend golden | pytest | for each generated variant: `postprocess(raw) ≈ expected` (walls within ±10 mm, openings within ±10 mm, room names exact). `nodims` → `SCALE_ASSUMED`. `cm` → correct mm. |
| Backend API | pytest + httpx `ASGITransport` | create/get/save/409/extract/delete on a temp `DATA_DIR` with SQLite; edit-token enforcement; upload limits; rate limit |
| Provider contract | pytest, `@pytest.mark.live` (skipped without keys) | each real provider returns schema-valid `RawExtraction` for `sample_clean.png` |
| Frontend unit | **vitest** | ported geometry (miters, quads, `detectRooms` ⇄ Python parity on the sample); `faces.ts` lettering and orientation; `elevation.ts` (e.g. 主臥室 立面 A = the top wall, width 3440, window W1 jambs at 1100/2900 from the viewer's left); SVG snapshot; DXF parse round-trip; legacy cm migration; ajv schema validation; collision |
| E2E | **Playwright** (Chromium; WebKit at M7), backend with `VISION_PROVIDER=mock` | upload `sample_clean.png` → warnings empty → rename a room → calibrate → 3D: canvas non-blank, press W and `__hb.camera` moves, can't pass through a wall → elevations: count = Σ room faces, 主臥室 立面 A contains "主臥室" and "1800" → download SVG and verify contents → print route renders A3 pages (`page.pdf()`) → reload persists → stale-tab save shows the 409 dialog |
| Extraction eval | `scripts/eval_extraction.py` (manual/nightly, needs keys) | metrics per provider/model on the synthetic set plus ≥ 15 real TW plans (private, gitignored): scale error %, wall endpoint median error (mm), opening recall/precision, room-name accuracy, latency, cost. Results go to `docs/eval/<date>.md`. |

**CI:** a single workflow with no service containers. Jobs: `ruff` + `pytest` (Python 3.12), `eslint` + `tsc` + `vitest` + `vite build`, Playwright with the mock provider, and a schema/codegen freshness check.

---

## 8. Milestones (build order)

Estimates assume one developer working with AI assistance. Each milestone ends green in CI.

| # | Milestone | Deliverables | Exit criteria | Est. |
|---|---|---|---|---|
| **M0** | **Clean slate & harness** | Delete Celery/Redis/MinIO/render-worker/Blender/nginx/compose/Alembic/auth/catalog API and the dead `features/editor/*`. `.python-version` 3.12, new `requirements.txt`, SQLite `db.py`, `LocalStorage`. FastAPI serves the SPA. `make dev` (uvicorn + vite) and `make test`. ESLint flat config, vitest, Playwright skeleton. New CI. `npm audit fix` for prod deps. | `make test` green locally and in CI; app boots with no external services | 1–1.5 d |
| **M1** | **Schema + fixtures + mock extraction** | `plan/schema.py`, JSON Schema export, TS codegen, ajv. `sample_spec.py` + generator (4 variants) + subset font. `RawExtraction`, post-processing, `MockProvider`. Projects API + `/extract`. | Golden tests pass for all variants; `POST /extract` returns the expected plan for `sample_clean.png` | 3 d |
| **M2** | **Real providers + eval** | Anthropic, OpenAI, and Gemini adapters (async, schema-constrained, repair retry). Record mode and cache. Eval script. Collect real plans. | Live contract tests pass. Eval on real plans: median scale error ≤ 2% for the best provider, room-name accuracy ≥ 90%. If not met, start §3.4 CV assist. | 2–3 d |
| **M3** | **Upload & correction editor** | Upload flow, image underlay, port the editor and store to mm/v1, opening offset UI, room naming, calibration tool, warnings panel, column tool, fixed versioned autosave. | E2E: upload → correct → reload persists; 409 path works | 4 d |
| **M4** | **3D viewer** | mm port of wall quads with opening cut-outs, floors/ceilings, doors/windows, orbit + walk with collision, lazy-loaded route. | E2E walk test; 60 fps on an M1 MacBook Air for the sample; editor chunk < 500 kB | 3 d |
| **M5** | **Elevations** | `faces.ts`, `elevation.ts`, SVG renderer, key plan, index page, print route (PDF), SVG/zip download. **M5b:** DXF writer. | Vitest golden elevations for the sample; e2e elevation count and contents; PDF prints on A3 in Chrome and Safari; (M5b) DXF opens in LibreCAD with readable 中文 | 4 d (+1.5 d DXF) |
| **M6** | **Furniture** | Static catalog, procedural meshes, place/rotate/snap, elevation projection. | Placed wardrobe appears in 2D, 3D, and the correct elevation with the correct width | 2–3 d |
| **M7** | **Launch hardening** | Read-only share view, rate limits, upload validation, project purge job (startup and daily via `asyncio` task), privacy and terms copy (zh-TW), error tracking (Sentry, optional), Dockerfile + Fly.io deploy with a volume, WebKit e2e, basic analytics. | Deployed URL; full e2e green against the deployed mock instance; real provider enabled in production with quotas | 2–3 d |
| **M8** | *(optional)* **AI styled render** | `ImageStyleProvider` + mock, capture UI, style presets, quota. | Works end to end with the mock in e2e; real provider behind a flag | 2 d |

**Critical path:** M0 → M1 → (M2 ∥ M3) → M4 → M5 → M6 → M7. M2 (real-model accuracy) runs in parallel with M3, because the editor is needed regardless of how good extraction gets.

---

## 9. Risks and mitigations

| Risk | Likelihood / impact | Mitigation |
|---|---|---|
| **Vision LLMs place walls imprecisely**, or miss thin partitions and openings | High / High | Pixel-space extraction plus deterministic scale; rectify and snap; correction editor is a first-class step, not an afterthought; eval-driven model choice; CV assist (§3.4) as a planned fallback |
| **Wrong scale** (missing, cluttered, or cm-vs-mm dimensions; marketing plans not to scale) | Medium / Very high (every downstream output is wrong) | Median-of-dimensions with outlier rejection, 坪 area cross-check, residual overlay, forced calibration when `SCALE_ASSUMED`, scale confidence shown prominently |
| Plan variety (multiple units per sheet, rotated sheets, colour fills, furniture drawn in, watermarks) | High / Medium | Crop tool before extraction (M3 stretch); deskew in preprocessing; prompt says to ignore furniture and hatching; real-plan eval set covers these cases |
| Elevation geometry edge cases (angled walls, columns, beams, bay windows 凸窗, faces split by columns) | Medium / Medium | v1 supports orthogonal and angled straight walls plus rectangular columns. Beams (樑) aren't visible on plans, so they're out of scope with a note in the title block. Bay windows are modelled as windows with sill depth (v2). |
| CJK text in PDF/DXF | Medium / Medium | PDF via browser print (system CJK fonts); DXF `\U+` escapes plus a documented font name; tested in LibreCAD and AutoCAD. SVG embeds a font stack. |
| Latency and cost of vision calls (30–90 s, several cents to tens of cents per plan) | Medium / Medium | Image downscale, SHA cache, per-IP quota, cheaper-model eval, progress UI, 120 s server timeout (replacing the old 30 s axios timeout) |
| Provider API drift (models and SDKs change) | Medium / Low | Models set via env; contract tests marked `live`; mock as the default path |
| Privacy (real home addresses on developer plans) and copyright of developer drawings | Medium / Medium | No accounts and no indexing; capability links; delete button; 180-day purge; recorded real fixtures kept out of git; terms state personal-use only |
| Mobile WebGL performance and pointer-lock limits | Medium / Low | Simple geometry, no shadows in walk mode, joystick fallback; desktop-first MVP |
| Legacy code drags scope | Medium / Medium | M0 deletes aggressively (git history keeps everything); new code lives in `lib/plan/*` with tests before UI work |
| SQLite on a single volume limits scale and HA | Low for MVP | `Storage`/DB behind small interfaces; move to Postgres + S3 when needed (models already SQLAlchemy) |

---

## 10. Explicitly out of scope for the MVP
- Accounts, teams, payments.
- Multi-floor plans.
- MEP (electrical and plumbing) layouts.
- Ceiling plans (天花板圖).
- Materials and PBR textures, beyond flat colours per surface.
- Photoreal GPU rendering.
- Real-time collaboration.
- GLB furniture assets.
- Native mobile apps.
