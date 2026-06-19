"""
All persistence is plain JSON/JSONL files in DATA_DIR (default: ./data).

Files:
  config.json        — all settings including API keys
  mappings.json      — device mappings keyed by jc_system_id
  sync_runs.json     — last MAX_RUNS sync run summaries
  sync_events.jsonl  — append-only event log (one JSON object per line)
"""

import asyncio
import json
import os
from pathlib import Path
from typing import Any

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
MAX_RUNS = 200  # keep last N run records

_lock = asyncio.Lock()  # single lock; all ops are fast local I/O so contention is negligible

CONFIG_DEFAULTS: dict[str, str] = {
    "jc_api_key": "",
    "snipeit_base_url": "",
    "snipeit_api_key": "",
    "snipeit_jc_field_id": "0",
    "sync_interval_minutes": "60",
    "auto_resolve_conflicts": "false",
    "dry_run_mode": "false",
    "default_snipeit_status_id": "1",
    "default_snipeit_model_id": "1",
    "default_snipeit_category_id": "1",
}


# ── Internal helpers ───────────────────────────────────────────────────────────

def _p(filename: str) -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR / filename


def _write_atomic(path: Path, content: str) -> None:
    """Write to a temp file then rename — safe against partial writes."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


# ── Config ─────────────────────────────────────────────────────────────────────

async def read_config() -> dict[str, str]:
    async with _lock:
        p = _p("config.json")
        if not p.exists():
            # Bootstrap from environment variables on first run
            cfg = CONFIG_DEFAULTS.copy()
            for key in CONFIG_DEFAULTS:
                env_val = os.environ.get(key.upper(), "")
                if env_val:
                    cfg[key] = env_val
            _write_atomic(p, json.dumps(cfg, indent=2))
            return cfg
        cfg = CONFIG_DEFAULTS.copy()
        cfg.update(json.loads(p.read_text(encoding="utf-8")))
        return cfg


async def write_config(updates: dict[str, str]) -> None:
    async with _lock:
        p = _p("config.json")
        cfg = CONFIG_DEFAULTS.copy()
        if p.exists():
            cfg.update(json.loads(p.read_text(encoding="utf-8")))
        cfg.update(updates)
        _write_atomic(p, json.dumps(cfg, indent=2))


# ── Device mappings ────────────────────────────────────────────────────────────

async def read_mappings() -> dict[str, dict]:
    async with _lock:
        p = _p("mappings.json")
        if not p.exists():
            return {}
        return json.loads(p.read_text(encoding="utf-8"))


async def write_mapping(jc_id: str, mapping: dict) -> None:
    """Upsert a single device mapping. Thread-safe, atomic write."""
    async with _lock:
        p = _p("mappings.json")
        data: dict = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        data[jc_id] = mapping
        _write_atomic(p, json.dumps(data, indent=2, default=str))


# ── Sync runs ──────────────────────────────────────────────────────────────────

async def read_runs() -> list[dict]:
    async with _lock:
        p = _p("sync_runs.json")
        if not p.exists():
            return []
        return json.loads(p.read_text(encoding="utf-8"))


async def write_run(run: dict) -> None:
    """Upsert a sync run record (newest first, capped at MAX_RUNS)."""
    async with _lock:
        p = _p("sync_runs.json")
        runs: list = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        updated = False
        for i, r in enumerate(runs):
            if r["id"] == run["id"]:
                runs[i] = run
                updated = True
                break
        if not updated:
            runs.insert(0, run)
        _write_atomic(p, json.dumps(runs[:MAX_RUNS], indent=2, default=str))


async def next_run_id() -> int:
    runs = await read_runs()
    return (max(r["id"] for r in runs) + 1) if runs else 1


# ── Sync events (append-only JSONL) ───────────────────────────────────────────

async def append_event(event: dict) -> None:
    async with _lock:
        p = _p("sync_events.jsonl")
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, default=str) + "\n")


async def read_events(
    limit: int = 500,
    event_type: str | None = None,
    jc_system_id: str | None = None,
    run_id: int | None = None,
) -> list[dict]:
    """Read events from the JSONL file, newest first, with optional filters."""
    async with _lock:
        p = _p("sync_events.jsonl")
        if not p.exists():
            return []
        lines = p.read_text(encoding="utf-8").splitlines()

    results = []
    for line in reversed(lines):
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event_type and event_type.lower() not in e.get("event_type", "").lower():
            continue
        if jc_system_id and e.get("jc_system_id") != jc_system_id:
            continue
        if run_id is not None and e.get("run_id") != run_id:
            continue
        results.append(e)
        if len(results) >= limit:
            break
    return results
