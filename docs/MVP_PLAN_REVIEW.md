# MVP plan review — 建商平面配置圖 → 立面圖 + walkable 3D

Reviewed [MVP_PLAN.md](MVP_PLAN.md) and [AUDIT.md](AUDIT.md) on `upgrade/ai-floorplan-mvp` at `d7688f0`. Only those two documents changed since the audit baseline `348dec6`. Evidence below comes from source inspection and in-memory Node/Three.js checks. I did not run the app, evaluate a live provider or reproduce the audit's installation results.

**Verdict — revise before committing to the schedule.** The thin FastAPI service, pixel observations, mm model and browser rendering are sensible. The biggest risk is a convincing drawing of the wrong wall. A plan can pass the proposed scale and room-name gates with an extra room, a door on the wrong partition and every window height invented. The proposed M5 discovers these errors after most of the budget is spent.

## Prioritized changes to §§0 and 8

**MUST** blocks the first external pilot. **SHOULD** improves the next release. **COULD** needs evidence of demand. The milestone table in #2 gives the build order. Access and cost controls come before any external uploads or paid traffic.

### 1. MUST — Narrow the launch promise

Ship a guided desktop pilot for **one cropped, upright, single-level, orthogonal apartment** per JPG/PNG. Accept Chinese labels and mm/cm chains. Require a known length when scale is uncertain. Deliver a corrected plan, one dimensioned SVG per interior wall face with a viewing arrow, and a first-person walk through connected rooms. State the input limits before upload. Mark outputs **示意圖，尺寸及高度須現場確認**. A plan image alone cannot establish finished heights or construction tolerances.

Keep simple rectangular wall projections where they change clear widths. Flag unsupported geometry such as isolated columns, angled walls, voids, bay recesses and multiple units for recropping or explicit exclusion. Never silently flatten them into a complete drawing. For a pilot, a clear refusal on an unsupported plan is acceptable.

Remove M6, M8 and M5b from the path. Defer furniture, styled renders, DXF, ZIP, orbit cutaways, mobile controls, public sharing, additional providers and general legacy migration. Accept screenshots of PDFs. §§3 and 5 currently assign PDF conversion to different runtimes. Make Chrome the initial tested target and defer the Safari and scale-accurate PDF promises until verified.

### 2. MUST — Prove one complete example before the rewrite

| Replace | First deliverable | Exit test |
|---|---|---|
| M0 and the start of M1 | Minimal test harness, one measured two-room case, one permitted real Taiwanese crop. Disconnect unused routes and workers. | Load the case without Postgres, S3 or a key. Establish expected face dimensions by hand. |
| Part of M3 + M5 + M4 | Edit a shared wall with an off-centre door, export both sides, walk across it. | A wall edit changes both sheets, the floor, the visible opening and collision together. Undo and reload agree. |
| M1 + early M7 + one M2 adapter | Private project, calibrated overlay, bounded extraction and correction loop. | One real crop reaches the same outputs. Failure preserves the image and manual editing. |
| Remaining M3–M5 + M7 | Held-out evaluation and deployed pilot drills. | Meet #13–14 before widening access. |

Start acquiring permissioned evaluation plans immediately. Re-estimate after the second row. One developer cannot count M2 and M3 as fully parallel. The proposed three-day M1 bundles a topology engine, schema, fixtures and project service.

The audit's API drift is real. For example, [api.ts](../frontend/src/lib/api.ts#L106) expects an array and patches the project root while [projects.py](../backend/app/api/v1/projects.py#L41) returns a page and patches `/meta`. Retire unused flows. Replace the login redirects, `/api/v1` client and protected [routes](../frontend/src/App.tsx) together. [main.py](../backend/app/main.py) still starts DB and bucket setup, and [Project](../backend/app/models/project.py) depends on JSONB and users. A SQLite URL swap or deleting auth in isolation will leave a broken M0. Save the large deletion pass until the replacement boots.

## Geometry and correction contract

### 3. MUST — Give one engine ownership of derived geometry (§§1–3, 5)

The plan assigns room construction to Python, geometry to TypeScript and face ownership to a later proximity search. `Room.polygon` has no connection to its wall sides. This split already causes trouble. [Editor2D](../frontend/src/features/editor2d/Editor2D.tsx#L79) recomputes rooms from walls, [useFloorplanTo3D](../frontend/src/features/editor3d/hooks/useFloorplanTo3D.ts#L53) prefers stored rooms and [updateWall](../frontend/src/store/floorplanStore.ts#L94) leaves polygons untouched.

Keep Python responsible for bounded observations, persistence and request validation. Put deterministic derivation in one TS module used by the editor, evaluation runner, sheets and walk. Persist stable shared nodes, directed wall runs with thickness, hosted openings, room label anchors and user overrides. Derive ordered boundary spans carrying `roomId, wallId, side, startMm, endMm` and actual inside corner points. One run may serve several rooms. Treat polygons and meshes as disposable results of one revision. Rebuild on import, calibration, committed edit, undo and load. Preserve names and heights by stable anchors and ask on ambiguous splits or merges.

Separate a **saveable draft** with unresolved observations and pixel locations from a **validated revision** eligible for outputs. A missing host cannot satisfy §2.3, yet the user needs to select and repair that opening. Enforce finite, bounded values, positive lengths/heights/scale, unique IDs, resolved references, count limits, simple non-overlapping room interiors and valid opening intervals. Test shared invalid cases. Generated types and Ajv alone do not execute arbitrary Pydantic cross-field checks. Use 1 mm persistence, 10 mm interactive snapping and a single documented rounding step after geometric calculations. Revalidate after rounding.

### 4. MUST — Make calibration recoverable before snapping (§§2.1, 3.2, 5.1)

The routed [BackgroundImagePanel](../frontend/src/features/editor2d/BackgroundImagePanel.tsx#L23) uses an object URL and independently appends only wall endpoints. [floorplan_ai.py](../backend/app/api/v1/floorplan_ai.py#L51) asks for guessed cm. Neither establishes correspondence between image and model.

Use one normalized image for display and inference. Store its dimensions, crop, orientation, deskew and resize mapping, or bake those operations into the retained raster. Specify the provider coordinate frame and validate it against that raster. Keep raw pixel endpoints, label anchors, calibration picks and a fixed origin even when the bounding box changes. A scale and translation cannot register a deskewed response over an unrotated original. Check corner round trips within one pixel.

Normalize full-width digits and punctuation. Preserve decimals and suffixes so `３，６００`, `360 cm` and `3.6M` all yield 3600 mm. Stripping the decimal turns 3.6 m into 36 m. Keep unsuffixed `360` ambiguous until supported. Associate each value with its own extension ticks and axis. Distinguish overall chains, partial spans, wall axes and clear dimensions. Exclude zero spans, room numbers, areas and duplicate observations. A chain total and its parts are correlated.

Compare independent long spans, horizontal against vertical where available. Two consistent readings can share a 10× unit mistake. Check held-out lengths against the **finished geometry** as well as the pixel fit. Treat 坪 as a warning only when the area basis matches. Gross area and a guessed 200 mm wall cannot certify scale. With missing, ambiguous or inconsistent evidence, force a known two-point length, explicit unit and overlay review. If the axes still disagree beyond tolerance, block metric export and request a better image. One scalar cannot repair stretch.

Calibrate before metric snapping and host assignment. Otherwise a bad initial scale can merge walls irreversibly. On recalibration, replay pixel-derived data and preview conflicts with manual edits. Preserve typed physical measurements, sill heights and defaults. Replace “rescales everything” with an undoable transaction that recomputes residuals and invalidates prior approval.

### 5. MUST — Replace the cycle finder with bounded-face traversal (§3.2)

I ran [detectRooms](../frontend/src/lib/geometry.ts#L306) directly on a 600 × 400 cm rectangle divided at x = 300 cm. The current DFS bins endpoints at 5 cm, stops at depth 12, emits empty `wallIds` and tests containment using a vertex that can lie on the boundary.

| Input to current helper | Observed | Required after normalization |
|---|---|---|
| Divider touching two unsplit walls | One 24 m² cycle | Two rooms |
| Both T joints split, perimeter starts at top left, divider last | Two 12 m² cycles | Two rooms |
| Same seven edges, list rotated to start at top right | Both rooms **plus** the 24 m² perimeter | Identical two rooms |
| Single rectangle subdivided into 17 edges | No room | One room |

These areas are centreline areas. Porting this algorithm and testing Python/TS agreement would preserve its errors.

Use bounded, direction-aware snapping with visible proposed gap repairs. A thickness-sized tolerance can erase a short return. Deduplicate overlaps, split T and X intersections, sort outgoing half-edges by angle, walk each directed side once and discard exterior loops. Flag dangling ends, ambiguous breaks and collapsed offsets. Keep a continuous host through confirmed doors. Offset each boundary by its own half-thickness, intersect adjacent inside lines and trim wall-attached columns. Existing [miters](../frontend/src/lib/geometry.ts#L151) only handle one neighbour per endpoint. Validate the resulting clear polygons again.

Keep 客廳 and 餐廳 as two labels in one open space unless a real partition separates them. Highlight orphan labels and gaps. Give the user join, split, redraw and reassign actions. An unresolved perimeter must never generate a plausible full set of sheets.

### 6. MUST — Define opening placement through every edit (§§2.2–2.3, 3.2)

Project **both** jambs onto the same finite run. Check orientation, perpendicular distances, usable span after corner trims, competing parallel walls and intervening junctions. Preserve unassigned candidates for manual attachment. Require positive width and height, nonnegative sill, no overlapping openings in v1 and a head within the host. Flag a head above either adjacent ceiling. Provide rehost, resize, delete, height, sill and swing controls.

Store the near-edge interval on a stable run. Remap to child spans after a split and flag any split through the opening. Reversing a run changes the offset to `L − offset − width` and swaps hinge and side. Shortening a wall must surface conflicts. [WallLayer](../frontend/src/features/editor2d/layers/WallLayer.tsx#L99) treats the legacy fraction as the **centre**. If imported, use `10 × (position × lengthCm − widthCm / 2)` mm. A 90 cm door halfway along 400 cm starts at 1550 mm.

### 7. MUST — Dimension the visible room side and identify assumptions (§5.3)

Replace the parallel-wall search with the boundary spans from #3. A nearby wall can overlap in projection while belonging to a different room. Group contiguous coplanar spans for one view, retain the host intervals and break at real returns. Define widths between the modeled inside faces, with finish build-up excluded unless supplied. Use clockwise order in y-down coordinates. Break ties for A by topmost then leftmost start, and use the same face ID on the sheet and key plan.

For a clockwise interior boundary, walk from the viewer's left corner to the right. Project world jamb points onto that unit tangent from the **trimmed** start, sort and check against the face limits. Flip swing symbols relative to the viewer. Draw vertical distances up from finished floor and invert y only for SVG. Dimension from common stations so the chain closes exactly. Block inconsistent geometry rather than clipping a jamb silently.

**Independent acceptance case.** In §2.4 the visible span is x = 100…3540 mm. W1 spans 1200…3000. The top view must read **1100 + 1800 + 540 = 3440 mm**. A synthetic opposite room with identical trims must read **540 + 1800 + 1100**. The sill is 900 and head 2300. Test all four directions, unequal trims, two openings, a return and a blank wall. Explicitly record whether each height, thickness, sill and swing is observed, assumed or user-confirmed. Show editable assumptions before export and on each sheet. Omit unknown swing symbols. Avoid overlapping dimension text and escape all user/model strings in standalone SVG.

### 8. MUST — Make the rendered space and walk constraints agree (§5.2)

[WallMesh](../frontend/src/features/editor3d/WallMesh.tsx#L57) passes only a wall to [buildWallQuads](../frontend/src/lib/geometry.ts#L221). It builds a solid prism without openings. I replayed the [FloorMesh](../frontend/src/features/editor3d/FloorMesh.tsx#L23) rotations with Three.js. For plan y = 0…400 cm, the floor spans z = −400…0 while the ceiling spans 0…400 and the far wall centre is at +400. A nonblank canvas passes despite that error.

Use one mm-to-metres transform for meshes, camera and collision. Assert matching asymmetric floor/wall/ceiling bounds and inward-facing surfaces. Build solids around the same jamb, sill and head intervals used on the sheet, including reveals, lintel undersides and continuous threshold floors. Keep passable leaves visibly open. Convert camera clipping distances too. The current [camera](../frontend/src/features/editor3d/Editor3D.tsx#L192) would clip the nearest metre under the new units.

Use a clearance-tested interior spawn in the entrance or a reachable room. A concave polygon's centroid can be outside. Expand solid wall **footprints**, jambs and columns by the 250 mm player radius. Allow only sufficiently wide, floor-level portals with head clearance and modeled floor beyond. Block windows, including floor-height glazing, and exits into the void. Use normalized, elapsed-time movement with swept or subdivided steps and sliding. Fix eye height, remove vertical flight and reset keys on blur. Offer click-to-enter, Esc, drag-look fallback and reset position. Scope saved camera state to the project and revalidate after edits.

**Walk test.** From a known spawn, cross a 900 mm door into the named next room, stop at a window, fail to squeeze through a 450 mm gap and stay inside after a long frame. Move the door and repeat at both locations. Assert the camera's room and clearances, and verify mesh openings by ray tests.

## Launch controls that belong before M7

### 9. MUST — Authorize reads, writes and paid use separately (§§1, 6)

As proposed, anyone can create projects and obtain fresh edit tokens. Anyone with the project URL can retrieve the original home plan. A private pilot can use revocable invitations exchanged for a secure, HttpOnly, same-site session, server-side project ownership and origin/CSRF checks on mutations. Require ownership on every project and image route. Bind image IDs to the project on the server. Require an active paid-use allowance for extraction. Keep credentials out of URLs, localStorage and logs. Give invitees a way to regain access and delete their work.

Keep sharing off. If later enabled, issue a separate expiring, revocable read capability for a sanitized snapshot excluding the upload, OCR, hashes and extraction metadata. Use HTTPS, explicit allowed hosts, private no-store responses and a restrictive referrer policy. Test a second owner and an expired session against every route, including direct image access.

### 10. MUST — Bound spend, concurrency and waiting time (§§3.3, 5.1, 9)

The existing [handler](../backend/app/api/v1/floorplan_ai.py#L132) calls a synchronous client inside an async route and returns exception or response fragments. The proposed 110 s attempt plus one retry can consume 220 s before overhead. The [client](../frontend/src/lib/api.ts#L34) currently times out at 30 s. A cancel button cannot guarantee the provider stopped billing.

Use one verified async model and a single end-to-end deadline below the deployed proxy and client limits. Include preprocessing, provider, repair and persistence. Disable implicit SDK retries. Permit a single repair only within the remaining time and budget. Keep DB transactions short and blocking decode work off the event loop. If the host cannot sustain that request, persist a small extraction status row and poll. Preserve manual tracing on failure. Ignore late results after cancel, deletion or a newer edit.

Rate-limit project creation, bytes and extraction by invite, project and trusted client IP. Persist atomic per-user and global daily spend reservations **before** dispatch, cap input pixels, output tokens and concurrent calls, charge retries, and reconcile actual usage. Deduplicate concurrent identical requests by project, normalized image, preprocessing, provider/model, prompt and schema versions. Return a retry time on quota exhaustion. Provide a global off switch. With a counting fake, prove duplicate clicks cause one call, exhausted budgets cause zero and restarts cannot reset the cap.

### 11. MUST — Specify the lifecycle of every stored copy (§§3.3, 6, 8)

[Storage](../backend/app/core/storage.py#L63) attempts public reads. [The AI route](../backend/app/api/v1/floorplan_ai.py#L105) trusts declared MIME and reads the entire file before checking length. Enforce a streaming body limit, decode and verify a single supported raster under decoded-pixel and memory limits, strip metadata and re-encode. Store only the needed normalized crop outside the static root under generated names. Reject malformed or oversized inputs before a paid call.

Before upload, show zh-TW disclosure of what leaves the device, the provider, purpose, retention, deletion and any provider-side limits. Let users crop out title blocks and addresses. Disable recording in production. Keep private fixtures outside the repo. The proposed blanket PNG exception also matches private fixture paths, and today's [.gitignore](../.gitignore) does not cover private JSON.

Use a private persistent volume, per-owner and global byte limits, atomic file writes and cleanup for failed inserts. Define “untouched” by owner activity. Prefer a short disclosed pilot lifetime over the unexplained 180 days. Delete access immediately and purge files, rows, temporary data and project-scoped caches on deletion or expiry. Prevent in-flight writes from recreating them. Retry failed cleanup. Specify backup expiry, encrypted backup of consistent SQLite and image snapshots, versioned migrations and a tested restore that respects deletions. Exercise disk-full, crash, restart and purge failures.

### 12. MUST — Make saves atomic and recoverable (§§5.1, 6)

The audit correctly identifies [the stale JSON version](../frontend/src/pages/EditorPage.tsx#L480). The sequential 409 check does not establish concurrent write safety. [save_project](../backend/app/services/project_service.py#L108) reads, compares in Python and later flushes. [Project](../backend/app/models/project.py#L49) has an ordinary version column. Two writers can both read v1. Use one conditional update scoped to owner, ID and expected version, increment in that statement and return the committed revision. Two simultaneous saves from v1 must yield one success and one conflict.

Serialize autosaves, retain newer dirty edits during requests and mark clean only the acknowledged snapshot. Keep the server revision outside undo history. [Undo/redo](../frontend/src/store/historyStore.ts#L60) calls [loadPlan](../frontend/src/store/floorplanStore.ts#L223), which clears dirty state. Clear history on project change and treat undo as an edit. Test consecutive saves, edit during save, undo → reload, project switching, offline recovery and stale tabs. Preserve a downloadable local draft on conflict before offering reload.

### 13. MUST — Make failure visible without collecting plans (§§6–8)

Instrument upload → extraction → calibration → validated rooms → first sheet → successful walk. Use random request IDs, stage, model/prompt version, timings, error codes, warning counts, retries, cache hits, token cost and completion counts. Exclude raw URLs, tokens, images, OCR, labels, geometry and provider payloads from logs, analytics and error reports. Disable session replay. Return a safe zh-TW error with a support ID.

Add readiness checks for DB and writable storage. Alert an assigned operator on spend thresholds, repeated provider failures, high rejection or timeout rates, save errors, low disk and overdue purge/backup. Rehearse disabling vision while users can still open, correct, export and delete. Run a deployed smoke test through the real proxy, including direct SPA reload and one capped live extraction with a permitted image. Never substitute sample geometry in production when a key is missing.

## Evidence for release

### 14. MUST — Replace the mock-only success gate with measured outcomes (§§0, 4, 7)

[CI](../.github/workflows/ci.yml) targets a missing backend test directory and [frontend/package.json](../frontend/package.json) has no test script. Add the cases above to CI on this branch. The proposed generator produces image, perfect observations and expected result from one source. That tests transformations but cannot measure recognition. Unknown mock hashes must fail explicitly. Map each normalized variant to its own cassette and verify the noisy transform. At 10 mm/px, ±2 px already allows ±20 mm before fitting. Separate exact clean assertions from noisy tolerances and topology invariants. Reconcile the sample's top spans (3600 + 1800 + 3000 = 8400 versus 9600 overall) and distinguish outside, axis and clear lengths before freezing expectations.

Use the proposed 15+ private Taiwanese plans as an initial screen. Separate tuning from held-out cases. Cover mm, cm, full-width text, dense chains, blur, no dimensions, open living/dining, narrow halls, sliding doors, columns and deliberately distorted or multi-unit sheets. Independently annotate known spans, wall sides, room adjacency, labels, opening hosts and jambs. Mark unknowns. Freeze supported cases and matching tolerances before testing. Report counts, failures, abstentions, raw versus corrected results, median and worst errors, p95 latency and total spend per successful plan including retries.

**Proposed pilot gates** need validation with homeowners. No live results are available in the audit.

| Decision | Pass condition |
|---|---|
| Trust scale | Median absolute error ≤2% on independent known spans. No accepted test plan with an unflagged error above 5%. All ambiguous and distorted controls require calibration or rejection. |
| Trust outputs | For every accepted corrected case, exact room adjacency and face count, correct opening hosts and side orientation, no missing passable doors. Check clear widths and jambs within 50 mm of independently known references. Report raw opening precision/recall and label accuracy separately. |
| Trust usability | At least four of five first-time users independently correct a supported real plan, download the intended sheet and walk into a second room. Time correction separately against the five-minute target. Report total elapsed time including inference and failed attempts. Remove the two-minute claim until observed. |
| Trust operations | Access, budget, deletion, concurrent save and restore drills pass on the pilot deployment. A failed model call never displays another plan. |

A small pilot establishes failure cases and correction effort. It cannot establish population-wide accuracy. If results miss the gates, narrow supported inputs or improve the failing step. A wall-stroke detector will not fix unit inference, mislabeled rooms or poor edit controls.

### 15. SHOULD — Verify physical print output before advertising PDF (§5.3)

Specify physical SVG width and height, printable margins, overflow handling and a scale bar. At 1:50 a 3440 mm face must measure 68.8 mm at 100% print size. Check the actual A3 PDF, Traditional Chinese glyphs, clipped labels and multipage breaks in each advertised browser. A font stack does not embed a font. If scaling cannot be guaranteed, label the drawing as dimension-led and omit a fixed print scale.

### 16. COULD — Expand only against a measured bottleneck

Trial a second provider on the same held-out cases if recognition dominates corrections. Try localized higher-resolution dimension crops if downsampling loses small text. Compare successful plans per dollar and median correction time before adding another production adapter. Revisit furniture or DXF only after users can consistently obtain the right wall and walk through the right doorway.
