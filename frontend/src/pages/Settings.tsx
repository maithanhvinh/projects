import { useEffect, useState } from "react";
import { api, type ConnectionTestResult } from "../api/client";

const FIELDS: { key: string; label: string; type?: string; hint?: string }[] = [
  { key: "jc_api_key", label: "JumpCloud API Key", type: "password", hint: "Found in JumpCloud Admin Portal → API Settings" },
  { key: "snipeit_base_url", label: "Snipe-IT Base URL", hint: "e.g. https://snipeit.example.com" },
  { key: "snipeit_api_key", label: "Snipe-IT API Key", type: "password", hint: "User → API Keys in Snipe-IT" },
  { key: "snipeit_jc_field_id", label: "JC Field ID", hint: "The N in _snipeit_jc_system_id_N from your Snipe-IT custom field" },
  { key: "sync_interval_minutes", label: "Sync Interval (minutes)", hint: "How often the background sync runs. Minimum 5." },
  { key: "default_snipeit_status_id", label: "Default Status ID", hint: "Snipe-IT status label ID for new assets (usually 1 = Ready to Deploy)" },
  { key: "default_snipeit_model_id", label: "Default Model ID", hint: "Snipe-IT model ID to use when creating assets" },
  { key: "default_snipeit_category_id", label: "Default Category ID", hint: "Snipe-IT category ID to use when creating assets" },
];

const TOGGLES: { key: string; label: string; hint: string }[] = [
  { key: "auto_resolve_conflicts", label: "Auto-resolve checkout conflicts", hint: "When enabled, conflicting checkouts are automatically fixed (checkin + re-checkout). When disabled (default), they are flagged for manual review." },
  { key: "dry_run_mode", label: "Global dry-run mode", hint: "When enabled, no changes are written to Snipe-IT — useful for testing." },
];

function ConnectionDot({ result }: { result: { ok: boolean; error: string | null } | undefined }) {
  if (!result) return <span className="w-2 h-2 rounded-full bg-gray-600 inline-block" />;
  return result.ok
    ? <span className="w-2 h-2 rounded-full bg-green-400 inline-block" />
    : <span className="w-2 h-2 rounded-full bg-red-500 inline-block" title={result.error ?? ""} />;
}

export default function Settings() {
  const [cfg, setCfg] = useState<Record<string, string>>({});
  const [edited, setEdited] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [connResult, setConnResult] = useState<ConnectionTestResult | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.settings.get().then((data) => {
      setCfg(data);
      setEdited(data);
    });
  }, []);

  const save = async () => {
    setSaving(true);
    setMsg(null);
    setError(null);
    try {
      await api.settings.update(edited);
      setCfg(edited);
      setMsg("Settings saved.");
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const testConnections = async () => {
    setTesting(true);
    setConnResult(null);
    // Save first so the test uses the latest values
    try {
      await api.settings.update(edited);
    } catch { /* ignore */ }
    try {
      const result = await api.settings.testConnections();
      setConnResult(result);
    } finally {
      setTesting(false);
    }
  };

  const set = (key: string, value: string) => setEdited((prev) => ({ ...prev, [key]: value }));

  return (
    <div className="p-8 max-w-2xl">
      <div className="mb-8">
        <h1 className="text-2xl font-bold text-white">Settings</h1>
        <p className="text-sm text-gray-500 mt-0.5">Configure API credentials and sync behaviour.</p>
      </div>

      {msg && <div className="mb-4 px-4 py-3 bg-green-950 border border-green-700 rounded-lg text-green-300 text-sm">{msg}</div>}
      {error && <div className="mb-4 px-4 py-3 bg-red-950 border border-red-700 rounded-lg text-red-300 text-sm">{error}</div>}

      <div className="space-y-6">
        {/* Text/password fields */}
        <div className="bg-surface border border-border rounded-lg divide-y divide-border/40">
          {FIELDS.map(({ key, label, type, hint }) => (
            <div key={key} className="px-5 py-4">
              <label className="block text-sm font-medium text-white mb-1">{label}</label>
              {hint && <p className="text-xs text-gray-500 mb-2">{hint}</p>}
              <input
                type={type ?? "text"}
                value={edited[key] ?? ""}
                onChange={(e) => set(key, e.target.value)}
                placeholder={type === "password" ? "••••••••" : ""}
                className="w-full bg-surface2 border border-border rounded-md px-3 py-2 text-sm text-white
                           focus:outline-none focus:ring-1 focus:ring-indigo-500 placeholder:text-gray-600"
              />
            </div>
          ))}
        </div>

        {/* Toggle fields */}
        <div className="bg-surface border border-border rounded-lg divide-y divide-border/40">
          {TOGGLES.map(({ key, label, hint }) => (
            <div key={key} className="px-5 py-4 flex items-start justify-between gap-4">
              <div className="flex-1">
                <div className="text-sm font-medium text-white">{label}</div>
                <div className="text-xs text-gray-500 mt-0.5">{hint}</div>
              </div>
              <button
                onClick={() => set(key, edited[key] === "true" ? "false" : "true")}
                className={`relative inline-flex h-6 w-11 flex-shrink-0 rounded-full border-2 border-transparent
                            transition-colors ${edited[key] === "true" ? "bg-indigo-600" : "bg-gray-700"}`}
              >
                <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transform transition-transform
                                  ${edited[key] === "true" ? "translate-x-5" : "translate-x-0"}`} />
              </button>
            </div>
          ))}
        </div>

        {/* Actions */}
        <div className="flex items-center gap-3">
          <button onClick={save} disabled={saving}
            className="px-5 py-2 bg-indigo-600 hover:bg-indigo-500 disabled:bg-gray-700 disabled:text-gray-500
                       text-white text-sm font-semibold rounded-lg transition-colors">
            {saving ? "Saving…" : "Save Settings"}
          </button>

          <button onClick={testConnections} disabled={testing}
            className="px-4 py-2 bg-surface border border-border hover:bg-surface2 text-gray-300
                       text-sm font-medium rounded-lg transition-colors">
            {testing ? "Testing…" : "Test Connections"}
          </button>
        </div>

        {/* Connection test results */}
        {connResult && (
          <div className="bg-surface border border-border rounded-lg p-5 space-y-3">
            <h3 className="text-sm font-semibold text-white">Connection Test Results</h3>
            {(["jumpcloud", "snipeit"] as const).map((svc) => (
              <div key={svc} className="flex items-center gap-3">
                <ConnectionDot result={connResult[svc]} />
                <span className="text-sm font-medium text-white capitalize">{svc === "snipeit" ? "Snipe-IT" : "JumpCloud"}</span>
                {connResult[svc]?.ok
                  ? <span className="text-xs text-green-400">Connected</span>
                  : <span className="text-xs text-red-400">{connResult[svc]?.error ?? "Failed"}</span>}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
