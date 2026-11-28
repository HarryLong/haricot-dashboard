# Raspberry Pi setup plan (milestone 8, Haricot on the Pi; diabetes side first)

Written 2026-11-22, to be carried out once the SSD arrives. Goal: the diabetes dashboard
runs on the Raspberry Pi 3 B+ (production) at the same addresses as today, while the PC
stays the development machine. Strava and the fitness side come later, on top.

**Who does what:** steps marked **(you)** need your hands (hardware, Cloudflare, Proton,
phone). Steps marked **(Claude)** are scripts and configuration I prepare and run with you.

## 0. What you need

- Raspberry Pi 3 Model B+, official 2.5 A power supply
- Intenso TX100 portable SSD (USB-C) and a **USB-C to USB-A cable** (the Pi 3 B+ has USB-A
  ports only); plug it straight into the Pi, no hub
- Network cable to the router (more reliable than the Pi 3's Wi-Fi)
- On the PC: [Raspberry Pi Imager](https://www.raspberrypi.com/software/)
- For off-site backups (step 7): your Proton Drive (backups are copied there by hand)

## 1. Install the OS directly on the SSD (you, ~15 min)

1. Connect the SSD to the PC and open Raspberry Pi Imager:
   - Device: **Raspberry Pi 3**
   - Operating system: **Raspberry Pi OS Lite (64-bit)** (under "Raspberry Pi OS (other)")
   - Storage: the **Intenso SSD** (double-check it is not another drive)
2. In the customisation settings ("Edit settings"):
   - Hostname: `haricot-pi`
   - Username and a strong password (note them in your password manager)
   - Time zone `Europe/Zurich`, keyboard layout as you use it
   - No Wi-Fi (we use the cable)
   - Services: **enable SSH**; ideally "allow public-key authentication only" with your PC's
     public key (I can generate one with you if you don't have one)
3. Write, then plug the SSD into the Pi (no SD card), connect the network cable, then power.
4. Wait ~2 minutes; on the PC: `ping haricot-pi.local` (or look up its address in the router).

*If it doesn't boot from the SSD* (rare with portable SSDs): put a small SD card in with only
the boot files; we set that up together.

## 2. Base system (Claude, guided over SSH, ~20 min) — done 2026-11-28

Result: Raspberry Pi OS (Debian 13 trixie, 64-bit) booting from the SSD; user `haricot` with
key-only SSH and passwordless sudo; Docker 29.10 + Compose v5.8 from Docker's repository;
script `deploy/pi/setup-base.sh` (idempotent). Deviations from the original plan: swap is the
OS default **zram** (compressed RAM, no SSD writes, no swap file needed); `noatime` was already
set; the journal stays **persistent but capped at 100 MB** (keeps logs across a crash; SSD
writes are negligible). Fan wired to 5 V (pins 4/6), ~41 °C idle.

Original checklist:

- `ssh <user>@haricot-pi.local`; full system update; reboot.
- Install Docker (official repository) and the compose plugin; Docker starts at boot, so the
  dashboard comes back by itself after a power cut.
- Reduce writes to the SSD:
  - container logs capped (`json-file`, 10 MB × 3 per container)
  - system journal kept in memory (`Storage=volatile`)
  - filesystem mounted with `noatime`
  - 1 GB swap file as headroom for the 1 GB of RAM
- SSH hardened (keys only, no password login). No ports opened: the tunnel is outbound only.

## 3. Production settings in the app (Claude, on the PC, before the move) — done 2026-11-28

Result: base `docker-compose.yaml` = production (image `haricot:latest`, `pull_policy: never`,
never built on the Pi); building moved to `docker-compose.dev.yaml` (PC). Postgres tuned
(`shared_buffers=64MB`, `effective_cache_size=256MB`, `work_mem=4MB`, `max_connections=30`),
also on the PC. Worker heartbeat every 5 min, "alive" within 15 min. Deploy script
`deploy/deploy-pi.ps1`: arm64 build on the PC (~4 min, partly emulated), `docker save | ssh
docker load` (521 MB image), compose file to `~/haricot`, pre-deploy `pg_dump` into
`~/haricot/backups` (last 5 kept), `up -d`, health check, image prune. First run loaded the
image; nothing started until the Pi has its `.env` (step 5).

Original checklist:

- Production compose (no dev override): no mounted source, no auto-reload, no
  `ALLOW_LOCAL_WITHOUT_ACCESS`, no Postgres port.
- Postgres tuned for 1 GB RAM (e.g. `shared_buffers=64MB`, small `work_mem`).
- Worker heartbeat every 5 minutes instead of 30 s (fewer writes); "worker alive" threshold
  adjusted.
- A deploy script on the PC: build the **arm64** image with `docker buildx`, copy it to the Pi
  (`docker save | ssh … docker load`, no registry needed), back up the database, restart.
  Migrations still run automatically on start.

## 4. New tunnel for the Pi (you, ~5 min)

1. Cloudflare Zero Trust → Networks → Tunnels → **Create a tunnel**, type cloudflared, name
   `haricot-pi`.
2. Copy the **token** (the long string in the install command); don't add any hostnames yet.
3. Give me the token via the Pi's `.env` (step 5), not in chat if you prefer.

## 5. First start on the Pi (Claude, ~15 min) — done 2026-11-28 (steps 4 and 5)

Result: tunnel `haricot-pi` created (no hostnames yet); Pi `~/haricot/.env` built from the PC's
(PC-only lines removed, `COMPOSE_PROFILES=tunnel`, own `TUNNEL_TOKEN`); db/app/worker/cloudflared
running, migrations applied to an empty database, worker alive, 4 tunnel connections
registered; ~515 MB RAM free, ~44 °C. Pitfall seen: the tunnel **ID** (36-character UUID) is
not the **token** (long string starting with `eyJ`, from the Docker install command after
`--token`). Note: `docker stats` shows 0 B memory per container on the Pi (memory cgroup
accounting is off in the kernel command line); harmless, `free -m` shows the totals.

Original checklist:

- Copy the project's compose file and `.env` to the Pi; in the Pi's `.env`: the new
  `TUNNEL_TOKEN`, `COMPOSE_PROFILES=tunnel`, no `COMPOSE_FILE` line. `CF_ACCESS_AUD`,
  `NS_API_SECRET` etc. stay the same (the addresses and Access applications don't change).
- Load the image, start `db`, `app`, `worker`, `cloudflared`. The tunnel connects but has no
  addresses yet, so the PC keeps serving everything.
- Check: `/api/health` on the Pi answers, worker alive.

## 6. Move the data and switch the addresses (together, ~20 min) — done 2026-11-28

Result: database copied PC → Pi (identical row counts); both addresses on tunnel `haricot-pi`;
login redirect on both hosts, `POST /api/v1/entries` → 401 from the Pi; GDH re-send filled the
readings that reached the PC after the copy (Pi 27,630 vs PC 27,627, no gaps). The PC no longer
runs `cloudflared` (temporary `COMPOSE_PROFILES=tunnel` removed) and is local-only. Pitfall seen:
after moving the public hostnames, the **DNS CNAMEs still pointed to the old tunnel** (HTTP 530);
fix in dash.cloudflare.com → haricot.dev → DNS → Records (target `<tunnel-id>.cfargotunnel.com`).
Tunnel `glucose-dev` deleted (6.7); only `haricot-pi` remains.

Order matters (GDH and the Access redirect trap, see architecture → Cloudflare Access):

1. **(Claude)** Copy the database from the PC to the Pi: `pg_dump` on the PC → copy →
   `pg_restore` on the Pi. GDH keeps uploading to the PC in the meantime. Avoid adding notes
   or set changes during this step.
2. **(you)** In Cloudflare, move the two addresses to the new tunnel: remove
   `diabetes.haricot.dev` and `fitness.haricot.dev` from tunnel `haricot-dev`, add them to
   `haricot-pi` (service **HTTP** → `app:8000`). Access applications stay as they are.
3. **(Claude)** Check through the internet: login redirect on both addresses,
   `POST /api/v1/entries` answers 401 (not 302), and the requests show up in the **Pi's** log.
4. **(you)** Make GDH re-send the last 24 hours, to fill the readings that reached the PC after
   the copy: in GDH change the Nightscout URL to anything, save, then back to
   `https://diabetes.haricot.dev`, save. (Duplicates are ignored.)
5. **(Claude)** Confirm the re-send and the next regular upload arrived on the Pi; log in to the
   dashboard and compare a few numbers with the PC.
6. **(Claude)** On the PC: remove the temporary `COMPOSE_PROFILES=tunnel` from `.env` and stop
   its `cloudflared`; from now on the PC is reachable only locally (`http://127.0.0.1:8000`).
   Its database stays as the development copy (and fallback for a few weeks).
7. **(you)** In Cloudflare, delete the now-empty PC tunnel (`glucose-dev`); only `haricot-pi`
   remains.

**Way back** if anything goes wrong in steps 2–5: move the two addresses back to the PC tunnel
(not deleted yet at that point) and keep the PC stack running; nothing is lost (GDH buffers 24 h).

## 7. Backups (revised 2026-11-28: no second Proton account, manual off-site copy) — done 2026-11-28 (7.1–7.4)

Result: deployed; first backup on the Pi at 13:13 (~200 KB), `/api/health` → `backup.ok`.

1. **(Claude)** Nightly job in the worker: `pg_dump -Fc` at 03:30 into `~/haricot/backups/daily`
   (14 kept) and `monthly` (12 kept); catch-up run when the worker starts after a missed night.
   No `age` encryption (see architecture → Backups).
2. **(Claude)** Data page: "Download latest backup", last download, reminder after 30 days,
   warning when the nightly backup is stale; `/api/health` reports the backup age.
3. **(together)** Restore test: done on the PC 2026-11-28 (scratch database, identical counts).
4. **(Claude)** Deploy to the Pi; check the first backup was written.
5. **(you)** Download the latest backup on the Data page and put it in Proton Drive; repeat when
   the Data page reminds you (every ~30 days).

Restoring production from a backup: copy the file to the Pi, stop `app` and `worker`, then
`docker compose exec -T db sh -c 'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < haricot-YYYY-MM-DD.dump`,
start them again.

## 8. Day-to-day afterwards

- New features: develop and test on the PC as now, then run the deploy script (step 3); the
  Pi backs up the database before switching to the new version.
- Glooko imports: on the Data page as now (they go to the Pi automatically).
- Power cuts: the Pi and the dashboard restart by themselves; GDH re-sends up to 24 h.

## Time

About 2 hours in total for steps 1–6, most of it waiting; backups (step 7) another ~30 min.
