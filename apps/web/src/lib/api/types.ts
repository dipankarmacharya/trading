/** Types aligned with FastAPI /api/health, workspace, history, and jobs responses. */

export type ConnectionState = "checking" | "online" | "offline" | "degraded";

export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
    details?: Record<string, unknown>;
  };
  what?: string;
  why?: string;
  detail?: unknown;
}

export interface WorkspaceStatus {
  root?: string;
  workspace?: string;
  present: boolean;
  config_path?: string;
  config_exists: boolean;
  paper: boolean | null;
  sec_user_agent_set: boolean;
  created: boolean;
  files: string[];
  warnings: string[];
  as_of: string;
}

export interface HealthSecurity {
  paper_only: boolean;
  allow_broker_http: boolean;
  broker_routes: boolean;
  public_ready: boolean;
  bind_host_default: string;
  cors_origins: string[];
  notes: string[];
}

export interface HealthResponse {
  ok: boolean;
  service: string;
  phase: number;
  phase1_step: number;
  paper_default: boolean;
  engine_path?: string;
  engine_present: boolean;
  engine_sha: string | null;
  skills_found: string[];
  skills_expected: number;
  tools_registered: string[];
  workspace: WorkspaceStatus;
  database: {
    path?: string;
    exists: boolean;
    wal: boolean;
  };
  lock: {
    path?: string;
    held_by_this_process: boolean;
    owner_pid: number | null;
  };
  security?: HealthSecurity;
  active_scanner_job_id: string | null;
  note?: string;
}

export interface ToolRunSummary {
  id: string;
  run_id: string;
  tool: string;
  job_id: string | null;
  input_fingerprint: string | null;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  exit_code: number | null;
  success: boolean;
  classification: string;
  data_as_of: string | null;
  timed_out: boolean;
  cancelled: boolean;
}

export interface HistoryRunsResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  total: number;
  limit: number;
  offset: number;
  runs: ToolRunSummary[];
}

export interface ScanHistorySummary {
  id: string;
  scan_id: string;
  job_id: string;
  mode: string;
  status: string;
  zero_hits: boolean;
  hit_count: number | null;
  partial: boolean;
  input_fingerprint: string | null;
  data_as_of: string | null;
  created_at: string;
  finished_at: string | null;
  has_snapshot?: boolean;
}

export interface HistoryScansResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  total: number;
  limit: number;
  offset: number;
  scans: ScanHistorySummary[];
}

export interface JobSummary {
  id: string;
  kind: string;
  status: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  request: Record<string, unknown>;
  result: Record<string, unknown> | null;
  error: Record<string, unknown> | null;
  warnings: string[];
  cancel_requested: boolean;
  tool_run_id?: string | null;
}

export interface JobsListResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  jobs: JobSummary[];
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly body: unknown;
  readonly code?: string;

  constructor(message: string, status: number, body: unknown, code?: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.body = body;
    this.code = code;
  }
}

/** Upstream daily hit fields from trader-scanner/scan.py */
export interface DailyScanHit {
  symbol: string;
  setups: string[];
  price: number;
  close_date?: string;
  rsi: number | null;
  volume: number | null;
}

/** Upstream ORB hit fields from trader-scanner/scan.py */
export interface OrbScanHit {
  symbol: string;
  setups: string[];
  price: number;
  at?: string;
  bar_start?: string;
  bar_index?: number;
  or_high?: number;
  or_low?: number;
  pct_over?: number;
  volume?: number | null;
  rsi?: number | null;
  close_date?: string;
}

export type ScanHit = DailyScanHit | OrbScanHit;

export interface ScanDocument {
  created_by?: string;
  created_at?: string;
  mode?: string;
  as_of?: string;
  universe?: number | string;
  scanned?: number;
  failed?: number;
  source?: string;
  filters?: Record<string, unknown>;
  note?: string;
  hits?: ScanHit[];
  offline?: string;
  counts?: Record<string, number>;
  seconds?: number;
  unconfirmed?: number;
}

export interface ScannerJobEnqueueResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  job_id: string;
  status: string;
  job: JobSummary;
}

export interface JobStatusResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  job: JobSummary;
}

export interface ScannerJobResult {
  what?: string;
  why?: string;
  data_used?: Record<string, unknown>;
  unconfirmed?: string[];
  exit_code?: number;
  zero_matches?: boolean;
  partial?: boolean;
  scan?: ScanDocument;
  scan_id?: string;
  promote?: {
    written?: boolean;
    path?: string;
    reason?: string;
    hit_count?: number;
    count?: number;
  };
  duration_ms?: number;
  scan_summary?: Record<string, unknown>;
}

export interface WatchlistResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  watchlist: ScanDocument;
}

export interface DailyScanRequestBody {
  symbols?: string | string[];
  watchlist?: string;
  universe?: string;
  limit?: number;
  min_price?: number;
  min_volume?: number;
  offline?: string;
  now?: string;
  pause?: number;
  show?: number;
  quiet?: boolean;
  no_write?: boolean;
  timeout_sec?: number;
}

export interface OrbScanRequestBody extends DailyScanRequestBody {
  or_minutes?: number;
  max_confirm?: number;
  at?: string;
  until?: string;
  config?: string;
}

export interface UniverseScanRequestBody {
  offline?: string;
  pause?: number;
  no_write?: boolean;
  timeout_sec?: number;
}

export type JobTerminalStatus =
  | "completed"
  | "failed"
  | "cancelled"
  | "interrupted";

export type JobStatus =
  | "queued"
  | "running"
  | JobTerminalStatus;

/** Shared envelope fields from trade.py `_envelope`. */
export interface TradeEnvelopeBase {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  run_id: string;
  input_fingerprint: string;
  as_of: string;
  paper: boolean;
  note?: string;
  tool?: Record<string, unknown>;
  wrote?: Record<string, unknown> | null;
}

export type EntrySetup = "orb" | "level";
export type EntrySide = "buy" | "long";
export type EntryStatus = "waiting" | "triggered" | "expired" | string;

export interface EntryCheckRequestBody {
  symbol: string;
  setup?: EntrySetup;
  or_minutes?: number;
  interval?: "5m" | "1m" | string;
  level?: number;
  min_volume_x?: number;
  side?: EntrySide;
  now?: string;
  offline?: string;
  config?: string;
  write?: boolean;
  timeout_sec?: number;
}

export interface EntryDocument {
  symbol?: string;
  setup?: string;
  side?: string;
  date?: string;
  interval?: string;
  or_minutes?: number;
  now?: string;
  status?: EntryStatus;
  phase?: string;
  reason?: string;
  opening_range?: {
    high?: number;
    low?: number;
    minutes?: number;
    bars?: number;
    of?: number;
    complete?: boolean;
    avg_volume?: number;
  };
  level?: number;
  trigger?: {
    time?: string;
    close_time?: string;
    bar_start?: string;
    bar_index?: number;
    price?: number;
    close?: number;
    volume?: number;
    [key: string]: unknown;
  };
  forming?: unknown;
  source?: string;
  checked_at?: string;
  [key: string]: unknown;
}

export interface EntryCheckResponse extends TradeEnvelopeBase {
  entry: EntryDocument;
}

export interface ExitPlanRequestBody {
  symbol?: string;
  from?: string;
  entry?: number;
  or_high?: number;
  or_low?: number;
  or_minutes?: number;
  setup?: string;
  date?: string;
  time?: string;
  entry_bar?: number;
  interval?: string;
  side?: string;
  stop?: string;
  target?: string;
  flat_by?: string;
  config?: string;
  offline?: string;
  now?: string;
  write?: boolean;
  timeout_sec?: number;
}

export interface PlanDocument {
  symbol?: string;
  side?: string;
  date?: string;
  setup?: string;
  entry?: number;
  entry_time?: string | null;
  entry_bar?: number | null;
  interval?: string;
  opening_range?: { high?: number; low?: number; minutes?: number };
  stop?: number;
  stop_rule?: string;
  stop_label?: string;
  target?: number;
  target_r?: number;
  target_label?: string;
  risk_per_share?: number;
  reward_risk?: number;
  flat_by?: string;
  stop_detail?: string;
  created_at?: string;
  note?: string;
  warnings?: string[];
  [key: string]: unknown;
}

export interface ExitPlanResponse extends TradeEnvelopeBase {
  plan: PlanDocument;
}

export interface PlanGetResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  plan: PlanDocument;
}

export interface BudgetSizeRequestBody {
  symbol?: string;
  plan?: string;
  config?: string;
  budget?: number;
  limit?: boolean | number | string | null;
  prices?: string;
  portfolio?: string;
  now?: string;
  write?: boolean;
  timeout_sec?: number;
}

export interface BudgetLabeled {
  shares?: number;
  planned_risk_usd?: number;
  notional_usd?: number;
  [key: string]: unknown;
}

export interface BudgetDocument {
  labeled?: BudgetLabeled;
  upstream?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface BudgetSizeResponse extends TradeEnvelopeBase {
  budget: BudgetDocument;
}

export interface RiskCheckRequestBody {
  symbol?: string;
  orders?: string;
  config?: string;
  portfolio?: string;
  prices?: string;
  state?: string;
  now?: string;
  today?: string;
  out?: string;
  no_write?: boolean;
  timeout_sec?: number;
}

export interface RiskVerdict {
  index?: number;
  symbol?: string;
  verdict?: "PASS" | "BLOCK" | string;
  reasons?: string[];
  warnings?: string[];
  info?: string[];
  amount?: string;
  value_usd?: number;
  max_loss?: number;
  [key: string]: unknown;
}

export interface RiskDocument {
  summary?: {
    all_pass?: boolean;
    pass?: number;
    block?: number;
    verdicts?: RiskVerdict[];
    [key: string]: unknown;
  };
  upstream?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface RiskCheckResponse extends TradeEnvelopeBase {
  risk: RiskDocument;
}

/** GET /api/charts/{symbol} — Phase 3.1 read-only OHLCV adapter. */
export type ChartInterval = "1m" | "5m" | "15m" | "1d";

export interface ChartCandle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface ChartLevel {
  id: string;
  label: string;
  price: number;
  kind: "observed" | "proposed" | string;
}

export interface ChartEntryOverlay {
  status?: string | null;
  reason?: string | null;
  setup?: string | null;
  trigger_price?: number | null;
  trigger_time?: string | null;
  bar_start?: string | null;
  opening_range?: { high?: number; low?: number; minutes?: number } | null;
  kind?: string;
}

export interface ChartPlanOverlay {
  entry?: number | null;
  stop?: number | null;
  target?: number | null;
  stop_label?: string | null;
  target_label?: string | null;
  risk_per_share?: number | null;
  flat_by?: string | null;
  kind?: string;
}

export interface ChartOverlays {
  entry: ChartEntryOverlay | null;
  plan: ChartPlanOverlay | null;
  levels: ChartLevel[];
  notes: string[];
}

export interface ChartResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  as_of: string;
  paper: boolean;
  symbol: string;
  interval: string;
  range?: string | null;
  timezone: string;
  source: "yahoo" | "offline" | string;
  offline?: string | null;
  data_as_of?: number | null;
  prev_close?: number | null;
  candle_count: number;
  dropped: Record<string, number>;
  candles: ChartCandle[];
  overlays: ChartOverlays;
  supported: {
    intervals: Record<string, string[]>;
    defaults: Record<string, string>;
  };
}

/** Time Machine — Phase 3.2 (upstream mc vs history kept separate). */
export interface TimeMachineMcSummary {
  replays?: number;
  seed?: number;
  window?: number;
  until?: string;
  bars_left?: number;
  pool_sessions?: number;
  pool_from?: string;
  pool_to?: string;
  p_target?: number;
  p_stop?: number;
  p_neither?: number;
  p_green?: number;
  avg_R?: number;
  median_close?: number;
  p5_close?: number;
  p95_close?: number;
  r_at_target?: number;
  hist?: { lo?: number; hi?: number; bins?: number[] };
  [key: string]: unknown;
}

export interface TimeMachineHistorySummary {
  sessions?: number;
  triggered?: number;
  target?: number;
  stop?: number;
  close?: number;
  green?: number;
  avg_R?: number;
  rule?: Record<string, unknown>;
  trade_count?: number | null;
  [key: string]: unknown;
}

export interface TimeMachineDocument {
  plan?: PlanDocument | Record<string, unknown>;
  mc?: TimeMachineMcSummary & Record<string, unknown>;
  history?: TimeMachineHistorySummary & {
    trades?: Array<Record<string, unknown>>;
  };
  verdict?: string;
  verdict_notes?: string | string[] | null;
  source?: string;
  data?: unknown;
  created_at?: string;
  created_by?: string;
  note?: string;
  warnings?: string[];
  [key: string]: unknown;
}

export interface TimeMachineRunRequestBody {
  plan?: string;
  symbol?: string;
  side?: string;
  date?: string;
  entry?: number;
  stop?: number;
  target?: number;
  entry_time?: string;
  setup?: string;
  or_minutes?: number;
  stop_rule?: string;
  replays?: number;
  seed?: number;
  window?: number;
  until?: string;
  offline?: string;
  now?: string;
  write?: boolean;
  write_path?: string;
  use_workspace_plan?: boolean;
  timeout_sec?: number;
}

export interface TimeMachineEnqueueResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  job_id: string;
  status: string;
  job: JobSummary;
}

export interface TimeMachineLatestResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  as_of: string;
  paper: boolean;
  timemachine: TimeMachineDocument;
  mc_summary: TimeMachineMcSummary;
  history_summary: TimeMachineHistorySummary;
  verdict?: string;
  verdict_notes?: string | string[] | null;
  offline_fixture_hint?: string;
}
