import { useEffect, useState, useCallback } from "react";
import { api, type SyncStatus, type DeviceStats, type SyncRun } from "../api/client";

function StatCard({ label, value, sub, color }: { label: string; value: number | string; sub?: string; color?: string }) {
  return (
    <div className="bg-surface border border-border rounded-lg p-5">
      <div className="text-xs text-gray-500 uppercase tracking-wide mb-1">{label}</div>
      <div className={`text-3xl font-bold ${color ?? "text-white"}`}>{value}</div>
      {sub && <div className="text-xs text-gray-500 mt-1">{sub}</div>}
    </div>
  );
}

function RunSummary({ run }: { run: SyncRun }) {
  const duration =
    run.finished_at && run.started_at
      ? Math.round((new Date(run.finished_at).getTime() - new Date(run.started_at).getTime()) / 1000)
      : null;

  return (
    <div className="bg-surface border border-border rounded-lg p-5">
      <div className="flex items-center gap-3 mb-3">
        <span
          className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold ${
            run.status === "completed"
              ? "bg-green-900 text-green-300"
              : run.status === "running"
              ? "bg-blue-900 text-blue-300 animate-pulse"
              : "bg-red-900 text-red-300"
          }`}
        >
          {run.status}
        </span>
        {run.dry_run && (
          <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold bg-yellow-900 text-yellow-300">
            DRY RUN
          </span>
        )}
        <span className="text-xs text-gray-500 ml-auto">
          {run.started_at ? new Date(run.started_at).toLocaleString() : "—"}
          {duration !== null ? ` · ${duration}s` : ""}
        </span>
      </div>
      <div className="grid grid-cols-4 gap-3 text-center">
        {[
          ["Created", run.devices_created, "text-green-400"],
          ["Updated", run.devices_updated, "text-blue-400"],
          ["Checkouts", run.checkouts_done, "text-indigo-400"],
          ["Conflicts", run.conflicts_found, run.conflicts_found > 0 ? "text-yellow-400" : "text-gray-500"],
          ["Errors", run.errors_count, run.errors_count > 0 ? "text-red-400" : "text-gray-500"],
          ["Total", run.devices_total, "text-white"],
        ].map(([label, val, cls]) => (
          <div key={String(label)} className="bg-surface2 rounded p-2">
            <div className={`text-lg font-bold ${cls}`}>{String(val)}</div>
            <div className="text-xs text-gray-500">{String(label)}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function Dashboard() {
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [stats, setStats] = useState<DeviceStats | null>(null);
  const [recentRuns, setRecentRuns] = useState<SyncRun[]>([]);
  const [dryRun, setDryRun] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, st, runs] = await Promise.all([
        api.sync.status(),
        api.devices.stats(),
        api.sync.runs(0, 5),
      ]);
      setStatus(s);
      setStats(st);
      setRecentRuns(runs.items);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [load]);

  const triggerSync = async () => {
    setSyncing(true);
    setMsg(null);
    setError(null);
    try {
      await api.sync.run(dryRun);
      setMsg(dryRun ? "Dry-run sync started — check Sync Logs for preview." : "Sync started.");
      setTimeout(load, 1500);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSyncing(false);
    }
  };

  const isRunning = status?.is_running ?? false;

  return (
    <div className="p-8">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-2xl font-bold text-white">Dashboard</h1>
          <p className="text-sm text-gray-500 mt-0.5">JumpCloud ↔ Snipe-IT asset sync</p>
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-gray-400 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={dryRun}
              onChange={(e) => setDryRun(e.target.checked)}
              className="rounded"
            />
            Dry run
          </label>
          <button
            onClick={triggerSync}
            disabled={syncing || isRunning}
            className="px-4 py-2 bg-indigo-600 hover:bg-indigo-500 disabled:bg-gray-700 disabled:text-gray-500
                       text-white text-sm font-semibold rounded-lg transition-colors"
          >
            {isRunning ? "⟳ Syncing…" : "▶ Sync Now"}
          </button>
        </div>
      </div>

      {error && (
        <div className="mb-4 px-4 py-3 bg-red-950 border border-red-700 rounded-lg text-red-300 text-sm">{error}</div>
      )}
      {msg && (
        <div className="mb-4 px-4 py-3 bg-green-950 border border-green-700 rounded-lg text-green-300 text-sm">{msg}</div>
      )}
      {isRunning && (
        <div className="mb-4 px-4 py-3 bg-blue-950 border border-blue-700 rounded-lg text-blue-300 text-sm animate-pulse">
          Sync in progress…
        </div>
      )}

      {/* Stats */}
      {stats && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-8">
          <StatCard label="Total Devices" value={stats.total} />
          <StatCard label="Synced OK" value={stats.ok} color="text-green-400" />
          <StatCard label="Unmatched" value={stats.unmatched} color={stats.unmatched > 0 ? "text-yellow-400" : "text-white"} sub="no Snipe-IT asset" />
          <StatCard label="Conflicts" value={stats.conflicts} color={stats.conflicts > 0 ? "text-yellow-400" : "text-white"} sub="need review" />
          <StatCard label="Errors" value={stats.errors} color={stats.errors > 0 ? "text-red-400" : "text-white"} />
        </div>
      )}

      {/* Recent runs */}
      <h2 className="text-base font-semibold text-white mb-3">Recent Sync Runs</h2>
      {recentRuns.length === 0 ? (
        <div className="text-gray-500 text-sm py-8 text-center bg-surface border border-border rounded-lg">
          No sync runs yet — click Sync Now to start.
        </div>
      ) : (
        <div className="space-y-3">
          {recentRuns.map((r) => (
            <RunSummary key={r.id} run={r} />
          ))}
        </div>
      )}
    </div>
  );
}
