const BASE = import.meta.env.VITE_API_BASE ?? "";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers ?? {}),
    },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    throw new ApiError(res.status, body.detail ?? "Request failed");
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

// ── Sync ──────────────────────────────────────────────────────────────────────

export const api = {
  sync: {
    run: (dry_run: boolean) =>
      request("/api/sync/run", { method: "POST", body: JSON.stringify({ dry_run }) }),
    status: () => request<SyncStatus>("/api/sync/status"),
    runs: (skip = 0, limit = 20) => request<PagedResult<SyncRun>>(`/api/sync/runs?skip=${skip}&limit=${limit}`),
    runEvents: (runId: number) => request<{ items: SyncEvent[] }>(`/api/sync/runs/${runId}/events`),
  },

  devices: {
    list: (skip = 0, limit = 50, filter = "all") =>
      request<PagedResult<DeviceMapping>>(`/api/devices?skip=${skip}&limit=${limit}&filter=${filter}`),
    stats: () => request<DeviceStats>("/api/devices/stats"),
    get: (jcId: string) => request<DeviceMapping & { recent_events: SyncEvent[] }>(`/api/devices/${jcId}`),
    overrideAsset: (jcId: string, snipeitAssetId: number) =>
      request(`/api/devices/${jcId}/override-asset`, {
        method: "PATCH",
        body: JSON.stringify({ snipeit_asset_id: snipeitAssetId }),
      }),
    resolveConflict: (jcId: string) =>
      request(`/api/devices/${jcId}/resolve-conflict`, { method: "POST" }),
    forceSync: (jcId: string) =>
      request(`/api/devices/${jcId}/force-sync`, { method: "POST" }),
  },

  logs: {
    events: (skip = 0, limit = 100, eventType?: string, jcSystemId?: string) => {
      const params = new URLSearchParams({ skip: String(skip), limit: String(limit) });
      if (eventType) params.set("event_type", eventType);
      if (jcSystemId) params.set("jc_system_id", jcSystemId);
      return request<{ items: SyncEvent[] }>(`/api/logs/events?${params}`);
    },
    exportUrl: () => `${BASE}/api/logs/export`,
  },

  settings: {
    get: () => request<Record<string, string>>("/api/settings"),
    update: (data: Record<string, string>) =>
      request("/api/settings", { method: "PATCH", body: JSON.stringify(data) }),
    testConnections: () => request<ConnectionTestResult>("/api/settings/test-connections", { method: "POST" }),
  },

  health: () => request<{ status: string }>("/api/health"),
};

// ── Types ─────────────────────────────────────────────────────────────────────

export interface PagedResult<T> {
  total: number;
  items: T[];
}

export interface SyncStatus {
  is_running: boolean;
  last_run: SyncRun | null;
}

export interface SyncRun {
  id: number;
  started_at: string | null;
  finished_at: string | null;
  trigger: string;
  dry_run: boolean;
  status: string;
  devices_total: number;
  devices_created: number;
  devices_updated: number;
  devices_skipped: number;
  checkouts_done: number;
  conflicts_found: number;
  errors_count: number;
}

export interface SyncEvent {
  id: number;
  sync_run_id: number;
  jc_system_id: string | null;
  event_type: string;
  old_value: string | null;
  new_value: string | null;
  detail: string | null;
  dry_run: boolean;
  created_at: string | null;
}

export interface DeviceMapping {
  id: number;
  jc_system_id: string;
  jc_serial_number: string | null;
  jc_display_name: string | null;
  jc_os: string | null;
  jc_user_id: string | null;
  jc_user_email: string | null;
  jc_user_display: string | null;
  snipeit_asset_id: number | null;
  snipeit_asset_tag: string | null;
  snipeit_asset_name: string | null;
  snipeit_user_id: number | null;
  snipeit_user_email: string | null;
  last_synced_at: string | null;
  last_sync_result: string | null;
  sync_error_detail: string | null;
  conflict_flag: boolean;
  conflict_detail: string | null;
  created_at: string | null;
}

export interface DeviceStats {
  total: number;
  ok: number;
  conflicts: number;
  errors: number;
  unmatched: number;
}

export interface ConnectionTestResult {
  jumpcloud: { ok: boolean; error: string | null };
  snipeit: { ok: boolean; error: string | null };
}
