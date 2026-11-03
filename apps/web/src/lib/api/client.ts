import { API_BASE_URL } from "@/lib/config";
import {
  ApiClientError,
  type BudgetSizeRequestBody,
  type BudgetSizeResponse,
  type ChartResponse,
  type DailyScanRequestBody,
  type TimeMachineEnqueueResponse,
  type TimeMachineLatestResponse,
  type TimeMachineRunRequestBody,
  type EntryCheckRequestBody,
  type EntryCheckResponse,
  type ExitPlanRequestBody,
  type ExitPlanResponse,
  type HealthResponse,
  type HistoryRunsResponse,
  type HistoryScansResponse,
  type JobStatusResponse,
  type JobsListResponse,
  type OrbScanRequestBody,
  type PlanGetResponse,
  type RiskCheckRequestBody,
  type RiskCheckResponse,
  type ScannerJobEnqueueResponse,
  type UniverseScanRequestBody,
  type WatchlistResponse,
  type WorkspaceStatus,
} from "@/lib/api/types";

export type FetchResult<T> =
  | { ok: true; data: T; fetchedAt: string }
  | { ok: false; error: ApiClientError; fetchedAt: string };

function utcNow(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

async function request<T>(
  path: string,
  init?: RequestInit,
  baseUrl: string = API_BASE_URL,
): Promise<FetchResult<T>> {
  const fetchedAt = utcNow();
  const url = `${baseUrl.replace(/\/$/, "")}${path}`;
  try {
    const res = await fetch(url, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.headers || {}),
      },
      cache: "no-store",
    });
    let body: unknown = null;
    const text = await res.text();
    if (text) {
      try {
        body = JSON.parse(text);
      } catch {
        body = text;
      }
    }
    if (!res.ok) {
      const errObj = body as {
        error?: { message?: string; code?: string };
        detail?:
          | string
          | { error?: { message?: string; code?: string }; message?: string };
      };
      const detailObj =
        typeof errObj?.detail === "object" && errObj.detail ? errObj.detail : null;
      const nestedErr = detailObj?.error;
      const message =
        errObj?.error?.message ||
        nestedErr?.message ||
        detailObj?.message ||
        (typeof errObj?.detail === "string" ? errObj.detail : null) ||
        `Request failed (${res.status})`;
      const code = errObj?.error?.code || nestedErr?.code;
      return {
        ok: false,
        fetchedAt,
        error: new ApiClientError(message, res.status, body, code),
      };
    }
    return { ok: true, data: body as T, fetchedAt };
  } catch (cause) {
    const message =
      cause instanceof TypeError
        ? "Backend unreachable — is the API running on 127.0.0.1:8000?"
        : cause instanceof Error
          ? cause.message
          : "Network error";
    return {
      ok: false,
      fetchedAt,
      error: new ApiClientError(message, 0, null, "network_error"),
    };
  }
}

export const api = {
  health: (baseUrl?: string) => request<HealthResponse>("/api/health", undefined, baseUrl),
  workspace: (baseUrl?: string) =>
    request<WorkspaceStatus>("/api/workspace", undefined, baseUrl),
  historyRuns: (params?: { limit?: number; tool?: string }, baseUrl?: string) => {
    const q = new URLSearchParams();
    if (params?.limit != null) q.set("limit", String(params.limit));
    if (params?.tool) q.set("tool", params.tool);
    const qs = q.toString();
    return request<HistoryRunsResponse>(
      `/api/history/runs${qs ? `?${qs}` : ""}`,
      undefined,
      baseUrl,
    );
  },
  historyScans: (params?: { limit?: number; mode?: string }, baseUrl?: string) => {
    const q = new URLSearchParams();
    if (params?.limit != null) q.set("limit", String(params.limit));
    if (params?.mode) q.set("mode", params.mode);
    const qs = q.toString();
    return request<HistoryScansResponse>(
      `/api/history/scans${qs ? `?${qs}` : ""}`,
      undefined,
      baseUrl,
    );
  },
  jobs: (kindPrefix?: string, baseUrl?: string) => {
    const qs = kindPrefix ? `?kind_prefix=${encodeURIComponent(kindPrefix)}` : "";
    return request<JobsListResponse>(`/api/jobs${qs}`, undefined, baseUrl);
  },
  job: (jobId: string, baseUrl?: string) =>
    request<JobStatusResponse>(`/api/jobs/${encodeURIComponent(jobId)}`, undefined, baseUrl),
  cancelJob: (jobId: string, baseUrl?: string) =>
    request<JobStatusResponse>(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
    }, baseUrl),
  watchlist: (baseUrl?: string) =>
    request<WatchlistResponse>("/api/watchlist", undefined, baseUrl),
  scannerUniverse: (body?: UniverseScanRequestBody, baseUrl?: string) =>
    request<ScannerJobEnqueueResponse>("/api/scanner/universe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }, baseUrl),
  scannerDaily: (body?: DailyScanRequestBody, baseUrl?: string) =>
    request<ScannerJobEnqueueResponse>("/api/scanner/daily", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }, baseUrl),
  scannerOrb: (body?: OrbScanRequestBody, baseUrl?: string) =>
    request<ScannerJobEnqueueResponse>("/api/scanner/orb", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }, baseUrl),
  entryCheck: (body: EntryCheckRequestBody, baseUrl?: string) =>
    request<EntryCheckResponse>("/api/entry/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }, baseUrl),
  exitPlan: (body?: ExitPlanRequestBody, baseUrl?: string) =>
    request<ExitPlanResponse>("/api/exit/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }, baseUrl),
  getPlan: (symbol?: string, baseUrl?: string) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<PlanGetResponse>(`/api/plan${qs}`, undefined, baseUrl);
  },
  budgetSize: (body?: BudgetSizeRequestBody, baseUrl?: string) =>
    request<BudgetSizeResponse>("/api/budget/size", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }, baseUrl),
  riskCheck: (body?: RiskCheckRequestBody, baseUrl?: string) =>
    request<RiskCheckResponse>("/api/risk/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }, baseUrl),
  chart: (
    symbol: string,
    params?: {
      interval?: string;
      range?: string;
      offline?: string;
      include_incomplete?: boolean;
      include_overlays?: boolean;
    },
    baseUrl?: string,
  ) => {
    const q = new URLSearchParams();
    if (params?.interval) q.set("interval", params.interval);
    if (params?.range) q.set("range", params.range);
    if (params?.offline) q.set("offline", params.offline);
    if (params?.include_incomplete != null) {
      q.set("include_incomplete", String(params.include_incomplete));
    }
    if (params?.include_overlays != null) {
      q.set("include_overlays", String(params.include_overlays));
    }
    const qs = q.toString();
    return request<ChartResponse>(
      `/api/charts/${encodeURIComponent(symbol)}${qs ? `?${qs}` : ""}`,
      undefined,
      baseUrl,
    );
  },
  timemachineRun: (body?: TimeMachineRunRequestBody, baseUrl?: string) =>
    request<TimeMachineEnqueueResponse>("/api/timemachine/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }, baseUrl),
  timemachineLatest: (symbol?: string, baseUrl?: string) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<TimeMachineLatestResponse>(
      `/api/timemachine/latest${qs}`,
      undefined,
      baseUrl,
    );
  },
};

export { API_BASE_URL };
