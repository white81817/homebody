# Astra floor-plan reading test (gpt-6.3-astra, dev run)

**Summary.** On the committed synthetic sample, Astra reproduced the plan's geometry exactly. Overall size, all 11 wall runs, all 11 openings (position, width, type and door swing) and every room boundary match the hand-written expected plan to 0 mm once wall thickness is taken into account. The only structural difference is that Astra split the open 客廳/餐廳 space into two rooms. Heights, sills and finishes don't appear on the drawing, so Astra assumed them, and they differ from our equally assumed defaults. One clean synthetic image and a single run can't show how it handles real developer plans. See [Limitations](#limitations).

## What was run

- **Model:** `gpt-6.3-astra` via `codex exec` with high reasoning effort. It ran on the owner's Codex subscription for this development test only. No API key was used, and the app wasn't involved.
- **Input:** only `backend/fixtures/sample_2r2l.png`. The file Astra saw (`floorplan.png`) is byte-identical to the fixture. Astra was **not** given `sample_2r2l.expected.json`, `sample_2r2l.raw.json` or `scripts/sample_spec.py`.
- **Task given to Astra:** read the plan, write its own measured JSON, and build a Blender model, renders and a GLB from that JSON. Astra chose its own JSON format. It isn't our `RawExtraction`, and the test didn't go through `backend/app/vision` or the post-processing pipeline.
- **Outputs**, copied to [`docs/astra-test/`](astra-test/). The 28 MB `.blend` file was left out.

| File | What it is |
|---|---|
| [`astra_model.json`](astra-test/astra_model.json) | Astra's reading of the plan: scale, dimension chains, rooms, walls, openings, confidence and notes |
| [`build_model.py`](astra-test/build_model.py) | The Blender 5.x script Astra wrote. It builds the model from the JSON, exports the GLB and renders the two PNGs |
| [`astra_model.glb`](astra-test/astra_model.glb) | GLB export, 2.5 MB, full-height walls |
| [`overview.png`](astra-test/overview.png), [`topdown.png`](astra-test/topdown.png) | Cutaway renders. Both were rendered with **Cycles on the CPU**: the script falls back to Cycles CPU, 32 samples and denoising when no Metal device is available headless. The saved file is still set to Eevee |
| [`compare.py`](astra-test/compare.py) | My comparison script (stdlib only): `python3 -I docs/astra-test/compare.py` |

## How the comparison accounts for wall thickness

Astra reports room polygons **on wall centrelines**. For example, 主臥室 is 3600 × 3600, which is the dimension-chain value. `sample_2r2l.expected.json` stores **clear interior** polygons, so the same 主臥室 is 3440 × 3440 there. `compare.py` moves each edge of an Astra room inward by half the thickness of the wall it sits on. The thicknesses come from Astra's own wall list: 200 mm exterior (100 per side) and 120 mm partition (60 per side). An edge with no wall under it isn't moved. That only applies to Astra's virtual 客廳/餐廳 split line. Areas and IoU are counted on a 10 mm raster, which is exact for this rectilinear plan.

## Overall

| | Astra | Expected | |
|---|---|---|---|
| Overall wall axes | 9600 × 8400 | 9600 × 8400 | ✅ exact |
| Outside faces | 9800 × 8600 | 9800 × 8600 (200 mm exterior) | ✅ |
| Scale | 0.1 px/mm, origin (150, 150) px | 10 mm/px, origin (150, 150) px | ✅ identical |
| Dimension chains | top 3600/1800/4200, left 3600/3600/1200, bottom 1800/5400/2400 | same | ✅ all closed |
| Wall runs | 11 unsplit centreline runs | 11 runs in `sample_spec.WALL_RUNS` (23 segments after splitting at junctions) | ✅ same runs, same thicknesses and same exterior/partition split |
| Rooms | 8 | 7 | ⚠️ 客廳/餐廳 split, see below |
| Openings | 11 | 11 | ✅ all matched |
| Total clear floor | 72.53 m² | 72.42 m² | IoU 0.9985 |
| Self-reported confidence | 0.95 | — | |

## Per room (clear interior)

| Room | Astra axis W×D | Astra → clear W×D | Expected clear W×D | Δ W / Δ D (mm) | Clear area Astra / expected (m²) | IoU |
|---|---|---|---|---|---|---|
| 主臥室 | 3600×3600 | 3440×3440 | 3440×3440 | 0 / 0 | 11.83 / 11.83 | 1.000 |
| 衛浴 | 1800×3600 | 1680×3440 | 1680×3440 | 0 / 0 | 5.78 / 5.78 | 1.000 |
| 臥室 | 4200×3600 | 4040×3440 | 4040×3440 | 0 / 0 | 13.90 / 13.90 | 1.000 |
| 玄關 | 1800×1800 | 1640×1680 | 1640×1680 | 0 / 0 | 2.76 / 2.76 | 1.000 |
| 廚房 | 2400×3600 | 2240×3440 | 2240×3440 | 0 / 0 | 7.71 / 7.71 | 1.000 |
| 陽台 | 9600×1200 | 9400×1000 | 9400×1000 | 0 / 0 | 9.40 / 9.40 | 1.000 |
| 餐廳 | 5400×1800 | 5280×1740 | part of 客廳/餐廳 (L-shape) | — | 9.19 / — | — |
| 客廳 | 7200×1800 | 7040×1700 | part of 客廳/餐廳 (L-shape) | — | 11.97 / — | — |
| **客廳 ∪ 餐廳** | — | — | 客廳/餐廳 L-shape | — | **21.16 / 21.05** | **0.995** |

The 0.11 m² surplus in 客廳 ∪ 餐廳 isn't a reading error. Astra's 客廳 top edge (y = 5400, x 0–7200) is walled only for its first 1800 mm, by the 玄關 partition F1. My offset rule moves an edge only when one wall covers all of it, so the 60 mm half-partition band (1760 × 60 mm) stays in the area. Astra's centreline polygons are correct.

Astra also transcribed the printed 坪 values. Its clear areas agree with them within ±0.05 坪 for every room except the two halves of its split: 餐廳 printed 2.6 vs 2.78 坪, 客廳 printed 3.8 vs 3.62 坪. Their sum matches: 6.4 printed vs 6.40 坪. So the y = 5400 split line is plausible, but the drawing doesn't fix where it falls.

## Openings

All 11 openings were matched. Both jambs are at 0 mm error for every one, measured along the host wall axis.

| Astra | Expected | Type | Jambs (mm, wall axis) | Door swing | Height A / E | Sill A / E |
|---|---|---|---|---|---|---|
| D1 | o4 D1 | door | (0,3900)–(0,4800) | hinge 3900, into 玄關 ✅ | 2100 / 2100 | 0 / 0 |
| D2 | o5 D2 | door | (2400,3600)–(3300,3600) | hinge 3300, into 主臥室 ✅ | 2100 / 2100 | 0 / 0 |
| D3 | o7 D3 | door | (3900,3600)–(4700,3600) | hinge 3900, into 衛浴 ✅ | 2100 / 2100 | 0 / 0 |
| D4 | o8 D4 | door | (5700,3600)–(6600,3600) | hinge 5700, into 臥室 ✅ | 2100 / 2100 | 0 / 0 |
| D5 | o9 | sliding door | (7200,4200)–(7200,5400) | — | 2100 / 2100 | 0 / 0 |
| D6 | o10 落地窗 | sliding door | (1800,7200)–(5400,7200) | — | 2200 / 2100 | 0 / 0 |
| A1 (`passage`) | o6 (`opening`) | open passage | (1800,4000)–(1800,5200) | — | 2800 / 2100 | 0 / 0 |
| W1 | o1 W1 | window | (1200,0)–(3000,0) | — | 1300 / 1400 | 900 / 900 |
| W2 | o2 "W3" | window | (4200,0)–(4800,0) | — | 700 / 1400 | 1500 / 900 |
| W3 | o3 "W2" | window | (6600,0)–(8400,0) | — | 1300 / 1400 | 900 / 900 |
| W4 | o11 W4 | window | (7800,7200)–(9000,7200) | — | 1150 / 1400 | 1050 / 900 |

- **Count:** 11 / 11. The breakdown is 4 swing doors, 2 sliding doors, 1 open passage and 4 windows. Astra's `passage` is our `opening`.
- **Labels:** the drawing has no window tags. Astra numbered the north windows left to right (W1, W2, W3). The spec happens to call the bathroom window W3 and the bedroom window W2. That's only a naming difference.
- **Heights and sills:** the plan doesn't print any. Every expected value is flagged `assumed: ["height", "sill"]`, so differences here reflect two sets of defaults, not accuracy. Astra's picks are reasonable architecture: a high, small bathroom window (sill 1500), a kitchen window above the counter (sill 1050) and a full-height passage.

## Room segmentation and other differences

1. **客廳/餐廳 split.** The drawing prints two labels, 餐廳 and 客廳, in one open space with no wall between them. The expected plan models it as **one** L-shaped room named 客廳/餐廳, as the app does. Astra made **two** rectangles and split them at y = 5400 by extending the 玄關 partition. Its notes say so: *"The undimensioned foyer return and open dining/living division follow y=5400, inferred by extending the short wall. There is no wall between dining and living."* For our schema, the two rooms need to be merged, or the split needs to become a virtual boundary.
2. **Wall height.** Astra models all walls at 2800 mm, which is effectively the ceiling height. The expected defaults are `wallHeight` 3000 (to the slab) and `ceilingHeight` 2800. Neither value is on the drawing.
3. **Room types.** Astra gives names only. The expected plan has `type` (master_bedroom, bathroom, …). The mapping from these names is trivial.
4. **Inferred or invented content** (not on the drawing): every opening height and sill, the balcony enclosure, wall height, floor finishes (honey oak, celadon ceramic, travertine, …), glazing and frame profiles, and door leaves. Astra's notes say so explicitly. It also listed what it *didn't* infer: no ceiling and no furniture.
5. **Wall representation.** Astra keeps long unsplit runs, such as one 9600 mm partition H at y = 3600. Our schema splits walls at T-junctions and hosts each opening on a segment. That conversion is mechanical, and the backend post-processor already does it for model output.

## Limitations

- **Synthetic, clean sample.** `sample_2r2l.png` is generated from the same hand-written spec as the expected answer (`backend/scripts/gen_sample_plan.py`). It has vector-clean linework, an exact 10 mm/px scale, dimension chains that close perfectly, only orthogonal walls, and no furniture, hatching, stamps, scan noise, rotation or perspective. Real 建商平面配置圖 have all of these, plus dimensions to wall faces instead of axes and inconsistent 坪 rounding. A perfect score here is a sanity check, not evidence of production accuracy.
- **Single run.** There was one sample and one run, with no repeat to measure variance, so latency and cost aren't known either.
- **Different output contract.** Astra wrote free-form JSON, not our `RawExtraction`, so this tells us nothing about schema adherence or the repair loop in `backend/app/vision`. The production path would have to be tested separately through the app with `VISION_PROVIDER=openai`.
- **Subscription, dev only.** The run used the owner's Codex subscription. This build of the app only uses the mock provider. Running OpenAI models in production requires `OPENAI_API_KEY` and `OPENAI_MODEL` in the backend environment (see the README). No keys were read or used for this report.
- **Renders.** `overview.png` and `topdown.png` are Cycles CPU renders at 32 samples, made with temporary section cuts for illustration. They show the model; they aren't measurements.

## Loading `astra_model.glb` in the app (optional check)

The app's 3D viewer draws `homebody.plan/1` plans. It doesn't display arbitrary meshes. The only way to bring in a GLB is **新增專案 → 匯入檔案** (`POST /projects/{id}/scan`), which slices the mesh into approximate walls. I tried it with the e2e harness (mock backend, temporary data dir):

- The import succeeds: 「概略掃描 4 個空間 · 65 面牆 · 0 個門窗」.
- The slice picks up both faces of every wall and the open door leaves. The result is 65 short 120 mm wall segments, a 9800 × 8600 outer box, 4 unnamed rooms and no openings. One sliver room under 0.5 m² is an output issue, so **3D and 立面圖 stay blocked (請先完成校正)** until the plan is corrected in 平面校正. This is expected behaviour for mesh imports: the README already says they are approximate and need manual openings.
- So the GLB **can't be viewed as-is** in the 3D viewer. A better route would be a small converter from `astra_model.json` to `homebody.plan/1`: the walls and rooms are already on axes, and the openings already have offsets along their walls. That converter hasn't been built.
- This check found a real layout bug: on the blocked 3D tab the footer jumped to the middle of the screen. It's fixed in `frontend/src/index.css`, and the e2e suite now covers it using this GLB.

## Test 2: photos → 3D (gpt-6.3-astra)

The orchestrator rendered five views of an original bedroom scene in Blender. No third-party images were used. In a separate development run, `codex exec` with `gpt-6.3-astra` received **only the five photos**, with no dimensions or scene files. The comparison below uses the renderer's `astra-photo-test/ground_truth.json` and Astra's nominal dimensions. The app's reconstruction pipeline was outside this test.

[Photo 1](astra-test/photo/photo_1.jpg) · [Photo 3](astra-test/photo/photo_3.jpg) · [Cutaway preview](astra-test/photo/preview.png) · [Astra's measurements](astra-test/photo/reconstruction.json) · [Blender script](astra-test/photo/build_room.py)

Astra placed the origin at the floor corner on the left when facing the door from inside (southeast). Its x increases **east to west** along the south wall, and y runs north. Both opening offsets start at the east end. To compare the west jambs, use `west offset = room width − Astra offset − opening width`. This gives 3800 − 2500 − 900 = 400 for the south door and 3800 − 1150 − 1500 = 1150 for the north window.

All lengths are in mm. Δ is Astra minus ground truth, in the order shown. Furniture dimensions use each object's local width and depth. The bed excludes its separate headboard.

| Quantity | Ground truth | Astra (aligned) | Δ |
|---|---:|---:|---:|
| Room interior width × depth × height | 3800 × 3200 × 2700 | 3800 × 3200 × 2700 | 0 / 0 / 0 |
| Wall thickness | 120 | 120 (low confidence) | 0 |
| South door offset from west | 400 | 400 | 0 |
| Door width × height | 900 × 2100 | 900 × 2100 (height fixed) | 0 / 0 |
| North window offset from west | 1150 | 1150 | 0 |
| Window width × opening height | 1500 × 1200 | 1500 × 1200 | 0 / 0 |
| Window sill / head elevation | 900 / 2100 | 900 / 2100 (900 + 1200) | 0 / 0 |
| Bed width × depth × height | 1500 × 2000 × 450 | 1500 × 2000 × 450 | 0 / 0 / 0 |
| Wardrobe width × depth × height | 1200 × 600 × 2100 | 1200 × 600 × 2100 | 0 / 0 / 0 |
| Desk width × depth | 1000 × 500 | 1000 × 500 | 0 / 0 |
| Desk work surface above floor | 750 | 750 (720 + 30) | 0 |
| Camera height, all five views | 1500 | 1500 | 0 |

The reported nominal sizes match after rounding. Astra identified the desk as a possible floating shelf and modelled only a 30 mm top. The reference gives the work surface height. It gives no independent measurements for the top thickness, headboard, furniture locations or slab details. The window height and head are related quantities, and the door height was the scale assumption. Counting every zero as an independent success would overstate the result.

**Scale and limitations.** This was one synthetic, untextured scene with a standard door and sill. Astra assumed a 2100 mm door, which matched the rendered height by construction. Its fitted 1500 mm camera height matched too. It used a common perspective lens across the five views, reported heavy occlusion in photo 4 and rounded the fit to plausible sizes. Real photos with nonstandard elements, clutter and lens distortion will generally be less accurate. Absolute scale needs a verified reference such as a measured door height, a visible A4 sheet or LiDAR. For example, with the same proportions and a 2000 mm door, the estimated width would be 3800 × 2000 / 2100 ≈ 3619 mm, a shift of 181 mm.

## Real data, API

**Summary.** This test ran the app's own API paths against `gpt-6.3-astra` over the OpenAI API: `POST /projects/{id}/extract` for floor plans, `POST /projects/{id}/reconstructions` for photos, and `POST /projects/{id}/model3d` for plan → 3D. It used 8 real Taiwanese floor plans and 4 photo sets from public listings. On clean, single-unit line drawings or furnished plans of simple layouts, the extraction traced the walls, rooms and openings well (P3, P4, P7, P8). It did poorly on multi-unit floor plates, on plans whose interior partitions are dashed, and on large furnished plans where partitions are hidden behind furniture (P1, P5, P6). **None of the 8 plans printed dimensions, so every extraction came back with an assumed scale (`SCALE_ASSUMED`, `needsCalibration: true`).** Absolute sizes in mm are therefore unverified, and users must calibrate before export. Photo reconstruction produced plausible room layouts. It reported its own error as ±300–500 mm and flagged duplicate or mismatched photos correctly. The whole run cost about **US$2.18–2.27**, well under the US$10 cap.

### Setup

- **Model:** `gpt-6.3-astra`. `GET /v1/models/gpt-6.3-astra` returned 200 with id `gpt-6.3-astra`. Extraction used `/v1/chat/completions` and reconstruction used `/v1/responses`, with `VISION_PROVIDER=openai` and `OPENAI_MODEL=gpt-6.3-astra`. The key came from the environment and was never printed or written to a file.
- **Pricing** (OpenAI pricing page, Standard tier, per 1M tokens): input US$8.00, cached input US$0.40, cache write US$10.00, output US$40.00. The Batch tier is half of that.
- **Cost logging:** a small `httpx` hook on the local server logged each API call's tokens, latency and status. Cost = input × 8 + output × 40 per 1M. Almost all input tokens were cache writes, so the upper bound prices all input at the US$10 cache-write rate.
- **Prompts:** the PR branch prompts as of `8d40196` (extraction `2026-12-17.1`, reconstruction `2026-12-17.recon1`).
- **Blender:** Blender isn't installed on the test box, so every reconstruction job stored the generated Blender script and geometry JSON but didn't execute them (`blender: "stored"`). No GLB was produced, so only the geometry JSON was cross-checked.
- **Ground truth:** read by eye from each drawing. None of the plans has printed dimensions or per-room areas, so there is no metric ground truth. Accuracy below covers room count and separation, room names, opening detection and outline shape. It does not cover absolute mm.

### Sources (public listings and contract PDFs; images not committed)

| ID | Source |
|---|---|
| P1 | 齊興_緻 pre-sale contract, MOI 實價登錄 attachment: https://mlvr.land.moi.gov.tw/download/G1A011304150002-00/2-1%E9%A0%90%E5%AE%9A%E8%B2%B7%E8%B3%A3%E5%A5%91%E7%B4%84%E6%9B%B8(%E4%BF%AE%E6%AD%A3%E5%BE%8C).pdf (floor plan with units A1/A2/A3) |
| P2, P3 | 東明社會住宅招租手冊, p. 7 (二房型 and 三房型 diagrams). The public URL wasn't recovered |
| P4 | https://newhouse.591.com.tw/137407/layout (鈞貴極馥 A5, coloured furniture plan) |
| P5 | https://newhouse.591.com.tw/121199 (曉陽明2奇岩欣境, E1-2房4F, 67.76 坪, coloured) |
| P6 | https://newhouse.591.com.tw/124851 (吉美富徠, 13–14F plan, units A and B) |
| P7 | https://sale.591.com.tw/home/house/detail/2/20798144.html (also on 21372645; B/W line plan) |
| P8 | https://newhouse.591.com.tw/136187/layout (群和 FUTURE LINK E 戶) |
| L1 | https://rent.591.com.tw/22429171 (loft living room, 3 photos) |
| L2 | https://rent.591.com.tw/22514168 (bedroom 1331房, 3 photos) |
| L3 living | https://rent.591.com.tw/22514168 (shared living room; photos b and c are the same image) |
| L3 suite | https://rent.591.com.tw/22471708 (three different rooms labelled 2F套房, 2F雅房, 3F雅房) |

### Floor-plan extraction

Latency is the API call time. Cost uses the Standard rates above.

| Plan | Type | Latency | Tokens in/out | Cost | Rooms out (expected) | Openings out (D/W/SD/O) | Names | Result |
|---|---|---:|---|---:|---|---|---|---|
| P1 | contract floor plate, 3 units, dashed lines | 20.6 s | 2040/1300 | $0.068 | 1 (A2 is one open unit with 2 balconies) | 5/0/0/0 | 2 × 陽台 orphaned | ⚠️ Picked unit A2 only and said so in its notes. Outline and balconies are right, but A2 became one room and the balcony labels weren't attached. Scale came out at 40 mm/px |
| P2 | social-housing 2-room diagram | 20.3 s | 1710/1526 | $0.075 | 4 (5 closed: 浴廁, 廚房, 2 臥室, 陽台 + open living) | 6/2/1/0 | 浴廁, 廚房; 2 bedrooms unnamed; 玄關/餐廳/陽台 orphaned | ⚠️ Good walls. The balcony wasn't closed into a room, and the red labels are partly cut off in the source (「客」, 「臥」) |
| P3 | social-housing 3-room diagram | 30.6 s | 1665/1871 | $0.088 | 6 (7 closed: 2 浴廁, 廚房, 3 臥室, 陽台) | 8/5/0/0 | mostly right; merged space named 玄關/餐廳/客/浴廁 | ⚠️ Good outline, doors and windows. The top-right 臥室 wasn't separated (its label is orphaned), and a 浴廁 label was merged into the living-space name |
| P4 | coloured furniture plan, A5 25 坪 | 17.2 s | 1656/1215 | $0.062 | 5 (5) | 5/4/0/0 | none printed, all unnamed | ✅ Rooms separated correctly, including the balcony and 2 baths |
| P5 | coloured 67.76 坪, 3–4 rooms, angled corner | 23.5 s | 1690/1755 | $0.084 | 6, one of them 143 m² (about 4 bedrooms + living/dining + baths) | 2/5/3/1 | none printed | ❌ Outer outline with the angled corner is right, but the bedrooms weren't separated: one polygon covers living, dining and bedrooms. Only 2 doors were found |
| P6 | architectural plan, units A + B, dashed partitions | 23.9 s | 1656/1341 | $0.067 | 8 small/large (unit A: several rooms) | 2/5/0/0 | 陽台 | ❌ Picked unit A only. The dashed interior partitions weren't turned into walls, so one 98 m² space remains. Scale came out at 66.7 mm/px |
| P7 | B/W line plan, multi-room | 24.2 s | 1899/2022 | $0.096 | 12 (12) | 9/2/2/1 | 廳, 室 ×4, 廚房, 廁 ×2, 陽台 ×3 as printed | ✅ Best result: all rooms, doors with swings, windows and sliding doors |
| P8 | furnished 1-room plan | 13.2 s | 1656/803 | $0.045 | 3 (3: bath, living/kitchen, bedroom) | 0/1/1/2 | none printed | ✅ Correct |

- **Rooms:** 3 of 8 plans had the right room separation (P4, P7, P8). P1 got unit A2's outline but no interior separation. P2 and P3 each missed one room. P5 and P6 failed.
- **Scale:** 8 of 8 got `SCALE_ASSUMED` (outer wall thickness taken as 200 mm). mm/px ranged from 18.2 to 66.7 depending on image resolution, so sizes in mm can't be trusted before calibration. There was no dimension string to check against.
- **Openings:** doors and windows were found on the line plans (P3, P7). On coloured furniture plans, doors are often hidden by furniture or drawn faintly (P5: 2 doors).
- **Multi-unit images:** when a drawing showed several units, the model chose one and explained the choice in its notes. It didn't ask the user.

### Photos → 3D and plan → 3D

| Run | Input | Latency (job) | Tokens in/out | Cost | Output | Assessment |
|---|---|---:|---|---:|---|---|
| R1 | L1 loft living, 3 photos | 85.7 s | 3314/5387 | $0.242 | 客廳 3500 × 4650 + 玄關 950 × 1000, bbox 3800 × 5950, 1 window, 1 door; confidence 0.72, self-estimated ±350 mm | Plausible L-shaped layout with stairs noted but the upper floor not invented. Scale from the washer, door and floor tiles |
| R2 | L2 bedroom, 3 photos | 60.9 s | 4987/3927 | $0.197 | 臥室 2575 × 3875, 1 window, 1 door; confidence 0.71, ±300 mm | Plausible. It noticed that photo c shows different furniture and bedding and relied on photos a and b |
| R3 | L3 shared living, 3 photos (b = c) | 55.7 s | 3870/3696 | $0.179 | 客廳 3400 × 3450, 1 opening, 1 door, 1 high window, 1 sliding door; confidence 0.63, ±400 mm | Plausible. It reported that photos b and c are identical, leaving only 2 viewpoints |
| R4 | L3 suite, 3 photos of different rooms | 55.6 s | 3209/3877 | $0.181 | 3 separate rooms side by side; confidence 0.44, ±500 mm | Correctly refused to merge different rooms. The listing labels (2F/3F) appear in the room names |
| M1 | P7 plan → 3D, extracted plan **not saved** | 15.0 s | 2030/535 | $0.038 | empty model, confidence 0.0 | ⚠️ The job succeeded but modelled nothing, because the project had no saved plan. The UI should block this or use the extraction draft |
| M2 | P7 plan → 3D, saved plan v2 | 115.1 s | 5887/9685 | $0.435 | 12 rooms; bbox 16130 × 16890 vs plan | ✅ Geometry matches the plan room by room. The cross-check reported 8 false `MODEL_DIMENSION_MISMATCH` warnings (see fix below) |
| M3 | P3 plan → 3D, saved plan v2 | 90.1 s | 4067/7412 | $0.329 | 6 rooms; cross-check ok, 15 comparisons | ✅ Faithful transcription. It kept the extraction's own gaps and noted them |

### Fix on this branch

`cross_check` matched model rooms to plan rooms **by exact name** (`{r.name: r}`). Real plans repeat names such as 室 and 陽台, so every model room with that name was compared with the *last* plan room of that name. That produced the 8 false mismatches in M2, with differences up to +118%. Rooms are now paired one-to-one: same name, nearest `labelAt` when both sides have one, otherwise plan order. Re-running M2's saved geometry gives 0 mismatches (27 comparisons), and M3 is unchanged (ok). A regression test covers duplicate names: `test_crosscheck_matches_duplicate_room_names_one_to_one`. The backend suite passes, with 3 skipped.

### Spend

15 API calls, all HTTP 200: 8 extractions and 7 reconstruction or model3d jobs. That's 41,336 input and 46,352 output tokens, for **US$2.18** at Standard rates, or **US$2.27** if all input is billed as cache writes. No failed or retried calls were logged. The earlier model-availability check isn't in this log and adds a negligible amount.

### Verdict

- **Real floor plans:** usable as a first draft for clean single-unit drawings (about 4–6 of 8 were good or close). It isn't reliable for multi-unit plates, dashed partitions or large furnished plans. Scale is always assumed, so calibration is mandatory. Room names are only as good as the printed labels, and coloured plans usually have none.
- **Real photos:** plausible layouts and honest uncertainty (confidence 0.44–0.72, self-estimated ±300–500 mm). There is no measured ground truth, so metric accuracy is unknown. Treat the output as approximate and ask the user for one measured length.
- **Plan → 3D:** faithful to the saved plan. It needs the plan to be saved first.

### Recommended product changes

1. **Require calibration and offer a scale hint.** Block export and 3D until the user confirms one known length or enters the unit's 坪數 or total area. When the title prints an area (for example 「67.76坪」), use it to propose a scale and show the implied area next to it.
2. **Handle multi-unit images and weak partitions.** Detect several units or a floor plate and ask the user to crop or pick a unit instead of silently choosing one. Prompt the model to treat dashed interior partitions as walls, or as optional walls flagged for review. Add a post-processing check that flags one room covering most of the unit (as in P5 and P6) as 「房間未分割」.
3. **Guard `model3d` on unsaved plans, and improve naming.** Reject `model3d` (or use the latest extraction draft) when the saved plan has no walls, instead of returning an empty success. Join split vertical labels (「客」「廳」) and assign names to unnamed rooms from furniture cues with low confidence. Keep the cross-check fix from this branch.

### AI 自動配置 — offline prompt checks

The layout prompt in `backend/app/vision/layout.py` sends preferences, room summaries and ranked catalog dimensions via Responses with strict JSON Schema. It treats labels as untrusted and asks only for catalog choices and placement anchors. Anchors are `against_longest_wall`, `opposite_door`, `near_window`, `center`, `corner`, `around_table`, `beside_bed` and `beside_sofa`. One brief feeds up to three deterministic local layouts (標準配置 / 收納加強 / 開闊空間). `tests/test_autolayout.py` uses an HTTP mock to check injected labels, unknown IDs, malformed output, fallback and usage estimates. No live Astra call was made for this feature.
