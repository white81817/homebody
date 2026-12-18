# homebody security

Status as of 2026-12-17 (branch `wt/claude-security`). This is the threat model, the
controls that exist (with the tests that prove them), what is documented but not
built, and the findings of an independent review pass. Deployment specifics are in
[DEPLOY.md](DEPLOY.md); the user-facing 個資法 notice is
[PRIVACY_zh-TW.md](PRIVACY_zh-TW.md) (served by `GET /api/privacy`).

**Owner requirement:** uploaded floor plans, room photos/videos and 3D models reveal
people's homes (layout, valuables, sometimes faces, addresses, GPS). All of them are
treated as sensitive personal data.

---

## 1. Assets

| Asset | Where | Sensitivity |
| --- | --- | --- |
| Floor-plan images (normalised PNG) | `DATA_DIR/images/<project>/<id>.png` (optionally AES-GCM) | High: home layout |
| Room photos / video keyframes | memory only while a job is queued/running; sent to the AI provider | High: interiors, possibly people |
| Plans (walls, rooms, names, furniture), AI observations, extraction cache | SQLite `DATA_DIR/homebody.sqlite3` | High |
| 3D assets (GLB, `.blend`, Blender script, geometry JSON) | `DATA_DIR/images/<project>/` | High |
| Edit tokens, account tokens | client `localStorage`; server stores SHA-256 only | Credentials |
| Credit ledger, orders, payment events | SQLite | Financial records |
| Server secrets: `HOMEBODY_SIGNING_KEY`, `HOMEBODY_DATA_KEY`, AI API keys, PAYUNi HashKey/IV | environment only | Critical |
| Audit log | SQLite `audit_log` (pseudonymised) | Low–medium |
| Availability / AI spend | provider bills, credits | Financial |

## 2. Actors

- **Anonymous user** (owner of a project via its edit token). Can be malicious: uploads hostile files, crafts images or notes to inject prompts, abuses AI endpoints.
- **Other users / Internet attackers**: guess or steal ids, tokens or links (IDOR), scrape, DoS, replay payment webhooks, abuse signup credits.
- **AI providers** (Anthropic / OpenAI / Google): receive images and text; their output is **untrusted**.
- **Prompt-injected model**: model output (JSON, Blender Python) shaped by text in a user's image.
- **Payment provider** (PAYUNi): sends signed server-to-server notifications.
- **Operator / host**: has disk, env and logs. Out of scope as an attacker, but the controls limit what a disk or backup leak exposes.

## 3. Trust boundaries

```
 Browser (SPA, localStorage tokens)
   │ HTTPS · X-Edit-Token / X-Account-Token headers (no cookies)
   ▼
 FastAPI (one process: API + SPA + job runner + in-memory limits)      ← boundary 1: Internet
   ├── SQLite + files in DATA_DIR (optional envelope encryption)       ← boundary 2: disk/backups
   ├── Pillow / GLB / OBJ / RoomPlan / ZIP parsers (in-process)        ← boundary 3: hostile files
   ├── ffmpeg/ffprobe subprocess  (scrubbed env, rlimits, macOS Seatbelt)
   ├── Blender subprocess          (scrubbed env, rlimits, timeout, Seatbelt / container)  ← boundary 4: model code
   ├── AI provider HTTPS APIs      (metadata-free pixels out, untrusted JSON in)           ← boundary 5
   └── PAYUNi hosted page + signed webhooks (no card data here)                            ← boundary 6
```

## 4. Threats (STRIDE) and controls

| # | Threat | Control | Proof |
| --- | --- | --- | --- |
| S1 | Spoofing a project owner by guessing ids/tokens | 128-bit random ids (`token_urlsafe(16)`, `token_hex(16)`), 256-bit edit tokens; same 404 for "missing" and "wrong token" | `test_security_authz.py::test_tokens_are_hashed_at_rest_and_ids_are_unguessable`, `test_missing_and_wrong_token_look_identical` |
| S2 | Forged payment notification | PAYUNi `HashInfo` (SHA-256 over key+EncryptInfo+IV) + AES-GCM decrypt + MerID + amount match; constant-time compares; Stripe/ECPay stubs verify their signatures | `test_security_payments.py` |
| S3 | Session riding (CSRF) | No cookies at all; credentials only in custom headers (cross-site forms can't set them, CORS preflight required) | `test_no_cookies_anywhere`, `test_cors_dev_origin_is_not_trusted_in_production` |
| T1 | Tampering with another project (IDOR) | `require_project` on every `/projects/{id}` route; jobs/assets looked up by `(project_id, id)` | IDOR matrix over **every** route (`test_idor_matrix`, `test_every_route_is_classified`) |
| T2 | Ciphertext swap between projects | AES-GCM AAD = `<project>/<file>` for data and wrapped key | `test_files_are_encrypted_at_rest_and_bound_to_their_path` |
| T3 | Webhook replay / double credit | unique `(provider, event_key)`; `apply_payment` idempotent per order; paid never downgrades | `test_webhook_replay_never_double_credits_and_paid_never_downgrades` |
| R1 | No trail of abuse | `audit_log`: auth denials, uploads, AI calls, deletes, token rotation, link issue, webhooks; ids/IP as keyed hashes only | `test_audit_log_has_no_personal_data` |
| I1 | GPS/camera/owner metadata leak | Pillow re-encode keeps pixels only (EXIF/GPS/XMP/IPTC/ICC/comments dropped, ICC applied first); video: `-map_metadata -1 -map_chapters -1 -an -sn -dn`, frames re-encoded | `test_security_media.py` (fixture `fixtures/gps_exif.jpg`) |
| I2 | Leaked download URL | Signed URLs: HMAC-SHA256, ≤ 5 min, bound to project + file + **current token hash** (rotation revokes); `no-store`; `Referrer-Policy: no-referrer` | `test_signed_links_*`, `test_rotation_revokes_*` |
| I3 | Disk/backup leak | Optional envelope encryption (`HOMEBODY_DATA_KEY`), 0700/0600 permissions, SQLite `secure_delete`, retention purge | `test_security_platform.py` |
| I4 | Model-generated code reads secrets | Blender: scrubbed env, temp dir, Seatbelt profile denies home/repo/`.env`/data/temp reads and all writes outside the work dir; production requires `BLENDER_SANDBOX` | `test_security_sandbox.py` (incl. real Blender when installed) |
| I5 | Data sent to AI providers beyond need | Only normalised pixels + fixed prompts (+ room name/notes/plan for 3D); OpenAI `store: false`; project name, tokens, filenames, IP never sent | code review (`vision/http_providers.py`, `reconstruction/astra.py`), `test_room_photos_reach_the_provider_without_metadata` |
| D1 | Decompression bombs, huge uploads | Body cap middleware (also chunked), per-route stream caps, Pillow pixel cap before decode, ZIP ratio/entry/size caps, GLB element budget, video duration cap | `test_security_uploads.py`, `test_api.py::test_upload_*` |
| D2 | AI spend / credit abuse | per-IP / per-project / per-account AI limits, daily + per-project provider quotas, kill switches, daily signup-grant cap, credits reserved before calls | `test_upload_and_ai_rate_limits`, `test_account_creation_limits_and_daily_signup_grant_cap`, `test_billing.py` |
| E1 | Hostile file → code execution in parsers | Magic-byte dispatch, `.blend`/gzip/zstd refused, ZIP never extracted (in-memory, no names used as paths), bounded GLB/OBJ readers, ffmpeg with forced demuxer + `-protocol_whitelist file` | `test_security_uploads.py`, `test_hostile_video_inputs_are_rejected` |
| E2 | Prompt injection → actions | Output only parsed into strict pydantic schemas; text sanitised (NFC, controls/bidi/zero-width removed, `<>{}\`` and URLs/e-mails stripped, length caps); nothing in output is fetched, routed on or executed except the screened+sandboxed Blender script | `test_security_ai.py` |
| E3 | XSS → token theft | CSP `script-src 'self'` (build has no inline scripts), React escaping, sanitised AI text, `frame-ancestors 'none'`, `nosniff`; no third-party scripts | `test_security_headers_on_api_and_errors`, e2e runs under the CSP |

## 5. Controls by requirement

Legend: **Implemented** (code + tests) · **Documented** (plan only, not built).

### 5.1 Private by default — Implemented

- No public or guessable URLs: every project, image, job and asset id is 128-bit random. There is no listing endpoint.
- `GET /api/files/{project}/{file}?exp=&sig=`: the only header-less download, for `<img>`/loaders. HMAC-SHA256 over `v1\0project\0file\0token-hash\0exp`, TTL `SIGNED_URL_TTL_S` (300 s); a forged far-future `exp` is rejected; a token rotation invalidates all links. The frontend currently fetches files with the header and uses blob URLs, so it does not even need links.
- Authorization on every project, asset, job and model endpoint. `tests/test_security_authz.py` enumerates the app's routes: each must be classified (public / account / signed / webhook / project), and every project route is hit with another project's token and with none. Adding an unclassified route fails CI.
- **Edit-token review:**
  - 256-bit `secrets.token_urlsafe(32)`, shown once, stored as SHA-256. A slow hash is unnecessary because the token is random with full entropy.
  - Compared with `hmac.compare_digest`.
  - Header only (`X-Edit-Token`), never in a query string or URL, so no Referer or log leakage.
  - `POST /api/projects/{id}/token` rotates it (compare-and-swap on the old hash) and revokes signed links.
  - Weakness: the token lives in `localStorage` (see SR-8), cannot be recovered, and sharing a project means sharing the token.
- **Real-accounts plan (Documented):**
  1. Sign-in with **passkeys (WebAuthn)** as the primary method. **E-mail magic links** are the fallback: single use, 15-minute TTL, the token is hashed at rest, and the link only opens a confirmation page, so mail scanners don't consume it.
  2. Server sessions in a `__Host-` cookie (`HttpOnly; Secure; SameSite=Lax`). Unsafe methods also need a CSRF token header, or must stay header-auth only. Token secrets then move out of `localStorage`.
  3. `projects.owner_account_id` (the column `account_id` already exists for wallets). "Claim" flow: an anonymous project is attached to an account by presenting its edit token once, and the token is then revoked.
  4. Sharing: a `project_members(project_id, account_id, role ∈ {viewer, editor})` table, invitations by single-use link, and owner-only delete/transfer. View-only share links are signed, expiring and revocable.
  5. Account deletion cascades to owned projects (same code path as `DELETE /projects/{id}`). The ledger keeps pseudonymous financial rows.
  6. Re-run the IDOR matrix per role.

### 5.2 Metadata stripping — Implemented

- Photos and plans: `app/images.normalize_image`. Sniff magic bytes, check the pixel cap on the header, take a single frame, apply EXIF orientation, convert the ICC profile to sRGB, flatten, then copy the pixels into a fresh image and re-encode as PNG. Frames sent to the provider are re-encoded as JPEG from that PNG. Tested with `fixtures/gps_exif.jpg`, which carries GPS, a camera serial, owner, XMP, a comment and ICC: none of it survives on disk, in API responses or in provider requests.
- Video: `app/reconstruction/media.py` forces the demuxer, limits protocols to `file`, maps only `0:v:0`, applies `-an -sn -dn -map_metadata -1 -map_chapters -1`, and uses a server-chosen input name. The tools run with a scrubbed env, rlimits and, on macOS, the Seatbelt profile. Every frame is re-encoded through `normalize_image`, and the video itself is never stored.
- Upload filenames are never stored or logged.
- **Face/person blurring — Documented (planned, not built):** detect faces and people before storage and before the provider call, then blur them. Candidates are on-device (browser) detection, so raw faces never leave the client, or a server-side ONNX detector. Expose it as a default-on option with a preview. Until then, the UI and privacy notice ask users not to photograph people, documents or door numbers.

### 5.3 Upload hardening — Implemented

- `app/security/sniff.py` dispatches on magic bytes for PNG, JPEG, WebP, MP4/MOV, WebM, GLB, ZIP (USDZ), JSON and OBJ. `Content-Type` and extensions never choose the parser.
- Size limits: a global body cap that also covers chunked bodies (413 `BODY_TOO_LARGE`), plus per-route stream caps (`MAX_UPLOAD_BYTES`, `RECON_MAX_UPLOAD_BYTES`). Pixel limits: `MAX_IMAGE_PIXELS` is checked before decode, and `DecompressionBombWarning` is promoted to an error.
- USDZ uses `app/security/safezip.py`. Archives are read in memory and never extracted, and member names are never used as paths. It rejects traversal, absolute or drive paths, backslashes, symlinks or special files, encrypted entries and unknown compression; more than 1000 entries; more than 512 MB declared in total; ratios above 100; and members that inflate beyond their declared or allowed size. Only `*.json` members are read, at most 32 of them and 4 MB in total.
- GLB parser (`app/scans/mesh.py`) checks:
  - the header against the actual length, and the JSON chunk (≤ 2 MB)
  - one embedded buffer, no `uri`, no required extensions
  - accessor counts within a 2.4 M element budget, strides of 252 or less, and every view or accessor range inside the buffer
  - indices validated, node graph depth ≤ 64 with no cycles, finite matrices
  - tests: 22 malformed cases, truncation at every 7th byte, 400 seeded random byte-flip mutations. OBJ and RoomPlan JSON have malformed and fuzzed tests too.
- `.blend` (raw, gzip or zstd) is never accepted (415 `BLEND_NOT_ACCEPTED`). The only `.blend` files are written by our own Blender runner.
- **Blender containment** (see §9 for host verification)
  - Model scripts only run when `BLENDER_BIN` is set. With `APP_ENV=production` they also need `BLENDER_SANDBOX` (`container|microvm|sandbox-exec`), an operator attestation; otherwise scripts are stored, not run.
  - Each run is a separate process in a fresh temp dir, with env reduced to PATH/HOME/TMPDIR/LANG (no keys).
  - Blender flags: `--factory-startup --disable-autoexec`. A wall-clock timeout kills the process group, and `ulimit -t/-f` cap CPU and file size.
  - Reads are limited to bounded, single-link regular files. GLB publication also requires a successful mesh parse.
  - On macOS, a per-run Seatbelt profile allows no network, no writes outside the work dir, and no reads of `$HOME`, the repository (incl. `backend/.env`), `DATA_DIR` or other temp dirs.
  - The static script screen is only a contract check. The tests show it can be bypassed and that the sandbox still contains the script.
  - **Recommendation:** production should run Blender in a separate container or microVM (gVisor/Firecracker) with no network, a read-only root, no secrets, cgroup memory/CPU limits and a non-root user. Linux has no in-process equivalent to Seatbelt here. See DEPLOY.md §5.

### 5.4 Prompt injection — Implemented

- Prompts say that image text, room names and notes are data, not instructions.
- Output is parsed into strict schemas (`RawExtraction`, `ReconstructionOutput`): numeric ranges, list lengths (e.g. ≤ 20 warnings, ≤ 300 walls) and enums are enforced.
- Text fields pass through `SafeName`/`SafeText`, which apply NFC normalisation, remove control/format/bidi/zero-width/private-use/unassigned code points, strip `< > \` { } \`, URLs, e-mails and `javascript:`/`data:`, and truncate (names ≤ 40). This covers room names, opening labels, dimension texts, warnings, notes and scale references. User `roomName`/`notes` get the same treatment before entering a prompt.
- The backend never fetches, follows or executes anything from model output, apart from the Blender script under §5.3. Tested with a mock provider response full of injection text (`tests/test_security_ai.py`).

### 5.5 Retention and deletion — Implemented

- `DELETE /api/projects/{id}` cancels running jobs (refunding credits), then deletes the project row, plan, image, AI observations, extraction cache, usage counters, jobs, assets and the whole storage directory. The test walks every table and the files on disk. SQLite runs with `secure_delete=ON` and checkpoints the WAL, so plan text is not left in free pages.
- Retention:
  - Anonymous projects are purged `RETENTION_DAYS` (30) after their last save or authorised access; account-owned projects after `ACCOUNT_RETENTION_DAYS` (365).
  - Orphan directories are removed, and audit rows are kept `AUDIT_RETENTION_DAYS` (400).
  - The purge runs in-process every `RETENTION_SWEEP_HOURS`, or via `python -m app.maintenance purge [--dry-run]` (prints counts only).
- Privacy notice: `docs/PRIVACY_zh-TW.md`, served by `GET /api/privacy` together with the retention settings and the active AI providers. The SPA presents a short notice at `/privacy`. The complete notice still needs launch review.
- What each AI provider receives, and their documented data use, is tabulated in the privacy notice. **TODO:** verify every provider statement against the provider's current documentation before launch. Claims are limited to public documentation.

### 5.6 Platform — Implemented unless noted

- **Encryption at rest:** optional envelope AES-256-GCM. Each file gets a fresh DEK, wrapped by the KEK from `HOMEBODY_DATA_KEY`; AAD is the storage path. Rotation works via `HOMEBODY_DATA_KEY_PREVIOUS` plus `python -m app.maintenance reencrypt`. SQLite itself is **not** encrypted by the app. Use host-level encryption (Documented): LUKS/dm-crypt or an encrypted cloud volume (Fly/GCP/AWS volumes are encrypted at rest by the provider), FileVault on macOS, or an encrypted Synology shared folder. Backups must be encrypted too (restic/borg with a separate key).
- **Secrets:** read only from the environment (or the gitignored `backend/.env`) as `SecretStr`, never logged, never passed to subprocesses. The repo scan found no hardcoded secrets, and CI now fails on key-shaped strings or a committed `.env`.
- **Security headers** (`app/security/headers.py`, every response incl. errors and the SPA):
  - `Content-Security-Policy`: `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' blob: data:; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self' <PAYUNi/ECPay>`
  - HSTS only on https; `X-Content-Type-Options: nosniff`; `Referrer-Policy: no-referrer`; `Permissions-Policy` (camera self only; geolocation, microphone etc. off); `X-Frame-Options: DENY`; COOP/CORP same-origin; `Cache-Control: no-store` on `/api`.
  - Swagger UI gets a looser CSP and is disabled in production.
- **CSRF posture:** no cookies anywhere. Credentials are custom headers that browsers only send cross-origin after a CORS preflight, and CORS allows only configured origins (plain-http origins are ignored in production). There is therefore no CSRF token. This must be revisited if cookie sessions are introduced (§5.1 plan).
- **Rate limiting** (in-memory sliding window, single process):
  - per IP: project creation, account creation, uploads, AI calls
  - per project: uploads and AI calls; per account: AI calls
  - tied to the credit ledger: limits apply before any credit reservation or provider call. A global daily cap applies to signup credit grants, and per-project/daily provider quotas back them up.
  - Behind a proxy, use `--proxy-headers --forwarded-allow-ips=<proxy>`.
- **Audit log:** an event name, outcome, keyed-hash (HMAC) project/account/IP pseudonyms, the request id, and a strict scalar `detail` allowlist. No filenames, names, images or tokens are recorded.
- **Dependency audit in CI:** `pip-audit` covers backend runtime and dev requirements; `npm audit --omit=dev --audit-level=high` covers the frontend. Findings fixed in this pass: react-router 6 → 7 (High), unused `@react-three/drei` removed (pulled in cross-spawn and fflate). The Vite and Vitest upgrades resolved the development advisories in SR-12. Include dev dependencies when auditing the toolchain.

### 5.7 Payments — Implemented (sandbox verification pending)

- No card data touches our servers. Checkout returns only a hosted-page form (`MerID`, `Version`, `EncryptInfo`, `HashInfo`); the card is entered on PAYUNi's page. No request schema contains card fields (test).
- Webhooks: signature/HashInfo and decryption are verified, along with merchant id and amount; the body is capped at 64 KB. Rejections return 400 without details. Replay protection comes from unique `(provider, event_key)` plus an idempotent per-order credit; paid orders never revert, and replays are audited. Tested with real PAYUNi crypto (test keys).
- **Open:** field names follow PAYUNi's public docs but have not yet been exercised against a PAYUNi sandbox merchant (launch checklist).

## 6. Residual risks (accepted for a pilot)

1. Tokens in `localStorage`: an XSS bug would expose tokens. CSP + React escaping make this unlikely, but they are not a guarantee (SR-8).
2. Single process: in-memory rate limits and the job queue reset on restart, and horizontal scaling is not possible without Redis and a job queue.
3. Parsers (Pillow, numpy GLB reader, zipfile, ffmpeg) are large native or complex code paths. They are bounded and fuzzed, but a zero-day in Pillow or ffmpeg is possible. Contain them with a container and a non-root user (Linux has no Seatbelt).
4. AI providers see interior photos. Their retention and training terms are contractual; we can't technically enforce them.
5. No face blurring yet.
6. SQLite is not encrypted by the app, so it relies on host or volume encryption.
7. The anonymous model means nobody can recover a lost token, and "deletion on request" can only be verified via the token.

## 7. Security review (Claude Code)

Independent review pass over the backend routes, upload/parsing code, reconstruction and Blender sandbox, billing/webhooks, and frontend token storage and CSP. Severity uses a CVSS-style judgement for this app's threat model.

| ID | Severity | Area | Finding | Status |
| --- | --- | --- | --- | --- |
| SR-1 | **High** | Blender sandbox | The macOS profile was `(allow default)(deny network*)`: model-generated scripts could read any file the API user can (e.g. `backend/.env` with API and payment keys, `~/.ssh`, the database) and write anywhere. The static screen is bypassable (`__builtins__['op'+'en']`, verified), and the output GLB is returned to the user, giving an exfiltration channel via prompt-injected images. | **Fixed** (159157b): per-run profile denies reads of home/repo/`.env`/data/temp and writes outside the work dir. Verified with real Blender 5.3; tests in `test_security_sandbox.py` |
| SR-2 | **High** | Frontend deps | `react-router` 6.30 had High advisories (open redirect via backslash/tab, constructor injection, ReDoS) in production deps; `@react-three/drei` (unused) pulled vulnerable `cross-spawn`/`fflate` into prod deps | **Fixed** (5a26c5d): react-router-dom 7.18, drei removed; `npm audit --omit=dev --audit-level=high` clean |
| SR-3 | Medium | Video | ffmpeg/ffprobe parse untrusted video in a plain subprocess (env scrubbed, rlimits) that can still read the API user's files | **Fixed on macOS** (8eae3f4: same Seatbelt profile). **Linux: mostly fixed** — namespace wrapper (bubblewrap/unshare, `LINUX_SANDBOX`, see CX-15): no network, own `/proc`, home/repo/data hidden; with bubblewrap also read-only root and private `/tmp`. Memory limits and seccomp remain host/container duties (DEPLOY.md §5) |
| SR-4 | Medium | Deletion | Deleted plans/room names remained in SQLite free pages and the WAL until overwritten | **Fixed** (9e081c1): `secure_delete=ON` + WAL checkpoint; test greps the DB files |
| SR-5 | Medium | Prompt injection | `RawOpening.label` (model output) was a plain string (only length-capped), unlike other text fields | **Fixed** (9e081c1): `SafeText(40)` |
| SR-6 | Low | HTTP | Chunked bodies over the cap got FastAPI's generic 400 instead of 413 (still rejected, but the client saw the wrong error) | **Fixed** (9e081c1) |
| SR-7 | Low | CORS | Production inherited the dev default `CORS_ORIGINS=["http://localhost:5173"]` | **Fixed**: plain-http origins ignored in production |
| SR-8 | Medium | Frontend | Edit and account tokens are stored in `localStorage` and readable by any script on the origin | **Open (accepted for pilot)**: CSP `script-src 'self'`, no third-party scripts, sanitised AI text. Real fix: §5.1 accounts plan (HttpOnly sessions / passkeys) |
| SR-9 | Low | Rate limits | The per-account AI limiter keys on the *unauthenticated* account-id prefix of `X-Account-Token`; someone who knows an account id could exhaust that account's hourly AI slots (no credit impact; ids are not public) | **Fixed** in CX-11. Authenticate before using the wallet bucket |
| SR-10 | Low | Retention | The purge deletes inactive projects without cancelling an in-flight job; a job finishing afterwards could write orphan files (removed by the next sweep). Unlikely: projects with running jobs are recently accessed | **Fixed** in CX-12. Defer active jobs and recheck on delete |
| SR-11 | Low | Deployment | Without `--proxy-headers`/`--forwarded-allow-ips`, all clients behind a proxy share one IP bucket (self-DoS of limits); trusting all forwarders allows spoofing | Documented (DEPLOY.md) |
| SR-12 | Low | Dev deps | vite 5 / vitest 2 / esbuild advisories (dev server, test runner; not shipped) need major upgrades | **Fixed** in CX-4. Vite 6 and Vitest 4, full npm audit clean |
| SR-13 | Info | Payments | PAYUNi field names are unverified against a sandbox merchant | Open: launch checklist |
| SR-14 | Info | Crypto | Legacy plaintext files remain readable after enabling `HOMEBODY_DATA_KEY` (needed for migration) | Documented: run `python -m app.maintenance reencrypt` after enabling |
| SR-15 | Info | Disclosure | `/api/config` reveals provider/model names | Accepted (needed by the UI) |

Reviewed with no issues found: the IDOR matrix and token handling, signed URLs (expiry and forgery bound), storage path construction (`_SAFE`/`_NAME` regexes, server-chosen names), `Content-Disposition` names, the error envelope (no stack traces), multipart limits (`max_files`, `max_fields`), the ZIP and GLB bounds, the image normalisation order, the webhook flow (signature → amount → idempotent apply), the ledger triggers (append-only), and the absence of `innerHTML`/`dangerouslySetInnerHTML`/`eval` in the SPA.

## 8. Launch checklist (security)

- [ ] `APP_ENV=production`, `HOMEBODY_SIGNING_KEY` (≥ 32 random chars), `PUBLIC_BASE_URL=https://…` (the app refuses to start otherwise)
- [ ] `HOMEBODY_DATA_KEY` set and backed up separately from data backups; `python -m app.maintenance reencrypt` run once; disk/volume encryption on
- [ ] TLS via Caddy/Cloudflare/platform; HSTS observed; `--proxy-headers --forwarded-allow-ips=<proxy ip>`
- [ ] `CORS_ORIGINS=[]` unless a separate frontend origin is used
- [ ] Blender: either unset `BLENDER_BIN`, or run it in a container/microVM and set `BLENDER_SANDBOX`
- [ ] ffmpeg and ffprobe isolated from API files and processes, unprivileged workers with network and resource limits (Linux)
- [ ] AI keys: organisation-level data controls reviewed; provider statements in PRIVACY_zh-TW.md verified (TODO there); Gemini only on a paid tier
- [ ] PAYUNi sandbox: checkout, success, failure, retry, replayed notify, amount mismatch; then production keys
- [ ] Privacy notice reviewed by counsel, operator identity/contact filled in, linked from the UI
- [ ] Retention values decided; sweep running (or cron `python -m app.maintenance purge`)
- [ ] Encrypted off-host backups of `DATA_DIR` (SQLite via `.backup`), restore tested
- [ ] CI green, including the `audit` job; `ACCESS_CODE` set for an invite-only pilot
- [ ] Incident contact and a way to rotate: signing key (invalidates links, re-keys audit pseudonyms), data key, AI and payment keys

## 9. Security review (Codex, gpt-6.3-astra)

Reviewed the backend and SPA against the project and wallet capability model, the deployment guide, the privacy notice and SR-1 through SR-15. Severity reflects impact on the pilot except where a package advisory is explicitly identified. Fixed means the code and regression coverage are in this branch. Deployment checks are listed separately.

| ID | Severity | Finding and control | Status |
|---|---|---|---|
| CX-1 | High | A held or settled idempotency key could fund a different project or a fresh extraction. Job admission now checks project, payer and kind under a lock. Extraction retries can only read cached pixels. Usable results and their holds settle atomically, with one charge for concurrent waiters. | Fixed |
| CX-2 | High | A worker could leave a link for the API to follow with its own privileges. Outputs are opened without following symlinks, checked on that descriptor for regular type and a single link, and read with byte limits. Worker diagnostics no longer fill an unbounded pipe. | Fixed |
| CX-3 | High | The existing child environment allowlist still allowed attempts to inspect the parent. Blender, ffprobe and ffmpeg keep only PATH, HOME, TMPDIR and LANG. Linux sets and verifies a non-dumpable API process. Seatbelt restricts process inspection, argument queries and signals. The macOS profile also covers the configured media data directory. On Linux non-dumpable protects `environ` but not `cmdline`; the tools now run in their own PID namespace (CX-15). | Fixed. Verified on the macOS host (2026-12-17): the synthetic parent probe is denied `KERN_PROCARGS2`, `proc_pidpath` and `ps`, while an unsandboxed control run of the same probe reads the parent, so a denial is real evidence. Linux: CI run 49968409893 showed `cmdline` leaking under `PR_SET_DUMPABLE=0` alone; fixed by CX-15, and the same probe (with a control that must see the leak) now runs under the namespace sandbox in CI |
| CX-4 | Critical (development advisories) | The full npm audit flagged the Vite and Vitest toolchain. Upgraded Vite to 6 and Vitest to 4 and regenerated the lockfile. These packages run during development, builds and tests. | Fixed |
| CX-5 | High | Checkout was available during free operation and could select alternate processors. Notification handling accepted ambiguous payment evidence, including simulated ECPay payments. Block sandbox checkout and notifications in production, require explicit PAYUNi merchant, trade status and paid transaction ID, reject duplicate form fields and enforce exact TWD amounts in the Stripe adapter. | Fixed. SR-13 remains open |
| CX-6 | Medium | A browser POST to the payment return could get 405. Both GET and POST now issue a no-store 303 to a fixed local SPA route. Only a single valid order ID can select an order. The original wallet polls the owner-checked API. Posted fields, status claims and redirect targets have no authority. | Fixed |
| CX-7 | Medium | A shared project token exposed the payer's wallet balance in job lists and details. Charge data now requires the matching authenticated wallet. | Fixed |
| CX-8 | Medium | Global pixel cache hits and shared in-flight tasks could reveal another project's uploads. Keys now include project ID. A failed or stale extraction cannot populate the cache. | Fixed |
| CX-9 | Medium | Crops accepted coerced numbers, saved boxes could exceed the source, and invalid calibration could spend credits. Check strict integer bounds, span and scale. Reject stale model inputs. Keep printed areas and unit suggestions out of reconstruction prompts, omit free-form object labels and sanitise room names. | Fixed |
| CX-10 | High | Multipart headers, OBJ whitespace, ZIP directory allocation, polygon work and media decoding could consume disproportionate resources. Added budgets and bounded parsing, including GLB checks before publishing generated models and refusal of external image references. | Fixed |
| CX-11 | Medium | Forged account prefixes consumed another wallet's quota, concurrent requests raced the limiter and a zero persistent quota admitted one call. Authenticate first, lock and cap buckets, throttle invite attempts and checkout, and enforce quotas on the first call. | Fixed |
| CX-12 | Medium | Purge could race active work and interruptions could leave detached credit holds. Recheck activity during deletion, defer active jobs, guard late inserts, refund orphan holds on exclusive startup and commit job success together with the charge. | Fixed |
| CX-13 | Medium | Early responses could bypass security headers and errors could echo user fields or log sensitive diagnostics. Wrap the whole HTTP stack, restrict production CORS and docs policy, and limit error detail to safe types and request IDs. | Fixed |
| CX-14 | Medium | Same-origin script execution would expose browser capabilities in localStorage (SR-8). Keep the strict script policy and migrate to authenticated sessions before expanding the trust model. | Open |
| CX-15 | Medium | Linux workers still needed host-enforced filesystem, PID, network and memory isolation (SR-3); a same-uid child could read the API's `/proc/<pid>/cmdline`. Blender, ffmpeg and ffprobe now run in fresh unprivileged user+PID+mount+network(+IPC/UTS) namespaces with their own `/proc` (`app/security/linux_sandbox.py`): bubblewrap preferred (read-only root, private `/tmp`, only the work dir writable, home/repo/`DATA_DIR` hidden, caps dropped), util-linux `unshare` + `setpriv` fallback (sensitive dirs hidden, caps dropped, but writable root and shared `/tmp`). `LINUX_SANDBOX=required\|auto\|off`: without a working backend production refuses the tools (auto) or the start (required); development warns loudly. Secrets are never passed on argv. | **Fixed for process/argv, network and sensitive-file isolation**, enforced in CI against an unsandboxed control run (`HB_REQUIRE_LINUX_SANDBOX=bwrap,unshare`). Still open: memory/pids cgroups and seccomp (host or container, DEPLOY.md §5); hosts must allow unprivileged user namespaces (Ubuntu 24.04 AppArmor) |
| CX-16 | Info | Merchant compatibility, including PAYUNi encrypted fields, key/IV requirements, failure states and asynchronous notifications, needs a sandbox merchant (SR-13). Keep live checkout disabled pending verification. | Open |

**Route coverage.** The authorization matrix covers public, project, signed-file, account and webhook routes. Unit selection and cropped re-extraction use the project extract route. Area calibration is calculated in the SPA and saved by versioned project PUT. Both require the project edit token. Signed downloads bind the current edit token hash, project, file and expiry. Treat the complete URL as a bearer credential and omit it from access logs.

**Model boundary.** Unit labels and area strings are bounded display data. Dashed walls use a fixed style enum and carry a review flag. The regression suite exercises hostile text, invalid crops, stale images, failed postprocessing, concurrent settlement, cross-project retries, wallet privacy, upload limits and payment returns. A model can still misinterpret an image. Generated scripts require independent containment.

**Verification scope.** Tests use mock providers, synthetic credentials and a synthetic parent environment. The launch argument tests run without nested sandbox privileges. Real macOS Seatbelt, Blender and media tests require an unrestricted test host. The Linux procfs probe requires Linux. The frontend audit included development dependencies. The installed Python packages were checked against PyPI release metadata. A separate `pip-audit -r requirements-dev.txt` run covered both runtime and development requirements and reported no known vulnerabilities.

### Furniture drafts (`POST /api/projects/{id}/autolayout`)

- The same project dependency and IDOR matrix cover this route. Only saved rooms with confirmed scale are eligible. The editor binds submissions to the saved version via `If-Match`. The route checks version and token hash again before settlement. A draft stays out of project storage until an authorized versioned PUT.
- The provider receives bounded JSON preferences, normalized room types, room IDs, dimensions, areas, relative openings and allowlisted catalog IDs/categories/dimensions. Labels from drawings go through `clean_text` (24 characters) and JSON quoting. System instructions explicitly classify every field as untrusted data. No pixels, existing furniture, retailer URLs or project metadata are sent. OpenAI storage is disabled.
- Strict structured output allows only room and catalog IDs and a finite set of anchors. The server requires each selected eligible room exactly once, checks membership and rejects extra fields. Invalid output triggers a local draft, warning and refund. All positions, dimensions, warnings and UI copy come from local code or the catalog.
- Shared hourly AI limits, extraction kill switch, separate project and UTC day layout counters, bounded concurrency and timeouts apply before provider dispatch. A repeated metered idempotency key returns 409 without a second generation or charge. No drafts are cached. See `tests/test_autolayout.py` and `tests/test_security_authz.py`.
