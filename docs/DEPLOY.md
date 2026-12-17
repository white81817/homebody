# homebody deployment readiness

Status as of 2026-12-17 (branch `upgrade/ai-floorplan-mvp`). **Nothing has been deployed.** This
document says how the app is built today, where it can run, what has to change before each stage,
and what to check before launch. Security controls and their tests are in [SECURITY.md](SECURITY.md).
That document links here for containers (§5) and proxy headers (§9). Prices, costs and region
lists are **estimates** made in December 2026. Check them against the provider's pricing page
before you commit to anything.

Contents: [1 Architecture](#1-architecture-as-built) · [2 Hosting](#2-hosting-options-for-taiwan-users) ·
[3 Postgres](#3-postgres-when-and-how-to-leave-sqlite) · [4 Env vars and secrets](#4-environment-variables-and-secrets) ·
[5 Blender/ffmpeg workers and containers](#5-blender-and-ffmpeg-workers-sandboxing-and-containers) ·
[6 Payments](#6-payments) · [7 Email](#7-email) · [8 Backups](#8-backups-restore-and-retention) ·
[9 HTTPS, headers, observability, AI cost](#9-https-proxy-headers-security-headers-observability-ai-cost-guardrails) ·
[10 Launch checklist](#10-launch-checklist)

---

## 1. Architecture as built

```
 Browser (zh-TW SPA, tokens in localStorage, no cookies)
   │ HTTPS (TLS ends at Caddy / Cloudflare / the platform proxy)
   ▼
 uvicorn app.asgi:app   ── ONE process, ONE worker ─────────────────────────────────────────┐
   ├── FastAPI /api/*            routes, auth (X-Edit-Token / X-Account-Token / X-Access-Code)│
   ├── SPAStaticFiles  /         frontend/dist (FRONTEND_DIST), index.html fallback for GET  │
   ├── in-memory state           rate limiters, extraction semaphore, job semaphore          │
   ├── JobRunner (asyncio tasks) photo/video → 3D, plan → 3D model; inputs only in memory    │
   ├── retention loop            every RETENTION_SWEEP_HOURS (asyncio task)                  │
   ├── subprocesses              ffmpeg/ffprobe (video), Blender (BLENDER_BIN)               │
   └── outbound HTTPS            Anthropic / OpenAI / Gemini APIs                            │
 DATA_DIR (default backend/data, mode 0700) ◄──────────────────────────────────────────────┘
   ├── homebody.sqlite3 (+ -wal, -shm)   stdlib sqlite3, WAL, secure_delete=ON
   └── images/<project>/<file>           normalised PNGs, GLB/.blend/scripts/geometry JSON
                                          (AES-256-GCM envelope when HOMEBODY_DATA_KEY is set)
```

What happens at startup (`app/main.py`):

1. `Settings()` loads values from the environment and `backend/.env`. Real environment variables
   win over `.env`, and names are case-insensitive. With `APP_ENV=production` the app **refuses to
   start** without a ≥ 32-character `HOMEBODY_SIGNING_KEY` and an `https://` `PUBLIC_BASE_URL`, or
   when `MOCK_FALLBACK_SAMPLE=true`.
2. `Database(DATA_DIR/homebody.sqlite3)` creates the schema (`CREATE TABLE IF NOT EXISTS`) and runs
   the additive column migrations in `db.MIGRATIONS`. There is no migration tool.
3. The furniture catalog is seeded from `backend/fixtures/catalog.json`.
4. In the lifespan, the vision and reconstruction providers are chosen. `JobRunner.recover_interrupted()`
   then marks every job left `queued`/`running` as `INTERRUPTED` and refunds its credits. Finally
   the retention sweeper starts.

A deployment artifact therefore needs `backend/app`, `backend/fixtures`, a built `frontend/dist`
(or `FRONTEND_DIST`), and `docs/PRIVACY_zh-TW.md` (or `PRIVACY_NOTICE_FILE`). Without the privacy
file, `GET /api/privacy` returns an empty notice. The app runs on Python 3.12. **The repo has no
Dockerfile or service unit yet.** The sketches below are proposals.

### The single-process constraint

Run exactly **one** uvicorn process with **one** worker (`--workers 1`, which is the default):
no gunicorn `-w N`, no second replica, no autoscaling. Several things depend on this:

- Rate limits (`security/ratelimit.py`) and the concurrency semaphores for extraction
  (`MAX_CONCURRENT_EXTRACTIONS`) and jobs (`MAX_CONCURRENT_RECONSTRUCTIONS`) live in memory. A
  second process would double every limit, and a restart resets them.
- Job inputs (photos, frames, plans) exist only in the memory of the process that accepted them.
  On startup, every job that is still active in the DB is failed as interrupted. A second process
  starting up would kill the first one's running jobs.
- SQLite has a single writer. `BEGIN IMMEDIATE` transactions serialise writes on one host's disk,
  and the DB file can't be shared over NFS/SMB.

Consequences for operations: **every deploy or restart interrupts running 3D jobs** (they are
refunded and the user resubmits), and there are no zero-downtime deploys. Deploy at quiet hours.
Scaling out needs the work in §3 (Postgres, job table with leases, shared rate limits, object
storage) and §5 (worker split).

Real per-call timings (from [ASTRA_TEST.md](ASTRA_TEST.md), `gpt-6.3-astra`): extraction runs 13–31 s
**synchronously inside the HTTP request**. Reconstruction jobs take 56–86 s and plan → 3D jobs
90–115 s; both are async (202 + polling). Proxies must allow at least
`QUEUE_WAIT_S + EXTRACTION_TIMEOUT_S` (10 + 90 = 100 s by default) per request.

## 2. Hosting options for Taiwan users

Latency from Taiwan, roughly: GCP `asia-east1` (Changhua, Taiwan) < 10 ms; Tokyo 30–50 ms; Singapore
50–70 ms. Any of these is fine for this app, because AI calls take tens of seconds and go to US
providers anyway. 個資法 does not generally require data to stay in Taiwan, but the privacy notice
must name the server location (its 〔上線前填入〕 placeholder in §四).

**All monthly costs below are ESTIMATES (USD, December 2026, before tax). They cover infrastructure
only; AI spend is extra (see §9).**

| Option | What it looks like | Est. monthly infra | Pros | Cons / work needed |
| --- | --- | --- | --- | --- |
| **A. Owner's Mac Studio + Cloudflare Tunnel** | uvicorn on 127.0.0.1 under a dedicated macOS user, `cloudflared` tunnel to a domain, `ACCESS_CODE` (optionally Cloudflare Access in front) | ≈ US$0–5: tunnel free, domain ≈ US$1/mo amortised, electricity | Blender + Seatbelt sandbox already verified on macOS (SR-1, SR-3 fixed there); no inbound ports; home IP hidden; FileVault already gives disk encryption | Uptime depends on home power/ISP and macOS updates; disable sleep; Cloudflare terminates TLS (they see traffic, so name them in the privacy notice as a processor); Cloudflare Free/Pro **caps request bodies at 100 MB** (§9) and times out origins after 100 s; not suitable for a public launch |
| **A′. Synology NAS + Cloudflare Tunnel** | API in Container Manager (Docker) with `DATA_DIR` on an encrypted shared folder; `cloudflared` as a container | ≈ US$0–5 | Always on, RAID, Hyper Backup / snapshots built in | No Seatbelt, so ffmpeg runs unsandboxed (SR-3) unless containerised as in §5; Blender is slow on NAS CPUs and official Linux builds target x86-64, so leave `BLENDER_BIN` unset (scripts stored only); ARM models are a poor fit; DSM's Docker daemon runs as root |
| **B. Single Linux VM + volume + Caddy** | Vultr or Linode (Akamai) **Tokyo**, Hetzner (**no Tokyo**; nearest is Singapore), or a **GCP `asia-east1` VM**; Caddy for TLS; systemd or Docker Compose; Blender/ffmpeg jailed per §5 | 2 vCPU/4 GB: Vultr/Linode ≈ US$20–24, Hetzner SG ≈ US$8–15, GCP e2-medium ≈ US$28–32. 4 vCPU/8 GB (comfortable with Blender): ≈ US$40–60 (GCP e2-standard-2 + disk ≈ US$55–65). Add ≈ US$5 for 50 GB block storage and ≈ US$1–3 for backup object storage | Full control of the Linux sandbox (bubblewrap/nsjail/gVisor); keeps the single-process design; predictable cost; GCP `asia-east1` keeps data in Taiwan | You patch the OS; a single VM means single-host availability (use snapshots + off-host backups); the §5 jail has to be built |
| **C. Fly.io / Render / Railway with a volume** | Container with a persistent volume; one machine, autoscaling off. Fly `nrt` (Tokyo); Render and Railway have Singapore | Fly shared-cpu-2x 4 GB ≈ US$20–30 incl. volume and IPv4; Render Standard (2 GB) ≈ US$25 + disk, 4 GB plans ≈ US$85; Railway usage-based ≈ US$20–40 always-on | Git-push deploys, managed TLS, secret stores | A volume binds the app to one machine (deploy = downtime + interrupted jobs). These platforms don't allow nested sandboxes (no bwrap/gVisor in the app container), so leave `BLENDER_BIN` unset or run Blender elsewhere; `--forwarded-allow-ips` has to trust the platform proxy (§9); the 4 GB+ RAM that Blender needs is costly on Render |
| **D. GCP Cloud Run + Cloud SQL + Cloud Storage** (`asia-east1`) | Stateless API on Cloud Run, Postgres on Cloud SQL, files in GCS, a worker service or Cloud Run Jobs for Blender (gVisor-sandboxed by default) | ≈ US$60–150: Cloud SQL smallest shared-core ≈ US$10–30 (HA doubles it), Cloud Run with min-instances 1 ≈ US$30–60, GCS/egress/Secret Manager a few dollars | Horizontal scaling, managed backups/PITR, data in Taiwan, good isolation for Blender | **Not possible with today's code.** Needs all of §3 (Postgres, job table with leases, shared rate limits), an S3/GCS `Storage` implementation, and the §5 worker split. Weeks of work |

**Recommendation**

- **Pilot (invite-only, ≤ a few dozen users): option A.** Run the Mac Studio behind Cloudflare
  Tunnel with `APP_ENV=production`, `ACCESS_CODE`, `BILLING_ENABLED=false` and low daily AI caps
  (§9). It's the only host where the Blender sandbox is already verified. Keep `backend/.env` (mode
  0600) as the secret store there (§4, §5).
- **Public launch: option B.** Use one Linux VM: GCP `asia-east1` if "data stored in Taiwan" matters
  for trust or the privacy notice, otherwise Vultr/Linode Tokyo for cost, with 4 vCPU / 8 GB. Add
  Caddy, the §5 jail for Blender/ffmpeg, and off-host encrypted backups (§8). This keeps the
  single-process design that the code and tests assume.
- **Move to D (or a multi-VM setup with managed Postgres) only** when one VM can't keep up, or when
  you need HA or zero-downtime deploys. Do §3 first.

## 3. Postgres: when and how to leave SQLite

**When.** Stay on SQLite for the pilot and an early public launch on one VM. Move when any of these
becomes true:
- you need more than one API or worker process, or a second host (HA, zero-downtime deploys, Cloud Run);
- write contention appears (every `BEGIN IMMEDIATE` serialises writers: ledger, usage counters,
  image attach, delete);
- you want managed point-in-time recovery and read replicas;
- the DB grows past what you're comfortable backing up as one file (tens of GB).

**What the code actually is.** The DB layer is **stdlib `sqlite3` with raw SQL**, with no ORM.
(MVP_PLAN.md §1 mentions SQLAlchemy; that isn't what was built.) The SQLite-specific code is in
three files:

| File | SQLite-specific usage |
| --- | --- |
| `backend/app/db.py` | `Database` class (~35 methods); `SCHEMA` via `executescript`; `MIGRATIONS` via `PRAGMA table_info`; `PRAGMA journal_mode=WAL / foreign_keys / busy_timeout / secure_delete / wal_checkpoint(TRUNCATE)`; `BEGIN IMMEDIATE` (×3); `INSERT OR REPLACE` (extraction cache); `INTEGER PRIMARY KEY AUTOINCREMENT` (ledger, audit log); scalar `MAX(updated_at, COALESCE(...))` (retention); `?` placeholders; `sqlite3.Row`; `sqlite3.IntegrityError` for idempotent job insert |
| `backend/app/billing/ledger.py` | `CreditStore` takes `sqlite3.Connection`; `BEGIN IMMEDIATE` (×4) around balance read + append (credit, reserve, refund, apply_payment); `IntegrityError` for webhook replay |
| `backend/app/catalog.py` | `BEGIN IMMEDIATE` upsert with `ON CONFLICT … DO UPDATE SET … = excluded.…`; `IntegrityError` |

Timestamps are ISO-8601 `TEXT` and compared as strings. JSON is stored as `TEXT`.

**Concrete work list**

1. **Driver and abstraction.** psycopg 3 (sync API, which fits the current threadpool-based calls)
   with `psycopg_pool`. Alternatively, port to SQLAlchemy Core so SQLite stays available for dev and
   tests. Either way: `?` → `%s`/bound params; `sqlite3.Row` → `dict_row`;
   `sqlite3.IntegrityError` → `psycopg.errors.UniqueViolation`, wrapped in a DB-neutral exception.
2. **Migrations.** Introduce **Alembic** (or an equivalent versioned-SQL runner) and replace
   `SCHEMA`/`MIGRATIONS`. `AUTOINCREMENT` → `bigint GENERATED ALWAYS AS IDENTITY`. Keep `TEXT`
   timestamps at first to limit the diff, then move to `timestamptz`; `jsonb` is optional. Use
   separate DB roles: a migration owner, and an app role without DDL rights.
3. **Transactions and locking.** `BEGIN IMMEDIATE` serialised everything; Postgres doesn't. The
   ledger reads the last `balance_after` and appends, so two concurrent reserves on one account
   could both pass. Lock the account row (`SELECT … FROM accounts WHERE id = %s FOR UPDATE`) inside
   each ledger transaction, or use `SERIALIZABLE` with retry. `reserve_usage` becomes
   `INSERT … ON CONFLICT (scope, key) DO UPDATE SET count = usage_counters.count + 1 WHERE
   usage_counters.count < %s RETURNING count` per counter in one transaction, rolling back if any
   returns no row. `INSERT OR REPLACE` → `INSERT … ON CONFLICT (key) DO UPDATE`. `MAX(a, b)` →
   `GREATEST(a, b)`.
4. **Append-only ledger.** Replace the SQLite triggers with a PL/pgSQL `BEFORE UPDATE OR DELETE`
   row trigger and a `BEFORE TRUNCATE` statement trigger (row triggers don't fire on TRUNCATE) that
   `RAISE EXCEPTION`. Also `REVOKE UPDATE, DELETE, TRUNCATE ON credit_ledger FROM <app role>`. Keep
   the `CreditStore.audit()` balance check as a migration verification step.
5. **`secure_delete` has no equivalent.** Deleted rows stay as dead tuples until VACUUM reuses the
   space (it isn't zeroed), and WAL archives/PITR keep them for the whole backup window. The
   practical replacement is **crypto-shredding**: encrypt the sensitive columns (`projects.plan_json`,
   `raw_json`, `name`, `extraction_cache.raw_json`, `jobs.input_json/result_json`) with a per-project
   DEK wrapped by `HOMEBODY_DATA_KEY`, reusing `security/crypto.EnvelopeCipher`, and delete the
   wrapped DEK on project deletion. State the backup retention window in the privacy notice either
   way.
6. **Connection pooling.** Use `psycopg_pool` in each process (e.g. min 1, max 10). Behind PgBouncer,
   Neon's pooler or Supabase Supavisor, use transaction mode and avoid session state and server-side
   prepared statements. On Cloud SQL, use the Cloud SQL connector or Auth Proxy (no public IP).
7. **Job queue in the DB** (needed for any worker split, §5):
   - Persist job inputs (frames, plan JSON) to storage, encrypted, with a reference in the job row.
     Today they live only in memory.
   - Workers claim with `SELECT id FROM jobs WHERE status = 'queued' ORDER BY created_at FOR UPDATE
     SKIP LOCKED LIMIT 1`, then set `running`, `worker_id` and `lease_until`, and heartbeat.
   - A reaper re-queues or fails jobs with expired leases. This replaces `recover_interrupted()`,
     which would otherwise fail other workers' live jobs.
   - Enforce the global concurrency cap with a count of running jobs or an advisory lock.
   - Turn cancellation (`JobRunner.cancel_project`) into a `cancel_requested` flag that workers poll.
   - Optionally add `LISTEN/NOTIFY` to wake workers.
8. **Shared limits.** The in-memory rate limiters and semaphores have to move to Redis or a Postgres
   table once there is more than one process.
9. **Storage.** For more than one host, add an S3/GCS implementation of `storage.LocalStorage`.
   Envelope encryption with path-bound AAD carries over unchanged.
10. **Tests and data migration.** Run the pytest suite against a Postgres service container in CI.
    Write a one-off copy script that preserves ledger `seq`/`balance_after` and the payment
    idempotency keys, then verify every account with `CreditStore.audit()`.

**Managed options** (keep the DB in the same region as the app):

| Service | Regions near Taiwan | Notes |
| --- | --- | --- |
| **Cloud SQL for PostgreSQL** | `asia-east1` (Taiwan), `asia-northeast1` (Tokyo) | Best with option D or a GCP VM; PITR; private IP + connector; HA doubles cost |
| **Neon** | AWS Singapore (check the current list for Tokyo) | Serverless, branching, built-in pooler; cold starts on free/low tiers |
| **Supabase** | Tokyo, Singapore | Postgres + Supavisor pooler; disable the unused auto-generated REST/Auth APIs or lock them down with RLS |
| **AWS RDS / Aurora** | Tokyo `ap-northeast-1`; AWS has a Taipei region (check RDS availability) | Most knobs, most cost; good with SES (§7) |

## 4. Environment variables and secrets

The source of truth is `backend/app/config.py` (`Settings`, pydantic-settings, `env_file=backend/.env`,
case-insensitive, unknown names ignored). `backend/.env.example` documents most of them. Variables
marked † exist in `Settings` but are not in `.env.example`. List values such as `CORS_ORIGINS` are
JSON (`["https://a.example"]`). "Secret" means the value goes only into a secret store, is never
logged and is never committed; the code reads it as `SecretStr`.

### Core

| Name | Required | Default | Purpose | Secret |
| --- | --- | --- | --- | --- |
| `APP_ENV` | **prod: `production`** | `development` | Enables the startup checks, hides `/api/docs`, gates Blender on `BLENDER_SANDBOX`, drops plain-http CORS origins | no |
| `PUBLIC_BASE_URL` | **prod (https)** | `http://localhost:8000` | Payment Return/Notify URLs; must start with `https://` in production | no |
| `DATA_DIR` | recommended | `backend/data` | SQLite DB + stored files (keep private, on an encrypted volume) | no |
| `FRONTEND_DIST` † | if not in repo layout | `<repo>/frontend/dist` | Built SPA served at `/` | no |
| `PRIVACY_NOTICE_FILE` | if not in repo layout | `<repo>/docs/PRIVACY_zh-TW.md` | Served by `GET /api/privacy` | no |
| `ACCESS_CODE` | pilot: yes | unset | When set, project creation needs the `X-Access-Code` header (invite-only) | **yes** |

### Storage, encryption, retention

| Name | Required | Default | Purpose | Secret |
| --- | --- | --- | --- | --- |
| `HOMEBODY_SIGNING_KEY` | **prod** (≥ 32 chars) | random per process in dev | HMAC for 5-min download links; keys the audit-log pseudonyms | **yes** |
| `HOMEBODY_DATA_KEY` | strongly recommended | unset (files plaintext) | base64 of 32 random bytes; AES-256-GCM envelope KEK for stored files | **yes**, escrow it (losing it loses the files) |
| `HOMEBODY_DATA_KEY_PREVIOUS` | during rotation | unset | Old KEK still accepted for decryption | **yes** |
| `SIGNED_URL_TTL_S` | no | `300` (10–3600) | Signed link lifetime | no |
| `RETENTION_DAYS` | no | `30` | Anonymous projects: days after last save/access | no |
| `ACCOUNT_RETENTION_DAYS` | no | `365` | Account-owned projects | no |
| `AUDIT_RETENTION_DAYS` | no | `400` | Audit-log rows | no |
| `RETENTION_SWEEP_HOURS` | no | `24` | In-process purge interval; `0` = off (use cron, §8) | no |

### AI providers

| Name | Required | Default | Purpose | Secret |
| --- | --- | --- | --- | --- |
| `VISION_PROVIDER` | no | `auto` | `auto\|mock\|anthropic\|openai\|gemini`; auto = first provider with a key (anthropic → openai → gemini), else mock | no |
| `VISION_MODEL` | no | unset | Overrides the provider-specific model | no |
| `VISION_MAX_OUTPUT_TOKENS` † | no | `16000` | Output cap per extraction call (cost ceiling, §9) | no |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` / `ANTHROPIC_BASE_URL` † | if anthropic | — / `claude-opus-5-5` / `https://api.anthropic.com` | Floor-plan extraction | key: **yes** |
| `OPENAI_API_KEY` / `OPENAI_MODEL` / `OPENAI_BASE_URL` † | if openai or astra | — / unset (required for openai vision) / `https://api.openai.com` | Extraction (chat completions) and the Astra reconstruction (responses API) | key: **yes** |
| `GEMINI_API_KEY` / `GEMINI_MODEL` / `GEMINI_BASE_URL` † | if gemini | — / unset / Google endpoint | Extraction; **paid tier only** (privacy notice) | key: **yes** |
| `MOCK_DELAY_MS`, `MOCK_FALLBACK_SAMPLE`, `MOCK_FIXTURES_DIR` † | no | `0`, `false`, `backend/fixtures` | Mock provider; `MOCK_FALLBACK_SAMPLE=true` is refused in production | no |

### Spend and concurrency guard (extraction)

| Name | Default | Purpose |
| --- | --- | --- |
| `EXTRACTION_ENABLED` | `true` | Kill switch for `/extract` and `/autolayout` (manual editing keeps working) |
| `MAX_CONCURRENT_EXTRACTIONS` | `2` | In-process semaphore |
| `QUEUE_WAIT_S` | `10` | Max wait for a slot |
| `EXTRACTION_TIMEOUT_S` | `90` | End-to-end deadline; keep `QUEUE_WAIT_S + this` below the proxy timeout |
| `MIN_REPAIR_BUDGET_S` | `15` | Time that must remain to try the one repair retry |
| `PROJECT_EXTRACTION_LIMIT` | `5` | Provider calls per project, lifetime (repairs count) |
| `DAILY_EXTRACTION_LIMIT` | `200` | Provider calls per UTC day, all users |
| `DAILY_AUTOLAYOUT_LIMIT` | `100` | Layout requests reaching a provider per UTC day, all users |

Layout uses the resolved OpenAI vision provider with `ASTRA_MODEL` (default `gpt-6.3-astra`). Mock, other vision providers and unavailable configurations use local rules. Set `VISION_PROVIDER=mock` for offline runs. Layout uses the extraction timeout, queue wait, concurrency and lifetime project limit values, with separate layout slots and counters. The hourly AI rate limits are shared. One submission covers up to three variants. The global UTC counter includes failures and mock calls. Set the daily limit to zero to block generation. If you override entitlements, add `autolayout` to feature costs and each eligible plan.

### Reconstruction, Blender, ffmpeg

| Name | Default | Purpose |
| --- | --- | --- |
| `RECONSTRUCTION_ENABLED` | `true` | Kill switch for all 3D jobs |
| `RECONSTRUCTION_PROVIDER` | `auto` | `auto\|mock\|openai_astra`; auto = astra when `OPENAI_API_KEY` is set |
| `ASTRA_MODEL` | `gpt-6.3-astra` | OpenAI model for reconstruction / plan → 3D |
| `ASTRA_MAX_OUTPUT_TOKENS` | `64000` | Output cap per job (largest cost lever, §9) |
| `RECONSTRUCTION_TIMEOUT_S` | `600` | Per job |
| `MAX_CONCURRENT_RECONSTRUCTIONS` | `1` | In-process semaphore |
| `PROJECT_RECONSTRUCTION_LIMIT` / `DAILY_RECONSTRUCTION_LIMIT` | `10` / `50` | Provider calls per project (lifetime) / per UTC day |
| `RECON_MAX_UPLOAD_BYTES` | `104857600` (100 MiB) | Whole multipart request. **Behind Cloudflare Free/Pro, set ≤ 94371840 (90 MiB)** (§9) |
| `RECON_MAX_IMAGES`, `RECON_MAX_VIDEO_SECONDS`, `RECON_VIDEO_FRAMES`, `RECON_FRAME_EDGE` | `12`, `60`, `12`, `1536` | Intake limits |
| `FFMPEG_BIN`, `FFPROBE_BIN` | `ffmpeg`, `ffprobe` | Resolved with `which`; without them only photos are accepted. On Linux, point them at jail wrappers (§5) |
| `BLENDER_BIN` | unset | Set → model scripts are executed to build GLB/.blend; unset → scripts stored only |
| `BLENDER_SANDBOX` | unset | `container\|microvm\|sandbox-exec`: operator attestation; **required for Blender to run in production** |
| `BLENDER_TIMEOUT_S` | `180` | Wall clock; process group killed |
| `BLENDER_DENY_NETWORK` | `true` | macOS: per-run Seatbelt profile (also used for ffmpeg) |
| `LINUX_SANDBOX` | `auto` | Linux: run Blender/ffmpeg/ffprobe in fresh user+PID+mount+network namespaces (bubblewrap, else util-linux `unshare`), §5. `required` = refuse to start/run without one; `auto` = refuse in production, loud error and unsandboxed run in development; `off` = never wrap (only if the tools already run in their own sandbox) |
| `MAX_ASSET_BYTES` | `52428800` | Cap per stored GLB/.blend |
| `MODEL_CROSSCHECK_TOLERANCE_PCT` / `_MM` | `5` / `150` | Model vs plan mismatch threshold |

### Limits, uploads, abuse

| Name | Default | Purpose |
| --- | --- | --- |
| `MAX_UPLOAD_BYTES` | `15728640` | Floor-plan image upload |
| `MAX_IMAGE_PIXELS`, `MAX_IMAGE_EDGE` | `40000000`, `2048` | Decode cap, normalised size |
| `MAX_PLAN_BYTES` † | `5242880` | Default body cap for JSON routes |
| `CREATE_PROJECTS_PER_HOUR_PER_IP` | `30` | |
| `UPLOAD_RATE_PER_HOUR_PER_IP` / `_PER_PROJECT` | `120` / `60` | |
| `AI_RATE_PER_HOUR_PER_IP` / `_PER_PROJECT` / `_PER_ACCOUNT` | `30` / `20` / `60` | Checked before credits are reserved and before any provider call |
| `HSTS_MAX_AGE` | `31536000` | Sent only when the request scheme is https (needs proxy headers, §9) |

### Billing

| Name | Default | Purpose |
| --- | --- | --- |
| `BILLING_ENABLED` | `false` | `true` → AI endpoints need `X-Account-Token` and spend credits |
| `SIGNUP_CREDITS` | `60` | Granted to new accounts, capped by `DAILY_SIGNUP_GRANTS` (`500`) per UTC day |
| `CREATE_ACCOUNTS_PER_HOUR_PER_IP` | `10` | |
| `ENTITLEMENTS_FILE` | unset | JSON override of plans / costs / products (`billing/plans.py`) |

### Payments

| Name | Required | Default | Purpose | Secret |
| --- | --- | --- | --- | --- |
| `PAYMENT_PROVIDER` | if billing | `payuni` | Default checkout provider (`payuni\|ecpay\|stripe`) | no |
| `PAYUNI_ENV` | if payuni | `sandbox` | `sandbox` → `sandbox-api.payuni.com.tw`, `production` → `api.payuni.com.tw` | no |
| `PAYUNI_MER_ID` | if payuni | unset | Merchant id (also checked on every notify) | no (but not public) |
| `PAYUNI_HASH_KEY` | if payuni | unset | Exactly 32 chars; AES-256-GCM key + HashInfo | **yes** |
| `PAYUNI_HASH_IV` | if payuni | unset | Exactly 16 chars | **yes** |
| `ECPAY_ENV`, `ECPAY_MERCHANT_ID` | if ecpay | `sandbox`, unset | Stub (CheckMacValue only) | no |
| `ECPAY_HASH_KEY`, `ECPAY_HASH_IV` | if ecpay | unset | CheckMacValue | **yes** |
| `STRIPE_SECRET_KEY` | — | unset | Stub: checkout not implemented | **yes** |
| `STRIPE_WEBHOOK_SECRET` | if stripe webhooks | unset | `Stripe-Signature` verification | **yes** |

### Email (proposed, not read by any code yet, see §7)

`EMAIL_PROVIDER` (`resend|postmark|ses|smtp`), `EMAIL_FROM`, `EMAIL_REPLY_TO`, `EMAIL_API_KEY`
(**secret**), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` (**secret**),
`MAGIC_LINK_TTL_S` (900).

### CORS and proxy

| Name / flag | Default | Purpose |
| --- | --- | --- |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | Only needed for a separate frontend origin. In production plain-http origins are dropped; set `[]` for the same-origin SPA |
| uvicorn `--proxy-headers --forwarded-allow-ips=<proxy>` | off | Not a setting, a launch flag. Without it all clients share the proxy's IP bucket (SR-11) and HSTS isn't sent (§9) |

### Secrets management

- **Never in the repo.** `backend/.env` is gitignored, and CI's `audit` job fails on key-shaped
  strings or a committed `.env`. Put only names and placeholders in docs and tickets.
- **Where to store them:**
  - **Mac pilot:** `backend/.env`, owned by the service user, mode 0600. The Blender/ffmpeg Seatbelt
    profile denies reads of that file. Prefer it over exporting secrets in a launchd plist, because
    process environments can be readable by same-user processes (see the §5 note).
  - **Linux VM:** a systemd `EnvironmentFile=/etc/homebody/env` (root:root 0600), or a 0600 `.env`
    outside the web root.
  - **PaaS:** Fly `fly secrets`, Render/Railway environment groups, GCP Secret Manager exposed as
    env vars on Cloud Run.
  - Children never get the variables (`security/subproc.scrubbed_env`), but on Linux see §5 on
    `/proc/<pid>/environ`.
- **Escrow** `HOMEBODY_DATA_KEY`, and every previous data key still needed by backups, in a password
  manager kept separate from the backups (§8). Without it the stored files can't be decrypted.
- **Least privilege:**
  - Use project-scoped AI keys with provider-side monthly budget limits (§9).
  - Use a separate PAYUNi sandbox merchant for testing.
  - Different values per environment; never reuse dev keys in production.

**Rotation procedures**

| Secret | Procedure | Effect |
| --- | --- | --- |
| `HOMEBODY_SIGNING_KEY` | Generate (`python -c "import secrets;print(secrets.token_urlsafe(48))"`), replace, restart | All signed links die (they last ≤ 5 min anyway). Audit pseudonyms are re-keyed, so old and new rows can't be correlated. There is no dual-key support |
| `HOMEBODY_DATA_KEY` | 1) Put the current key in `HOMEBODY_DATA_KEY_PREVIOUS` and the new key in `HOMEBODY_DATA_KEY`. 2) Restart. 3) Run `python -m app.maintenance reencrypt` with the same environment (prints a count only). 4) Spot-check downloads. 5) Remove `_PREVIOUS` and restart | Live data is re-wrapped. **Keep the old key escrowed until every backup taken before the rotation has expired** |
| AI API keys | Create a new project-scoped key, deploy, restart, check `/api/config` and one call, revoke the old key, check the provider usage page | Brief window where both keys are valid |
| `PAYUNI_HASH_KEY`/`_IV` | Rotate in the PAYUNi merchant console during a quiet window. Leave no pending orders: notifies for orders created under the old key will fail verification. Reconcile pending orders manually in the PAYUNi console (there's no query API in the code) | Checkout and notify switch together |
| `ECPAY_*`, `STRIPE_WEBHOOK_SECRET` | Same pattern (Stripe can roll webhook secrets with an overlap, but the code accepts only one secret) | |
| `ACCESS_CODE` | Replace, restart, redistribute | Existing projects are unaffected (the code only gates creation) |
| Edit / account tokens | Users rotate edit tokens with `POST /api/projects/{id}/token`. No operator action needed | |

Rotate everything right away after a suspected leak (laptop loss, a leaked `.env`, a compromised
host), and once a year otherwise.

## 5. Blender and ffmpeg workers: sandboxing and containers

**Today** (`app/reconstruction/blender.py`, `media.py`, `security/subproc.py`), every run is a
subprocess of the API process:
- static script screen (a contract check, bypassable);
- fresh temp dir; env reduced to `PATH/HOME/TMPDIR/LANG`;
- `--background --factory-startup --disable-autoexec`;
- `ulimit -t` (CPU) and `-f` (file size) via `/bin/sh`;
- wall-clock timeout that kills the process group; output must start with `glTF` and is size-capped.

All three tools receive only the four variables above. The API opens each output once,
rejects links and non-regular files, and limits bytes read. Generated GLBs must pass the
bounded mesh reader before publication.

On **macOS**, the per-run Seatbelt profile restricts network, writes outside the work
directory, reads of the repo, home, data and temporary files, other-process inspection,
signals and process argument queries. Keep the service under a dedicated user. The earlier
file-access tests passed on a real Mac (SR-1, SR-3). Rerun the revised profile and the synthetic
parent test on the deployment host before relying on them.

On **Linux**, before launching a child the API sets and verifies `PR_SET_DUMPABLE=0`.
This affects the whole API process for the rest of its lifetime, including core dumps
and debugging. Access to [the parent environment](https://man7.org/linux/man-pages/man5/proc_pid_environ.5.html)
is subject to [ptrace access checks](https://man7.org/linux/man-pages/man2/ptrace.2.html).
Drop all capabilities including `CAP_SYS_PTRACE`.

`PR_SET_DUMPABLE=0` does **not** protect `/proc/<pid>/cmdline`: any process of the same
user can read the API's argv (CI caught this, CX-15). So every Blender/ffmpeg/ffprobe run
is wrapped (`app/security/linux_sandbox.py`, `LINUX_SANDBOX`) in fresh unprivileged
namespaces with its own `/proc`, in which the API process does not exist:

- **bubblewrap** (preferred, `apt install bubblewrap`): `--unshare-all` (user, PID, mount,
  network, IPC, UTS, cgroup), new `/proc` and minimal `/dev`, read-only root, private `/tmp`,
  only the per-run work dir writable, home / repository (`.env`) / `DATA_DIR` covered by empty
  tmpfs (the tool's own install dir is re-bound read-only), `--cap-drop ALL`,
  `--die-with-parent`, `--new-session`.
- **util-linux `unshare`** (fallback, needs `unshare`, `setpriv`, `mount`): user, PID, mount,
  network, IPC and UTS namespaces with `--mount-proc`; home / repository / `DATA_DIR` covered by
  read-only mode-000 tmpfs; the tool is exec'd via `setpriv --no-new-privs` with an empty
  capability bounding set, so it cannot unmount them. It does **not** give a read-only root or
  a private `/tmp` (other jobs' temp files stay readable): install bubblewrap.

Which backend works is probed once per process (`/bin/true` through it) and logged at startup
(`linux tool sandbox: bwrap (auto)`). Unprivileged user namespaces must be allowed: Ubuntu 24.04
restricts them through AppArmor (`kernel.apparmor_restrict_unprivileged_userns=1`; set it to `0`,
or install an AppArmor profile that grants `userns` to `/usr/bin/bwrap`), some hardened kernels
use `kernel.unprivileged_userns_clone=0` / `user.max_user_namespaces=0`, and Docker's default
seccomp profile blocks nested namespaces. Without a working backend, `LINUX_SANDBOX=auto`
refuses video (HTTP 503 `VIDEO_SANDBOX_UNAVAILABLE`) and Blender (`sandbox_unavailable`) in
production and only runs them unwrapped in development with an `ERROR`-level log;
`LINUX_SANDBOX=required` additionally refuses to start. Set `LINUX_SANDBOX=off` only when
`BLENDER_BIN`/`FFMPEG_BIN`/`FFPROBE_BIN` are themselves wrappers into a separate sandbox
(nsjail, Podman, gVisor, microVM). Independently, never pass secrets on the API's command line
(they are read from the environment / `backend/.env` only).

CI (GitHub-hosted `ubuntu-latest`) installs bubblewrap, lifts the AppArmor restriction and sets
`HB_REQUIRE_LINUX_SANDBOX=bwrap,unshare`, so `tests/test_security_linux_sandbox.py` and the
synthetic parent test must prove — against an unsandboxed control run of the same probe — that
neither backend can read the parent's `cmdline`/`environ`, `DATA_DIR` or loopback network. On a
host without namespaces and without that variable those tests verify the refusal and skip.
Run them on the deployment host as the unprivileged service user.

**Remaining production requirements**

- Limit memory at the host or container level. CPU and per-file limits leave total RAM and disk use unbounded.
- On Linux the built-in namespace wrapper (above) isolates each tool from the API process,
  other processes, the network and the sensitive directories. It is not a VM boundary and
  adds no seccomp filter or memory cgroup: keep the systemd/container limits below, and for
  public scale prefer the worker split.
- `BLENDER_SANDBOX=container` or `microvm` records the operator's attestation. Provide an
  actual wrapper. The `sandbox-exec` option only enables Blender on macOS with the binary
  present and `BLENDER_DENY_NETWORK=true`.

**Requirements for the Linux sandbox** (Blender, and ffmpeg/ffprobe for SR-3):

- Network: none (`--network=none` / unshared net namespace).
- Filesystem: read-only root; read-write bind of **only** the per-run work dir. The work dir is the
  child's `cwd`, and all arguments are absolute paths inside it. Private `/tmp`, no `DATA_DIR`, no
  `.env`, no home.
- Identity: non-root UID (e.g. 65534), `no-new-privileges`, all capabilities dropped.
- Kernel surface: a seccomp filter (Docker's default profile or nsjail's policy). For a stronger
  boundary use **gVisor** (`runsc`) or a **Firecracker** microVM (`BLENDER_SANDBOX=microvm`).
- Resources (cgroups): memory 2 GiB for Blender / 1 GiB for ffmpeg, 2 CPUs, `pids-limit` 128, plus
  the existing timeouts.
- Environment: empty (`--clearenv`). No secrets on the host side of the wrapper either.

**Recommended staging**

1. **Pilot (Mac Studio).** `BLENDER_BIN=/Applications/Blender.app/Contents/MacOS/Blender`,
   `BLENDER_SANDBOX=sandbox-exec`, `BLENDER_DENY_NETWORK=true`, ffmpeg from Homebrew. Run the API as
   a dedicated non-admin macOS user that owns only the repo checkout and `DATA_DIR`.
2. **Single Linux VM (launch).** Run the API under systemd as user `homebody` with `NoNewPrivileges=yes`,
   `ProtectSystem=strict`, `ReadWritePaths=<DATA_DIR>`, `PrivateTmp=yes`, `ProtectHome=yes`,
   `MemoryMax=`, `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX` and `SystemCallFilter=@system-service`.
   Point `BLENDER_BIN`, `FFMPEG_BIN` and `FFPROBE_BIN` at small wrapper scripts that run the real
   binary under **bubblewrap** or **nsjail**: unshare all namespaces including net, clear the env,
   ro-bind the Blender install and system libs, bind `$PWD` (the work dir) read-write, die with the
   parent, and add cgroup limits via `systemd-run --scope -p MemoryMax=2G -p CPUQuota=200%` or
   nsjail's cgroup options. Set `BLENDER_SANDBOX=container`. Add a test that runs a script trying
   to read the `.env`, `/proc/1/environ`, `DATA_DIR` and the network through the wrapper, and expects
   failure. Unprivileged user namespaces must be enabled on the host (Ubuntu 24.04 restricts them
   with AppArmor, so allow `bwrap` explicitly).
3. **Containers instead of systemd.** If the API itself runs in Docker:
   - run it as non-root with `--read-only`, a tmpfs `/tmp`, the `DATA_DIR` volume, `--cap-drop ALL`
     and `--security-opt no-new-privileges`. This covers the in-process parsers (Pillow, GLB, ZIP).
   - Nested bwrap inside a default-seccomp Docker container usually fails. Either run the whole API
     container under gVisor (`--runtime=runsc`) and accept Blender inside it with `BLENDER_BIN`, or
     use the worker split below.
   - **Never mount the Docker socket into the API container.** That gives root on the host.
4. **Worker split (recommended for public scale).**
   - Move the job loop into a separate `worker` process/container. It needs §3 item 7: persisted
     inputs and a lease-based job table (with SQLite on one host, a polling worker plus file-based
     inputs is enough).
   - The worker holds the AI key; the API keeps payment keys.
   - Blender runs in a third, throwaway container or microVM per run with no network and no secrets:
     rootless Podman `podman run --rm --network=none --read-only --userns=keep-id --memory=2g
     --pids-limit=128 -v $WORK:$WORK:Z …`, gVisor, Firecracker, or Cloud Run Jobs in option D.
   - The worker's `BLENDER_BIN` is the launcher for that container, so the existing runner code
     needs no change.

**Sizing.** **No GPU is needed.** The driver only executes the model's script, saves the `.blend`
and exports a GLB; it never renders. ASTRA_TEST's Cycles renders were a separate dev run. Budget
1–2 GB RAM and 1–2 CPU cores per concurrent Blender run, with `MAX_CONCURRENT_RECONSTRUCTIONS=1`
as the default. The API itself needs about 300–500 MB. A 4 vCPU / 8 GB VM is comfortable.

## 6. Payments

**Principles (as built):** checkout is a **hosted page**. The server returns only
`{orderId, method: POST_FORM, actionUrl, fields}`, and the card is typed on the provider's page.
**No card data reaches our servers** (no request schema has card fields; tested). Crediting happens
**only** from verified server-to-server notifications, never from the browser return.

### PAYUNi 統一金流 (preferred)

- **Flow.** `POST /api/billing/checkout {productId}` creates an order `HB` + 16 hex. The browser then
  POSTs `MerID`, `Version=1.0`, `EncryptInfo` and `HashInfo` to `https://sandbox-api.payuni.com.tw/api/upp`
  (or `https://api.payuni.com.tw/api/upp` with `PAYUNI_ENV=production`). This is UNiPaypage.
- **URLs sent to PAYUNi** (built from `PUBLIC_BASE_URL`):
  - `NotifyURL = <PUBLIC_BASE_URL>/api/payments/webhook/payuni` (server-to-server; must be publicly
    reachable over HTTPS);
  - `ReturnURL = <PUBLIC_BASE_URL>/billing/return?order=<orderId>` (browser).
- **Verification** (`billing/payments.PayuniProvider.parse_webhook`):
  - body ≤ 64 KB; `MerID` must equal `PAYUNI_MER_ID`;
  - `HashInfo` = upper(SHA-256(HashKey + EncryptInfo + HashIV)), compared in constant time;
  - AES-256-GCM decrypt of `EncryptInfo` (key = HashKey, 32 B; nonce = HashIV, 16 B);
  - paid only when `Status=SUCCESS` and `TradeStatus=1`; amount must equal the order (`AMOUNT_MISMATCH`);
  - unique `(provider, event_key)` + idempotent `apply_payment` (replays never double-credit, paid
    never downgrades); reply `SUCCESS`.
- **Browser return.** Route both GET and POST `/billing/return` to the API before SPA fallback.
  The handler ignores the body and all payment claims. It redirects with 303 to
  `/billing/status/{orderId}` using a single well-formed order identifier, or to
  `/billing/status` if the identifier is invalid or missing. The SPA uses the original
  wallet to query `GET /api/billing/orders/{id}` up to 15 times and offers manual retry.
  Only a verified notification can credit the wallet.
- **Gaps to close before launch:**
  1. Verify the merchant identifier inside the encrypted payload, transaction number,
     explicit trade status, amounts, encoding and vendor key/IV requirements with a
     PAYUNi sandbox merchant (SR-13). Keep real payments disabled until this passes.
  2. Restrict payment methods to card at first. Async methods (ATM/CVS) send a later notify, and
     the order stays `pending` meanwhile. That's supported, but test it.
  3. Refunds and chargebacks: there's no code path (`credit_ledger` kinds are grant/purchase/hold/refund,
     where refund means returning a hold). Handle them manually in the PAYUNi console plus an
     operator-written negative ledger entry, which needs a small admin tool.
- **Network.** If Cloudflare Access (or any auth) fronts the site, exempt `/api/payments/webhook/*`.
  `ACCESS_CODE` doesn't affect webhooks. If PAYUNi publishes notify source IPs, allowlist them at the
  proxy as an extra layer.

**Sandbox test plan** (record order ids and outcomes; never paste HashKey/IV into tickets):

1. Use an isolated test hostname, wallet database and `DATA_DIR` behind HTTPS. Restrict
   access, keep Blender disabled and use mock AI providers. Configure `APP_ENV=development`,
   `PAYUNI_ENV=sandbox`, the sandbox merchant and `BILLING_ENABLED=true`. Production blocks
   sandbox checkout and notifications, including ECPay, and disables the Stripe stub.
   Never promote the sandbox database into production.
2. Success with a test card: notify arrives, the order is `paid`, the ledger has a `purchase` entry,
   the balance and plan period are updated, and the browser return page shows paid.
3. Declined card → `failed`, no credit. Abandoned checkout → stays `pending`.
4. Replay the same notify (resend from the console or re-POST the captured body) → no second credit,
   and an audit `payment.webhook` row for the replay.
5. Tampered `HashInfo`, wrong `MerID`, truncated `EncryptInfo` → 400 `WEBHOOK_REJECTED`, no state change.
6. Amount mismatch (sandbox order with an altered amount, if the console allows it; otherwise a
   unit test with real crypto) → rejected.
7. Notify before the browser return, and the browser return without a notify (block the webhook
   path briefly). The UI must not claim success until notify.
8. A 30-day plan product (`plus_30d`): plan and expiry set; buying again extends the period.
9. Then switch to production keys and do one real low-value purchase and a manual refund.

### ECPay 綠界 (alternate)

`ECPayProvider` implements AioCheckOut V5 with `CheckMacValue` signing/verification (stub, not
sandbox-tested). Its server notify is ECPay's `ReturnURL` (→ our webhook, ack `1|OK`), and the
browser return is `OrderResultURL`. The CSP `form-action` already allows both PAYUNi and ECPay
origins. ECPay's own e-invoice API makes it attractive if invoicing is done in the same place.

### Stripe (alternate)

Only webhook signature verification exists; Checkout Session creation isn't implemented. As far as
we know, Stripe doesn't onboard Taiwan-registered businesses, so it would need an entity in a
supported country (verify). It's useful for overseas customers in USD only.

### 電子發票 (e-invoice)

Every B2C sale needs a 統一發票. **Not implemented.** Before charging real money:
- decide the 加值中心 (ECPay, PAYUNi's partner service, or another provider);
- issue the invoice when the payment notify succeeds, and void or allowance (作廢/折讓) it on refund;
- collect the 載具 (mobile barcode / 自然人憑證 / member carrier), a 捐贈碼, or a 統編 for B2B. That
  means new personal data, so update the privacy notice.

Also confirm with an accountant the treatment of prepaid credits (履約保障 for 預付型商品) and the
digital-content cooling-off exemption (PRICING.md §7).

## 7. Email

**No email code exists** (no SMTP, no provider SDK, no templates). The privacy notice currently says
the service needs no email address. Mark all of the following as **not implemented**:

| Need | Source |
| --- | --- |
| Magic-link sign-in (fallback to passkeys): single use, 15-min TTL, token hashed at rest, link opens a confirmation page so scanners don't consume it | SECURITY.md §5.1 accounts plan |
| Email verification before signup credits are granted | PRICING.md §6 (free-credit abuse) |
| Payment receipts and order confirmations (the e-invoice provider can send the invoice itself) | §6 |
| Account-deletion confirmation and data-request replies (個資法 rights) | PRIVACY_zh-TW.md §五 |
| Operator alerts (spend, failures, backup freshness), which can go to a separate channel | §9 |

**Provider options** (estimates):

| Provider | Price (est.) | Notes |
| --- | --- | --- |
| Postmark | ≈ US$15/mo for 10k | Strongest transactional deliverability; separate message streams |
| Resend | free ≈ 3k/mo, ≈ US$20/mo for 50k | Simple API; good DX |
| AWS SES | ≈ US$0.10 per 1k | Cheapest; Tokyo region; needs sandbox exit and your own bounce handling |
| Mailgun | ≈ US$15–35/mo | EU/US regions only |

**DNS** for a sending subdomain (e.g. `mail.<domain>`):
- **SPF** `v=spf1 include:<provider> -all`;
- **DKIM** CNAME/TXT records from the provider (2048-bit);
- **DMARC** `_dmarc` `v=DMARC1; p=none; rua=mailto:<reports address>`, moving to `p=quarantine`
  once the reports are clean;
- a custom Return-Path/bounce domain.

Templates in zh-TW, no tracking pixels, no tokens in logs. Proposed env var names are listed in §4.

## 8. Backups, restore and retention

**What to back up:**
- `DATA_DIR/homebody.sqlite3`. Use a consistent online copy; never copy the file while it's being
  written.
- `DATA_DIR/images/`. The files are AES-GCM ciphertext when `HOMEBODY_DATA_KEY` is set, plaintext
  otherwise.
- The deployment config (env **names**, Caddyfile, unit files), versioned. Secrets live only in the
  escrow.

**Recommended setup (single host):**

1. **Nightly consistent snapshot:**
   `sqlite3 "$DATA_DIR/homebody.sqlite3" ".backup '/var/backups/homebody/db.sqlite3'"`
   (or `VACUUM INTO`, or Python `sqlite3.Connection.backup`). It's safe while the API runs.
2. **Encrypted, off-host:**
   `restic backup /var/backups/homebody/db.sqlite3 "$DATA_DIR/images"` to S3-compatible storage
   (Cloudflare R2, Backblaze B2, GCS) in a different provider or region.
   - restic encrypts client-side. Its password is a **separate** secret from `HOMEBODY_DATA_KEY`;
     escrow both.
   - The SQLite DB is not app-encrypted, so the backup encryption is what protects plans in backups.
3. **Optional continuous replication:** Litestream to object storage for RPO in minutes.
   - Litestream holds a read lock to manage checkpoints, so the app's
     `PRAGMA wal_checkpoint(TRUNCATE)` after a delete may be skipped (errors are suppressed). Deleted
     data then stays in the WAL/replica until the next checkpoint and the replica's retention.
   - Use encrypted buckets and a short replica retention (e.g. 72 h).
4. **Retention of backups.** Keep 7 daily + 4 weekly copies (≈ 30 days), and state "deleted data may
   persist in encrypted backups for up to 30 days" in the privacy notice. Backups are the one place
   `DELETE /projects` doesn't reach.
5. **Mac pilot:**
   - a launchd job runs the `.backup` + restic;
   - FileVault on; Time Machine to an **encrypted** disk is a second copy, not a replacement for
     off-host.
   - **Synology:** Hyper Backup with client-side encryption to C2 or another NAS, plus Btrfs snapshots.
6. **Managed Postgres (later).** Provider PITR (7–35 days). Crypto-shredding (§3 item 5) keeps
   deleted projects unreadable in those backups.

**Restore drill** (do it before the pilot opens, then quarterly):
1. On a scratch machine, `restic restore latest --target /tmp/restore`.
2. Run `sqlite3 db.sqlite3 "PRAGMA integrity_check"`.
3. Start the app with `DATA_DIR=/tmp/restore`, a throwaway `PUBLIC_BASE_URL`, the **same**
   `HOMEBODY_DATA_KEY` (and `_PREVIOUS` if a rotation happened after the backup), AI keys unset (mock)
   and `BILLING_ENABLED=false`.
4. Open a known test project with its edit token: plan, image and a 3D asset load.
5. Check that `GET /api/accounts/me/ledger` for a test account matches.
6. Record the time taken (RTO) and the backup age (RPO). Delete the scratch copy.

**Retention purge.** It runs in-process every `RETENTION_SWEEP_HOURS` (24) by default. On hosts that
restart often, or to keep the job visible, set `RETENTION_SWEEP_HOURS=0` and schedule it:

```
# cron / systemd timer / launchd, with the same environment and DATA_DIR as the API
python -m app.maintenance purge --dry-run   # prints counts only
python -m app.maintenance purge
```

It deletes inactive projects (same path as `DELETE /projects/{id}`), orphan file directories and
audit rows older than `AUDIT_RETENTION_DAYS`. The sweep defers queued and running jobs and
rechecks inactivity in the deletion transaction (SR-10). Alert if the purge hasn't logged a run in 48 h.

## 9. HTTPS, proxy headers, security headers, observability, AI cost guardrails

### TLS and the proxy

uvicorn must listen on **127.0.0.1 only**, behind a TLS-terminating proxy:

```
uvicorn app.asgi:app --host 127.0.0.1 --port 8000 --workers 1 \
  --proxy-headers --forwarded-allow-ips 127.0.0.1 --no-server-header
```

- `--proxy-headers` with a **specific** `--forwarded-allow-ips` makes `request.client.host` the real
  client for the rate limits, and makes `request.url.scheme` `https`. The app sends HSTS only when it
  sees https.
- Don't use `*` unless the app is unreachable except through the proxy. On Fly/Render/Railway the
  proxy addresses vary, so use `*` only together with a private bind.
- Without these flags, every user shares one rate-limit bucket (SR-11).

**Caddy (option B):**

```
homebody.example.tw {
    request_body { max_size 110MB }
    reverse_proxy 127.0.0.1:8000 {
        transport http { read_timeout 130s }
    }
}
```

Caddy gets Let's Encrypt certificates automatically and sets `X-Forwarded-For` and
`X-Forwarded-Proto`. Don't add security headers in Caddy; the app already sets them on every
response, including errors and the SPA.

**Cloudflare Tunnel (option A):**
- `cloudflared` ingress `hostname → http://127.0.0.1:8000`, with a final `http_status:404` rule.
- Turn on **Always Use HTTPS**.
- Turn **off** Rocket Loader, Email Address Obfuscation, auto-minify/HTML rewriting and the Web
  Analytics auto-injection. They inject scripts that the CSP `script-src 'self'` blocks (and they
  would weaken it if allowed).
- Add a cache rule that bypasses `/api/*` (the API already sends `no-store`).
- **Body limit:** Cloudflare Free/Pro rejects requests over 100 MB. The default
  `RECON_MAX_UPLOAD_BYTES` is 100 MiB (≈ 104.9 MB), so set `RECON_MAX_UPLOAD_BYTES=94371840`.
- **Timeout:** Cloudflare returns 524 after about 100 s. Set `EXTRACTION_TIMEOUT_S=80` so
  `QUEUE_WAIT_S + EXTRACTION_TIMEOUT_S` stays under it. Observed extraction calls took 13–31 s.
- Optional: put Cloudflare Access (email OTP, free up to 50 users) in front for the pilot, exempting
  `/api/payments/webhook/*`.

### Security headers and CSP

These are set by `app/security/headers.py` (details in SECURITY.md §5.6): CSP
`default-src 'self'; script-src 'self'; …; frame-ancestors 'none'; form-action 'self' <PAYUNi/ECPay
origins>`, HSTS (https only), `nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`,
`X-Frame-Options: DENY`, COOP/CORP `same-origin`, and `Cache-Control: no-store` on `/api`. Swagger
is off in production. Consequences for deployment:
- Serve the SPA from the **same origin** as the API.
- Third-party scripts (analytics, Sentry browser SDK, chat widgets) need a deliberate CSP change and
  a SECURITY.md update. Avoid them while tokens live in `localStorage` (SR-8).
- A new payment provider origin must be added to `PAYMENT_ORIGINS`.
- Submit to the HSTS preload list only after the domain is HTTPS-only for good.

### Observability (without personal data)

**Logs:**
- The app logs through Python `logging` to stdout/stderr. Collect them with journald, launchd
  `StandardOutPath` or the platform log stream, and keep them 14–30 days.
- Errors carry request ids (`X-Request-Id`) and never contain tokens.
- Signed file URLs are short-lived bearer credentials. Run uvicorn with `--no-access-log`
  and disable query logging at proxies and monitoring services. Redact project and order
  identifiers, custom auth headers and payment bodies.
- Blender output and media diagnostics are discarded. Keep request IDs and error types
  for investigation.

**Health:**
- `GET /api/health` returns 200 `{"db": true, "storage": true}` or 503 `degraded`. Point an external
  uptime check at it (UptimeRobot, Healthchecks.io, Cloudflare health checks).

**Metrics** (no `/metrics` endpoint exists yet; until one does, query SQLite read-only from a cron
script):
- daily AI calls: `usage_counters` rows with scope `day` (extraction) and `recon_day` (3D), keyed by
  UTC date;
- job outcomes and error codes: `jobs.status`, `jobs.error_code`;
- token usage of 3D jobs: `jobs.result_json → usage`;
- abuse signals: counts by `event`/`outcome` in `audit_log`;
- disk free on `DATA_DIR`, and backup age.

**Gap:** extraction calls don't record token usage. Only 3D jobs do. Add per-call usage logging
(counts only) before billing is on.

**Alerts:**
- provider-side budget alerts and hard monthly limits (OpenAI project budget; Anthropic/Gemini
  spend limits);
- daily AI counters at 80% of `DAILY_*_LIMIT`;
- job failure rate above 20%/h or any `INTERNAL`;
- `/api/health` down for 5 min; disk above 80%; last backup older than 26 h; purge not run in 48 h;
- spikes of denied `auth.project` or rejected `payment.webhook` events in the audit log.

**Error tracking:** server-side Sentry is optional. Use `send_default_pii=False`, strip request
bodies and headers (tokens are headers), and enable it only with a DPA and a note in the privacy
notice.

### AI cost guardrails (real numbers)

Measured over the OpenAI API with `gpt-6.3-astra` ([ASTRA_TEST.md](ASTRA_TEST.md) "Real data, API").
Standard rates were US$8 per 1M input and US$40 per 1M output tokens (cache write US$10 per 1M):

| Call | Observed tokens in / out | Observed cost per call | Latency |
| --- | --- | --- | --- |
| Floor-plan extraction (`/extract`, 8 real plans) | 1,656–2,040 / 803–2,022 | **US$0.045–0.096** (mean ≈ US$0.073) | 13–31 s |
| Photos → 3D (3 photos, 4 runs) | 3,209–4,987 / 3,696–5,387 | **US$0.18–0.24** | 56–86 s |
| Plan → 3D model (saved plan, 2 runs) | 4,067–5,887 / 7,412–9,685 | **US$0.33–0.44** | 90–115 s |
| Whole test (15 calls) | 41,336 / 46,352 | US$2.18 (US$2.27 if all input billed as cache writes) | |

These are lower than PRICING.md's conservative estimates (e.g. NT$5.6 ≈ US$0.175 per extraction,
assuming Claude Opus at US$5/US$25), so the credit prices there have margin. Video runs weren't
measured. With 12 keyframes, expect roughly 4× the photo input tokens.

**Hard ceilings.** Costs are bounded by the output caps and the daily call caps. Every provider
call, including the extraction repair retry, consumes a daily unit:
- extraction: `VISION_MAX_OUTPUT_TOKENS` 16,000 × US$40/1M ≈ **US$0.64 + input per call**;
- 3D: `ASTRA_MAX_OUTPUT_TOKENS` 64,000 ≈ **US$2.56 + input per job**.

At the defaults (200 extractions + 50 3D jobs per day), the theoretical worst case is
≈ 200 × US$0.66 + 50 × US$2.6 ≈ **US$260/day**. At typical observed costs the same caps come to
≈ 200 × US$0.073 + 50 × US$0.44 ≈ **US$37/day**.

**Recommended pilot settings** (estimates). The worst case is ≈ US$25/day, while typical use for
30 testers is ≈ US$15–25 **per month**:

```
DAILY_EXTRACTION_LIMIT=40
PROJECT_EXTRACTION_LIMIT=5
VISION_MAX_OUTPUT_TOKENS=8000         # observed max output 2,022
DAILY_RECONSTRUCTION_LIMIT=10
PROJECT_RECONSTRUCTION_LIMIT=5
ASTRA_MAX_OUTPUT_TOKENS=24000         # observed max output 9,685; raise if jobs fail RECONSTRUCTION_INVALID from truncation
MAX_CONCURRENT_RECONSTRUCTIONS=1
AI_RATE_PER_HOUR_PER_IP=10
```

Also set a **hard monthly budget** on the provider project (e.g. US$50 for the pilot). It's the
backstop if the app's counters are bypassed. The kill switches are `EXTRACTION_ENABLED=false` and
`RECONSTRUCTION_ENABLED=false` (restart required). Manual editing keeps working. Before public
launch, turn on `BILLING_ENABLED=true` so AI calls are paid for with credits, and add email
verification for signup credits (§7).

## 10. Launch checklist

Consistent with SECURITY.md §8 (items marked **§8** are taken from there).

### Pilot (invite-only, owner's Mac Studio or NAS)

- [ ] **§8** `APP_ENV=production`, `HOMEBODY_SIGNING_KEY` (≥ 32 random chars), `PUBLIC_BASE_URL=https://…`. The app refuses to start otherwise
- [ ] **§8** `HOMEBODY_DATA_KEY` set and escrowed separately from backups; `python -m app.maintenance reencrypt` run once; FileVault / encrypted Synology folder on
- [ ] **§8** TLS via Cloudflare Tunnel; HSTS seen in responses; uvicorn `--proxy-headers --forwarded-allow-ips 127.0.0.1`, bound to 127.0.0.1, one worker
- [ ] **§8** `CORS_ORIGINS=[]`
- [ ] **§8** Blender: Mac → `BLENDER_SANDBOX=sandbox-exec` (Seatbelt verified); NAS/Linux → `BLENDER_BIN` unset
- [ ] **§8** ffmpeg: Mac → Seatbelt (automatic); NAS → API container non-root, read-only root FS, or leave ffmpeg out (photos only)
- [ ] Secrets only in `backend/.env` (0600, service user); none exported in the launchd environment (§5 note)
- [ ] **§8** `ACCESS_CODE` set and shared privately; `BILLING_ENABLED=false`
- [ ] Pilot AI caps from §9; provider monthly budget limit and alerts set
- [ ] Cloudflare: `RECON_MAX_UPLOAD_BYTES=94371840`, `EXTRACTION_TIMEOUT_S=80`, Rocket Loader / email obfuscation / injections off, `/api/*` cache bypass
- [ ] **§8** AI keys: organisation data controls reviewed; provider statements in PRIVACY_zh-TW.md verified; Gemini only on a paid tier
- [ ] **§8** Privacy notice: operator identity/contact and server location filled in (mention Cloudflare); reviewed; linked from the UI
- [ ] **§8** Retention values decided; sweep running or purge scheduled
- [ ] **§8** Encrypted off-host backups (`.backup` + restic); **restore drill done** (§8)
- [ ] **§8** CI green incl. the `audit` job
- [ ] `/api/health` uptime check; disk and backup-age alerts
- [ ] **§8** Incident contact and rotation runbook (§4) for signing key, data key, AI keys
- [ ] Mac: dedicated non-admin user, sleep disabled, auto-restart after power loss, launchd keep-alive for uvicorn and `cloudflared`

### Public launch (Linux VM, billing on)

Everything in the pilot list, plus:

- [ ] Host per §2 option B (region written into the privacy notice); OS auto-security-updates; SSH keys only; firewall allows 80/443 only
- [ ] **§8** Caddy TLS; `--forwarded-allow-ips 127.0.0.1`
- [ ] **§8** API under systemd hardening or a non-root read-only container (§5); **Blender and ffmpeg behind the bwrap/nsjail/gVisor wrapper** with no network, no secrets and cgroup memory limits; containment test passing; `BLENDER_SANDBOX=container` (or `microvm`)
- [ ] **§8** PAYUNi sandbox test plan (§6) fully passed: checkout, success, failure, retry, replayed notify, amount mismatch. GET and POST browser returns verified; then production keys and one live purchase + refund
- [ ] 電子發票 issuing in place; prepaid-credit and refund terms reviewed by an accountant/counsel
- [ ] `BILLING_ENABLED=true`; signup credits gated by email verification (§7, needs the email implementation) or `SIGNUP_CREDITS`/`DAILY_SIGNUP_GRANTS` lowered
- [ ] Email provider with SPF/DKIM/DMARC (if accounts or magic links ship)
- [ ] Per-call token logging for extraction; daily spend report vs credits sold (PRICING.md §6)
- [ ] Backups: daily + Litestream (optional), 30-day retention stated in the privacy notice; quarterly restore drill scheduled
- [ ] Load check: one VM handles the expected concurrent extractions (`MAX_CONCURRENT_EXTRACTIONS`) and queue waits; deploy procedure accepts that restarts interrupt (and refund) running jobs
- [ ] Rerun the sandbox suite on the target OS and check both production and development dependency audits
- [ ] Plan for scale-out documented: trigger conditions from §3 and owner for the Postgres / worker-split work
