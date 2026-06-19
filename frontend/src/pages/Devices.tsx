import { useEffect, useState, useCallback } from "react";
import { api, type DeviceMapping } from "../api/client";

const FILTERS = ["all", "conflict", "error", "unmatched"] as const;
type Filter = (typeof FILTERS)[number];

function ResultBadge({ result, conflict }: { result: string | null; conflict: boolean }) {
  if (conflict) return <span className="px-2 py-0.5 rounded text-xs font-semibold bg-yellow-900 text-yellow-300">conflict</span>;
  if (result === "ok") return <span className="px-2 py-0.5 rounded text-xs font-semibold bg-green-900 text-green-300">ok</span>;
  if (result === "error") return <span className="px-2 py-0.5 rounded text-xs font-semibold bg-red-900 text-red-300">error</span>;
  if (result === "dry_run") return <span className="px-2 py-0.5 rounded text-xs font-semibold bg-yellow-900 text-yellow-200">dry run</span>;
  return <span className="px-2 py-0.5 rounded text-xs font-semibold bg-gray-800 text-gray-400">—</span>;
}

function DeviceDetail({ device, onClose, onRefresh }: {
  device: DeviceMapping & { recent_events?: any[] };
  onClose: () => void;
  onRefresh: () => void;
}) {
  const [overrideId, setOverrideId] = useState("");
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const resolveConflict = async () => {
    setSaving(true);
    try {
      await api.devices.resolveConflict(device.jc_system_id);
      setMsg("Conflict cleared.");
      onRefresh();
    } finally {
      setSaving(false);
    }
  };

  const forceSync = async () => {
    setSaving(true);
    try {
      await api.devices.forceSync(device.jc_system_id);
      setMsg("Force sync started.");
    } finally {
      setSaving(false);
    }
  };

  const applyOverride = async () => {
    if (!overrideId) return;
    setSaving(true);
    try {
      await api.devices.overrideAsset(device.jc_system_id, parseInt(overrideId));
      setMsg("Asset override saved.");
      onRefresh();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/60 z-50 flex justify-end" onClick={onClose}>
      <div className="w-full max-w-lg bg-gray-900 border-l border-border h-full overflow-y-auto p-6 shadow-2xl"
           onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between mb-5">
          <h2 className="text-lg font-bold text-white truncate">{device.jc_display_name ?? device.jc_system_id}</h2>
          <button onClick={onClose} className="text-gray-400 hover:text-white text-xl leading-none">✕</button>
        </div>

        {msg && <div className="mb-4 px-3 py-2 bg-green-950 border border-green-700 rounded text-green-300 text-sm">{msg}</div>}

        <div className="space-y-4 text-sm">
          <Section title="JumpCloud">
            <Row label="System ID" value={device.jc_system_id} mono />
            <Row label="Serial" value={device.jc_serial_number} mono />
            <Row label="OS" value={device.jc_os} />
            <Row label="User" value={device.jc_user_email} />
          </Section>

          <Section title="Snipe-IT">
            <Row label="Asset ID" value={device.snipeit_asset_id?.toString()} mono />
            <Row label="Asset Tag" value={device.snipeit_asset_tag} mono />
            <Row label="Asset Name" value={device.snipeit_asset_name} />
            <Row label="Checked-out to" value={device.snipeit_user_email} />
          </Section>

          <Section title="Sync Status">
            <Row label="Last synced" value={device.last_synced_at ? new Date(device.last_synced_at).toLocaleString() : "never"} />
            <Row label="Result" value={<ResultBadge result={device.last_sync_result} conflict={device.conflict_flag} />} />
            {device.conflict_detail && <Row label="Conflict" value={<span className="text-yellow-300">{device.conflict_detail}</span>} />}
            {device.sync_error_detail && <Row label="Error" value={<span className="text-red-300">{device.sync_error_detail}</span>} />}
          </Section>

          {/* Actions */}
          <div className="flex flex-wrap gap-2 pt-2">
            {device.conflict_flag && (
              <button onClick={resolveConflict} disabled={saving}
                className="px-3 py-1.5 bg-yellow-700 hover:bg-yellow-600 text-white text-xs rounded transition-colors">
                Clear Conflict
              </button>
            )}
            <button onClick={forceSync} disabled={saving}
              className="px-3 py-1.5 bg-indigo-700 hover:bg-indigo-600 text-white text-xs rounded transition-colors">
              Force Sync
            </button>
          </div>

          <Section title="Override Snipe-IT Asset">
            <div className="flex gap-2">
              <input value={overrideId} onChange={(e) => setOverrideId(e.target.value)}
                placeholder="Snipe-IT asset ID"
                className="flex-1 bg-surface2 border border-border rounded px-3 py-1.5 text-sm text-white" />
              <button onClick={applyOverride} disabled={saving}
                className="px-3 py-1.5 bg-gray-700 hover:bg-gray-600 text-white text-xs rounded transition-colors">
                Apply
              </button>
            </div>
          </Section>

          {device.recent_events && device.recent_events.length > 0 && (
            <Section title={`Recent Events (${device.recent_events.length})`}>
              <div className="space-y-1 max-h-64 overflow-y-auto">
                {device.recent_events.map((e: any) => (
                  <div key={e.id} className="flex gap-2 text-xs py-1 border-b border-border/40">
                    <span className="text-gray-500 w-32 flex-shrink-0">{e.created_at ? new Date(e.created_at).toLocaleTimeString() : ""}</span>
                    <span className={`font-medium ${e.event_type.includes("error") ? "text-red-400" : e.event_type.includes("conflict") ? "text-yellow-400" : "text-blue-400"}`}>
                      {e.event_type}
                    </span>
                    {e.new_value && <span className="text-green-400">{e.new_value}</span>}
                  </div>
                ))}
              </div>
            </Section>
          )}
        </div>
      </div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">{title}</div>
      <div className="bg-surface border border-border rounded-lg divide-y divide-border/40">{children}</div>
    </div>
  );
}

function Row({ label, value, mono }: { label: string; value: React.ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-start gap-2 px-3 py-2">
      <span className="text-gray-500 w-32 flex-shrink-0">{label}</span>
      <span className={`text-white truncate flex-1 ${mono ? "font-mono text-xs" : ""}`}>{value ?? <span className="text-gray-600">—</span>}</span>
    </div>
  );
}

export default function Devices() {
  const [devices, setDevices] = useState<DeviceMapping[]>([]);
  const [total, setTotal] = useState(0);
  const [filter, setFilter] = useState<Filter>("all");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<DeviceMapping | null>(null);
  const [detail, setDetail] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);
  const LIMIT = 50;

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.devices.list(page * LIMIT, LIMIT, filter);
      setDevices(data.items);
      setTotal(data.total);
    } finally {
      setLoading(false);
    }
  }, [filter, page]);

  useEffect(() => {
    load();
  }, [load]);

  const openDetail = async (d: DeviceMapping) => {
    setSelected(d);
    const full = await api.devices.get(d.jc_system_id);
    setDetail(full);
  };

  return (
    <div className="p-8">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-white">Devices</h1>
          <p className="text-sm text-gray-500 mt-0.5">{total} total</p>
        </div>
        <div className="flex gap-1">
          {FILTERS.map((f) => (
            <button key={f} onClick={() => { setFilter(f); setPage(0); }}
              className={`px-3 py-1.5 rounded text-xs font-medium transition-colors ${
                filter === f ? "bg-indigo-600 text-white" : "bg-surface text-gray-400 hover:text-white border border-border"
              }`}>
              {f}
            </button>
          ))}
        </div>
      </div>

      <div className="overflow-x-auto bg-surface border border-border rounded-lg">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border">
              {["JC Name", "Serial", "Snipe-IT Asset", "User", "Checkout", "Last Sync", "Status"].map((h) => (
                <th key={h} className="text-left px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wider">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={7} className="px-4 py-10 text-center text-gray-500">Loading…</td></tr>
            ) : devices.length === 0 ? (
              <tr><td colSpan={7} className="px-4 py-10 text-center text-gray-500">No devices found.</td></tr>
            ) : (
              devices.map((d) => (
                <tr key={d.id} onClick={() => openDetail(d)}
                  className="border-b border-border/40 hover:bg-surface2 cursor-pointer transition-colors">
                  <td className="px-4 py-3 font-medium text-white">{d.jc_display_name ?? <span className="text-gray-500">—</span>}</td>
                  <td className="px-4 py-3 font-mono text-xs text-gray-400">{d.jc_serial_number ?? "—"}</td>
                  <td className="px-4 py-3 text-gray-300">{d.snipeit_asset_name ?? <span className="text-yellow-500">unmatched</span>}</td>
                  <td className="px-4 py-3 text-gray-400 truncate max-w-32">{d.jc_user_email ?? "—"}</td>
                  <td className="px-4 py-3 text-xs">
                    {d.snipeit_user_email
                      ? <span className="text-green-400">{d.snipeit_user_email}</span>
                      : <span className="text-gray-600">not checked out</span>}
                  </td>
                  <td className="px-4 py-3 text-xs text-gray-500">
                    {d.last_synced_at ? new Date(d.last_synced_at).toLocaleString() : "never"}
                  </td>
                  <td className="px-4 py-3">
                    <ResultBadge result={d.last_sync_result} conflict={d.conflict_flag} />
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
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

      {selected && detail && (
        <DeviceDetail device={detail} onClose={() => { setSelected(null); setDetail(null); }} onRefresh={load} />
      )}
    </div>
  );
}
