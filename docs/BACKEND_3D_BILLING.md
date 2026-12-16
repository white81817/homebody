# 3D reconstruction, floor plan → 3D models, credits and payments

Backend contracts for the owner scope additions (Dec 2026): photo/video → 3D for renters (A), floor plan → high-quality 3D (B) and monetization (C). Pricing rationale and cost estimates are in [PRICING.md](PRICING.md); settings are in [`backend/.env.example`](../backend/.env.example). Generated TypeScript types: `JobResponse`, `CrossCheck`, `ReconstructionInfo`, `AccountResponse`, `PricingResponse`, `CheckoutResponse` in `frontend/src/lib/plan/types.gen.ts`.

The plan JSON (`homebody.plan/1`, mm) stays the source of truth. Model output is either converted into an editable **draft** plan by the deterministic post-processing (A) or kept as an illustration that is **cross-checked** against the plan (B). It never silently changes a saved plan.

## Jobs (A and B)

Both are long-running and asynchronous: the submit call returns **202** with a `JobResponse` (`status: queued`). Poll `statusUrl` until `succeeded` or `failed`. Every route needs `X-Edit-Token`. With billing on, also send `X-Account-Token`. An optional `Idempotency-Key` header (8–100 of `A-Za-z0-9_.:-`) returns the existing job instead of starting a second one.

| Method & path | Purpose |
|---|---|
| `POST /api/projects/{id}/reconstructions` | multipart `files` = 1–12 photos (PNG/JPEG/WebP) **or** one video (MP4/MOV/WebM, ≤ 60 s). Optional text fields `roomName` (≤ 40) and `notes` (≤ 500, e.g. a known measurement). |
| `POST /api/projects/{id}/model3d` | JSON `{useImage?: true, plan?: PlanV1}`. Models the saved plan, or an unsaved draft (e.g. straight from `/extract`, so it can run in parallel with editing), plus the project image. |
| `GET /api/projects/{id}/jobs` | the project's jobs, newest first (max 50) |
| `GET /api/projects/{id}/jobs/{jobId}` | status, `result`, `error {code, message}`, `charge` |
| `POST /api/projects/{id}/jobs/{jobId}/crosscheck` | re-runs the free, deterministic cross-check of a finished `floorplan_3d` job against the **current saved** plan |
| `GET /api/projects/{id}/assets/{assetId}` | stored file (`model/gltf-binary`, `text/x-python`, `application/x-blender`, `application/json`). Private, `no-store`; fetch with the header and load the GLB from a blob URL. |

**Photo/video result (`photos_3d`, `video_3d`).** `result.plan` is a draft. Save it with the normal `PUT /api/projects/{id}` and version, like an `/extract` draft. It carries:
- `scan.format` = `photos` | `video`, `scan.approximate = true`, `scan.warnings` (always `RECONSTRUCTION_APPROXIMATE`; also `LOW_CONFIDENCE` below 0.5, `RECONSTRUCTION_NOTE` for model caveats, `DEMO_RESULT` with the mock provider) and `scan.unplacedOpenings`.
- `reconstruction`: `confidence` (the model's self-report), `estimatedErrorMm`, `scaleReference`, `frameCount`, `blender` (`executed | stored | failed | none`) and `assets`.
- Wall and opening `confidence` ≤ 0.6. Defaulted opening heights and sills are listed in `assumed`.

If the model returns only room sizes and no walls, the first sized room becomes a rectangle and the plan gets a note saying so.

**Floor plan model result (`floorplan_3d`).** `result.crossCheck` compares the model's reported bounding box and per-room clear width/depth (rooms matched by exact name), plus the GLB's axis-aligned extents when a GLB exists, against the plan. Horizontal pairs are compared rotation-agnostically. A mismatch is `|diff| > max(MODEL_CROSSCHECK_TOLERANCE_MM, MODEL_CROSSCHECK_TOLERANCE_PCT × plan value)` and is reported as a `MODEL_DIMENSION_MISMATCH` warning that says the plan wins. `planVersion` is null when an unsaved draft was modelled.

**Assets.** For each job the backend stores the structured geometry (`geometry_json`), the Blender script (`blender_script`), a GLB if the model returned one, and, when `BLENDER_BIN` is set and the script ran, the rendered `glb` and `blend`. The executed GLB is stored last and is the one the cross-check uses.

**Blender execution.** This is off unless `BLENDER_BIN` is set; otherwise scripts are only stored. Model-generated code is untrusted. The runner screens the script statically (no `os`/`subprocess`/network/file modules, `exec`/`eval`/`open`/`getattr`, `bpy.ops.wm.*`, import or export ops), runs it in a temp directory with an environment of only `PATH/HOME/TMPDIR/LANG` (no keys), uses `--factory-startup --disable-autoexec`, a wall-clock timeout that kills the process group, and `ulimit` CPU and file-size caps. On macOS it also runs under `sandbox-exec` with network denied. A host-side driver saves the `.blend` and exports the GLB. **This is defence in depth, not a security boundary.** In production, run Blender in a container or VM with no network and no secrets.

**Video.** Video needs `ffmpeg` and `ffprobe`. Keyframes are sampled evenly (`RECON_VIDEO_FRAMES`, default 12), not by scene detection. Without ffmpeg, video uploads return `415 VIDEO_UNSUPPORTED` and `GET /api/config` reports `reconstruction.videoSupported = false`, so the UI should offer photos only. Frames are JPEG-encoded at ≤ 1536 px. Uploads and frames live only in memory and temp directories and are discarded after the job is queued; only the model's outputs are stored.

**Limits and errors.** `RECONSTRUCTION_ENABLED=false` → 503 `RECONSTRUCTION_DISABLED`. Quotas are per project and per UTC day → 429 `PROJECT_QUOTA` / `DAILY_QUOTA`. The plan's concurrent-job limit → 429 `TOO_MANY_JOBS`. Other errors: request over `RECON_MAX_UPLOAD_BYTES` → 413, more than 12 photos or video mixed with photos → 400 `INVALID_UPLOAD`, video too long → 413 `VIDEO_TOO_LONG`, unreadable video → 422 `VIDEO_UNREADABLE`, nothing to model → 409 `NOTHING_TO_MODEL`. Failed jobs report `PROVIDER_*`, `RECONSTRUCTION_INVALID`, `RECONSTRUCTION_TIMEOUT`, `INTERRUPTED` or `INTERNAL`.

**Process model.** Jobs run as asyncio tasks in the API process. Inputs aren't persisted, so jobs that were queued or running when the process stopped are marked `INTERRUPTED` and refunded at the next startup. That's also why the API must run as **one process** (one uvicorn worker), consistent with the SQLite design.

## Accounts and credits (C)

Projects stay anonymous behind their edit tokens. An **account** is a separate wallet.

| Method & path | Purpose |
|---|---|
| `POST /api/accounts` | create → `{id, accountToken, plan, balance}`. The token (`<accountId>.<secret>`) is shown once and stored hashed. Send it as `X-Account-Token`. Rate-limited per IP. Grants `SIGNUP_CREDITS` and the plan's monthly credits. |
| `GET /api/accounts/me` | plan, expiry, balance, entitlements, per-feature costs for this plan, recent ledger entries |
| `GET /api/accounts/me/ledger?limit=` | ledger entries, newest first |
| `GET /api/billing/pricing` | public: feature costs, plans, products, default payment provider, `billingEnabled` |
| `POST /api/projects` with `X-Account-Token` | optional: records the owning account on the project |

**Ledger.** `credit_ledger` is append-only; SQLite triggers reject UPDATE and DELETE. Every entry has a globally unique idempotency key and a running `balanceAfter`. Kinds are `grant`, `purchase`, `hold` and `refund`. Monthly grants are keyed `monthly:<account>:<plan>:<YYYY-MM>`, so they happen at most once per month and plan.

**Metering.** When `BILLING_ENABLED=true`, these endpoints require `X-Account-Token`:
- `/extract`, as `floorplan_extract`
- `/reconstructions`, as `photo_to_3d` or `video_to_3d`
- `/model3d`, as `astra_model`

Order of operations: kill switch → entitlement check (`FEATURE_NOT_IN_PLAN` 403) → credit **reserve** (a `hold` entry, `INSUFFICIENT_CREDITS` 402 with `needed` and `balance`) → the existing spend guard (counters, concurrency) → provider. Success **commits** the hold. Failures, timeouts, interruptions, quota rejections, cache hits and replays **refund** it. Responses include `charge {feature, credits, status, balance}`. Reusing an `Idempotency-Key` never charges twice.

With `BILLING_ENABLED=false` (the pilot default) nothing is charged and no account is needed.

## Payments (C)

| Method & path | Purpose |
|---|---|
| `POST /api/billing/checkout` `{productId, provider?}` | creates a pending order (`HB` + 16 hex: a valid PAYUNi/ECPay trade number) and returns `{orderId, method, actionUrl, fields}`. The browser POSTs `fields` to `actionUrl`. |
| `GET /api/billing/orders/{orderId}` | the account's order status (`pending`, `paid`, `failed`) |
| `POST /api/payments/webhook/{payuni\|ecpay\|stripe}` | provider notification. The provider verifies it (bad signature → 400 `WEBHOOK_REJECTED`), the amount must match the order (`AMOUNT_MISMATCH`), then one transaction appends the purchase credits, extends the plan period and marks the order paid. Redeliveries are no-ops. Replies with the provider's expected acknowledgement (`SUCCESS`, `1|OK`, `ok`). |

`PayuniProvider` implements UNiPaypage: `EncryptInfo` = hex(base64(AES-256-GCM ciphertext) + `:::` + base64(tag)) of the URL-encoded trade parameters, with key HashKey (32 bytes) and nonce HashIV (16 bytes). `HashInfo` = upper(SHA-256(HashKey + EncryptInfo + HashIV)). `ECPayProvider` implements CheckMacValue. `StripeProvider` only verifies webhooks. **None of these has been run against a sandbox merchant account; do that before launch.** No code path makes a live payment call.
