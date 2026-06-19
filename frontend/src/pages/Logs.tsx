import { useEffect, useState, useCallback } from "react";
import { api, type SyncRun, type SyncEvent } from "../api/client";

function EventTypeBadge({ type }: { type: string }) {
  const cls = type.includes("error")
    ? "bg-red-900 text-red-300"
    : type.includes("conflict")
    ? "bg-yellow-900 text-yellow-300"
    : type.includes("created")
    ? "bg-green-900 text-green-300"
    : type.includes("DRY")
    ? "bg-yellow-950 text-yellow-200"
    : "bg-indigo-900 text-indigo-300";
  return <span className={`px-2 py-0.5 rounded text-xs font-semibold ${cls}`}>{type}</span>;
}

export default function Logs() {
  const [runs, setRuns] = useState<SyncRun[]>([]);
  const [total, setTotal] = useState(0);
  const [expandedRun, setExpandedRun] = useState<number | null>(null);
  const [runEvents, setRunEvents] = useState<Record<number, SyncEvent[]>>({});
  const [page, setPage] = useState(0);
  const LIMIT = 20;

  const load = useCallback(async () => {
    const data = await api.sync.runs(page * LIMIT, LIMIT);
    setRuns(data.items);
    setTotal(data.total);
  }, [page]);

  useEffect(() => { load(); }, [load]);

  const toggleRun = async (runId: number) => {
    if (expandedRun === runId) {
      setExpandedRun(null);
      return;
    }
    setExpandedRun(runId);
    if (!runEvents[runId]) {
      const data = await api.sync.runEvents(runId);
      setRunEvents((prev) => ({ ...prev, [runId]: data.items }));
    }
  };

  const fmt = (iso: string | null) => iso ? new Date(iso).toLocaleString() : "—";
  const duration = (r: SyncRun) => r.finished_at && r.started_at
    ? `${Math.round((new Date(r.finished_at).getTime() - new Date(r.started_at).getTime()) / 1000)}s`
    : "…";

  return (
    <div className="p-8">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-white">Sync Logs</h1>
          <p className="text-sm text-gray-500 mt-0.5">{total} runs recorded</p>
        </div>
        <a href={api.logs.exportUrl()} download="sync_events.csv"
          className="px-3 py-2 bg-surface border border-border text-gray-400 hover:text-white text-sm rounded-lg transition-colors">
          ↓ Export CSV
        </a>
      </div>

      <div className="space-y-2">
        {runs.length === 0 ? (
          <div className="text-gray-500 text-sm py-10 text-center bg-surface border border-border rounded-lg">
            No sync runs yet.
          </div>
        ) : (
          runs.map((run) => (
            <div key={run.id} className="bg-surface border border-border rounded-lg overflow-hidden">
              <button
                className="w-full flex items-center gap-4 px-5 py-3 text-left hover:bg-surface2 transition-colors"
                onClick={() => toggleRun(run.id)}
              >
                <span className="text-gray-500 text-xs w-6">#{run.id}</span>
                <span className={`px-2 py-0.5 rounded text-xs font-semibold flex-shrink-0 ${
                  run.status === "completed" ? "bg-green-900 text-green-300"
                    : run.status === "running" ? "bg-blue-900 text-blue-300"
                    : "bg-red-900 text-red-300"
                }`}>{run.status}</span>
                {run.dry_run && <span className="px-2 py-0.5 rounded text-xs bg-yellow-900 text-yellow-300 flex-shrink-0">DRY</span>}
                <span className="text-xs text-gray-400 flex-shrink-0">{run.trigger}</span>
                <span className="text-xs text-gray-500">{fmt(run.started_at)} · {duration(run)}</span>
                <span className="ml-auto flex gap-3 text-xs">
                  {run.devices_created > 0 && <span className="text-green-400">+{run.devices_created}</span>}
                  {run.devices_updated > 0 && <span className="text-blue-400">~{run.devices_updated}</span>}
                  {run.checkouts_done > 0 && <span className="text-indigo-400">✓{run.checkouts_done}</span>}
                  {run.conflicts_found > 0 && <span className="text-yellow-400">⚠{run.conflicts_found}</span>}
                  {run.errors_count > 0 && <span className="text-red-400">✗{run.errors_count}</span>}
                </span>
                <span className="text-gray-600 text-xs">{expandedRun === run.id ? "▲" : "▼"}</span>
              </button>

              {expandedRun === run.id && (
                <div className="border-t border-border px-5 py-3">
                  {!runEvents[run.id] ? (
                    <div className="text-gray-500 text-sm py-4 text-center">Loading events…</div>
                  ) : runEvents[run.id].length === 0 ? (
                    <div className="text-gray-500 text-sm py-4 text-center">No events recorded for this run.</div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs">
                        <thead>
                          <tr className="border-b border-border">
                            {["Time", "JC System ID", "Event", "Old", "New", "Detail"].map((h) => (
                              <th key={h} className="text-left pb-2 pr-4 text-gray-600 font-medium">{h}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {runEvents[run.id].map((e) => (
                            <tr key={e.id} className="border-b border-border/30">
                              <td className="py-1.5 pr-4 text-gray-500 whitespace-nowrap">
                                {e.created_at ? new Date(e.created_at).toLocaleTimeString() : ""}
                              </td>
                              <td className="py-1.5 pr-4 font-mono text-gray-400 max-w-24 truncate">{e.jc_system_id ?? "—"}</td>
                              <td className="py-1.5 pr-4"><EventTypeBadge type={e.event_type} /></td>
                              <td className="py-1.5 pr-4 text-gray-500 max-w-28 truncate">{e.old_value ?? "—"}</td>
                              <td className="py-1.5 pr-4 text-green-400 max-w-28 truncate">{e.new_value ?? "—"}</td>
                              <td className="py-1.5 text-gray-500 max-w-48 truncate">{e.detail ?? "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}
            </div>
          ))
        )}
      </div>

      {total > LIMIT && (
        <div className="flex items-center justify-between mt-4 text-sm text-gray-500">
          <span>Page {page + 1} of {Math.ceil(total / LIMIT)}</span>
          <div className="flex gap-2">
            <button disabled={page === 0} onClick={() => setPage((p) => p - 1)}
              className="px-3 py-1 rounded bg-surface border border-border disabled:opacity-40 hover:text-white transition-colors">
              ← Prev
            </button>
            <button disabled={(page + 1) * LIMIT >= total} onClick={() => setPage((p) => p + 1)}
              className="px-3 py-1 rounded bg-surface border border-border disabled:opacity-40 hover:text-white transition-colors">
              Next →
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
