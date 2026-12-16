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
