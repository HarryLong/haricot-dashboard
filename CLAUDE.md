# Haricot

Personal, self-hosted dashboards under `*.haricot.dev`: the diabetes dashboard (glucose +
insulin), the fitness dashboard (Strava activities with glucose/insulin overlaid), the cheese
advent calendar, possibly more later. Single user (me).

**Naming:** anything generic or infrastructure-related is called `haricot` (compose project,
image `haricot:dev`, database/user `haricot`, Pi `haricot-pi`, tunnels `haricot-dev`/`haricot-pi`,
browser-storage prefix `haricot.`). Use "diabetes"/"glucose" or "fitness" only for things that
are specific to that domain (pages, API routes like `/api/glucose`, tables like `glucose_reading`).

**Read `docs/architecture.md` first.** It is the source of truth for decisions,
data model, API, metrics, frontend pages and deployment. Update it when a decision changes.

## Status (2026-12-17)

- Milestones 1 (tunnel) and 2 (skeleton) done; full schema created by Alembic migration `0001`.
- **Production runs on the Pi since 2026-11-28** (milestone 8, diabetes side; pi-setup-plan
  steps 1–6). Only production is reachable from the internet: `cloudflared` runs only with
  `COMPOSE_PROFILES=tunnel` (Pi, tunnel `haricot-pi`). The development PC is local-only
  (`http://127.0.0.1:8000`); its database is a development copy from the switch, no longer
  receiving GDH uploads. Real data lives on the Pi.
- Public addresses (same app, tunnel `haricot-pi`):
  `https://diabetes.haricot.dev` = diabetes side + GDH uploads; `https://fitness.haricot.dev` =
  fitness side + Strava callback/webhook (`FITNESS_BASE_URL`). The frontend chooses the side by
  hostname (`frontend/src/site.ts`). Was `glucose-dev.haricot.dev` until 2026-11-22.
- Windows PC runs Docker Desktop on WSL 2. Git repo on branch `main`, remote on GitHub (the user
  pushes; Claude only commits).
- Milestone 3 done: GDH uploads live to `POST /api/v1/entries` (`backend/app/nightscout.py`,
  `backend/app/glucose.py`). GDH sends ~every 5 min; occasional 10–20 min gaps come from GDH's side.
- Milestone 4 done: Glooko importer (`backend/app/glooko.py`, CLI only for now:
  `cmd /c "docker compose exec -T app python -m app.glooko - < path\to\export.zip"`);
  90-day sample imported. Upload endpoint waits for Cloudflare Access.
- Cloudflare Access on (2026-11-22): whole host requires login (One-time PIN, policy `Only me`);
  Bypass apps for paths `api/v1/entries` and `strava/webhook` (policy `Public (bypass)`).
- Milestone 5 done: Overview (current value, metric tiles, time in ranges, AGP, history chart
  with bolus/carbs/basal strips) and Insulin pages; private API checks the Access JWT
  (`backend/app/auth.py`; needs `CF_ACCESS_TEAM_DOMAIN`, `CF_ACCESS_AUD`, `ALLOWED_EMAIL` in `.env`).
- Infusion set changes (added after milestone 5): manual button + reminder + stats
  (`backend/app/infusion_api.py`, `frontend/src/infusion.ts`); settings dialog backed by
  `backend/app/user_settings.py`.
- Frontend pages: Dashboard (`/`: all statistics as tiles in one grid; the Glucose / Insulin /
  Infusion sets buttons filter tiles only, never page sections; the "Overview" chart sits right
  below the statistics) and Entries (`/entries`: manage infusion set changes and notes only). The user records real set changes: browser/screenshot
  tests against the dev stack use the real DB, so they may only modify or delete entries they
  created themselves (track their ids) and must clean them up. Better: run browser tests that
  write data against a throwaway instance on the test DB:
  `docker compose run -d --name haricot-uitest --no-deps -e POSTGRES_DB=haricot_test -p 127.0.0.1:8001:8000 app`
  (then `docker rm -f haricot-uitest`); `haricot_test` is recreated by the next `uv run pytest`.
- Installable on the phone as a full-screen app (Chrome → Install app): `/manifest.webmanifest`
  from `backend/app/main.py`, named/iconed per hostname; icons in `frontend/public/icons/`
  (SVG source, PNGs rendered from it). No service worker, no push notifications (decided 2026-11-28).
- Data page (`/data`): Glooko upload in the browser (raw `application/zip` body), import history,
  data status and gaps, backup download.
- Backups (`backend/app/backup.py`): worker `pg_dump -Fc` nightly 03:30 into `./backups/daily`
  (14) and `monthly` (12), not encrypted; off-site = the user downloads on the Data page and puts
  it in Proton Drive by hand (reminder after 30 days).
- Cheese advent calendar (`cheese.haricot.dev`, built 2026-12-17, not yet deployed): table
  `cheese` (migration `0004`), `backend/app/cheese_api.py`, CSV importer
  `backend/app/cheese_import.py` (old sheets in `samples/cheese/`), pages `CalendarPage.vue` and
  `CheesesPage.vue`, logic in `frontend/src/cheese.ts`, palette in `frontend/src/cheese.css`. Only
  Alex's and Harry's grades. Local view: `http://cheese.localhost:8000`. Not in the MCP server.
- Milestone 9 (MCP server) built 2026-11-29, not yet deployed: `/mcp` in the app
  (`backend/app/mcp_server.py`, `mcp` SDK 2.x, stateless JSON), 11 read-only tools; dashboard
  statistics ported to `backend/app/stats.py` (mirror of `frontend/src/stats.ts`, keep in sync).
  Auth = Cloudflare Access **Managed OAuth** on a separate Access app for `diabetes.haricot.dev/mcp`
  (no OAuth code in the app; `require_access` checks the JWT; its AUD goes into `CF_ACCESS_AUD`).
  Next: deploy, create that Access app, connect claude.ai / Claude Code. Old PC volume `glucose-dashboard_pgdata` can go after a few weeks.
- Milestone 6 (Strava sync) built 2026-12-17, not yet deployed: `backend/app/strava.py` (client,
  encrypted tokens, rate limits), `strava_sync.py` (fetch/backfill/nightly jobs), `strava_api.py`
  (connect/callback, webhook, `/api/strava/*`), `jobs.py` (queue with priorities, migration
  `0005`); Strava card on the fitness start page (`StravaCard.vue`). Local connect needs
  `FITNESS_BASE_URL=http://localhost:8000` in the PC's `.env`; open `http://fitness.localhost:8000`.
  Next: milestone 7 (fitness dashboard + records, plan in `docs/architecture.md` → Milestones).

## Layout and commands

- `backend/` (uv project): `app/` (FastAPI `main.py`, `worker.py`, `models.py`, `config.py`),
  `alembic/versions/`. `Dockerfile` and `docker-compose.yaml` at the repo root.
- Deploy to the Pi (production): `.\deploy\deploy-pi.ps1` (arm64 build on the PC, image over
  SSH, pre-deploy DB backup, restart, health). The Pi never builds; `~/haricot/.env` there is
  never touched by the script. SSH: `ssh haricot@haricot-pi` (key `~/.ssh/id_ed25519_haricot`).
- Run stack (PC): `docker compose up -d --build`. Logs: `docker compose logs -f app worker`.
  On the PC, `.env` sets `COMPOSE_FILE` to include `docker-compose.dev.yaml`: source is mounted,
  `app` auto-reloads, `worker` needs `docker compose restart worker`, db on `127.0.0.1:5433`.
  Changing `.env` needs `docker compose up -d` (recreate), not just restart.
- Tests (from `backend/`, stack running): `uv run pytest`. Uses database `haricot_test`.
  Since 2026-11-28 Windows (Application Control / Smart App Control) blocks the venv's
  `python.exe`, so run them in a container instead (from the repo root):
  `docker run --rm --network haricot_default -v "${PWD}:/repo" -w /repo/backend -e UV_PROJECT_ENVIRONMENT=/tmp/venv -e UV_LINK_MODE=copy -e TEST_POSTGRES_HOST=db -e TEST_POSTGRES_PORT=5432 python:3.12-slim sh -c "pip install -q --root-user-action=ignore uv==0.13.7 && uv sync --locked -q && uv run -q pytest -q -p no:cacheprovider"`
  (`uv run ruff …` on Windows still works.)
  Use `127.0.0.1`, not `localhost`, for host → container connections (::1 hangs on Windows).
- Lint (from `backend/`): `uv run ruff check . ; uv run ruff format .`
- Frontend (`frontend/`): `npm run dev` (Vite on :5173, proxies `/api` to 127.0.0.1:8000),
  `npm run build` (vue-tsc type-check + build). Without local Node, run npm in
  `node:24-alpine` with `node_modules` in the `haricot-fe-node-modules` volume.
- Charts: overlay with switchable layers, but no free-floating second y-scale: events (bolus,
  carbs) are markers on the glucose line; a continuous second measure (basal) gets a confined
  band with its own axis. Fixed entity colours and the validated range palette live in
  `frontend/src/theme.ts`. Check new charts against the dataviz skill and look at a screenshot.
- New migration: edit `models.py`, then
  `docker compose exec app alembic revision --autogenerate -m "..."` (lands in
  `backend/alembic/versions/` through the dev mount). `docker compose exec app alembic check`
  verifies models and migrations match.

## Stack

- Backend: Python 3.12, FastAPI, PostgreSQL 16, Alembic, APScheduler (worker).
- Frontend: Vue 3 + TypeScript + Vite, ECharts (`vue-echarts`), TanStack Query (Vue), plain HTML
  controls. **No PrimeVue** (v5 is commercially licensed; dropped). npm installs use
  `--before=<date ≥ 2 weeks ago>`.
- Runtime: Docker Compose — services `cloudflared`, `app`, `worker`, `db`.
  Same compose file on the PC (prototype) and a Raspberry Pi (production, model TBD).

## Rules that are easy to get wrong

- GDH (GlucoDataHandler) uploads Nightscout-style to `POST /api/v1/entries`:
  `api-secret` header = SHA1 hex of the secret; respond **exactly 200** on success
  (anything else = retry). It re-sends up to the last 24 h, so inserts must be idempotent.
  Do not point GDH at a placeholder that answers 200 — it would skip those readings forever.
  GDH also **follows redirects** (Android HttpURLConnection, POST→GET): if Cloudflare Access ever
  redirects `/api/v1/entries` to its login page (200), GDH marks those readings uploaded and drops
  them. After any Access/tunnel change, immediately check `POST /api/v1/entries` returns the app's
  401 (not 302). Recovery: change GDH's Nightscout URL and back (resets its marker, re-sends 24 h),
  or re-import Glooko.
- Glucose stored as integer mg/dL, UTC `timestamptz`; display in mmol/L (÷ 18.016).
- Glooko CSV timestamps are naive **Europe/Zurich** local time (convert to UTC);
  the DST fall-back hour is ambiguous (glucose there is dropped, insulin kept as summer time).
  Files identified by header row, first line is metadata, BOM present.
- Glooko daily totals can disagree with the bolus/basal rows (export defect); don't trust them blindly.
- Edit files with the Edit/Write tools, never PowerShell `Get-Content`/`Set-Content`
  (5.1 reads UTF-8 as ANSI and writes CRLF + BOM; it garbled `docs/architecture.md` once).
- GDH vs Glooko glucose dedup: readings within ±2 min are the same reading; GDH wins.
- Glucose dashboard = all glucose + insulin data. Fitness dashboard reuses those
  components (time-range props) and overlays Strava streams. Keep them as shared components.
- Strava data obtained through the Strava API is shown only to me and must not be fed to AI models
  (Strava API terms): never expose it through our MCP server (milestone 9). This includes Claude
  Code itself: never query, print or screenshot the `activity`/`activity_stream` tables (or
  `raw`) of the dev or production database, and never call the real Strava API. Develop and
  test with made-up activities only (`tests/test_strava.py` fakes the API; screenshots on the
  throwaway `haricot-uitest` instance with seeded fake rows). Once Strava is connected, that also
  means not calling `/api/strava/status` or fitness pages against the real database.
- Don't read `.env` (secrets); its variable names are in `.env.example`. For AI on rides the
  agent uses Strava's official MCP server (allowed for subscribers' own data) next to ours.
- AI access = remote MCP server on the Pi (`/mcp` in the app, behind Access with Managed OAuth,
  never a redirect to non-browser clients, read-only tools). See `docs/architecture.md` → "AI access (MCP)".
- Never commit `.env`; keep `.env.example` up to date.

## Reference material

- GlucoDataHandler source: `C:\dev\GlucoDataHandler`
  (`mobile/.../transfer/NightscoutUploader.kt`, `common/.../Constants.kt`).
- Glooko sample export (90 days): `samples/glooko/*.zip`. Personal health data —
  `samples/` is in `.gitignore`; never commit it.
- The architecture doc also exists on claude.ai (snapshot); `docs/architecture.md` in this repo wins.
