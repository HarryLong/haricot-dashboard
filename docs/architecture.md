# Haricot — Architecture

Haricot is the umbrella for my self-hosted personal dashboards under `*.haricot.dev`: today the diabetes dashboard (`diabetes.haricot.dev`) and the cheese advent calendar (`cheese.haricot.dev`, see "Cheese advent calendar"), next the fitness dashboard (`fitness.haricot.dev`), possibly more later. Infrastructure names are generic (`haricot`): compose project, Docker image (`haricot:dev`), database and user (`haricot`), Pi hostname (`haricot-pi`), tunnels (`haricot-dev` on the PC, `haricot-pi`). "Diabetes"/"glucose" and "fitness" are used only for what is specific to them.

As of 2026-11-22. Source of truth for this project; update it when a decision changes.

## Goals and decisions

A self-hosted web app that stores my CGM history, shows live glucose metrics over a configurable rolling window, and overlays glucose on every Strava activity. The app has two dashboards. The glucose dashboard holds everything about glucose and insulin. The fitness dashboard reuses parts of it (glucose, insulin, carbs) with Strava fitness data overlaid. Version 1 is visualisation only. AI access comes later as a **remote MCP server on the Pi** (see "AI access (MCP)"), so any agent anywhere can query the data; no agent or model runs on the Pi.

**In scope for v1**

- Glucose dashboard: history chart, rolling-window metrics (TIR, GMI, CV, …), AGP, insulin and carbs.
- Fitness dashboard: every Strava activity with its streams plotted and glucose overlaid, plus year-to-date totals and year-over-year comparison.
- Optional Glooko upload for insulin, carbs and historical glucose.

**Out of scope for v1:** MCP server (milestone 9, built after v1), notifications/alarms, multi-user support.

**Decisions so far**

| Topic | Decision | Why |
| --- | --- | --- |
| Glucose ingestion | Backend emulates the Nightscout `POST /api/v1/entries` endpoint; GDH uploads to it directly | No real Nightscout or MongoDB to run; push, no polling |
| Insulin and carbs | Manual Glooko export upload (zip), optional | Glooko API not offered to private customers |
| Activities | Strava API (OAuth + webhook + streams) | Strava is where all rides land, including Zwift |
| Backend | Python, FastAPI | Good fit for data processing |
| Frontend | TypeScript, Vue 3 + Vite, ECharts (vue-echarts), TanStack Query; plain HTML controls (no component library) | Already know Vue; readable months later; ECharts handles large zoomable time series and synced axes. PrimeVue was planned but dropped on 2026-11-22: v5 moved to a commercial "PrimeUI" licence (free Community licence with a key and yearly renewal, banner without it), and only two simple controls were needed |
| Database | PostgreSQL | Simple, robust; ~105k glucose rows a year |
| Hosting | Docker Compose on a Raspberry Pi; prototype on the Windows PC | Cheap, same compose file both places |
| Public access | Cloudflare Tunnel (`haricot.dev`), Cloudflare Access for the dashboard | No port forwarding, no DDNS, free |
| Display units | mmol/L (stored as integer mg/dL) | Matches GDH's upload format; convert on display |

## System overview

```
 GDH on phone ── POST /api/v1/entries ─┐
 You, in a browser (dashboard, login) ─┤
 Glooko export (zip upload, by hand) ──┼──► Cloudflare (TLS, Access login, *.haricot.dev)
 Strava (webhook in) ──────────────────┘                 │ tunnel
                                                         ▼
                                    ┌──── Docker Compose on the Pi ───────────────┐
                                    │ cloudflared ──► app (FastAPI: API, webhooks, │
                                    │                      serves frontend)        │
                                    │                       │                      │
                                    │ worker (Strava sync, ─► PostgreSQL           │
                                    │  imports, backups)                           │
                                    └──────────┬───────────────────────────────────┘
                                               │ API calls go out directly, not through Cloudflare
                                               ▼
                                            Strava API
```

All inbound traffic enters through Cloudflare and the tunnel; the worker calls Strava's API directly. GDH and the Strava webhook bypass the login; everything else requires it.

## Data sources

Three inputs feed the database: GDH pushes glucose in real time, Strava notifies us of new activities, and Glooko exports are uploaded by hand.

### GlucoDataHandler (Nightscout upload)

CamAPS FX → phone notification → GDH notification reader → GDH Nightscout uploader → our backend. Based on GDH source (`NightscoutUploader.kt`):

- **Request:** `POST {url}/api/v1/entries`, body = JSON array of `{sgv, date, dateString, device, type:"sgv", direction, delta, noise, filtered, unfiltered, rssi}`. `sgv` is mg/dL, `date` is epoch ms (UTC).
- **Auth:** header `api-secret` = SHA1 hex of the secret, or `?token=` query parameter. We accept the header; token optional.
- **Success:** GDH treats only HTTP `200` as success and then advances its "uploaded until" marker. Anything else is retried.
- **Retries:** GDH re-sends at most the last 24 h (`DB_MAX_DATA_WEAR_TIME_MS`); its local DB keeps 7 days. Backend outages over 24 h lose data on this path (Glooko import fills gaps).
- **HTTPS only:** Android blocks cleartext HTTP; GDH accepts any certificate (`trustAllCertificates = true`). Cloudflare provides a valid cert anyway.
- **Idempotency:** batches overlap, so inserts must skip readings we already hold.
- **Not available via GDH:** insulin, carbs, IOB.

GDH settings: Transfer → Nightscout → URL `https://diabetes.haricot.dev` (the hostname stays the same when the app moves to the Pi), API secret, interval.

### Strava

- **OAuth (once):** "Connect Strava" button → Strava consent → redirect to `https://fitness.haricot.dev/strava/callback` (`FITNESS_BASE_URL`; the Strava API app's "Authorization Callback Domain" is `fitness.haricot.dev`) → store access + refresh token (scope `activity:read_all`).
- **Webhook:** subscription to `https://fitness.haricot.dev/strava/webhook`. Strava first sends a `GET` with `hub.challenge` that we echo. Then each new/updated/deleted activity triggers a small `POST` (`object_type`, `object_id`, `aspect_type`, `owner_id`), no ride data.
- **Fetch:** worker calls `GET /activities/{id}` and `GET /activities/{id}/streams` (keys: time, distance, latlng, altitude, velocity_smooth, heartrate, cadence, watts, temp, moving, grade_smooth). Outbound, no tunnel needed.
- **Backfill:** paged `GET /athlete/activities`, throttled under 200 requests / 15 min and 2,000 / day.
- **Constraints:** Standard-tier API access requires a Strava subscription (since June 2026). API terms: data shown only to the athlete (fine), no use in AI models. This binds data **obtained through the Strava API**, so Strava-API data is never exposed through our MCP server. For AI analysis of rides, use **Strava's own MCP server**: its policy lets subscribers "access the Strava MCP in connection with their personal use of their own Strava data … and … bring their own AI Application to interact with their own data through the Strava MCP" (subject to the operational requirements on the Strava developer site). The agent connects to both MCP servers and combines them (see "AI access (MCP)"). Fallback if that ever changes: the user's own non-API exports (Strava bulk export, bike-computer FIT files).
- Zwift rides arrive like any other activity, without GPS. Every sport type is in scope (rides, runs, hikes, backcountry ski, …).

**Implementation (milestone 6, built 2026-12-17):** `backend/app/strava.py` (client), `strava_sync.py` (jobs), `strava_api.py` (endpoints), `jobs.py` (queue).

- **Tokens:** stored in `setting` `strava.auth`, encrypted with Fernet (key = SHA-256 of `APP_ENCRYPTION_KEY`), next to the athlete id/name and scope. Refreshed 5 min before expiry under a row lock, in their own DB session. The OAuth `state` is a timestamp signed (HMAC) with the same key, valid 15 min, so no server-side session is needed. The callback requires `activity:read_all` (without it private activities would be missing and the nightly check would drop them).
- **Local development:** Strava accepts `localhost` redirects whatever the callback domain, so the PC's `.env` sets `FITNESS_BASE_URL=http://localhost:8000`; after the callback the app sends the browser on to `http://fitness.localhost:8000/`. The webhook only works on the public site.
- **Queue and priorities:** webhook events queue `strava_fetch` at HIGH priority; backfill and nightly fetches at NORMAL. The worker runs the queue every 20 s.
- **Rate limits:** read limits 100 / 15 min and 1,000 / day (overall 200 / 2,000), read from `X-ReadRateLimit-*` (fallback `X-RateLimit-*`) after every request and kept in `setting` `strava.rate`. NORMAL work stops at 80 % of a window, HIGH may use all of it; a 429 or a used-up window postpones the job to the next window (15-min windows start at :00/:15/:30/:45, the day at 00:00 UTC). About 400 activities a day can be backfilled (2 requests each).
- **Backfill:** lists 200 activities per request and stores the summaries immediately (`raw.resource_state` = 2), so lists and totals are usable within minutes; then fetches each activity's detail + streams (`resource_state` = 3). Summaries never overwrite a detailed row. Started automatically on the first connection; "Import history again" only fetches what is not detailed yet.
- **Nightly check (04:15):** lists the last 7 days; queues fetches for missing or changed activities (name, sport, distance) and deletes local activities no longer on Strava.
- **Webhook events:** ignored unless `owner_id` is the connected athlete and `subscription_id` is ours (still answered 200); `delete` removes the activity at once; an athlete event with `authorized: false` forgets the tokens. The subscription is created after connecting (only when `FITNESS_BASE_URL` is https), or with "Set up" on the fitness page; one per Strava app, so an old address is replaced.
- **Disconnect:** revokes at Strava, forgets the tokens and drops queued Strava jobs; stored activities stay.
- `raw` leaves out `segment_efforts` (~100 kB per ride, unused).
- **Development rule:** real Strava data never goes to an AI model, Claude Code included. Claude builds and tests the fitness side only with made-up activities (`tests/test_strava.py` fakes the Strava API; screenshots use the throwaway test instance) and never queries or screenshots the `activity`/`activity_stream` tables of the dev or production database.

### Glooko export (manual upload)

Uploaded as the zip Glooko produces. Findings from the 90-day sample (24 Aug – 21 Nov 2026, in `samples/glooko/`):

| File | Content | Use |
| --- | --- | --- |
| `cgm_data_N.csv` | Glucose every 5 min, mmol/L, sensor label; split every 20,000 rows | Historical glucose, gap fill |
| `Insulin data/bolus_data_1.csv` | Bolus units + carbs entered | Boluses and carbs |
| `Insulin data/basal_data_1.csv` | Basal segments: start, duration (mostly 10 min), rate U/h | Intraday basal curve (approximate) |
| `Insulin data/insulin_data_1.csv` | Daily basal, bolus, total | Total daily dose |
| `alarms_data_1.csv` | Pump events (occlusion, low battery) | Chart markers |
| `bg_data`, `cgm_carbs_data`, `Manual data/*` | Header only | Ignored |

Parsing rules:

- Skip the BOM and the first metadata line (`Name:…,Date Range:…`); never store the name.
- Identify files by header row, not filename.
- **Timestamps are naive Europe/Zurich local time.** Convert to UTC on import. Evidence: daily totals at 23:00 every day across the DST change; bolus sums per local day match totals within ~0.2 U.
- **DST fall-back hour is ambiguous.** Rows are sorted by naive local time, so the two passes through 02:00–02:59 are interleaved and cannot be told apart (in the sample only 6 of 12 slots have both readings). Glucose readings in that hour are **dropped** (~18 readings/year; an honest gap beats a fake sawtooth). Boluses, basal and pump events there are kept and assigned to the first pass (summer time); daily totals are unaffected. Spring-forward (non-existent) times are converted with the pre-transition offset.
- Drop exact duplicate rows in every file before anything else (7 in the sample).
- Several boluses in the same minute (4 in the sample, e.g. a correction plus a carb bolus) are **merged**: units and carbs summed. Rows with 0 U and no carbs are skipped; 0 g carbs is stored as null.
- Basal segments with identical start and duration but different rates (8 in the sample): first row wins (display only).
- Daily totals carry float noise (`12.199999999999996`); rounded to 0.01 U. The daily row (stamped 23:00) covers the local date it is stamped on.
- Basal reconstructed from segments is ~8% under Glooko's daily basal totals; use daily totals for TDD and splits, segments only for the curve.
- **Daily totals are not always consistent with the detail rows** (3 of 89 days in the sample): on 20 Oct the daily row says 1.06 U total / 0 U bolus while 11.5 U of boluses and 19.4 U of basal segments are present; on 18 Sep and 2 Nov the daily bolus total exceeds the listed boluses by 1.0 and 3.0 U. The import stores what Glooko exports (verified against the raw CSV); the Insulin page should flag days where the daily row and the detail rows disagree.
- Glooko CGM timestamps are the GDH timestamps truncated to the minute (GDH is 21–24 s later in the overlap) with identical values except mmol rounding (±2 mg/dL). This confirms both the UTC conversion and the ±2 min dedup window.
- Carbs come from the bolus file (670 of 686 boluses carry carbs).
- Sensor label varies (`CamAPS Dexcom G7`, `CamAPS Dexcom G6`); keep it per reading.

## Data model

All timestamps are stored as UTC `timestamptz`; glucose is stored as integer mg/dL and converted to mmol/L (÷ 18.016) only for display. Every table has a natural unique key so repeated imports update rows instead of duplicating them.

| Table | Key columns | Other columns | Unique key / notes |
| --- | --- | --- | --- |
| `glucose_reading` | `ts` | `mgdl` int, `source` (gdh, glooko), `sensor` text, `trend` text null | Unique on `ts`. A GDH and a Glooko reading within ±2 min are the same reading; GDH wins (an incoming GDH reading deletes Glooko readings within ±2 min; the Glooko import will skip readings within ±2 min of a GDH one). GDH readings among themselves dedupe on exact `ts` only, since GDH may send one per minute. `trend` = GDH `direction` (Dexcom label); `sensor` is null for GDH |
| `bolus` | `ts` | `units` numeric, `carbs_g` numeric null, `source` | Unique on `ts` |
| `basal_segment` | `ts_start` | `duration_min` int, `rate_u_per_h` numeric | Unique on `ts_start` + `duration_min`; display only |
| `insulin_daily_total` | `local_date` | `basal_u`, `bolus_u`, `total_u` | Unique on `local_date` (Europe/Zurich day) |
| `pump_event` | `ts`, `type` | `device` text | Unique on (`ts`, `type`) |
| `activity` | `strava_id` | `name`, `sport_type`, `start_ts`, `elapsed_s`, `moving_s`, `distance_m`, `elevation_gain_m`, `avg_hr`, `avg_watts`, `trainer` bool, `raw` jsonb | Unique on `strava_id`; `raw` keeps the full Strava payload |
| `activity_stream` | `activity_id` | `time_s` int[], `distance_m`, `altitude_m`, `velocity_ms`, `heartrate`, `cadence`, `watts`, `grade_pct`, `temp_c` (arrays), `latlng` jsonb | One row per activity; arrays aligned by index. Absolute time = `start_ts + time_s` |
| `import_run` | `id` | `kind` (glooko, strava_backfill), `started_at`, `finished_at`, `counts` jsonb, `error` | Audit trail for uploads and backfills |
| `setting` | `key` | `value` jsonb, `updated_at` | Target range, Strava tokens (encrypted), worker heartbeat (`worker.heartbeat`), etc. |
| `job` | `id` | `kind`, `payload` jsonb, `status` (queued, running, done, failed), `priority` (higher first; added in `0005`), `attempts`, `run_after`, `created_at`, `started_at`, `finished_at`, `error` | Work queue for the worker (`backend/app/jobs.py`); indexed on (`status`, `run_after`). Retries with 2, 4, 8… min delays, `failed` after 5 attempts; done jobs pruned after 7 days |
| `infusion_set_change` | `id` | `ts`, `note` text null, `created_at` | Recorded by hand (button or backdated form); indexed on `ts`. Added in migration `0002` |
| `note` | `id` | `ts`, `text` (≤ 500 chars), `created_at` | Free-text notes ("something particular happened"); indexed on `ts`. Added in migration `0003` |
| `cheese` | `id` | `year`, `day` (1–24), `name`, `grade_alex`, `grade_harry` (numeric 0–10 in half points, null = not graded), `comment`, `origin` (free text, e.g. `CH`), `created_at`, `updated_at` | Cheese advent calendar; unique on (`year`, `day`). Each year's calendar link is in `setting` under `cheese.calendar_urls` (`{"2025": "https://…"}`). Added in migration `0004` |

`activity` also has `fetched_at` (last time the worker fetched it from Strava; used for "last Strava sync" in health). Constraint names follow a naming convention (`pk_<table>`, `ck_<table>_<name>`, …) set on the SQLAlchemy metadata, so autogenerated migrations stay consistent. Schema lives in `backend/app/models.py`; migrations in `backend/alembic/versions/`.

Why streams as arrays: a 3-hour ride is ~10,800 points per channel; one row with arrays loads in a single query and maps directly to chart series. Glucose for an activity is a range query on `glucose_reading` (start − 1 h to end + 6 h).

## Backend API and jobs

One FastAPI app serves the API and the built frontend; a worker process (same image) runs scheduled and queued jobs.

**Public endpoints** (bypass Cloudflare Access, protected by their own secret)

| Method | Path | Caller | Behaviour |
| --- | --- | --- | --- |
| POST | `/api/v1/entries` | GDH | Verify `api-secret` (SHA1 hex of the trimmed secret, case-insensitive; always `401` while `NS_API_SECRET` is unset); store readings; answer `200` with `[]` on success, `401` on bad secret, `422` on malformed JSON. Single unusable entries (non-`sgv` type, value outside 10–1000 mg/dL, no timestamp) are skipped and logged without failing the batch |
| GET | `/strava/webhook` | Strava | Verify `hub.verify_token`; echo `{"hub.challenge": …}` |
| POST | `/strava/webhook` | Strava | Queue a fetch job for the activity id; answer `200` within 2 s |

**Private endpoints** (behind Cloudflare Access login)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/glucose?from=&to=` | Readings for the chart (downsampled for long ranges) |
| GET | `/api/glucose/latest` | Current value, trend, minutes since last reading |
| GET | `/api/metrics?from=&to=` | Metrics block for a window (see Metrics) |
| GET | `/api/agp?from=&to=` | Percentiles 5/25/50/75/95 per 15-min slot of day |
| GET | `/api/insulin?from=&to=` | Boluses, carbs, basal segments, daily totals |
| GET | `/api/activities?year=` | Activity list with summary fields |
| GET | `/api/activities/{id}` | Activity, streams, aligned glucose, glucose summary |
| GET | `/api/stats/year?year=` | YTD distance, elevation, time, count; same date last year |
| POST | `/api/import/glooko?filename=` | Upload a Glooko zip as the raw body with `Content-Type: application/zip` (or `application/x-zip-compressed`); anything else is 415, so cross-site forms can't trigger it (no CSRF). Max 50 MB. Returns the `import_run` (counts incl. file name); 422 with a message for unreadable files (the failed attempt is still logged). The CLI (`python -m app.glooko <zip or ->`) still works |
| GET | `/api/import/runs?limit=` | Import history, newest first |
| GET | `/api/data/summary` | Per source: count and first/last timestamp (GDH glucose, Glooko glucose, boluses, basal, pump alarms; daily totals by date); last reading age; glucose gaps > 30 min in the last 7 days (an ongoing gap has `to: null`) |
| GET | `/strava/connect`, `/strava/callback` | OAuth flow (behind Access) |
| GET | `/api/strava/status` | Connection, webhook, activity counts and dates, backfill progress, queue, rate-limit pause (no activity data) |
| POST | `/api/strava/backfill` | Start the history backfill (JSON body required, like all three actions) |
| POST | `/api/strava/webhook` | Create the webhook subscription (public site only) |
| POST | `/api/strava/disconnect` | Revoke access, forget tokens; activities stay |
| GET | `/api/infusion-sets/status` | Last change, interval, due time, seconds until due (negative = overdue) |
| GET | `/api/infusion-sets?from=&to=` | Changes in the window (all changes when both are omitted) with days since the previous change; stats (count, mean/median/min/max days, late = worn > interval + 1 h) |
| PATCH | `/api/infusion-sets/{id}` | Edit `{ts?, note?}` (`""` clears the note); 409 if another change is within ±30 min of the new time; future times refused |
| POST | `/api/infusion-sets` | Record a change `{ts?, note?}` (default now). JSON only. A change within ±30 min of an existing one returns that one (`created: false`, double-press guard); future times refused |
| DELETE | `/api/infusion-sets/{id}` | Remove a change (undo, mistakes) |
| GET | `/api/notes?from=&to=` | Notes in the window, oldest first (all notes when both are omitted) |
| POST / PATCH / DELETE | `/api/notes`, `/api/notes/{id}` | Add `{ts?, text}` (default now), edit `{ts?, text?}`, delete. Text trimmed, 1–500 chars; future times refused |
| GET | `/api/cheese` | Every cheese (by year, day) and `calendar_urls`; the frontend filters, sorts and averages (24 rows a year) |
| PUT / DELETE | `/api/cheese/{year}/{day}` | Open or edit a door (whole entry replaced: `{name, grade_alex?, grade_harry?, comment?, origin?}`; name 1–100 chars, grades 0–10 in half points), or clear it. Year 2000–2100, day 1–24 |
| PUT | `/api/cheese/calendars/{year}` | `{url}`: where that year's calendar came from (`""` clears it) |
| GET / PUT | `/api/settings` | User settings; currently `infusion_set_interval_days` (1–14, half days; default 3), stored in `setting` as `infusion_set.interval_days` |
| GET | `/api/health` | DB reachable, last reading age, last Strava sync, worker alive (heartbeat < 90 s). `503` only if the DB is unreachable (it is the app's Docker healthcheck) |
| GET / POST | `/mcp` | MCP server for AI agents (Streamable HTTP, stateless JSON). Behind its own Access app with Managed OAuth; see "AI access (MCP)" |

**Worker jobs**

- `strava_fetch {id}`: queued by the webhook (HIGH), backfill and nightly check; fetch activity + streams, upsert.
- `strava_backfill {page, run_id}`: page through history, throttled by Strava's rate-limit headers; resumable (see "Strava").
- `strava_reconcile`: queued nightly at 04:15 local.
- `glooko_import(file)`: parse and upsert, run inline (90 days ≈ 37k rows in a few seconds), all-or-nothing in one transaction; every attempt is logged in `import_run` with counts or the error. Code: `backend/app/glooko.py`.
- Nightly: Strava reconciliation (catch missed webhooks, last 7 days) and database backup.

- Every 30 s: heartbeat into `setting` (`worker.heartbeat`).

Scheduling: APScheduler 3.x inside the worker; queue = the `job` table (no Redis needed at this scale).

Implementation: synchronous SQLAlchemy 2 with psycopg 3 (simpler than async; enough for one user). Python dependencies managed with `uv` (`backend/pyproject.toml`, `backend/uv.lock`).

## Metrics

All metrics are computed server-side in Python over the selected window (presets 24 h, 7, 14, 30, 90 days, custom), using international consensus thresholds in mmol/L. Ranges are configurable in settings.

| Metric | Definition | Target (consensus) |
| --- | --- | --- |
| Time very low (TBR2) | % readings < 3.0 | < 1% |
| Time low (TBR1) | % readings 3.0–3.8 | < 4% (incl. very low) |
| Time in range (TIR) | % readings 3.9–10.0 | > 70% |
| Time in tight range (TITR) | % readings 3.9–7.8 | > 50% (emerging) |
| Time high (TAR1) | % readings 10.1–13.9 | < 25% (incl. very high) |
| Time very high (TAR2) | % readings > 13.9 | < 5% |
| Mean glucose | mean, mmol/L | — |
| GMI (estimated HbA1c) | from mean, in % and mmol/mol | < 7% / 53 mmol/mol |
| SD | standard deviation, mmol/L | — |
| CV | SD / mean × 100 | ≤ 36% |
| GRI | Glycemia Risk Index, 0–100 | lower is better |
| LBGI | Kovatchev low blood glucose index | < 2.5 (bands: < 1.1 minimal, 1.1–2.5 low, 2.5–5 moderate, > 5 high) |
| HBGI | Kovatchev high blood glucose index | < 4.5 (bands: < 4.5 low, 4.5–9 moderate, > 9 high) |
| Coverage | time covered by readings (each counts up to 5 min) / window length; time-based so 1-min GDH readings can't push it over 100% | ≥ 70% |
| Low episodes | count of periods < 3.9 for ≥ 15 min | — |
| High episodes | count of periods > 13.9 for ≥ 15 min | — |

Insulin-need indicators (frontend `stats.ts`, Insulin tiles; added 2026-11-23). A measured insulin sensitivity factor needs clean correction boluses (no carbs or other bolus for ±3 h, high start, readings 3 h later): only **1** such case in ~3 months of data, and CamAPS lowers basal after corrections, which distorts the drop. So the dashboard shows proxies instead, over days with consistent Glooko totals; neutral in compare mode:

| Indicator | Definition |
| --- | --- |
| Insulin per 10 g carbs | Σ total daily insulin ÷ Σ carbs entered × 10 (days with carbs) |
| Estimated ISF | "100 rule": 100 ÷ average total daily dose, mmol/L per U; an estimate from TDD, not a measurement |
| Basal per day | average basal delivered by CamAPS (daily totals) |

Formulas:

- GMI (%) = 3.31 + 0.02392 × mean glucose (mg/dL); GMI (mmol/mol) = 12.71 + 4.70587 × mean glucose (mmol/L)
- GRI = min(100, 3.0 × %very low + 2.4 × %low + 1.6 × %very high + 0.8 × %high)
- f(BG) = 1.509 × [(ln BG_mg/dL)^1.084 − 5.381]; r = 10 f²; LBGI = mean of r where f < 0 (0 otherwise); HBGI = mean of r where f > 0 (0 otherwise)

Time-in-range percentages are time-weighted (each reading counts for the gap to the next, capped at 15 min) so gaps and the 1-minute readings GDH may send do not skew them.

Extras for later: overnight-only TIR (00:00–06:00), day-of-week and hour-of-day heatmaps. Exercise-related glucose figures belong to the fitness dashboard, not here.

## Frontend

A Vue 3 + TypeScript single-page app built with Vite and served by FastAPI. Charts: ECharts via `vue-echarts` (zoomable time axes, synced y-axes). Controls: plain HTML. Data fetching: TanStack Query for Vue (previous data held, dimmed, while a new window loads). Code: `frontend/`.

Chart conventions (implemented in milestone 5):

- **Overview chart** (the glucose history chart, titled "Overview"): one overlaid plot (changed 2026-11-22 from four stacked strips, which made correlations hard to see), each layer switchable (Glucose, Bolus & carbs, Basal, Set changes, Notes, Pump alarms; remembered per browser). Notes are aqua pins just above the glucose line (labels = first ~24 characters when zoomed to ≤ 2 days; full text, HTML-escaped, in the tooltip); "+ Add note" in the chart header opens an inline form (time prefilled with now). Carbs are entered with the bolus on the pump, so each bolus row is **one** marker (merged 2026-11-22): ▼ 0.9 mmol/L below the glucose line at its time, area grows with the insulin dose, label "25 g · 2.5 U" (or just units / just carbs) when zoomed to ≤ 2 days, overlapping labels hidden. To avoid the dual-axis trap, boluses have no y-scale of their own. Basal (U/h) is the only second scale: a translucent band confined to the bottom quarter, axis on the right. The tooltip is built from the data: glucose, active basal, and boluses within ~1% of the visible width (≥ 5 min; up to 3, nearest first), e.g. "Bolus: 2.5 U for 25 g carbs at 07:25". Target band 3.9–10.0 always shown.
- Otherwise no dual y-axes; the fitness overlay (milestone 7) should follow the same pattern: events as markers on the glucose line, a continuous second measure only in its own confined band.
- Fixed entity colours (light/dark): glucose blue, bolus orange, carbs aqua, basal amber; same everywhere.
- Glucose ranges use a diverging scale: dark red / red (lows) | neutral grey (in range) | amber / dark amber (highs). Red/green was rejected: green next to red fails colour-blind separation. Light and dark steps were validated separately (colour-blind and normal-vision separation pass); range colours always come with labels and values.
- The AGP is only drawn for windows of 7 days or more (14 recommended); it has a table view. The time-in-ranges list doubles as its table.
- API values are mg/dL; the frontend converts to mmol/L (`src/units.ts`). Long windows (> 14 days) get averaged glucose (30 min for 90 days) to keep ~5,000 points.
- Theme: per-device setting in the Settings dialog, **Dark (default)**, Light or Automatic (follow the device's `prefers-color-scheme`); stored in localStorage (`haricot.theme`; all browser settings use the `haricot.` prefix, older `glucose.` keys are moved once on load), applied as `data-theme` on `<html>` by an inline script in `index.html` before the app loads (no flash). CSS dark tokens live under `:root[data-theme='dark']` and, for Automatic, under the media query with `:root:not([data-theme])`; chart colours follow via `isDark` in `src/theme.ts`.

The app has two dashboards plus a data page. The **glucose dashboard** holds all glucose and insulin data. The **fitness dashboard** reuses its components (glucose chart, insulin and carb markers, basal strip) for an activity's time window and overlays Strava data on top. Building those as shared Vue components, each taking a time range, keeps the two pages consistent.

| Section | Page | Contents |
| --- | --- | --- |
| Glucose dashboard | Dashboard (`/`) | One page for all statistics (Overview and Insulin merged on 2026-11-22). Top: current value + trend + age, infusion set status card with "Set changed now" / "Changed earlier…". Then the time window (24 h … 90 d, custom). Then **Statistics**: all statistic tiles in one grid (`frontend/src/stats.ts`: 15 glucose, 4 insulin, 4 infusion set), with **type filter buttons** (Glucose · Insulin · Infusion sets; remembered per browser) that show/hide individual tiles only. **Compare mode** (toggle next to the window): period A = the selected window, period B = "Previous period" (same length right before A) or custom dates. Each tile then shows A, B and Δ = A − B (percentages in percentage points); tiles with a better direction (e.g. TIR higher, time low lower, CV lower) say "✓ better" / "▲ worse", others show a neutral Δ; shortest/longest shows values only; basal/bolus compares the basal share. While comparing, all charts are hidden (they show one period). Directly below the statistics (when not comparing): the **Overview** chart (own layer toggles, "+ Add note"). Then: time in ranges + AGP, and one **Insulin** section (insulin per day + carbs per day, daily values table; the Glooko mismatch notice, markers and diagnostic columns were removed at the user's request, mismatching days are still left out of the averages). **Every section is collapsible** (Statistics, Overview, Time in ranges, Daily pattern, Insulin): the title is a toggle with a chevron, state remembered per device (`frontend/src/collapse.ts`, localStorage `glucose.collapsed`); collapsed sections don't render their content. `/insulin` redirects here. (A "days each set was worn" chart was tried and removed at the user's request.) |
| Fitness dashboard | Activities | Year selector; YTD tiles (distance, elevation, moving time, count) with delta vs same date last year; cumulative distance by day-of-year, this year vs previous years; activity list with sport icon, distance, elevation and a glucose mini-summary (start, min, end) |
| Fitness dashboard | Activity detail | Glucose chart, bolus/carb markers and basal strip for the ride window (− 1 h to + 6 h), with Strava streams overlaid on a shared time axis: heart rate, power, speed, altitude/grade, cadence; selectable series; map for outdoor rides; glucose summary (at start, min, drop rate, 2 h / 6 h after) |
| Glucose dashboard | Entries (`/entries`; `/infusion-sets` redirects) | Managing what is entered by hand, no statistics. **Infusion sets**: status card with "Set changed now" (15 s Undo instead of a confirm dialog) and "Changed earlier…"; backdated entry form with note; full history with inline edit of time and note, and delete (second click confirms). **Notes**: add (any past time), full list with inline edit and two-click delete |
| All pages | Reminder | Banner on pages without the status card when a change is due within 12 h (amber ●) or overdue (red ▲, with how long); browser tab title gets "▲ Set change overdue" while overdue. Set changes are also a switchable layer on the glucose chart |
| All pages | Settings | Gear icon in the top bar opens a settings dialog (native `<dialog>`): theme (per device, applies immediately) and infusion set change interval (server-side) |
| Data | Data (`/data`) | Built 2026-11-22. Glooko import (drag & drop or file picker, result table: in file / new / updated / skipped because GDH had it; on failure "nothing was changed"); data status per source with date ranges, last GDH reading, a hint when Glooko insulin data is ≥ 2 days old, glucose gaps > 30 min in the last 7 days; import history. Strava status lives on the fitness side instead (its OAuth callback is there) |
| Fitness dashboard | Start page (`/`) | Built 2026-12-17 (milestone 6): Strava card (Connect with Strava; account; webhook state with "Set up"; activity count and date range, last sync; history import progress, rate-limit pause, failed fetches; "Import history again"; two-click Disconnect) and a placeholder for the dashboard |

Development: Vite dev server on the PC (`cd frontend; npm install; npm run dev`, needs Node LTS) proxies `/api` to FastAPI on `127.0.0.1:8000`, so the frontend hot-reloads while the backend runs in Docker. Without local Node, build in a container: `docker run --rm -v ${PWD}/frontend:/app -v haricot-fe-node-modules:/app/node_modules -w /app node:24-alpine npm run build`. The Docker image builds the frontend in its own Node stage and FastAPI serves it (SPA fallback to `index.html`).

Backend development: `docker-compose.dev.yaml` (enabled on the PC via `COMPOSE_FILE` in `.env`) mounts `backend/app` and `backend/alembic` into the containers, runs uvicorn with `--reload`, and publishes Postgres on `127.0.0.1:5433`. Tests (`uv run pytest` in `backend/`) create a separate `haricot_test` database there, apply the Alembic migrations, and hit the API through FastAPI's TestClient.

## Cheese advent calendar

Added 2026-12-17. Every December we (Alex and Harry) open a 24-door cheese advent calendar and grade each cheese 0–10 (half points allowed). It used to be a spreadsheet per year (2024–2026); `cheese.haricot.dev` replaces it. Same app, database and Access setup as the other sides; the frontend chooses the side by hostname and has its own warm palette (`frontend/src/cheese.css`, keyed on `data-site="cheese"`, light and dark).

Decisions (2026-12-17): only Alex's and Harry's grades are kept (guest tasters of 2024/2025 were dropped on import); access stays "Only me" (we enter grades together); doors in order 1–24 (first built scattered like a real calendar; changed to plain order on 2026-12-17 at the user's request); always 24 doors.

| Page | Contents |
| --- | --- |
| Calendar (`/`, `/2025`) | Year chips with ‹ › arrows (swipe on phones). Years = every year with cheeses plus the current year, so a new season needs no change; `/` shows the current year in December (or once it has cheeses), otherwise last year's with an "opens in N days" teaser. Summary: doors opened, Alex ⌀, Harry ⌀, best cheese, calendar link. 24 doors in reading order 1–24, 6 × 4 on wide screens, 4 × 6 on phones. Door states: opened (name, both grades, ★ for the year's top 3, door folded back), today (glowing), ready (past, not yet entered), locked (future: dimmed with 🔒; tap shows "opens in N days" with "Open anyway"). Opening a door swings it open and shows the editor: name, grade pickers 0–10 with +½ (tap the chosen number again to clear), comment, optional origin; existing doors can be cleared (two clicks) |
| Cheeses (`/cheeses`) | All cheeses with filters in the URL (`q`, `years`, grade range on Together / Alex / Harry, `origin`) and sorting (together, Alex, Harry, disagreement, date, name; high/low first). Summary (count, averages, % within 1 point of each other); "Alex vs Harry" scatter (one dot per pair of grades, area = number of cheeses, dashed agreement diagonal; tap a dot to list those cheeses); per-year averages table with each year's best; ranked list with an Alex and a Harry bar per cheese (numbers always shown) and the comment; tap a row to edit |

"Together" = mean of the grades given (one grade alone counts). Colours: Alex = categorical violet, Harry = categorical orange (validated with the dataviz validator against both cheese surfaces).

Importing the old spreadsheets (CSV export per year): `python -m app.cheese_import <year> <file.csv | ->` (`backend/app/cheese_import.py`). It reads the `Cheese`, `Alex`, `Harry`, `Comments` columns by header and ignores the others; the day is the row position (the date column mixes formats); rows without a name are skipped; a trailing two-letter country code becomes the origin; a link below the doors becomes the calendar URL. Re-running updates the same doors. The 2024–2026 sheets are in `samples/cheese/` (not committed).

Not exposed through the MCP server (nobody asked; it is diabetes-only).

## AI access (MCP)

Decided 2026-11-22; milestone 9. Instead of building an AI agent into the app, the app exposes its data as an **MCP server**, so any MCP-capable agent (claude.ai connectors on web and phone, Claude Desktop, Claude Code, API-based agents) can query it from anywhere. The models run at the provider; the Pi only answers tool calls.

**Where it runs:** on the Pi, inside the existing `app` container, as a Streamable HTTP MCP endpoint at `/mcp` on the public hostname (no separate service). A local stdio server on the PC was considered and rejected: it only works from that PC.

**Authentication (decided 2026-11-29): Cloudflare Access Managed OAuth.** Access itself is the OAuth authorization server for MCP clients (RFC 8414/9728 discovery, dynamic client registration, PKCE; open beta since 2026-04). The app holds no OAuth code:

- `/mcp` stays **behind Access** (no bypass), in its own self-hosted Access application for `diabetes.haricot.dev/mcp` with policy `Only me` and Managed OAuth on. The whole-host application is unchanged, so browsers keep the normal login.
- To non-browser clients without a token, Access answers **401 with `WWW-Authenticate`** pointing to its OAuth metadata, never a redirect. The client registers itself, the owner logs in once with the One-time PIN in the browser, and the client then calls `/mcp` with an opaque Access token. Access turns it into the usual signed `Cf-Access-Jwt-Assertion` for the origin.
- The app checks that JWT exactly like every private endpoint (`require_access` in `app/auth.py`: signature, AUD, `ALLOWED_EMAIL`), so the MCP app's AUD tag must be in `CF_ACCESS_AUD`. If the check fails, the answer is a 403, not a redirect.
- Token lifetimes are set in the Access application: access token 15 min, grant session (refresh) 2 weeks. Revoke by revoking the user's sessions in Zero Trust or by turning Managed OAuth off.
- Every tool call is logged in the app log (tool, arguments, outcome, duration), and each `/mcp` request is logged with the caller's email. There is no rate limiting in the app: only the owner gets through Access.
- Fallback, if Managed OAuth stops working with a client: an in-app authorization server (the `mcp` SDK has the provider interface) with `/oauth/authorize` behind Access and the other OAuth endpoints bypassed. The tools would stay the same.

**Implementation:** `backend/app/mcp_server.py`, official `mcp` Python SDK 2.x (`MCPServer`), Streamable HTTP, **stateless, plain JSON responses** (no sessions or SSE streams to hold on the Pi). It runs inside the FastAPI app: the session manager runs in the app's lifespan, and `/mcp` is a raw ASGI route registered before the SPA fallback. Sync tools run in threads and each opens its own DB session. The dashboard statistics are ported to Python in `backend/app/stats.py`, mirroring `frontend/src/stats.ts` tile by tile; keep the two in sync. `metrics.episodes()` feeds both the episode counts and `find_episodes`. The server's `instructions` tell the agent about the data sources, units, the insulin data lag and the Glooko caveats.

**Data exposed:** read-only (all tools annotated `readOnlyHint`), glucose in mmol/L (1 decimal), times as Europe/Zurich ISO 8601 with offset, compact column/row tables. Inputs take ISO dates (`2026-11-01` = local midnight) or datetimes (naive = local time) and `now`. Windows are half-open, and each tool has a default window and a maximum. The tools reuse the dashboard's functions so numbers match.

| Tool | Returns |
| --- | --- |
| `get_current()` | Now, latest glucose (trend, 5-min change, age), infusion set status, how far each source reaches (`insulin_data_until`: insulin comes from manual Glooko exports and lags) |
| `get_statistics(start, end)` | All dashboard statistics (glucose, insulin, infusion sets) with unit, target, `meets_target`, better direction. Default 14 d, max 400 |
| `compare_periods(a_start, a_end, b_start, b_end)` | A, B, Δ = A − B (percentage points for %) and verdict better / worse / no change |
| `get_daily_summary(start, end)` | One row per local day: TIR/below/above, mean, CV, episodes, coverage, Glooko daily insulin, carbs, consistent flag. Default 14 d, max 120 |
| `get_glucose(start, end, resolution_minutes)` | Raw readings `[time, mmol, trend]` or local-midnight-aligned buckets `[start, mean, min, max]`. Automatic resolution targets about 600 points, cap 3,000. Default 24 h |
| `get_daily_pattern(start, end)` | AGP percentiles 5/25/50/75/95 per 15 min of the local day |
| `get_insulin(start, end, include_basal)` | Boluses with carbs, daily totals with consistent flag, pump alarms. Basal as merged runs of equal rate, by default only for windows ≤ 3 days (CamAPS changes the rate about every 10 min) |
| `find_episodes(kind, start, end, limit)` | `low` < 3.9, `very_low` < 3.0, `high` > 13.9, `above_range` > 10.0, each ≥ 15 min. Per episode: duration, nadir/peak, glucose 1 h before, boluses/carbs 4 h before, notes −3 h…+1 h, set age, pump alarms 6 h before |
| `get_window_context(start, end)` | Everything for ≤ 3 days in one call: summary (start/end/min/max/mean glucose, TIR, steepest 15-min drop in mmol/L per hour, bolus/carbs/basal totals, set age), every reading, boluses, basal runs, notes, set changes, pump alarms. Made for activity windows from Strava's MCP (start − 1 h to end + 6 h) |
| `list_notes(start, end)`, `list_set_changes(start, end)` | Manual entries; no window = all. Set changes include days since the previous one and wear statistics |

`query_sql` (ad-hoc read-only SQL through a dedicated Postgres role) is not built. Add it only if the tools above turn out to be too narrow.

- **Never exposed:** Strava-API data (activities, streams), secrets/settings, the `setting`/`job` tables.
- **Rides:** the agent gets activities from **Strava's official MCP server** (allowed for subscribers' own data with their own AI application) and asks ours for the matching glucose/insulin context, typically via `get_window_context`. Our server never relays Strava data.
- Writes (e.g. `add_note`) are out of scope at first; if added later, explicit and narrow.
- Privacy: every tool call sends health data to the AI provider the user connects; that is the user's choice per agent.
- Medical: agent output is informational; therapy changes go through the care team.

## Deployment

One compose file runs unchanged on the Windows PC (prototype) and the Raspberry Pi (production); only `.env` differs.

| Service | Image | Role |
| --- | --- | --- |
| `cloudflared` | `cloudflare/cloudflared` | Outbound tunnel; routes the public hostname to `http://app:8000` |
| `app` | our image (Python 3.12 + built frontend) | FastAPI on port 8000: API, webhooks, static frontend |
| `worker` | same image, different command | Strava fetch/backfill, imports, nightly jobs |
| `db` | `postgres:16` | Data on a named volume (Pi: on the external USB SSD, not an SD card) |
| `cloudflared` | `cloudflare/cloudflared` | compose profile `tunnel`: runs only where `.env` has `COMPOSE_PROFILES=tunnel`, i.e. production |

**Environments** (decided 2026-11-28: only production is reachable from the internet)

| | Development | Production |
| --- | --- | --- |
| Machine | Windows PC, Docker Desktop | Raspberry Pi 3 Model B+ (1 GB RAM), 64-bit Raspberry Pi OS Lite, booting from the Intenso TX100 USB-C SSD; hostname `haricot-pi` |
| Reachable at | **locally only**: `http://127.0.0.1:8000`, Vite dev server on `:5173` (no Access login; `ALLOW_LOCAL_WITHOUT_ACCESS`) | `diabetes.haricot.dev` (diabetes side, GDH uploads) and `fitness.haricot.dev` (fitness side, Strava callback and webhook), behind Cloudflare Access |
| Tunnel | none (the PC tunnel `glucose-dev` served the public addresses until the switch to the Pi on 2026-11-28) | `haricot-pi` (`COMPOSE_PROFILES=tunnel`) |
| GDH, Strava webhook | never (each has one target: production) | yes |
| Data | its own database: test data, or a copy restored from a production backup when current data is needed | the live data |
| Images | built locally | built multi-arch (`docker buildx`, amd64 + arm64) |

**Raspberry Pi 3 B+ notes** (decided 2026-11-22)

- Sizing: measured on the PC, the stack uses ~215 MB RAM (app 86 MB incl. dev reloader, db 57, worker 52, cloudflared 21) and near-idle CPU; fits in 1 GB alongside the OS.
- OS and data on the external HDD (USB boot, no SD card); swap file on the HDD as headroom.
- HDD must be self-powered or on a powered hub (Pi 3 B+ USB budget ~1.2 A); official 2.5 A PSU.
- Never build on the Pi: images built on the PC with `docker buildx` for arm64, shipped via a private registry or `docker save | ssh pi docker load`.
- Postgres tuned small (e.g. `shared_buffers=64MB`). USB 2.0 and Ethernet share ~300 Mbit/s: fine for this load.
- The MCP server (milestone 9) runs on the Pi inside the existing `app` container; models and agents run at the AI provider, never locally. Expected cost: ~10–30 MB more RAM, tool calls in the millisecond-to-sub-second range (heaviest: 90-day statistics over ~26k readings).

**Cloudflare Access**

Set up 2026-11-22 (moved forward from milestone 8, before any endpoint returns health data); first on `glucose-dev.haricot.dev`, then split into two hostnames:

| Access application | Hostname / path | Policy |
| --- | --- | --- |
| Diabetes (whole host) | `diabetes.haricot.dev`, empty path | `Only me` |
| Fitness (whole host) | `fitness.haricot.dev`, empty path | `Only me` |
| GDH upload | `diabetes.haricot.dev/api/v1/entries` | `Public (bypass)` |
| Strava webhook | `fitness.haricot.dev/strava/webhook` | `Public (bypass)` |
| Cheese (whole host) | `cheese.haricot.dev`, empty path | `Only me` (planned 2026-12-17; its AUD goes into `CF_ACCESS_AUD`) |

The Strava OAuth callback (`fitness.haricot.dev/strava/callback`) stays behind Access: it is reached by my own browser right after logging in to Strava. Each whole-host application has its own AUD tag; `CF_ACCESS_AUD` lists all of them, comma-separated (the app accepts a token for any listed AUD). Editing an application's domains keeps its AUD; creating a new application means adding its AUD (the `kid=` parameter of the login redirect). The frontend picks the side by hostname (`frontend/src/site.ts`): `fitness.*` shows the fitness side (a placeholder until milestone 7), `cheese.*` the cheese advent calendar, everything else the diabetes side. The web app manifest (`/manifest.webmanifest`) is named and iconed the same way (`frontend/public/icons/<side>.svg`, PNGs rendered from it with `rsvg-convert`). Locally, `http://cheese.localhost:8000` shows the cheese side (browsers resolve `*.localhost` to 127.0.0.1).

**Changing the hostname safely** (GDH follows redirects, see below): add the new hostname to the tunnel and to all three Access applications **alongside** the old one; check that `POST https://<new>/api/v1/entries` returns 401 (not 302); only then change GDH's URL (this resets its upload marker, so it re-sends 24 h, harmlessly); check a new `GDH upload:` log line; then remove the old hostname from tunnel and Access.

- Login method: One-time PIN (Zero Trust → Integrations → Identity providers; not added automatically for new organisations).
- Reusable policies (Access controls → Policies): `Only me` (Allow, my email, 1-month session) and `Public (bypass)` (Bypass, Everyone).
- Application for the whole hostname (empty path) with `Only me`; separate applications for paths `api/v1/entries` and `strava/webhook` with `Public (bypass)`. The more specific path wins. Bypassed requests are not logged by Cloudflare; the app's own secrets protect them.
- Verified: `/api/health` and `/` redirect (302) to the Access login; `POST /api/v1/entries` reaches the app (401 without secret); `/api/v1/entriesX` is still protected.
- **GDH follows redirects** (Android HttpURLConnection turns a redirected POST into a GET), so a missing bypass makes GDH treat the Access login page (200) as a successful upload and drop those readings. Happened once during setup (one reading lost). After any Access or tunnel change, check `POST /api/v1/entries` returns 401, not 302.
- The app validates the `Cf-Access-Jwt-Assertion` header on every private endpoint (`backend/app/auth.py`): RS256 signature against the team's public keys, AUD tag of the main application, issuer, and `ALLOWED_EMAIL`. Missing configuration fails closed (403). Requests without a `CF-Ray` header (only possible from the host itself, since the port is bound to 127.0.0.1) are accepted only when `ALLOW_LOCAL_WITHOUT_ACCESS=true`, set in the dev compose file only. Exempt: `/api/v1/entries`, `/strava/webhook` (own secrets) and `/api/health` (Docker healthcheck).

**Secrets** (in `.env`, never committed; see `.env.example`): `TUNNEL_TOKEN`, `NS_API_SECRET`, `STRAVA_CLIENT_ID`, `STRAVA_CLIENT_SECRET`, `STRAVA_VERIFY_TOKEN`, `POSTGRES_PASSWORD`, `APP_ENCRYPTION_KEY` (for stored Strava tokens).

**Backups** (revised 2026-11-28: manual off-site copy instead of rclone; implemented in milestone 8)

- Nightly at 03:30 local the worker runs `pg_dump -Fc` (`backend/app/backup.py`; `postgresql-client-16` from the PostgreSQL apt repository, matching the server) into `backups/daily/haricot-YYYY-MM-DD.dump`; the first of each month is also kept in `backups/monthly/`. Retention 14 daily + 12 monthly. If the newest backup is older than 26 h when the worker starts (machine was off), it runs one right away. Written to a `.tmp` file and renamed, so a failed dump never replaces a good one.
- Location: `./backups` next to the compose file, mounted into the worker (read-write) and the app (read-only); on the Pi `~/haricot/backups` on the SSD, next to the deploy script's pre-deploy dumps.
- Off-site: **manual**. The Data page has "Download latest backup" (`GET /api/backups/latest`, behind Access) and reminds after 30 days without a download; the user puts the file in Proton Drive (end-to-end encrypted). Rejected: rclone `protondrive` (unofficial backend, would need the account password and TOTP secret on the Pi, so a separate paid Proton account); PC pulling into the Proton Drive app's folder (more moving parts than needed for a ~200 KB file).
- Not encrypted with `age`: on the Pi the files sit next to the database they copy, and the off-site copy is in an end-to-end encrypted drive; no key that could be lost along with every backup.
- `/api/health` reports `backup.age_s` / `backup.ok`; the Data page shows the latest backup, how many are kept, the last download, and a warning when the nightly backup is stale.
- Restore (tested 2026-11-28, identical row counts): `createdb` a scratch database, `pg_restore --no-owner -d <db> haricot-YYYY-MM-DD.dump`; to replace production: stop app and worker, `pg_restore --clean --if-exists --no-owner -d haricot`, start again.

**Migrations:** Alembic, run automatically on `app` start (`alembic upgrade head` before uvicorn).

**Start order:** `db` healthy (pg_isready) → `app` runs migrations and becomes healthy (`/api/health`) → `worker` and `cloudflared` start. `app` is also published on `127.0.0.1:8000` for local access and the Vite dev proxy.

**Moving prototype data to the Pi:** `pg_dump` on the PC, restore on the Pi, then switch the GDH URL to the Pi hostname.

## Risks, open questions and milestones

**Risks**

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Backend offline > 24 h (Pi, power, internet) | GDH readings lost for that period | `/api/health` check; Glooko import fills gaps |
| GDH notification reader breaks after a CamAPS update | No live data | Glooko import as fallback; watch GDH releases |
| Cloudflare Access misconfigured for `/api/v1/entries` | GDH follows the redirect to the login page, sees 200, silently drops readings | Re-test the endpoint after every Access change; recover by toggling GDH's URL (re-sends 24 h) or a Glooko import |
| Strava changes API terms or pricing again | Fitness dashboard stops syncing | Store raw activity + streams locally; FIT files from Strava bulk export as fallback source |
| Glooko export format changes | Import fails | Header-based parsing, clear error per file, `import_run` log |
| SD card / disk failure on the Pi | Data loss | DB on SSD; nightly backups on the SSD; off-site copy downloaded to Proton Drive (Data page reminds after 30 days) |
| Health data exposed publicly | Privacy | Cloudflare Access on everything except the two secret-protected endpoints; `/mcp` behind Access too (Managed OAuth), JWT checked in the app |

**Open questions**

- [ ] Strava API access: Premium member, which should meet the subscription requirement; confirm when creating the API app.
- [x] Rides for AI analysis: via Strava's official MCP server, combined by the agent with ours (2026-11-22). Check Strava's MCP operational requirements (auth, rate limits) when setting it up.
- [x] MCP OAuth implementation: Cloudflare Access Managed OAuth in front, no OAuth code in the app (2026-11-29; see "AI access (MCP)"). Still to confirm with real clients: a path-scoped Access app (`/mcp`) with Managed OAuth, claude.ai and Claude Code completing the flow.
- [x] Frontend stack: decided (Vue 3, ECharts; PrimeVue dropped for licensing).
- [x] Glucose dedup window between GDH and Glooko: ±2 min confirmed on real overlap (9 readings, GDH 21–24 s after Glooko, same values).
- [x] Pi model and storage: Pi 3 Model B+ with an external HDD (see Deployment).
- [x] Off-Pi backup destination: Proton Drive, copied manually from the Data page's download (revised 2026-11-28; see Deployment → Backups).
- [ ] Pi storage: a small USB SSD (120–256 GB, e.g. portable USB SSD or SATA SSD in an enclosure) is recommended; capacity needs are < 10 GB for the first years. Not suitable for the database: the 10-year-old HDD (age, power draw) and budget USB sticks such as the Hama stick on hand (no wear levelling for constant small writes; fail like SD cards). The Hama stick is fine as a test drive during Pi setup or as a nightly extra backup copy. Whatever the medium, milestone 8 reduces writes: worker heartbeat every 5 min, capped container logs, journald in RAM, `noatime`.

**Milestones**

1. Tunnel smoke test with placeholder container (done 2026-11-22).
2. Skeleton: compose file, FastAPI app, Postgres, Alembic, `/api/health` (done 2026-11-22; full schema created in migration `0001`).
3. GDH ingestion: `/api/v1/entries` live; point GDH at `glucose-dev.haricot.dev` (done 2026-11-22: first upload stored 276 readings covering 24 h, ~5-min cadence).
4. Glooko importer and the 90-day backfill (done 2026-11-22: 25,596 readings, 682 boluses, 10,357 basal segments, 89 daily totals, 8 pump events).
5. Glucose dashboard: history chart, metrics, AGP, insulin and carbs (done 2026-11-22: Overview and Insulin pages, Access JWT check in the app).
6. Strava OAuth, webhook, backfill (built 2026-12-17; next: deploy, connect, webhook).
7. Fitness dashboard: activity list, year-to-date stats, activity detail with glucose and insulin overlay, personal records. Records planned (2026-12-17), per sport type, all-time and per year, each linking to its activity, with a badge on record-setting activities; best efforts computed once per activity when it arrives and stored: power (best 5 s, 30 s, 1, 5, 20, 60 min; power curve this year vs all-time; FTP estimate = 95 % of best 20 min; W/kg if a weight is entered), fastest distances (runs 1 km, 5 km, 10 km, half, marathon; rides 10, 20, 40, 100 km; trainer/virtual rides excluded from speed, kept for power), biggest efforts (longest by distance and moving time, most climbing, biggest week/month/year, longest weekly streak), glucose records (best time in range during and 6 h after, longest activity without a low, smallest glucose drop per hour on activities > 2 h, activities with a low this year vs last).
8. Move the diabetes side to the Pi, with backups and arm64 images (moved forward before 6–7 on 2026-11-22, once the SSD arrives; step-by-step plan in `docs/pi-setup-plan.md`). Cloudflare Access is already done and stays as is: the hostnames only move to the Pi's tunnel.
9. MCP server on the Pi (remote, OAuth, read-only tools; see "AI access (MCP)"). Replaces the earlier "AI analysis agent" idea. Server and tools built 2026-11-29 (`backend/app/mcp_server.py`); next: deploy, Access app with Managed OAuth, connect claude.ai / Claude Code.
