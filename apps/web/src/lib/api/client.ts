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
  type AlertsAddRequestBody,
  type AlertsAddResponse,
  type AlertsCheckRequestBody,
  type AlertsCheckResponse,
  type AlertsClockResponse,
  type AlertsHistoryResponse,
  type AlertsListResponse,
  type AlertsQuoteResponse,
  type CongressFetchRequestBody,
  type CongressHistoryResponse,
  type CongressImportTextResponse,
  type CongressNewRequestBody,
  type CongressParseRequestBody,
  type CongressResearchRequestBody,
  type CongressResearchResponse,
  type BrokerAccountResponse,
  type BrokerOrdersResponse,
  type BrokerPositionsResponse,
  type BrokerPreviewResponse,
  type BrokerStatusResponse,
  type TicketsActionResponse,
  type TicketsHistoryResponse,
  type TicketsLogResponse,
  type TicketsShowResponse,
  type TradeEnvelopeBase,
  type AnalystLatestResponse,
  type AnalystResearchRequestBody,
  type AnalystResearchResponse,
  type NewsCheckRequestBody,
  type NewsCheckResponse,
  type NewsLatestResponse,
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
  type UniverseResponse,
  type WatchlistResponse,
  type WorkspaceStatus,
  type AgentDataMode,
  type AgentConversationsResponse,
  type AgentMessageResponse,
  type AgentProviderResponse,
  type AgentResetResponse,
  type AgentResumeResponse,
  type AgentSessionCreateResponse,
  type AgentSessionGetResponse,
} from "@/lib/api/types";

export type FetchResult<T> =
  | { ok: true; data: T; fetchedAt: string }
  | { ok: false; error: ApiClientError; fetchedAt: string };

export type RequestOptions = {
  baseUrl?: string;
  signal?: AbortSignal;
};

function utcNow(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

async function request<T>(
  path: string,
  init?: RequestInit,
  options?: RequestOptions | string,
): Promise<FetchResult<T>> {
  const opts: RequestOptions =
    typeof options === "string" ? { baseUrl: options } : options || {};
  const fetchedAt = utcNow();
  const baseUrl = opts.baseUrl ?? API_BASE_URL;
  const url = `${baseUrl.replace(/\/$/, "")}${path}`;
  try {
    const res = await fetch(url, {
      ...init,
      signal: opts.signal ?? init?.signal,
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
    if (
      (cause instanceof DOMException && cause.name === "AbortError") ||
      (cause instanceof Error && cause.name === "AbortError")
    ) {
      return {
        ok: false,
        fetchedAt,
        error: new ApiClientError("Request aborted", 0, null, "aborted"),
      };
    }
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

function asOpts(baseUrlOrOpts?: string | RequestOptions): RequestOptions | undefined {
  if (baseUrlOrOpts == null) return undefined;
  if (typeof baseUrlOrOpts === "string") return { baseUrl: baseUrlOrOpts };
  return baseUrlOrOpts;
}

export const api = {
  health: (baseUrlOrOpts?: string | RequestOptions) =>
    request<HealthResponse>("/api/health", undefined, asOpts(baseUrlOrOpts)),
  workspace: (baseUrlOrOpts?: string | RequestOptions) =>
    request<WorkspaceStatus>("/api/workspace", undefined, asOpts(baseUrlOrOpts)),
  historyRuns: (
    params?: { limit?: number; tool?: string },
    baseUrlOrOpts?: string | RequestOptions,
  ) => {
    const q = new URLSearchParams();
    if (params?.limit != null) q.set("limit", String(params.limit));
    if (params?.tool) q.set("tool", params.tool);
    const qs = q.toString();
    return request<HistoryRunsResponse>(
      `/api/history/runs${qs ? `?${qs}` : ""}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  historyScans: (
    params?: { limit?: number; mode?: string },
    baseUrlOrOpts?: string | RequestOptions,
  ) => {
    const q = new URLSearchParams();
    if (params?.limit != null) q.set("limit", String(params.limit));
    if (params?.mode) q.set("mode", params.mode);
    const qs = q.toString();
    return request<HistoryScansResponse>(
      `/api/history/scans${qs ? `?${qs}` : ""}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  jobs: (kindPrefix?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = kindPrefix ? `?kind_prefix=${encodeURIComponent(kindPrefix)}` : "";
    return request<JobsListResponse>(`/api/jobs${qs}`, undefined, asOpts(baseUrlOrOpts));
  },
  job: (jobId: string, baseUrlOrOpts?: string | RequestOptions, signal?: AbortSignal) => {
    const opts = asOpts(baseUrlOrOpts) || {};
    if (signal) opts.signal = signal;
    return request<JobStatusResponse>(
      `/api/jobs/${encodeURIComponent(jobId)}`,
      undefined,
      opts,
    );
  },
  cancelJob: (jobId: string, baseUrlOrOpts?: string | RequestOptions) =>
    request<JobStatusResponse>(
      `/api/jobs/${encodeURIComponent(jobId)}/cancel`,
      { method: "POST" },
      asOpts(baseUrlOrOpts),
    ),
  watchlist: (baseUrlOrOpts?: string | RequestOptions) =>
    request<WatchlistResponse>("/api/watchlist", undefined, asOpts(baseUrlOrOpts)),
  universe: (baseUrlOrOpts?: string | RequestOptions) =>
    request<UniverseResponse>("/api/universe", undefined, asOpts(baseUrlOrOpts)),
  scannerUniverse: (body?: UniverseScanRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<ScannerJobEnqueueResponse>(
      "/api/scanner/universe",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  scannerDaily: (body?: DailyScanRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<ScannerJobEnqueueResponse>(
      "/api/scanner/daily",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  scannerOrb: (body?: OrbScanRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<ScannerJobEnqueueResponse>(
      "/api/scanner/orb",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  entryCheck: (body: EntryCheckRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<EntryCheckResponse>(
      "/api/entry/check",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      asOpts(baseUrlOrOpts),
    ),
  exitPlan: (body?: ExitPlanRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<ExitPlanResponse>(
      "/api/exit/plan",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  getPlan: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<PlanGetResponse>(`/api/plan${qs}`, undefined, asOpts(baseUrlOrOpts));
  },
  budgetSize: (body?: BudgetSizeRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<BudgetSizeResponse>(
      "/api/budget/size",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  riskCheck: (body?: RiskCheckRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<RiskCheckResponse>(
      "/api/risk/check",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  chart: (
    symbol: string,
    params?: {
      interval?: string;
      range?: string;
      offline?: string;
      include_incomplete?: boolean;
      include_overlays?: boolean;
    },
    baseUrlOrOpts?: string | RequestOptions,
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
      asOpts(baseUrlOrOpts),
    );
  },
  timemachineRun: (body?: TimeMachineRunRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<TimeMachineEnqueueResponse>(
      "/api/timemachine/run",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  timemachineLatest: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<TimeMachineLatestResponse>(
      `/api/timemachine/latest${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  newsCheck: (body?: NewsCheckRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<NewsCheckResponse>(
      "/api/news/check",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  newsResearch: (body?: NewsCheckRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<NewsCheckResponse>(
      "/api/news/research",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  newsLatest: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<NewsLatestResponse>(
      `/api/news/latest${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  analystResearch: (
    body?: AnalystResearchRequestBody,
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<AnalystResearchResponse>(
      "/api/analyst/research",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  analystLatest: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<AnalystLatestResponse>(
      `/api/analyst/latest${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  analystSymbol: (symbol: string, baseUrlOrOpts?: string | RequestOptions) =>
    request<AnalystResearchResponse>(
      `/api/analyst/${encodeURIComponent(symbol)}`,
      undefined,
      asOpts(baseUrlOrOpts),
    ),
  alertsList: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<AlertsListResponse>(`/api/alerts${qs}`, undefined, asOpts(baseUrlOrOpts));
  },
  alertsAdd: (body: AlertsAddRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<AlertsAddResponse>(
      "/api/alerts",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  alertsFromPlan: (body?: AlertsAddRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<AlertsAddResponse>(
      "/api/alerts/from-plan",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  alertsCheck: (body?: AlertsCheckRequestBody, baseUrlOrOpts?: string | RequestOptions) =>
    request<AlertsCheckResponse>(
      "/api/alerts/check",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  alertsReset: (id: string, baseUrlOrOpts?: string | RequestOptions) =>
    request<TradeEnvelopeBase>(
      "/api/alerts/reset",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id }),
      },
      asOpts(baseUrlOrOpts),
    ),
  alertsHistory: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<AlertsHistoryResponse>(
      `/api/alerts/history${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  alertsCheckLatest: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<AlertsCheckResponse>(
      `/api/alerts/check/latest${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  alertsClock: (now?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = now ? `?now=${encodeURIComponent(now)}` : "";
    return request<AlertsClockResponse>(
      `/api/alerts/clock${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  alertsQuote: (
    body: { symbols?: string[]; offline?: string; write?: boolean; holdings?: boolean },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<AlertsQuoteResponse>(
      "/api/alerts/quote",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),

  congressResearch: (
    body: CongressResearchRequestBody,
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<CongressResearchResponse>(
      "/api/congress/research",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  congressNew: (
    body?: CongressNewRequestBody,
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<CongressResearchResponse>(
      "/api/congress/new",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  congressParse: (
    body: CongressParseRequestBody,
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<CongressResearchResponse>(
      "/api/congress/parse",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  congressFetch: (
    body: CongressFetchRequestBody,
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<CongressResearchResponse>(
      "/api/congress/fetch",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  congressImportText: (
    body: { text: string; doc_id?: string },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<CongressImportTextResponse>(
      "/api/congress/import-text",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      asOpts(baseUrlOrOpts),
    ),
  congressLatest: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<CongressResearchResponse>(
      `/api/congress/latest${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  congressHistory: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<CongressHistoryResponse>(
      `/api/congress/history${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },

  ticketsShow: (
    opts?: { symbol?: string; index?: number; now?: string; today?: string },
    baseUrlOrOpts?: string | RequestOptions,
  ) => {
    const q = new URLSearchParams();
    if (opts?.symbol) q.set("symbol", opts.symbol);
    if (opts?.index != null) q.set("index", String(opts.index));
    if (opts?.now) q.set("now", opts.now);
    if (opts?.today) q.set("today", opts.today);
    const qs = q.toString() ? `?${q}` : "";
    return request<TicketsShowResponse>(`/api/tickets${qs}`, undefined, asOpts(baseUrlOrOpts));
  },
  ticketsPreview: (
    body?: {
      symbol?: string;
      index?: number;
      now?: string;
      today?: string;
      persist?: boolean;
    },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<TicketsShowResponse>(
      "/api/tickets/preview",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  ticketsApprove: (
    body: {
      index: number;
      reply: string;
      confirm: boolean;
      acknowledge_historical_fixture?: boolean;
      symbol?: string;
      now?: string;
    },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<TicketsActionResponse>(
      "/api/tickets/approve",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      asOpts(baseUrlOrOpts),
    ),
  ticketsHistoricalPrepare: (
    body?: { symbol?: string },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<Record<string, unknown>>(
      "/api/tickets/historical/prepare",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  ticketsHistoricalShow: (
    body?: { symbol?: string; index?: number; now?: string },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<Record<string, unknown>>(
      "/api/tickets/historical/show",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  ticketsHistoricalApprove: (
    body: {
      index: number;
      reply: string;
      confirm: boolean;
      acknowledge_historical_simulation: boolean;
      symbol?: string;
      now?: string;
    },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<Record<string, unknown>>(
      "/api/tickets/historical/approve",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      asOpts(baseUrlOrOpts),
    ),
  ticketsDecline: (
    body: { index: number; confirm: boolean; reply?: string; symbol?: string; now?: string },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<TicketsActionResponse>(
      "/api/tickets/decline",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      asOpts(baseUrlOrOpts),
    ),
  ticketsFlatten: (
    body: {
      symbol: string;
      qty?: number;
      confirm: boolean;
      confirm_replace_orders: boolean;
      now?: string;
    },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<TicketsActionResponse>(
      "/api/tickets/flatten",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      asOpts(baseUrlOrOpts),
    ),
  ticketsLog: (opts?: { all?: boolean; now?: string }, baseUrlOrOpts?: string | RequestOptions) => {
    const q = new URLSearchParams();
    if (opts?.all) q.set("all", "true");
    if (opts?.now) q.set("now", opts.now);
    const qs = q.toString() ? `?${q}` : "";
    return request<TicketsLogResponse>(`/api/tickets/log${qs}`, undefined, asOpts(baseUrlOrOpts));
  },
  ticketsHistory: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<TicketsHistoryResponse>(
      `/api/tickets/history${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  brokerStatus: (baseUrlOrOpts?: string | RequestOptions) =>
    request<BrokerStatusResponse>("/api/broker/status", undefined, asOpts(baseUrlOrOpts)),
  brokerAccount: (baseUrlOrOpts?: string | RequestOptions) =>
    request<BrokerAccountResponse>("/api/broker/account", undefined, asOpts(baseUrlOrOpts)),
  mockBrokerAccount: (
    opts?: { historical_simulation?: boolean },
    baseUrlOrOpts?: string | RequestOptions,
  ) => {
    const q = new URLSearchParams();
    if (opts?.historical_simulation) q.set("historical_simulation", "true");
    const qs = q.toString() ? `?${q}` : "";
    return request<{
      status?: string;
      paper?: boolean;
      simulated?: boolean;
      label?: string;
      historical_simulation?: boolean;
      account: BrokerAccountResponse["account"];
      ledger?: {
        mode?: string;
        label?: string;
        path?: string;
        starting_cash?: number;
        cash?: number;
        buying_power?: number;
        buying_power_model?: string;
        realized_pnl_sum?: number;
        realized_pnl_rows?: number;
        open_position_cost_basis?: number;
        note?: string;
      };
      realized_pnl?: Array<Record<string, unknown>>;
      as_of?: string;
      source?: string;
      note?: string;
    }>(`/api/broker/mock/account${qs}`, undefined, asOpts(baseUrlOrOpts));
  },
  brokerOrders: (
    opts?: { status?: string; limit?: number; symbol?: string },
    baseUrlOrOpts?: string | RequestOptions,
  ) => {
    const q = new URLSearchParams();
    if (opts?.status) q.set("status", opts.status);
    if (opts?.limit != null) q.set("limit", String(opts.limit));
    if (opts?.symbol) q.set("symbol", opts.symbol);
    const qs = q.toString() ? `?${q}` : "";
    return request<BrokerOrdersResponse>(`/api/broker/orders${qs}`, undefined, asOpts(baseUrlOrOpts));
  },
  brokerPositions: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<BrokerPositionsResponse>(
      `/api/broker/positions${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  brokerPreview: (
    body: {
      index?: number;
      symbol?: string;
      persist?: boolean;
      now?: string;
      client_order_id?: string;
    },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<BrokerPreviewResponse>(
      "/api/broker/preview",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  brokerAppOrders: (symbol?: string, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    return request<{ orders: Array<Record<string, unknown>>; count: number }>(
      `/api/broker/app-orders${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  mockBrokerPreview: (
    body: {
      index?: number;
      symbol?: string;
      historical_simulation?: boolean;
      now?: string;
      today?: string;
      execution_mode?: string;
      client_order_id?: string;
    },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<Record<string, unknown>>(
      "/api/broker/mock/preview",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      },
      asOpts(baseUrlOrOpts),
    ),
  mockBrokerSubmit: (
    body: {
      confirmation_token: string;
      confirm: boolean;
      acknowledge_mock_execution: boolean;
      historical_simulation?: boolean;
      execution_mode?: string;
      client_order_id?: string;
    },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<Record<string, unknown>>(
      "/api/broker/mock/submit",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      asOpts(baseUrlOrOpts),
    ),
  mockBrokerCancel: (
    orderId: string,
    body: { confirm: boolean; historical_simulation?: boolean },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<Record<string, unknown>>(
      `/api/broker/mock/orders/${encodeURIComponent(orderId)}/cancel`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      asOpts(baseUrlOrOpts),
    ),
  mockBrokerOrders: (
    opts?: { status?: string; symbol?: string; historical_simulation?: boolean },
    baseUrlOrOpts?: string | RequestOptions,
  ) => {
    const q = new URLSearchParams();
    if (opts?.status) q.set("status", opts.status);
    if (opts?.symbol) q.set("symbol", opts.symbol);
    if (opts?.historical_simulation) q.set("historical_simulation", "true");
    const qs = q.toString() ? `?${q}` : "";
    return request<{ orders: Array<Record<string, unknown>>; count: number; label?: string }>(
      `/api/broker/mock/orders${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  mockBrokerPositions: (
    opts?: { symbol?: string; historical_simulation?: boolean },
    baseUrlOrOpts?: string | RequestOptions,
  ) => {
    const q = new URLSearchParams();
    if (opts?.symbol) q.set("symbol", opts.symbol);
    if (opts?.historical_simulation) q.set("historical_simulation", "true");
    const qs = q.toString() ? `?${q}` : "";
    return request<{ positions: Array<Record<string, unknown>>; count: number; label?: string }>(
      `/api/broker/mock/positions${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  mockBrokerJournal: (
    opts?: { symbol?: string; historical_simulation?: boolean },
    baseUrlOrOpts?: string | RequestOptions,
  ) => {
    const q = new URLSearchParams();
    if (opts?.symbol) q.set("symbol", opts.symbol);
    if (opts?.historical_simulation) q.set("historical_simulation", "true");
    const qs = q.toString() ? `?${q}` : "";
    return request<{ journal: Array<Record<string, unknown>>; count: number; label?: string }>(
      `/api/broker/mock/journal${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },
  mockBrokerReconcile: (historical?: boolean, baseUrlOrOpts?: string | RequestOptions) => {
    const qs = historical ? "?historical_simulation=true" : "";
    return request<{ reconcile: Record<string, unknown>; label?: string }>(
      `/api/broker/mock/reconcile${qs}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },

  // --- Phase 6.2/6.3 agent conversation ---
  agentProvider: (baseUrlOrOpts?: string | RequestOptions) =>
    request<AgentProviderResponse>("/api/agent/provider", undefined, asOpts(baseUrlOrOpts)),

  agentCreateSession: (
    body?: {
      mode?: AgentDataMode | string;
      clock_now?: string | null;
      bound_symbol?: string | null;
    },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<AgentSessionCreateResponse>("/api/agent/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: body?.mode ?? "offline_fixture",
        clock_now: body?.clock_now ?? null,
        bound_symbol: body?.bound_symbol ?? null,
      }),
    }, asOpts(baseUrlOrOpts)),

  agentListConversations: (
    opts?: { mode?: AgentDataMode | string; limit?: number },
    baseUrlOrOpts?: string | RequestOptions,
  ) => {
    const params = new URLSearchParams();
    if (opts?.mode) params.set("mode", String(opts.mode));
    if (opts?.limit != null) params.set("limit", String(opts.limit));
    const q = params.toString();
    return request<AgentConversationsResponse>(
      `/api/agent/conversations${q ? `?${q}` : ""}`,
      undefined,
      asOpts(baseUrlOrOpts),
    );
  },

  agentResumeSession: (sessionId: string, baseUrlOrOpts?: string | RequestOptions) =>
    request<AgentResumeResponse>(
      `/api/agent/session/${encodeURIComponent(sessionId)}/resume`,
      { method: "POST" },
      asOpts(baseUrlOrOpts),
    ),

  agentGetHistory: (sessionId: string, baseUrlOrOpts?: string | RequestOptions) =>
    request<AgentResumeResponse>(
      `/api/agent/session/${encodeURIComponent(sessionId)}/history`,
      undefined,
      asOpts(baseUrlOrOpts),
    ),

  agentGetSession: (sessionId: string, baseUrlOrOpts?: string | RequestOptions) =>
    request<AgentSessionGetResponse>(
      `/api/agent/session/${encodeURIComponent(sessionId)}`,
      undefined,
      asOpts(baseUrlOrOpts),
    ),

  agentSendMessage: (
    sessionId: string,
    message: string,
    opts?: { cancel?: boolean; signal?: AbortSignal },
    baseUrlOrOpts?: string | RequestOptions,
  ) =>
    request<AgentMessageResponse>(
      `/api/agent/session/${encodeURIComponent(sessionId)}/message`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message,
          cancel: Boolean(opts?.cancel),
        }),
        signal: opts?.signal,
      },
      asOpts(baseUrlOrOpts),
    ),

  agentResetSession: (sessionId: string, baseUrlOrOpts?: string | RequestOptions) =>
    request<AgentResetResponse>(
      `/api/agent/session/${encodeURIComponent(sessionId)}/reset`,
      { method: "POST" },
      asOpts(baseUrlOrOpts),
    ),

  agentDeleteSession: (sessionId: string, baseUrlOrOpts?: string | RequestOptions) =>
    request<{ deleted?: boolean; session_id?: string }>(
      `/api/agent/session/${encodeURIComponent(sessionId)}`,
      { method: "DELETE" },
      asOpts(baseUrlOrOpts),
    ),
};

export { API_BASE_URL };
