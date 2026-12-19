# homebody MVP Plan — 建商平面圖 → 立面圖 + 3D walkthrough

*Companion to [AUDIT.md](./AUDIT.md). Date: 2026-12-17. Status: **revised after review** ([MVP_PLAN_REVIEW.md](./MVP_PLAN_REVIEW.md); see §11 for item-by-item reconciliation). Where §§1–10 below conflict with §0/§8/§11, §0/§8/§11 win. The owner additions in §§12–14 supersede earlier decisions on scans, furniture, jobs and payments.*

## 0. Goal and definition of done

**Launch promise (narrowed, guided desktop pilot).** A homeowner in Taiwan uploads **one cropped, upright, single-level, orthogonal apartment** as a JPG/PNG (a screenshot of a PDF is fine) of the developer's floor plan (建商平面配置圖: Chinese room labels, dimension chains in mm or cm). They get:

1. A **corrected, to-scale plan** (walls, doors, windows, rooms with 中文 names) that they reviewed in a 2D editor over the source image. When scale evidence is missing, ambiguous or inconsistent, they **must** enter one known length (two-point calibration) before any metric output.
2. **One dimensioned SVG per interior wall face (立面圖)** with a key-plan viewing arrow, printable from Chrome.
3. A **first-person walk** through the connected rooms (doors passable, windows and walls not).

Every output is stamped **示意圖，尺寸及高度須現場確認**, and every assumed value (heights, sills, swings, wall thickness) is listed as an assumption on the sheet. Input limits are stated before upload. Unsupported geometry (isolated columns, angled walls, voids, bay recesses, multiple units) is flagged for re-cropping or explicit exclusion — never silently flattened. A clear refusal on an unsupported plan is acceptable for the pilot.

**Deferred out of the launch path:** AI styled render (M8), ZIP export, orbit cutaways, mobile controls, public sharing links, PDF upload/conversion, Safari and scale-accurate-PDF promises, general legacy-plan migration. Real-provider adapters exist behind env vars, but only one is evaluated and enabled for the pilot. *Owner scope additions (Dec 2026): renter scan import (§12), an IKEA-style furniture catalog with placement (§13) and a simple DXF export are now in scope; see the S/F milestones in §8.*

**Pilot is "done" when** these hold on a single deployed instance:
- Backend pytest + frontend vitest + Playwright (mock provider, Chrome) pass in CI.
- The gates of review #14 (trust scale / outputs / usability / operations) pass on a held-out set of permissioned real plans. The "2 minutes" claim is removed until observed.
- Access, budget, deletion and concurrent-save drills pass on the deployment.

---

## 1. Architecture decision

### 1.1 Recommendation: shrink to "thin FastAPI + fat frontend"

| Concern | MVP choice | Dropped from current repo |
|---|---|---|
| API | **FastAPI** (Python 3.12, current FastAPI/Pydantic) | — |
| DB | **SQLite** (one file, SQLAlchemy sync, WAL mode) | Postgres, asyncpg, Alembic |
| Files | **Local disk** under `DATA_DIR`, behind a 3-method `Storage` interface (S3 later) | MinIO, boto3, presigned uploads |
| Jobs | **None.** Vision extraction is a synchronous request (≤ 120s) with a progress UI. Results are cached by image SHA-256. | Celery, Redis, render workers |
| Auth | **Private projects with an edit token**: every project route — reads and the image included — requires `X-Edit-Token` (stored hashed; sent as a header, never in a URL). No public read links in the pilot. Optional `ACCESS_CODE` gates project creation (invite-only pilot). Invite → HttpOnly session is the M7 upgrade (§11, #9). | JWT, refresh tokens, passlib, users table |
| Geometry, 3D, elevations, exports | **All client-side, in TypeScript**, as pure functions with unit tests | Puppeteer/Blender render workers |
| Serving | FastAPI serves the built SPA (`frontend/dist`) at `/`, with the API at `/api`, so there's **one process** | nginx, 3 compose files |
| Deploy | One small Dockerfile → Fly.io / Render / Railway with a persistent volume (SQLite + uploads). Docker is **not** needed for local dev. | — |

**Geometry ownership (review #3).** Python owns observations (pixel-space extraction), persistence, request validation and the *first* deterministic derivation at import time (scale, rectify, bounded-face rooms, opening hosting) so imports can be golden-tested offline. The derived geometry is persisted as stable walls (split at junctions), hosted openings and rooms whose polygon edges carry `{wallId, side}`. After import, the TS module `lib/plan/derive.ts` is the single engine used by the editor, sheets and walk; it must pass the **same golden vectors** (`backend/fixtures/*.expected.json` plus the shuffled/jittered cases from the pytest suite, exported as JSON) as the Python implementation. Rooms are re-derived on every committed edit, undo and load; names/heights carry over via label anchors.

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
  furniture?: FurnitureInstance[] | null
  scan?: ScanInfo | null                          // provenance and warnings, §12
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
  catalogId: string                             // stable id from GET /api/catalog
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

**Revisions adopted from review (#3, #6, #7) — implemented in iteration 1:**
- S1 and F1 add optional `scan` and `furniture` fields. Existing v1 plans can omit both.
- `Room.edges[i] = {wallId, side} | null` describes polygon edge `polygon[i] → polygon[i+1]`; `side` is the wall side the room sees. Polygons are **clear (inside-face) polygons**, clockwise in y-down coordinates (positive shoelace area), and may contain collinear vertices where a wall run is split by a junction on the other side.
- `Opening.assumed: ('height'|'sill'|'swing'|'width')[]` records which values were defaulted rather than observed/confirmed. `swing` is omitted when unknown (never guessed).
- `extraction.unplacedOpenings[]` keeps openings that could not be hosted, with their pixel jambs, so the user can attach them manually. `extraction.needsCalibration` blocks metric output.
- `source.transform.originPx` is fixed at first import (wall bounding-box corner in the normalised image) and never changes on recalibration, so pixel observations can always be replayed.

### 2.3 Validation rules — two levels (review #3)
**Structural (enforced on every save; Pydantic):** finite, bounded numbers; positive lengths/heights/scale; unique ids; all `wallId`/edge references resolve; count limits (≤ 2000 walls, ≤ 1000 openings, ≤ 300 rooms); wall length ≥ 100 mm; thickness 50–600; width/height > 0; sill ≥ 0. A **draft** that passes these is saveable.

**Output-eligibility (`plan/validate.py` → `issues[]`, blocks sheets/walk in the UI):**
- `0 ≤ offset` and `offset + width ≤ wallLength`; openings on one wall don't overlap; `sill + height ≤ wall height`.
- Room polygon is simple (non-self-intersecting), has ≥ 3 vertices, and has area ≥ 0.5 m².
- `extraction.needsCalibration` is false.

Persistence is 1 mm; import rounds wall nodes and opening intervals to 10 mm once, then derived polygons are computed from the rounded nodes and rounded to 1 mm, then revalidated.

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

### 3.1b Image normalisation and coordinate frame (review #4, #11)
One normalised raster is used for display, inference and calibration: stream the upload with a byte cap, sniff magic bytes (PNG/JPEG/WebP only), decode with a decoded-pixel cap, reject multi-frame, apply EXIF orientation, flatten alpha onto white, downscale to ≤ 2048 px longest edge, strip metadata, re-encode PNG under a generated name outside any static root. The provider is told the exact `width×height` of that raster and its responses are rejected if coordinates fall outside it. The cache/cassette key is the SHA-256 of the **decoded pixels** (not file bytes), so it is stable across re-encodes.

### 3.2 Post-processing — revised (pure Python, unit-tested)
Changes vs. the original list below, from review #4–#6:
- **Number parsing** keeps decimals and suffixes after NFKC normalisation: `３，６００`, `3,600`, `360 cm`, `360公分`, `3.6M`, `3.6m` → 3600 mm. Unsuffixed values are *ambiguous* (mm vs cm) and resolved by `units_hint` or by plausibility of the implied overall plan size; if both readings remain plausible → `UNITS_AMBIGUOUS` + calibration required.
- **Scale**: per-dimension mm/px, median, inliers within 3 %, ≥ 2 inliers. Horizontal and vertical spans are compared independently; disagreement > 3 % → `SCALE_INCONSISTENT` and calibration required (one scalar cannot fix stretch). Only one axis → lower confidence + `SCALE_SINGLE_AXIS`. No usable evidence → `SCALE_ASSUMED` (200 mm exterior wall) and calibration required. 坪 is a warning-only cross-check (`AREA_MISMATCH`), never a scale source.
- **Calibration is replayable**: the raw pixel extraction is stored per project; `POST /extract` with `{calibration: {a, b, lengthMm}}` re-runs post-processing on the stored observations without a paid call. Calibration happens before metric snapping.
- **Rectify** uses direction-aware snapping: an endpoint is moved only along its own wall direction to meet another wall's line, within `clamp(0.75·max(thickness), 50, 200) mm`, so short returns are not erased. Collinear overlaps merge; walls split at T/X intersections; wall gaps that exactly host a door/window observation are bridged (continuous host through doors). Dangling walls are pruned for room finding and flagged (`DANGLING_WALL`).
- **Rooms** use **bounded-face traversal** (half-edges sorted by angle, each directed side walked once, exterior faces discarded) — not the DFS cycle finder. Each face edge is offset inward by its own wall's half-thickness and adjacent offset lines are intersected; collapsed/self-intersecting results are flagged. Two labels in one face (客廳 + 餐廳 open plan) stay one room named `客廳/餐廳`. Unlabelled faces → `UNLABELED_ROOM`; labels outside every face → `ORPHAN_LABEL`. Result is invariant to wall order (tested by shuffling).
- **Openings**: both jambs are projected onto the same finite wall; the candidate must be parallel (≤ 10°), within `thickness/2 + 100 mm` perpendicular, and contain both projections. Unhostable → kept in `extraction.unplacedOpenings` + `OPENING_UNATTACHED`. Overlaps → `OPENING_OVERLAP`. Defaults for height/sill are recorded in `assumed`.

Original list (superseded where it conflicts with the above):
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

**Iteration-1 reality (review #14):** the generator lives at `backend/scripts/gen_sample_plan.py`, uses a macOS system CJK font (fallbacks listed in the script) and its **outputs are committed** under `backend/fixtures/` (`sample_2r2l.png`, `.raw.json`, `.expected.json`, `mock_index.json`), so tests never depend on fonts. The expected plan is **hand-specified** in `sample_spec.py` (split walls, clear room polygons, opening hosts and offsets computed by hand), not produced by the post-processor, so the golden test is not tautological. The sample is now dimensioned on wall **axes** and chains close (top 3,600 + 1,800 + 4,200 = 9,600; left 3,600 + 3,600 + 1,200 = 8,400), fixing the 8,400 ≠ 9,600 inconsistency. The column was dropped from the sample (isolated columns are out of pilot scope). The mock provider fails explicitly on unknown image hashes (`MOCK_FALLBACK_SAMPLE=1` only for local demos). Noisy/cm/nodims variants are produced in-memory by tests (jitter, shuffled order, cm text, removed dimensions) rather than as separate images; a noisy *image* variant is deferred to the real-plan eval work.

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
Use the catalog API and the placement rules in §13. The editor, elevation drawings and 3D scene all consume the same instance dimensions and position.

### 5.5 Optional AI styled render (M8)
"Capture" grabs the current 3D view (`gl.domElement.toDataURL`) plus a depth/line pass. The user picks a style preset (北歐, 日式無印, 現代簡約, 工業風), then the backend `ImageStyleProvider` (same abstraction pattern, image-edit capable model, env key) returns an image. The mock provider applies a deterministic filter. This sits behind the `FEATURE_STYLED_RENDER` flag and has its own per-IP quota.

---

## 6. API (all under `/api`) — revised

Every `/projects/{id}…` route requires `X-Edit-Token` (constant-time compare against a stored SHA-256). Header auth is not sent automatically by browsers, so it is CSRF-safe; tokens never appear in URLs or logs.

| Method & path | Purpose |
|---|---|
| `GET /health`, `GET /config` | liveness + storage/DB readiness; active provider, limits, kill-switch state |
| `POST /projects` (JSON `{name?}`, header `X-Access-Code` if configured) | create → `{id, editToken, version}`; rate-limited per IP |
| `GET /projects/{id}` | plan + version + image metadata + output-eligibility `issues` |
| `PUT /projects/{id}` (body `{plan, version}`) | **atomic** conditional update (`UPDATE … WHERE id=? AND version=?`) → new version, or 409 with the current version |
| `PUT /projects/{id}/image` (raw body, `Content-Type: image/png|jpeg|webp`) | streamed upload with byte/pixel caps → normalised image metadata |
| `GET /projects/{id}/image` | the normalised image (`Cache-Control: private, no-store`) |
| `POST /projects/{id}/extract` (body `{calibration?, units?}`) | run provider (or replay stored observations when only recalibrating) → `{plan, warnings, needsCalibration, issues}`; never overwrites the saved plan |
| `POST /projects/{id}/scan?version=…` | Import one raw or multipart scan and replace the plan with a version check. Returns the new version, saved plan, warnings and issues. |
| `GET /catalog`, `GET /catalog/facets`, `GET /catalog/{id}` | Public item search, available styles and categories, and item details. See [backend contracts](BACKEND_SCAN_CATALOG.md). |
| `DELETE /projects/{id}` | delete rows, image files and project-scoped cache entries |

**Spend/concurrency guard (review #10):** kill switch `EXTRACTION_ENABLED`; global semaphore (`MAX_CONCURRENT_EXTRACTIONS`); single-flight per cache key so duplicate clicks cause one provider call; persistent SQLite counters reserved **before** dispatch — per-project (`PROJECT_EXTRACTION_LIMIT`) and global daily (`DAILY_EXTRACTION_LIMIT`); a repair retry reserves another unit; one end-to-end deadline (`EXTRACTION_TIMEOUT_S`, default 90 s, below proxy/client limits) covering preprocessing, provider and repair; no implicit HTTP retries; cache hits are free; errors map to zh-TW messages with a request id and never echo upstream text.

Storage: `edit_token` is stored as SHA-256. Pilot retention is short and disclosed (default 30 days, `RETENTION_DAYS`); purge job lands in M7.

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

## 8. Milestones (build order) — revised

The original table is kept below for reference; **this table supersedes it** (review #2: prove one complete example end-to-end before widening).

| # | Iteration | Deliverables | Exit test |
|---|---|---|---|
| **I1** | **Backend core + import pipeline** (this branch) | Delete dead infra; lean FastAPI + SQLite + local storage; schema `homebody.plan/1` + JSON Schema + TS codegen; edit-token auth; streamed upload; atomic saves; provider abstraction (anthropic/openai/gemini over HTTP + mock); spend guard; post-processing (scale, rectify, bounded faces, openings, calibration replay); committed sample fixture; pytest + ruff green. | Sample PNG → `/extract` (mock) → plan equals the hand-specified expected plan; shuffled/jittered/cm/no-dims cases behave; limit tests pass. |
| **I2** | **Vertical slice in the browser** | New API client; upload → extract → 2D correction over the image (move/split/join walls, rehost/resize openings, rename rooms, calibrate); TS `derive.ts` passing the shared golden vectors; serialized autosave with 409 handling and local draft; elevation SVG for every face (review #7 acceptance case); first-person walk with collision (review #8 walk test). Retire old routes/login/editor in the same change. | Edit a shared wall with an off-centre door → both sheets, floor, opening and collision change together; undo/reload agree. Playwright on Chrome. |
| **I3** | **One real provider + eval** | Enable the best single provider; collect permissioned real plans; held-out eval script and report. | Review #14 "trust scale/outputs" gates on held-out plans. |
| **I4** | **Pilot hardening** | Invite → HttpOnly session; zh-TW disclosure + crop before upload; purge job; readiness/alerts on spend and failures; deploy (Dockerfile + volume); drills. | Review #14 "trust usability/operations" gates. |

Deferred until after the pilot: ZIP, styled render, sharing, mobile, Safari, additional production providers. (Furniture and a simple DXF writer were pulled forward by the owner's scope additions, §12–§13.)

**Owner scope additions (Dec 2026) — milestones.** These run alongside I2–I4; see §12 (renter scans) and §13 (furniture catalog) for the design. "BE" = backend worktree (`upgrade/codex-backend`), "FE" = this branch.

| # | Iteration | Deliverables | Exit test |
|---|---|---|---|
| **S1** | **Scan importers (BE)** | `POST /api/projects/{id}/scan` (raw or multipart, edit token): RoomPlan `CapturedRoom` JSON → `homebody.plan/1` walls/openings in mm; USDZ: unzip and look for embedded CapturedRoom JSON, else a clear `SCAN_UNSUPPORTED` error with how-to-export instructions; GLB and OBJ use a cross-section at 1.2 m, low wall confidence and `SCAN_APPROXIMATE`. Synthetic RoomPlan fixture + pytest goldens. | Synthetic `CapturedRoom` fixture → expected walls (±10 mm), doors/windows hosted with correct offset/width/sill/height; rooms derived. |
| **S2** | **Scan upload UI (FE)** | Landing offers 「上傳平面圖」 or 「匯入 iPhone 掃描」; file picker accepting `.json,.usdz,.glb,.obj`; result goes into the same 2D correction editor (no source-image underlay; scale comes from metre units, mesh results require manual review). | Upload the synthetic fixture → editor → 3D/elevations, Playwright. |
| **F1** | **Catalog + import (BE)** | `catalog` table, `GET /api/catalog?style=&category=&q=`; `scripts/import_catalog.py` (JSON/CSV, validation, upsert by `(source, external_id)`); 24 IKEA seed items with separate dimension and price verification flags. `homebody.plan/1` gains optional `furniture[]` (non-breaking). | Import is idempotent; invalid rows rejected with row numbers; seed loads. |
| **F2** | **Placement (FE)** | Catalog browser (style chips, category, price TWD, outbound link), drag-place in 2D, rotate with 15° snap, snap back-to-wall, same in 3D (drag on floor plane); parametric low-poly meshes sized to W/D/H; furniture in elevations as dimensioned outlines. | Place a PAX against 主臥室 wall A → 2D footprint, 3D box and elevation A outline with width 1000 all agree; persists across reload. |
| **S3** | *(later)* **Native iOS RoomPlan capture app** | Swift app: RoomPlan session → exports `CapturedRoom` JSON + USDZ → uploads with the project edit token. Not built in the pilot. | — |

### Original milestone table (superseded)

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
- Native mobile apps (the iOS RoomPlan capture app is a later milestone, §12.3).

---

## 11. Review reconciliation

Item numbers refer to [MVP_PLAN_REVIEW.md](./MVP_PLAN_REVIEW.md). **Accepted** = adopted as written; **Modified** = adopted with a narrower or different mechanism (reason given); **Deferred** = not in the launch path yet (reason given). "I1…I4" are the iterations in §8.

| # | Review item | Decision | Notes |
|---|---|---|---|
| 1 | Narrow the launch promise | **Accepted** | §0 rewritten: one cropped, upright, single-level, orthogonal unit per JPG/PNG; forced calibration when scale is uncertain; 示意圖 stamp; unsupported geometry flagged; furniture/styled render/DXF/ZIP/sharing/mobile/Safari/PDF-upload deferred. |
| 2 | Prove one complete example first | **Modified** | §8 now builds a vertical slice (I1 backend import pipeline → I2 browser slice) before real providers and hardening. We still do the deletion pass in I1 because the old backend cannot boot without Postgres/Redis/MinIO anyway; the *frontend* deletion (old login/editor routes) happens in I2 together with its replacement, as the review asks. |
| 3 | One engine owns derived geometry; draft vs validated | **Modified** | Python derives at import (golden-testable offline, no browser); TS `derive.ts` owns derivation after import and must pass the same exported vectors. Rooms persist `edges[{wallId, side}]` (boundary spans). Two-level validation (structural on save, output-eligibility `issues[]`) adopted as written. User-override preservation on split/merge lands in I2 with the editor. |
| 4 | Recoverable calibration before snapping; number parsing; axis cross-check | **Accepted** | Normalised raster + fixed `originPx`; stored raw observations; replay on recalibration without a paid call; NFKC + suffix/decimal parsing; unsuffixed values ambiguous; horizontal vs vertical check; 坪 is warning-only; assumed scale forces calibration. Interactive conflict preview vs manual edits is I2. |
| 5 | Bounded-face traversal instead of DFS cycles | **Accepted** | Implemented in Python in I1 with the review's failure cases as tests (unsplit T, rotated edge order, subdivided rectangle) plus shuffled order. |
| 6 | Opening placement through every edit | **Modified** | Import-time rules accepted (both jambs on one finite wall, orientation, distance, unplaced kept, overlaps flagged, `assumed` provenance). Edit-time remapping (split/reverse/shorten) is part of `derive.ts` in I2. Legacy fraction import deferred with legacy migration (no users have legacy data). |
| 7 | Dimension the visible room side; acceptance case | **Accepted (I2)** | Data needed is produced in I1 (clear polygons + edge→wall/side + opening intervals); the 1100 + 1800 + 540 acceptance case is exactly the sample's 主臥室 top face and becomes a vitest golden in I2. |
| 8 | Rendered space and walk constraints agree | **Accepted (I2)** | One mm→m transform; walk test from review adopted as the I2 exit test. Mobile/drag-look fallback limited to desktop drag-look. |
| 9 | Authorize reads, writes, paid use separately | **Modified** | I1: every project route incl. reads and the image requires the edit token (no public reads, sharing off), token header-only (CSRF-safe), optional `ACCESS_CODE` for invite-only creation, per-project extraction allowance. Invite → HttpOnly session and second-owner tests are I4: they need a user model we don't otherwise have yet. |
| 10 | Bound spend, concurrency, waiting | **Accepted** | Kill switch, global semaphore, single-flight dedupe, persistent per-project + global daily counters reserved before dispatch, repair charged, single end-to-end deadline, no implicit retries, safe zh-TW errors. Per-user spend and token-cost reconciliation deferred to I3/I4 (needs real usage numbers). |
| 11 | Lifecycle of stored copies | **Modified** | I1: streamed byte cap, magic sniffing, decoded-pixel cap, metadata strip + re-encode, generated names outside static root, atomic writes, cleanup on delete incl. cache, `.gitignore` for private fixtures. Disclosure copy, crop UI, purge job, backups/restore drills are I4. |
| 12 | Atomic, recoverable saves | **Accepted** | I1: single conditional UPDATE; concurrency test (two saves from v1 → one 200, one 409). Client autosave serialization/undo semantics in I2. |
| 13 | Visible failure without collecting plans | **Modified** | I1: request ids on errors, zh-TW messages, no payload/token logging, readiness in `/health`. Funnel metrics, alerts and deployed smoke tests are I4. Mock never substitutes sample geometry unless `MOCK_FALLBACK_SAMPLE=1` (dev only). |
| 14 | Measured outcomes instead of mock-only gate | **Accepted** | Pilot gates adopted in §0. CI fixed to run real tests. Expected plan is hand-specified (not generated by the code under test); sample chain inconsistency fixed; unknown mock hashes fail; clean assertions exact, jitter assertions toleranced. Real-plan held-out eval is I3. |
| 15 | Verify physical print output before advertising PDF | **Accepted (I2/I4)** | Sheets are "dimension-led"; no fixed print scale is advertised until an A3 Chrome print is measured. |
| 16 | Expand only against a measured bottleneck | **Accepted** | Three adapters exist (cheap, env-selected, not called in tests) but only one is enabled/evaluated for the pilot; CV assist (§3.4) only if eval shows wall placement is the bottleneck. |

---

## 12. Renters: scan an existing home (owner scope addition A)

**User.** A renter doesn't have a 建商平面圖. They scan the room or home they live in and then plan furniture in it. Everything downstream (2D editor, 3D walk, elevations, furniture) is unchanged: every input path ends as the same `homebody.plan/1` document.

### 12.1 Input paths

| Input | Source | What we get | Pilot status |
|---|---|---|---|
| **RoomPlan `CapturedRoom` JSON** | iPhone/iPad Pro with LiDAR, Apple RoomPlan (iOS 16+). Exported by our future app or by apps that expose `CapturedRoom` as JSON (`JSONEncoder` on `CapturedRoom`) | `walls[]`, `doors[]`, `windows[]`, `openings[]`, `objects[]`, each with `dimensions` (x = width, y = height, z = depth, metres), a 4×4 column-major `transform` (world, metres, y-up) and `parentIdentifier` for openings → wall | **S1** uses the measured geometry |
| **USDZ** | RoomPlan `export(to:)`, Polycam, 3D Scanner App | A zipped USD scene. RoomPlan USDZ names prims `Wall*/Door*/Window*/Opening*`; some apps embed the CapturedRoom JSON as a sidecar | **S1** inspects the archive in memory for an embedded `*.json` CapturedRoom; otherwise reject with `SCAN_UNSUPPORTED` and instructions to export JSON. Parsing binary `.usdc` is out of scope (needs the USD library). |
| **GLB / OBJ** | Polycam, 3D Scanner App, Scaniverse | A mesh with no semantics | **S1, approximate**. Slice 1.2 m above the lowest vertex. Fit axis-aligned runs and emit walls with confidence 0.4 and a `SCAN_APPROXIMATE` warning. Add openings manually. Clearly labelled 「概略」 in the UI. |
| Photos of hand-drawn / rental-listing plans | Phone camera | Image | Same vision path as 建商平面圖 (§3); calibration is usually required. |

### 12.2 RoomPlan → plan mapping (deterministic, backend)
- **Frame:** RoomPlan world is metres, y-up, right-handed. Plan x = world x × 1000, plan y = world z × 1000 (looking down −y, +z maps to the bottom of the plan, so no mirroring), translated so the wall bounding box starts at (0, 0).
- The endpoints are the fourth transform column (centre) plus or minus half the surface width along the first column projected onto XZ. Use the measured thickness when it falls within 50–600 mm. Otherwise use 120 mm and warn. The median wall bottom supplies the floor datum.
- Rectify and split walls, then project both jambs onto the closest compatible finite wall (§3.2). Use measured height and sill relative to the floor. Leave door swing unknown. Retain unhosted jambs in mm for repair.
- Derive clear rooms and wall sides through the same bounded-face traversal as image imports. Prompt the user to name rooms. The MVP ignores object, section and floor annotations.
- Scan imports store format, approximation status, warnings and orphan openings in `plan.scan`. They omit the image-only `source` and `extraction` fields. Review the geometry and address output issues before drawing sheets or walking.

### 12.3 Later: native capture app (S3, not in pilot)
A small SwiftUI app using `RoomCaptureView` that exports `CapturedRoom` JSON + USDZ and uploads it to a project via the edit token (QR code from the web app carries the project id; the token is entered once). Multi-room merge via `StructureBuilder` (iOS 17). Out of scope until the web importer has real users.

### 12.4 Privacy
Scans can contain identifying content (USDZ textures in some apps). Only the derived geometry is stored by default; the uploaded file is discarded after import.

---

## 13. Furniture catalog and placement (owner scope addition B)

> The [current catalog and compatibility guide](FURNITURE.md) supersedes the original IKEA assortment and shopping UI described below and in F1.

**User.** People want to try popular, real furniture (especially IKEA) at real size in their space, filtered by trending interior styles.

### 13.1 Catalog item model (backend table + JSON/CSV import)
```ts
interface CatalogItem {
  id: string
  slug: string
  nameZh: string
  nameOriginal: string
  brand: string
  retailer: string
  category: string
  styleTags: string[]
  widthMm: number
  depthMm: number
  heightMm: number
  price: number
  currency: 'TWD'
  productUrl: string
  model: ParametricModel | AssetModel
  dimsVerified?: boolean
  priceVerified?: boolean
  source: string
  externalId: string
  updatedAt: string
}
```
- The SQLite catalog starts with 24 manually entered items, including KALLAX, BILLY, PAX, POÄNG and KIVIK. Each has a direct IKEA Taiwan product link. Show 「尺寸待確認」 and 「價格待確認」 until the respective flags are true. Style tags include 北歐, 日式無印, 侘寂, 奶油風 and 工業風.
- The offline [JSON/CSV importer](BACKEND_SCAN_CATALOG.md#catalog-import) checks schema constraints and reports row errors before committing a batch. It preserves the local ID for a given source and external ID. A future authorized feed can use the same format. The MVP has no scraper.
- Parametric records specify a primitive and parameters. Asset records require a URL, license and attribution.
- **Copyright:** no IKEA photos or 3D models are bundled or hot-linked. The 3D/2D representation is our own parametric low-poly geometry sized to W/D/H. Third-party models only if CC0/CC-BY with attribution stored on the item and shown in the UI.

### 13.2 Plan storage
`homebody.plan/1` gains an optional `furniture[]` (additive, no version bump): `{id, catalogId, at, rotation, size{w,d,h}, elevation, label?}` as in §2.2. The size is copied from the catalog at placement so later catalog edits don't move a user's design.

### 13.3 Placement UX (FE/F2)
- Catalog drawer: search, style chips, category, price (NT$) and 「前往商品頁」 link, verification badges.
- 2D: drag from the catalog onto the plan; drag to move; rotate handle with **15° snap** (Shift = free); **snap back-to-wall** when the back edge is within 150 mm of a wall face and roughly parallel (≤ 15°), offset by half the wall thickness; collision with walls shown as a red outline (not blocked).
- 3D: same item meshes; click-select and drag on the floor plane with the same snapping rules (shared pure functions in `lib/furniture/snap.ts`).
- Elevations: furniture whose back is within 300 mm of a face and faces into the room is drawn as a dimensioned outline (width + height) on that face; items further out are drawn dashed (「投影」) when they overlap the face's projection.
- Walk mode: furniture is visible but not collidable in the pilot.

### 13.4 Frontend phasing
F2 uses the generated API types from F1. Verify that moving and rotating one instance updates the footprint, 3D model and dimensioned elevation together, including after a save and reload.

---

## 14. Photo/video → 3D, floor plan → 3D models, credits and payments (owner additions, Dec 2026)

These supersede §1.1 "Jobs: none" and §10 "Accounts, teams, payments" for the listed features only. The backend is implemented; the frontend isn't yet.

- **Renters without a LiDAR scan** upload room photos or a short video. An async job asks the `ReconstructionProvider` (OpenAI `gpt-6.3-astra` by default; mock offline) for structured room geometry in mm plus a Blender script and/or GLB. The geometry becomes an editable draft through the same post-processing as scans, with confidence, estimated error and warnings attached (`plan.reconstruction`, `plan.scan`).
- **Floor plan → high-quality 3D**: the same provider models the plan image plus the plan JSON. This can run in parallel with editing because the request may carry an unsaved draft. The plan stays the source of truth. The model's dimensions and GLB extents are cross-checked against it and mismatches become warnings.
- **Jobs**: an SQLite `jobs` table and in-process asyncio tasks (no queue service), one API process.
- **Accounts and credits**: wallet accounts separate from anonymous project tokens, an append-only credit ledger, reserve → commit/refund metering on every AI endpoint ahead of the existing spend guard, and entitlements per plan. PAYUNi is the default payment provider, with ECPay and Stripe as stubs.

Contracts: [BACKEND_3D_BILLING.md](BACKEND_3D_BILLING.md). Pricing: [PRICING.md](PRICING.md).
