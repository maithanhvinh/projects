# JumpCloud ↔ Snipe-IT Sync Portal

Automates asset creation, renaming, and checkout between JumpCloud and Snipe-IT.  
When a device appears in JumpCloud, it creates or updates the matching Snipe-IT asset.  
When a user is bound to that device in JumpCloud, it checks out the asset to that user in Snipe-IT.

---

## Table of Contents

1. [How It Works](#1-how-it-works)
2. [Architecture](#2-architecture)
3. [Prerequisites](#3-prerequisites)
4. [One-Time Snipe-IT Setup](#4-one-time-snipe-it-setup)
5. [Installation & First Run](#5-installation--first-run)
6. [Configuration Reference](#6-configuration-reference)
7. [Sync Logic](#7-sync-logic)
8. [API Reference](#8-api-reference)
9. [Admin Portal Pages](#9-admin-portal-pages)
10. [Common Operations](#10-common-operations)
11. [Troubleshooting](#11-troubleshooting)
12. [Development Guide](#12-development-guide)
13. [Project Structure](#13-project-structure)

---

## 1. How It Works

### Device sync

```
JumpCloud device → search Snipe-IT by serial → match found?
  Yes → update asset name if hostname changed
  No  → create new asset, tag with JC system ID
```

### User checkout

```
JC device has bound user → find same user in Snipe-IT by email
  Asset not checked out         → checkout to user
  Already checked out to user   → no-op
  Checked out to different user → flag conflict (or auto-resolve if configured)
```

### Key design principle

The **physical device** is the source of truth, not the hostname.  
After a reinstall, the machine gets a new hostname but keeps its serial number and JumpCloud system ID. The portal matches on serial first, then on the JumpCloud system ID stored in a Snipe-IT custom field. It updates the asset name rather than creating a duplicate.

---

## 2. Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  Docker Compose                                             │
│                                                             │
│  ┌─────────────┐  REST   ┌──────────────────────────────┐  │
│  │  React UI   │ ──────▶ │     FastAPI Backend           │  │
│  │  :3000      │ ◀────── │                              │  │
│  └─────────────┘         │  ┌──────────────┐            │  │
│                           │  │ APScheduler  │ (bg sync)  │  │
│                           │  └──────┬───────┘            │  │
│                           │         │                     │  │
│                           │  ┌──────▼───────────────┐    │  │
│                           │  │    Sync Engine        │    │  │
│                           │  └──┬──────────────┬─────┘    │  │
│                           │     │              │           │  │
│                           │  ┌──▼──────┐  ┌───▼───────┐  │  │
│                           │  │JumpCloud│  │ Snipe-IT  │  │  │
│                           │  │ client  │  │  client   │  │  │
│                           └──┴─────────┴──┴───────────┴──┘  │
│                                                             │
│  ┌─────────────┐                                            │
│  │ PostgreSQL  │ ◀── SQLAlchemy ORM                        │
│  │  :5432      │                                            │
│  └─────────────┘                                            │
└─────────────────────────────────────────────────────────────┘
         │                              │
  ┌──────▼──────┐              ┌────────▼────────┐
  │  JumpCloud  │              │   Snipe-IT       │
  │  API (cloud)│              │  (your server)   │
  └─────────────┘              └─────────────────┘
```

| Component | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2.0 (async) |
| Background jobs | APScheduler (embedded, no Redis needed) |
| Database | PostgreSQL 15 |
| Frontend | React 18, Vite, Tailwind CSS |
| HTTP client | httpx (async, with retry) |
| Migrations | Alembic |
| Deployment | Docker Compose |

---

## 3. Prerequisites

- Docker + Docker Compose v2
- A JumpCloud admin API key
- A Snipe-IT instance with API access
- Network access from the Docker host to both APIs

---

## 4. One-Time Snipe-IT Setup

Before running the portal, create a custom field in Snipe-IT so the app can store the JumpCloud system ID on each asset. This is the stable anchor that survives device reinstalls.

### Steps

1. Log into Snipe-IT as admin.
2. Go to **Settings → Custom Fields**.
3. Create a new **Fieldset** (e.g., "JumpCloud Metadata") or use an existing one.
4. Add a new field:
   - **Field name:** `JumpCloud System ID`
   - **Field type:** Text
   - **Required:** No
5. Associate the fieldset with your hardware models (Settings → Custom Fields → fieldset → Models tab).
6. Find the field's DB column number:
   - Go to Settings → Custom Fields → click the field you just created
   - The URL or field detail shows the column name: `_snipeit_jc_system_id_N`
   - Note the number `N` — this is your `SNIPEIT_JC_FIELD_ID`

> **Example:** if the column is `_snipeit_jc_system_id_3`, set `SNIPEIT_JC_FIELD_ID=3`

---

## 5. Installation & First Run

### Step 1 — Clone and configure

```bash
git clone <your-repo> jc-snipeit
cd jc-snipeit
cp .env.example .env
```

Edit `.env` and fill in all required values (see [Configuration Reference](#6-configuration-reference)).

### Step 2 — Start the stack

```bash
docker compose up -d
```

This will:
- Start PostgreSQL
- Run Alembic migrations (creates all tables)
- Seed default configuration
- Start the FastAPI backend on port 8000
- Build and serve the React frontend on port 3000

### Step 3 — Open the portal

Open [http://localhost:3000](http://localhost:3000) in your browser.

### Step 4 — Test connections

Go to **Settings** and click **Test Connections**.  
Both JumpCloud and Snipe-IT should show as connected.  
If either fails, check your API keys and `SNIPEIT_BASE_URL`.

### Step 5 — Run a dry-run sync

On the **Dashboard**, check the **Dry run** box and click **Sync Now**.  
Go to **Sync Logs** to review what *would* happen — assets that would be created, renamed, users that would be checked out.  
No changes are written to Snipe-IT in dry-run mode.

### Step 6 — Run the first live sync

Once you're satisfied with the dry-run preview, uncheck **Dry run** and click **Sync Now**.

---

## 6. Configuration Reference

### Environment variables (`.env`)

These are set once at deploy time. API credentials can also be updated later via the Settings UI.

| Variable | Required | Description |
|---|---|---|
| `DB_PASSWORD` | Yes | PostgreSQL password |
| `SECRET_KEY` | Yes | 32+ char random string for encryption. Generate: `python3 -c "import secrets; print(secrets.token_hex(32))"` |
| `PORTAL_API_KEY` | No | If set, all API requests require `X-API-Key: <value>` header |
| `JC_API_KEY` | Yes* | JumpCloud admin API key |
| `SNIPEIT_BASE_URL` | Yes* | Your Snipe-IT URL, e.g. `https://snipeit.example.com` |
| `SNIPEIT_API_KEY` | Yes* | Snipe-IT user API token |
| `SNIPEIT_JC_FIELD_ID` | Yes* | The `N` from your `_snipeit_jc_system_id_N` custom field |

*Can be configured via the Settings UI after first launch instead of in `.env`.

### In-app settings (Settings page)

These can be changed at runtime without restarting Docker.

| Setting | Default | Description |
|---|---|---|
| Sync Interval | `60` | How often the background sync runs, in minutes |
| Auto-resolve conflicts | `false` | When `true`, conflicting checkouts are automatically fixed (checkin + re-checkout). When `false`, conflicts are flagged for manual review. |
| Global dry-run mode | `false` | When `true`, no writes go to Snipe-IT — overrides the per-run toggle |
| Default Snipe-IT Status ID | `1` | Status label ID for newly created assets (get from Snipe-IT: Settings → Status Labels) |
| Default Model ID | `1` | Model ID for new assets when JumpCloud doesn't provide model info |
| Default Category ID | `1` | Category ID for new assets |

### How to find Snipe-IT IDs

```
Status labels: GET /api/v1/statuslabels
Models:        GET /api/v1/models
Categories:    GET /api/v1/categories
```

Or navigate in the Snipe-IT UI — the ID is in the URL when you click edit on any item.

---

## 7. Sync Logic

### Device matching (priority order)

The portal never creates a duplicate. It checks these in order before creating a new asset:

| Priority | Method | Notes |
|---|---|---|
| 1 | **Local mapping table** | Fastest path — jc_system_id already linked to a Snipe-IT asset ID |
| 2 | **Serial number** | `GET /api/v1/hardware?serial={serial}` — most reliable physical identity |
| 3 | **JC system ID custom field** | Searches Snipe-IT assets where `jc_system_id` field = this device's JC ID. Catches devices synced before the local DB existed. |
| 4 | **Create new asset** | Only if all above fail |

### Asset name update

After matching an existing asset:
- Compare JumpCloud `displayName` with Snipe-IT `asset.name`
- If different → PATCH the Snipe-IT asset name (handles reinstalls where hostname changed)
- Log the rename event

### User matching

| Priority | Method |
|---|---|
| 1 | Email address (most reliable — preserved by LDAP sync) |
| 2 | Username (fallback) |

### Checkout behaviour

| Scenario | Default | With `auto_resolve_conflicts=true` |
|---|---|---|
| Asset available | Checkout to JC user | Same |
| Already checked out to same user | No-op | Same |
| Checked out to different user | Flag conflict | Checkin → checkout to JC user |
| JC user not found in Snipe-IT | Skip, log warning | Same (retry next cycle) |
| Device has no bound user | Skip, leave existing checkout | Same |

### Conflict resolution

When a conflict is flagged:
1. The device row in the Devices table shows a **conflict** badge.
2. Click the device → **Clear Conflict** button to acknowledge and let the next sync re-evaluate.
3. Or enable `auto_resolve_conflicts` in Settings to handle all future conflicts automatically.

---

## 8. API Reference

Base URL: `http://localhost:8000`

### Sync

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/sync/run` | Trigger sync. Body: `{"dry_run": bool}` |
| `GET` | `/api/sync/status` | Current sync status + last run summary |
| `GET` | `/api/sync/runs` | Paginated list of sync runs. Query: `skip`, `limit` |
| `GET` | `/api/sync/runs/{run_id}/events` | All events for a specific sync run |

### Devices

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/devices` | Paginated device list. Query: `skip`, `limit`, `filter` (all/conflict/error/unmatched) |
| `GET` | `/api/devices/stats` | Counts by status (total, ok, conflicts, errors, unmatched) |
| `GET` | `/api/devices/{jc_system_id}` | Single device with recent event history |
| `PATCH` | `/api/devices/{jc_system_id}/override-asset` | Manually link to a Snipe-IT asset ID. Body: `{"snipeit_asset_id": int}` |
| `POST` | `/api/devices/{jc_system_id}/resolve-conflict` | Clear conflict flag |
| `POST` | `/api/devices/{jc_system_id}/force-sync` | Re-sync a single device immediately |

### Logs

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/logs/events` | Filterable event log. Query: `event_type`, `jc_system_id`, `skip`, `limit` |
| `GET` | `/api/logs/export` | Download all events as CSV |

### Settings

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/settings` | All config values (API keys masked) |
| `PATCH` | `/api/settings` | Update config. Body: `{"key": "value", ...}` |
| `POST` | `/api/settings/test-connections` | Ping JumpCloud + Snipe-IT, return status |

### Health

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/health` | Returns `{"status": "ok"}` |

Interactive API docs (Swagger UI): `http://localhost:8000/docs`

---

## 9. Admin Portal Pages

### Dashboard

- Live stats: total devices, synced OK, conflicts, errors, unmatched
- **Sync Now** button with dry-run toggle
- Live status indicator during active sync
- Last 5 sync run summaries with created/updated/checkout/conflict/error counts

### Devices

- Full device mapping table: JC name, serial, Snipe-IT asset, JC user, checkout status, last sync, result badge
- Filter by: All / Conflict / Error / Unmatched
- Click any row to open a detail drawer:
  - Full JumpCloud and Snipe-IT field values
  - Conflict detail and resolution button
  - Force sync button
  - Manual asset ID override
  - Last 50 sync events for this device

### Sync Logs

- Expandable list of all sync runs
- Per-run event table: timestamp, JC system ID, event type, old/new value, detail
- CSV export of all events

### Settings

- All configuration fields with inline descriptions
- Toggle switches for boolean settings
- Test Connections with live pass/fail indicators per service

---

## 10. Common Operations

### Manually link a device to a specific Snipe-IT asset

Use this when the automatic matching picks the wrong asset, or when you want to pre-link before the first sync.

**Via UI:** Devices → click device → Override Snipe-IT Asset → enter asset ID → Apply.

**Via API:**
```bash
curl -X PATCH http://localhost:8000/api/devices/{jc_system_id}/override-asset \
  -H "Content-Type: application/json" \
  -d '{"snipeit_asset_id": 42}'
```

### Re-sync a single device without waiting for the next scheduled run

**Via UI:** Devices → click device → Force Sync.

**Via API:**
```bash
curl -X POST http://localhost:8000/api/devices/{jc_system_id}/force-sync
```

### Resolve a checkout conflict

1. Go to Devices, filter by **conflict**.
2. Click the device row.
3. Verify the conflict detail (who it's currently checked out to vs. who JumpCloud says).
4. Click **Clear Conflict** — the next sync will re-evaluate and checkout to the JumpCloud user.

Or enable `auto_resolve_conflicts` in Settings to handle all conflicts automatically going forward.

### Change the sync schedule

Settings → Sync Interval (minutes) → Save Settings.  
The scheduler is rescheduled immediately without a restart.

### Run a one-off dry-run from the CLI

```bash
curl -X POST http://localhost:8000/api/sync/run \
  -H "Content-Type: application/json" \
  -d '{"dry_run": true}'
```

Then check results:
```bash
curl http://localhost:8000/api/sync/status
```

### Export sync history to CSV

```bash
curl http://localhost:8000/api/logs/export -o sync_events.csv
```

Or click **↓ Export CSV** on the Logs page.

### View live backend logs

```bash
docker compose logs -f backend
```

### Restart just the backend (after config changes)

```bash
docker compose restart backend
```

### Run database migrations after an update

```bash
docker compose exec backend alembic upgrade head
```

---

## 11. Troubleshooting

### "A sync is already in progress" (409)

The sync lock is held. Wait for the current sync to complete, or if it's stuck from a crash:

```bash
docker compose restart backend
```

On restart, any stale "running" sync runs are automatically marked "failed".

### JumpCloud connection fails

- Verify `JC_API_KEY` in `.env` or Settings.
- The key must have at minimum read access to Systems and Users.
- Check from the backend container: `docker compose exec backend curl -s -H "x-api-key: $JC_API_KEY" https://console.jumpcloud.com/api/v2/systems?limit=1`

### Snipe-IT connection fails

- Verify `SNIPEIT_BASE_URL` (must not have a trailing slash) and `SNIPEIT_API_KEY`.
- The API token user must have permission to read/write hardware and read users.
- Test: `docker compose exec backend curl -s -H "Authorization: Bearer $SNIPEIT_API_KEY" $SNIPEIT_BASE_URL/api/v1/hardware?limit=1`

### Assets are being created as duplicates

- This means the serial number in JumpCloud is blank for those devices, AND the JC system ID custom field is not configured correctly.
- Check `SNIPEIT_JC_FIELD_ID` — if it's `0`, the custom field search is disabled.
- Verify the fieldset containing the JC system ID field is assigned to the model used by those assets.

### A device shows "unmatched" after multiple syncs

The device has no serial number and the JC system ID custom field lookup is returning no results. Possible causes:
- The Snipe-IT model for this asset doesn't have the JC fieldset assigned.
- The `SNIPEIT_JC_FIELD_ID` is wrong.
- The custom field was added after the asset was created and was never populated.

Fix: use the manual override (Devices → device → Override Snipe-IT Asset) to link them, then future syncs will use the cached mapping.

### User not found in Snipe-IT

The JumpCloud user exists but isn't in Snipe-IT. This usually means the LDAP sync from JumpCloud to Snipe-IT hasn't run yet. The sync portal will retry on the next cycle. If it persists, check your LDAP sync configuration in Snipe-IT (Admin → LDAP).

### Snipe-IT rate limiting (429 errors)

The sync client enforces a 0.6 second delay between write operations and retries up to 3 times with exponential backoff. For large fleets (500+ devices), increase the sync interval to reduce write frequency.

### View raw sync events for a device

```bash
curl "http://localhost:8000/api/logs/events?jc_system_id=<jc_system_id>&limit=50"
```

---

## 12. Development Guide

### Run locally without Docker

**Backend:**
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Point to a local Postgres
export DATABASE_URL="postgresql+asyncpg://portal:changeme@localhost:5432/portal"
export ALEMBIC_DATABASE_URL="postgresql+psycopg2://portal:changeme@localhost:5432/portal"

alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev   # starts on :5173, proxies /api to localhost:8000
```

### Add a new Alembic migration

```bash
cd backend
alembic revision --autogenerate -m "describe your change"
# Review the generated file in alembic/versions/
alembic upgrade head
```

### Rebuild after code changes

```bash
docker compose build backend   # or frontend
docker compose up -d
```

### Database access

```bash
docker compose exec db psql -U portal -d portal
```

Useful queries:

```sql
-- How many devices are mapped?
SELECT last_sync_result, count(*) FROM device_mapping GROUP BY last_sync_result;

-- What conflicts exist?
SELECT jc_system_id, jc_display_name, conflict_detail FROM device_mapping WHERE conflict_flag = true;

-- Last 10 sync runs
SELECT id, trigger, dry_run, status, devices_created, checkouts_done, errors_count, started_at
FROM sync_run ORDER BY started_at DESC LIMIT 10;

-- Events for a specific run
SELECT event_type, jc_system_id, old_value, new_value, detail
FROM sync_event WHERE sync_run_id = <id> ORDER BY created_at;
```

---

## 13. Project Structure

```
jc-snipeit/
├── backend/
│   ├── alembic/
│   │   ├── env.py                    # Alembic runtime config (reads ALEMBIC_DATABASE_URL)
│   │   ├── script.py.mako            # Migration file template
│   │   └── versions/
│   │       └── 0001_initial_schema.py  # Creates all tables
│   ├── app/
│   │   ├── main.py                   # FastAPI app, lifespan hooks, CORS, router registration
│   │   ├── config.py                 # Pydantic settings (reads .env)
│   │   ├── database.py               # Async SQLAlchemy engine + session factory
│   │   ├── scheduler.py              # APScheduler setup, reschedule function
│   │   ├── models/
│   │   │   ├── device_mapping.py     # Core mapping table: one row per physical device
│   │   │   ├── sync_run.py           # SyncRun (per execution) + SyncEvent (per action)
│   │   │   └── app_config.py         # Key-value config table with seed defaults
│   │   ├── services/
│   │   │   ├── jumpcloud.py          # JumpCloud API client (paginated, retried)
│   │   │   ├── snipeit.py            # Snipe-IT API client (rate-limited, retried)
│   │   │   └── sync_engine.py        # Core sync logic + factory function
│   │   └── api/
│   │       ├── sync.py               # POST /run, GET /status, GET /runs
│   │       ├── devices.py            # GET/PATCH device mappings, force-sync, conflict resolve
│   │       ├── logs.py               # GET events, CSV export
│   │       └── settings.py           # GET/PATCH config, test-connections
│   ├── alembic.ini
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── api/client.ts             # Typed fetch wrapper + all API types
│   │   ├── App.tsx                   # Router setup
│   │   ├── components/
│   │   │   └── Layout.tsx            # Sidebar navigation shell
│   │   ├── pages/
│   │   │   ├── Dashboard.tsx         # Stats, Sync Now button, recent runs
│   │   │   ├── Devices.tsx           # Device table with filters and detail drawer
│   │   │   ├── Logs.tsx              # Expandable sync run + event history
│   │   │   └── Settings.tsx          # Config form + connection test
│   │   ├── main.tsx
│   │   └── index.css
│   ├── index.html
│   ├── package.json
│   ├── vite.config.ts                # Dev proxy: /api → localhost:8000
│   ├── tailwind.config.js
│   ├── nginx.conf                    # Production: serve SPA + proxy /api to backend
│   └── Dockerfile                    # Multi-stage: node build → nginx
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md                         # This file
```

---

## Key Data Model

```
device_mapping (one row per physical device)
├── jc_system_id          ← stable JumpCloud ID, never changes
├── jc_serial_number      ← primary match key vs Snipe-IT
├── jc_display_name       ← current hostname (updated each sync)
├── jc_user_email         ← currently bound user in JumpCloud
├── snipeit_asset_id      ← linked Snipe-IT asset
├── snipeit_user_email    ← who it's checked out to in Snipe-IT
├── last_sync_result      ← ok | error | conflict | dry_run
└── conflict_flag         ← true if checkout conflict needs review

sync_run (one row per sync execution)
└── sync_event (one row per action taken within a run)
    ├── event_type        ← asset_created | asset_renamed | checkout_done |
    │                        conflict_flagged | user_not_found | error | …
    ├── old_value / new_value
    └── detail
```
