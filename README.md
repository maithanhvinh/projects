# JumpCloud ↔ Snipe-IT Sync Portal

Automates asset creation, renaming, and checkout between JumpCloud and Snipe-IT.  
No database required — all state is stored as plain JSON files in a local `data/` folder.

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
12. [Development — Run Without Docker](#12-development--run-without-docker)
13. [Project Structure](#13-project-structure)

---

## 1. How It Works

### Device sync

```
JumpCloud device → search Snipe-IT by serial number → match found?
  Yes → update asset name if hostname changed
  No  → create new asset, tag with JC system ID
```

### User checkout

```
JC device has bound user → find same user in Snipe-IT by email
  Asset not checked out          → checkout to user
  Already checked out (same)     → no-op
  Checked out to different user  → flag conflict (or auto-resolve if configured)
```

### Key principle

The **physical device** is the source of truth, not the hostname.  
After a reinstall, the machine keeps its serial number. The portal matches on serial first, then on the JumpCloud system ID stored in a Snipe-IT custom field. It updates the asset name — never creates a duplicate.

---

## 2. Architecture

```
┌──────────────────────────────────────┐
│  Docker Compose                      │
│                                      │
│  ┌──────────────┐  ┌──────────────┐  │
│  │  React UI    │  │  FastAPI     │  │
│  │  nginx :3000 │  │  backend     │  │
│  │              │  │  :8000       │  │
│  │  /api/* ─────┼─▶│              │  │
│  └──────────────┘  │  APScheduler │  │
│                    │  (bg sync)   │  │
│                    └──────┬───────┘  │
│                           │ reads/   │
│                           │ writes   │
│                    ┌──────▼───────┐  │
│                    │  ./data/     │  │
│                    │  config.json │  │
│                    │  mappings.json│ │
│                    │  sync_runs.. │  │
│                    │  sync_events │  │
│                    └──────────────┘  │
└──────────────────────────────────────┘
        │                    │
  JumpCloud API         Snipe-IT API
  (cloud)               (your server)
```

| Component | Technology |
|---|---|
| Backend | Python 3.12, FastAPI |
| Background jobs | APScheduler (embedded — no Redis) |
| Storage | Plain JSON files (`./data/`) |
| Frontend | React 18, Vite, Tailwind CSS |
| HTTP client | httpx (async, with retry) |
| Deployment | Docker Compose (2 containers only) |

### What's in `./data/`

| File | Contents |
|---|---|
| `config.json` | All settings including API keys |
| `mappings.json` | Device mapping records (one per JC system ID) |
| `sync_runs.json` | Last 200 sync run summaries |
| `sync_events.jsonl` | Append-only event log (one JSON object per line) |

> **Security:** `data/` is excluded from git via `.gitignore`. It contains your API keys. Keep it out of version control and back it up.

---

## 3. Prerequisites

- Docker + Docker Compose v2
- A JumpCloud admin API key
- A Snipe-IT instance with API access
- Network access from the Docker host to both APIs

---

## 4. One-Time Snipe-IT Setup

Create a custom field in Snipe-IT so the portal can store the JumpCloud system ID on each asset. This stable link survives device reinstalls.

### Steps

1. Log into Snipe-IT as admin.
2. Go to **Settings → Custom Fields**.
3. Create or open a fieldset (e.g. "JumpCloud Metadata").
4. Add a field:
   - **Field name:** `JumpCloud System ID`
   - **Field type:** Text
   - **Required:** No
5. Assign that fieldset to your hardware models (Fieldset → Models tab).
6. Find the field's column number:
   - Click the field in Custom Fields settings.
   - The DB column name is shown as `_snipeit_jc_system_id_N`.
   - Note the number `N` — this is your `SNIPEIT_JC_FIELD_ID`.

> **Example:** if the column is `_snipeit_jc_system_id_3`, set `SNIPEIT_JC_FIELD_ID=3` in settings.

---

## 5. Installation & First Run

### Step 1 — Get the code

```bash
git clone <your-repo> jc-snipeit
cd jc-snipeit
```

### Step 2 — (Optional) pre-load credentials

You can configure everything via the Settings UI after launch. Or pre-load credentials now:

```bash
cp .env.example .env
# edit .env and fill in JC_API_KEY, SNIPEIT_BASE_URL, SNIPEIT_API_KEY, SNIPEIT_JC_FIELD_ID
```

On first startup, these env vars are written to `data/config.json` automatically.

### Step 3 — Start

```bash
docker compose up -d
```

That's it. Two containers start — backend and frontend. No database to provision.

### Step 4 — Configure in the UI

Open [http://localhost:3000](http://localhost:3000) → **Settings**.  
Fill in your API keys and click **Test Connections**. Both should show green.

### Step 5 — Dry run first

On the **Dashboard**, check **Dry run** and click **Sync Now**.  
Go to **Sync Logs** to see exactly what *would* change — no writes happen yet.

### Step 6 — Live sync

Once satisfied, uncheck **Dry run** and click **Sync Now**.

---

## 6. Configuration Reference

All settings live in `data/config.json` and are editable from the Settings page.

| Key | Default | Description |
|---|---|---|
| `jc_api_key` | — | JumpCloud admin API key |
| `snipeit_base_url` | — | Your Snipe-IT URL (no trailing slash) |
| `snipeit_api_key` | — | Snipe-IT user API token |
| `snipeit_jc_field_id` | `0` | The `N` from `_snipeit_jc_system_id_N` in Snipe-IT |
| `sync_interval_minutes` | `60` | Background sync frequency |
| `auto_resolve_conflicts` | `false` | Auto checkin+checkout on user conflicts |
| `dry_run_mode` | `false` | Global dry-run override — no writes to Snipe-IT |
| `default_snipeit_status_id` | `1` | Status label ID for new assets |
| `default_snipeit_model_id` | `1` | Model ID for new assets |
| `default_snipeit_category_id` | `1` | Category ID for new assets |

### How to find Snipe-IT IDs

Navigate to the item in Snipe-IT and check the URL — the ID is the number at the end.  
Or query the API:
```
GET /api/v1/statuslabels
GET /api/v1/models
GET /api/v1/categories
```

---

## 7. Sync Logic

### Device matching (priority order)

The portal never creates a duplicate. It checks these in order:

| Priority | Method | Details |
|---|---|---|
| 1 | **Local mapping** | `mappings.json` already links this JC system ID to a Snipe-IT asset ID — fastest path |
| 2 | **Serial number** | `GET /api/v1/hardware?serial={serial}` — most reliable physical identity |
| 3 | **JC system ID custom field** | Searches Snipe-IT assets where the custom field equals this JC system ID |
| 4 | **Create new** | Only if all above fail |

### After matching an asset

- If the JumpCloud display name differs from the Snipe-IT asset name → rename the Snipe-IT asset.
- Write/update the JC system ID into the custom field so future syncs can find it even after a DB reset.

### Checkout behaviour

| Scenario | Default | With `auto_resolve_conflicts = true` |
|---|---|---|
| Asset not checked out | Checkout to JC user | Same |
| Checked out to same user | No-op | Same |
| Checked out to different user | Flag conflict | Checkin → checkout to JC user |
| JC user not in Snipe-IT | Skip, retry next cycle | Same |
| No user bound to device | Skip | Same |

---

## 8. API Reference

Base: `http://localhost:8000` — interactive docs at `/docs`

### Sync

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/sync/run` | Start sync. Body: `{"dry_run": bool}` |
| `GET` | `/api/sync/status` | Is a sync running? + last run summary |
| `GET` | `/api/sync/runs` | All run summaries. Query: `skip`, `limit` |
| `GET` | `/api/sync/runs/{id}/events` | Events for one run |

### Devices

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/devices` | All device mappings. Query: `filter` (all/conflict/error/unmatched) |
| `GET` | `/api/devices/stats` | Counts by status |
| `GET` | `/api/devices/{jc_system_id}` | One device + recent events |
| `PATCH` | `/api/devices/{jc_system_id}/override-asset` | Manually link to Snipe-IT asset. Body: `{"snipeit_asset_id": int}` |
| `POST` | `/api/devices/{jc_system_id}/resolve-conflict` | Clear conflict flag |
| `POST` | `/api/devices/{jc_system_id}/force-sync` | Re-sync one device now |

### Logs

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/logs/events` | Event log. Query: `event_type`, `jc_system_id` |
| `GET` | `/api/logs/export` | Download all events as CSV |

### Settings

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/settings` | All config (API keys masked) |
| `PATCH` | `/api/settings` | Save config. Body: `{"key": "value", …}` |
| `POST` | `/api/settings/test-connections` | Ping both APIs |

---

## 9. Admin Portal Pages

### Dashboard
Live stats (total devices, OK, conflicts, errors, unmatched), **Sync Now** button with dry-run toggle, active sync indicator, last 5 run summaries.

### Devices
Full table: JC hostname, serial, Snipe-IT asset, JC user, checkout status, last sync time, result badge.  
Filter tabs: All / Conflict / Error / Unmatched.  
Click any row to open a detail drawer with full field values, conflict resolution, force sync, and manual asset ID override.

### Sync Logs
Expandable list of all sync runs. Click a run to see every event — timestamp, device, event type, old/new values. CSV export button.

### Settings
All config fields with descriptions, toggle switches for boolean options, Test Connections button with live status indicators.

---

## 10. Common Operations

### Change any setting

Settings page → edit → Save Settings. Takes effect immediately (no restart needed).  
The sync schedule is rescheduled live when you change the interval.

### Manually link a device to a specific Snipe-IT asset

Devices → click device → **Override Snipe-IT Asset** → enter asset ID → Apply.

```bash
# or via API:
curl -X PATCH http://localhost:8000/api/devices/{jc_system_id}/override-asset \
  -H "Content-Type: application/json" \
  -d '{"snipeit_asset_id": 42}'
```

### Re-sync one device immediately

Devices → click device → **Force Sync**.

### Resolve a checkout conflict

Devices → filter **Conflict** → click device → read the conflict detail → **Clear Conflict**.  
The next sync cycle will checkout to the JumpCloud user.

### View live backend logs

```bash
docker compose logs -f backend
```

### Export sync history

```bash
curl http://localhost:8000/api/logs/export -o sync_events.csv
```

### Restart after a code update

```bash
docker compose build backend
docker compose up -d
```

### Back up all state

```bash
cp -r data/ data-backup-$(date +%Y%m%d)/
```

---

## 11. Troubleshooting

### "A sync is already in progress" (409)

The sync lock is held. Wait for the current sync to finish, or if it seems stuck:
```bash
docker compose restart backend
```

### JumpCloud API fails

- Verify `jc_api_key` in Settings → Test Connections.
- The key needs read access to Systems and Users (created in JumpCloud Admin → API Settings).

### Snipe-IT API fails

- Verify `snipeit_base_url` (no trailing slash) and `snipeit_api_key`.
- The API token user needs hardware read/write and user read permissions.

### Assets are being duplicated

- `snipeit_jc_field_id` is `0` or wrong → the custom field lookup is disabled.
- Verify the number matches `_snipeit_jc_system_id_N` exactly.
- The fieldset must be assigned to the models those assets use.

### "User not found in Snipe-IT"

The JumpCloud user hasn't been synced to Snipe-IT via LDAP yet. The portal will retry automatically on the next sync cycle. Check your Snipe-IT LDAP sync configuration if the user never appears.

### Device shows "unmatched" after multiple syncs

The device has no serial number (common for VMs) and the custom field lookup is not finding it. Use the manual override (Devices → Override Snipe-IT Asset) to link them once — all future syncs use the cached mapping.

### Inspect the raw data files

```bash
# All device mappings
cat data/mappings.json | python3 -m json.tool

# Last 5 sync runs
cat data/sync_runs.json | python3 -m json.tool | head -100

# Last 20 events
tail -20 data/sync_events.jsonl | python3 -c "import sys,json; [print(json.dumps(json.loads(l), indent=2)) for l in sys.stdin]"
```

---

## 12. Development — Run Without Docker

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export DATA_DIR=./data   # store data locally instead of /app/data

uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev   # starts on :5173, proxies /api → localhost:8000
```

The Vite dev proxy is configured in `vite.config.ts` — no CORS issues in development.

---

## 13. Project Structure

```
jc-snipeit/
│
├── data/                          # ← CREATED AT RUNTIME (gitignored)
│   ├── config.json                #   all settings + API keys
│   ├── mappings.json              #   device→asset mapping records
│   ├── sync_runs.json             #   last 200 run summaries
│   └── sync_events.jsonl          #   append-only event log
│
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI app entry point + lifespan
│   │   ├── storage.py             # all file I/O — read/write JSON + JSONL
│   │   ├── scheduler.py           # APScheduler background sync
│   │   ├── services/
│   │   │   ├── jumpcloud.py       # JumpCloud API client (paginated, retried)
│   │   │   ├── snipeit.py         # Snipe-IT API client (rate-limited, retried)
│   │   │   └── sync_engine.py     # core sync logic + engine factory
│   │   └── api/
│   │       ├── sync.py            # POST /run, GET /status, GET /runs
│   │       ├── devices.py         # device CRUD + force-sync + conflict resolve
│   │       ├── logs.py            # event log + CSV export
│   │       └── settings.py        # config read/write + connection test
│   ├── requirements.txt           # 5 packages only
│   └── Dockerfile
│
├── frontend/
│   ├── src/
│   │   ├── api/client.ts          # typed fetch wrapper + all API types
│   │   ├── App.tsx                # router setup
│   │   ├── components/Layout.tsx  # sidebar nav
│   │   └── pages/
│   │       ├── Dashboard.tsx
│   │       ├── Devices.tsx
│   │       ├── Logs.tsx
│   │       └── Settings.tsx
│   ├── vite.config.ts             # dev proxy: /api → :8000
│   ├── nginx.conf                 # production: serve SPA + proxy /api
│   └── Dockerfile                 # multi-stage: node build → nginx
│
├── docker-compose.yml             # 2 containers: backend + frontend
├── .env.example                   # optional credential bootstrap
├── .gitignore                     # excludes data/ and .env
└── README.md
```

### Key data model (mappings.json)

Each key in `mappings.json` is a JumpCloud system ID. Each value:

```json
{
  "jc_system_id":       "abc123",
  "jc_serial_number":   "C02XY1234ABC",
  "jc_display_name":    "MacBook-Pro-Vinh",
  "jc_os":              "macOS 14.5",
  "jc_user_id":         "u789",
  "jc_user_email":      "vinh@company.com",
  "jc_user_display":    "Vinh Mai",
  "snipeit_asset_id":   42,
  "snipeit_asset_tag":  "JC-4ABC",
  "snipeit_asset_name": "MacBook-Pro-Vinh",
  "snipeit_user_id":    7,
  "snipeit_user_email": "vinh@company.com",
  "last_synced_at":     "2025-06-19T10:30:00+00:00",
  "last_sync_result":   "ok",
  "conflict_flag":      false,
  "conflict_detail":    null,
  "created_at":         "2025-06-01T08:00:00+00:00"
}
```
