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

export interface UniverseSymbolRow {
  symbol: string;
  name: string;
}

export interface UniverseDocument {
  path: string;
  favorites_path?: string;
  exists: boolean;
  count: number;
  symbols: UniverseSymbolRow[];
  favorites?: UniverseSymbolRow[];
  recent: UniverseSymbolRow[];
}

export interface UniverseResponse {
  what: string;
  why: string;
  data_used: Record<string, unknown>;
  unconfirmed: string[];
  universe: UniverseDocument;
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

/** Phase 4.1 — original trader-news/news.py wrap. */
export interface NewsCheckRequestBody {
  tickers?: string[];
  hours?: number;
  show_all?: boolean;
  forms?: string;
  no_sec?: boolean;
  no_moves?: boolean;
  move_pct?: number;
  user_agent?: string;
  config?: string;
  offline?: string;
  now?: string;
  dry_run?: boolean;
  persist?: boolean;
  timeout_sec?: number;
}

/** Phase 4.1.1 — feed ticker ≠ verified subject for Yahoo RSS. */
export interface NewsAttribution {
  feed_ticker?: string | null;
  subject_verified?: boolean;
  subject_basis?: string | null;
  subject_company?: string | null;
  display_label?: string | null;
  relevance?: string | null;
}

export interface NewsItem {
  id?: string | null;
  source?: string | null;
  kind?: "headline" | "filing" | string | null;
  /** Original engine field: Yahoo/SEC *feed request* symbol — not verified issuer for RSS. */
  ticker?: string | null;
  feed_ticker?: string | null;
  attribution?: NewsAttribution;
  title?: string | null;
  summary?: string | null;
  link?: string | null;
  link_invalid?: boolean;
  published_at?: string | null;
  time?: string | null;
  touches?: string[];
  tags?: string[];
  new?: boolean;
  form?: string | null;
  items?: string[];
  important?: boolean;
}

export interface NewsMove {
  ticker: string;
  price?: number | null;
  prev_close?: number | null;
  pct?: number | null;
  time?: string | null;
  moving?: boolean;
}

export interface NewsPayload {
  checked_at?: string | null;
  retrieved_at?: string | null;
  tickers?: string[];
  items: NewsItem[];
  moves: NewsMove[];
  notes: string[];
  item_count: number;
  new_count: number;
  empty: boolean;
  attribution_summary?: {
    verified_company_feed?: number;
    feed_only_unverified?: number;
    note?: string;
  };
}

export interface NewsCheckResponse extends TradeEnvelopeBase {
  news: NewsPayload;
  has_new?: boolean;
  status?: string;
  fresh?: boolean;
  from_cache?: boolean;
  stale?: boolean;
}

export interface NewsLatestResponse extends TradeEnvelopeBase {
  news: NewsPayload;
  has_new?: boolean;
  status?: string;
  fresh?: boolean;
  from_cache?: boolean;
  stale?: boolean;
  options?: Record<string, unknown>;
}

/** Phase 4.2 — original trader-analyst/facts.py wrap. */
export interface AnalystResearchRequestBody {
  tickers?: string[];
  symbol?: string;
  cik?: string;
  quarters?: number;
  no_filings?: boolean;
  write_metrics?: boolean;
  metrics_path?: string;
  user_agent?: string;
  config?: string;
  offline?: string;
  persist?: boolean;
  timeout_sec?: number;
}

export interface AnalystFieldMeta {
  label: string;
  origin: "reported" | "derived" | string;
  meaning: string;
}

export interface AnalystFilingBlock {
  form?: string | null;
  filed?: string | null;
  period?: string | null;
  accession?: string | null;
  exhibit?: string | null;
  index?: string | null;
  url?: string | null;
  url_invalid?: boolean;
  exhibit_invalid?: boolean;
}

export interface AnalystQuarterRow {
  end?: string | null;
  start?: string | null;
  fiscal?: string | null;
  derived?: boolean;
  quarter_derived?: boolean;
  revenue?: number | null;
  gross_profit?: number | null;
  operating_income?: number | null;
  net_income?: number | null;
  eps_diluted?: number | null;
  gross_margin?: number | null;
  operating_margin?: number | null;
  net_margin?: number | null;
  revenue_yoy?: number | null;
  net_income_yoy?: number | null;
  eps_yoy?: number | null;
  filed?: string | null;
  form?: string | null;
  field_origins?: Record<string, string>;
}

export interface AnalystCompany {
  ticker?: string | null;
  entity?: string | null;
  cik?: string | null;
  rows: AnalystQuarterRow[];
  ttm?: {
    revenue?: number | null;
    net_income?: number | null;
    eps_diluted?: number | null;
    field_origins?: Record<string, string>;
  };
  concepts?: Record<string, string[]>;
  filings?: {
    report?: AnalystFilingBlock | null;
    earnings_8k?: AnalystFilingBlock | null;
  } | null;
  changes?: string[];
  note?: string | null;
  missing?: string[];
  source?: string | null;
}

export interface AnalystPayload {
  retrieved_at?: string | null;
  tickers?: string[];
  cik?: string | null;
  companies: AnalystCompany[];
  company_count: number;
  empty: boolean;
  field_catalog?: Record<string, AnalystFieldMeta>;
  note?: string | null;
}

export interface AnalystResearchResponse extends TradeEnvelopeBase {
  analyst: AnalystPayload;
  status?: string;
  fresh?: boolean;
  from_cache?: boolean;
  stale?: boolean;
  partial?: boolean;
  wrote?: { path?: string; exists?: boolean; metrics?: string | null } | null;
}

export interface AnalystLatestResponse extends TradeEnvelopeBase {
  analyst: AnalystPayload;
  status?: string;
  fresh?: boolean;
  from_cache?: boolean;
  stale?: boolean;
  options?: Record<string, unknown>;
}

/** Phase 4.4 — original trader-pelosi/ptr.py wrap (House Clerk PTRs). */
export interface CongressResearchRequestBody {
  members?: string[];
  member?: string;
  year?: number;
  since?: string;
  filing_type?: string;
  limit?: number;
  offline?: string;
  symbol?: string;
  persist?: boolean;
  timeout_sec?: number;
}

export interface CongressNewRequestBody {
  members?: string[];
  member?: string;
  year?: number;
  today?: string;
  offline?: string;
  dry_run?: boolean;
  read?: boolean;
  tickers?: string[];
  symbol?: string;
  persist?: boolean;
  timeout_sec?: number;
}

export interface CongressParseRequestBody {
  text_file?: string;
  path?: string;
  filed?: string;
  tickers?: string[];
  symbol?: string;
  persist?: boolean;
  timeout_sec?: number;
}

export interface CongressFetchRequestBody {
  doc_id: string;
  year?: number;
  filed?: string;
  symbol?: string;
  persist?: boolean;
  timeout_sec?: number;
}

export interface CongressFiling {
  doc_id?: string;
  type?: string | null;
  type_name?: string | null;
  last?: string | null;
  first?: string | null;
  name?: string | null;
  district?: string | null;
  chamber?: string | null;
  year?: number | null;
  filed?: string | null;
  url?: string | null;
  url_invalid?: boolean;
  source?: string | null;
}

export interface CongressRow {
  owner?: string | null;
  owner_name?: string | null;
  type?: string | null;
  type_name?: string | null;
  date?: string | null;
  notified?: string | null;
  filed?: string | null;
  amount?: string | null;
  amount_low?: number | null;
  amount_high?: number | null;
  status?: string | null;
  account?: string | null;
  description?: string | null;
  ticker?: string | null;
  ticker_verified?: boolean;
  asset_type?: string | null;
  asset?: string | null;
  shares?: number | null;
  option?: Record<string, unknown> | null;
  days_to_disclose?: number | null;
  late?: boolean | null;
  flagged?: boolean | null;
  note?: string | null;
}

export interface CongressReport {
  name?: string | null;
  status?: string | null;
  district?: string | null;
  chamber?: string | null;
  doc_id?: string;
  filed?: string | null;
  pdf?: string | null;
  url?: string | null;
  rows?: CongressRow[];
  row_count?: number;
  tickers?: string[];
  source?: string | null;
}

export interface CongressPayload {
  kind?: string;
  retrieved_at?: string | null;
  members?: string[];
  year?: number | null;
  since?: string | null;
  filing_type?: string | null;
  filings?: CongressFiling[];
  filings_all?: CongressFiling[];
  filing_count?: number;
  reports?: CongressReport[];
  rows?: CongressRow[];
  row_count?: number;
  empty?: boolean;
  chamber?: string | null;
  offline?: string | null;
  dry_run?: boolean;
  doc_id?: string | null;
  text_file?: string | null;
  note?: string | null;
}

export interface CongressResearchResponse extends TradeEnvelopeBase {
  congress: CongressPayload;
  status?: string;
  has_new?: boolean;
  fresh?: boolean;
  from_cache?: boolean;
  stale?: boolean;
  stdout?: string;
}

export interface CongressHistoryResponse extends TradeEnvelopeBase {
  history: { runs: Array<Record<string, unknown>> };
  status?: string;
}

export interface CongressImportTextResponse extends TradeEnvelopeBase {
  path: string;
  status?: string;
}

/** Phase 5.1 — original trader-broker/ticket.py (no broker HTTP). */
export interface TicketItem {
  index: number;
  ready?: boolean;
  live_ready?: boolean;
  historical_fixture?: boolean;
  lifecycle?: string;
  status?: string | null;
  status_display?: string | null;
  plain?: string | null;
  fingerprint?: string | null;
  fingerprint_match_risk?: boolean;
  paper?: boolean;
  broker_label?: string | null;
  tool?: string | null;
  tool_input?: Record<string, unknown>;
  why?: string | null;
  bracket?: boolean;
  symbol?: string | null;
  side?: string | null;
  qty?: number | null;
  entry?: number | null;
  stop?: number | null;
  target?: number | null;
  max_loss?: number | null;
  notional_usd?: number | null;
  setup?: string | null;
  flat_by?: string | null;
  risk_per_share?: number | null;
  note?: string | null;
}

export interface TicketsPayload {
  kind?: string;
  retrieved_at?: string | null;
  tickets: TicketItem[];
  ticket_count: number;
  ready_count: number;
  live_ready_count?: number;
  historical_fixture_count?: number;
  empty?: boolean;
  filter_symbol?: string | null;
  clock?: {
    clock_pinned?: boolean;
    pinned_now?: string | null;
    evaluation_today?: string | null;
    real_today_ny?: string | null;
    risk_date?: string | null;
    risk_now_new_york?: string | null;
    risk_checked_at?: string | null;
  };
  prerequisites?: Record<string, unknown>;
  effects?: Record<string, unknown>;
  orders_status?: string | null;
  orders_created_at?: string | null;
  orders_source?: string | null;
  note?: string | null;
}

export interface TicketsShowResponse extends TradeEnvelopeBase {
  tickets: TicketsPayload;
  status?: string;
  broker_http?: boolean;
}

export interface TicketsActionResponse extends TradeEnvelopeBase {
  status?: string;
  broker_http?: boolean;
  effects?: Record<string, unknown>;
  ticket?: TicketItem;
  stdout?: string;
  orders?: unknown;
}

export interface TicketsLogResponse extends TradeEnvelopeBase {
  log: { text?: string; records?: Array<Record<string, unknown>> };
  status?: string;
  broker_http?: boolean;
}

export interface TicketsHistoryResponse extends TradeEnvelopeBase {
  history: { runs: Array<Record<string, unknown>> };
  status?: string;
}

/** Phase 5.2 — BrokerAdapter (paper reads + preview; no submit). */
export interface BrokerStatusPayload {
  provider?: string;
  connection?: string;
  paper?: boolean;
  base_url?: string | null;
  account_id?: string | null;
  credentials_configured?: boolean;
  http_enabled?: boolean;
  submit_enabled?: boolean;
  message?: string;
  as_of?: string;
  health?: string;
}

export interface BrokerStatusResponse {
  status?: string;
  paper?: boolean;
  broker: BrokerStatusPayload;
  config?: Record<string, unknown>;
  submission_enabled?: boolean;
  phase?: string;
  as_of?: string;
  source?: string;
}

export interface BrokerAccountResponse {
  status?: string;
  paper?: boolean;
  account: {
    account_id?: string;
    status?: string;
    currency?: string;
    cash?: number | null;
    buying_power?: number | null;
    portfolio_value?: number | null;
    paper?: boolean;
    as_of?: string;
    raw_source?: string;
  };
  as_of?: string;
  source?: string;
  note?: string;
}

export interface BrokerOrdersResponse {
  status?: string;
  paper?: boolean;
  orders: Array<Record<string, unknown>>;
  count: number;
  as_of?: string;
  source?: string;
  app_states?: Array<{ broker_status?: string; app_state?: string }>;
}

export interface BrokerPositionsResponse {
  status?: string;
  paper?: boolean;
  positions: Array<Record<string, unknown>>;
  count: number;
  as_of?: string;
  source?: string;
  note?: string;
}

export interface BrokerPreviewResponse {
  status?: string;
  paper?: boolean;
  preview: {
    eligible_for_future_submission?: boolean;
    submission_enabled?: boolean;
    blocked_reasons?: string[];
    warnings?: string[];
    clock?: Record<string, unknown>;
    ticket?: Record<string, unknown>;
    engine_risk?: Record<string, unknown>;
    broker?: Record<string, unknown>;
    idempotency_key?: string;
    app_order?: Record<string, unknown> | null;
    note?: string;
    as_of?: string;
  };
  broker_http_submit?: boolean;
}

/** Phase 4.3 — original trader-alerts/alerts.py wrap (manual checks only). */
export interface AlertsAddRequestBody {
  symbol?: string;
  above?: number;
  below?: number;
  stop?: number;
  target?: number;
  pct?: number;
  opening_bell?: boolean;
  at?: string;
  from_plan?: boolean;
  plan?: string;
  label?: string;
  before_close?: boolean;
  date?: string;
  direction?: "up" | "down";
  rearm?: boolean;
  note?: string;
  id?: string;
}

export interface AlertsCheckRequestBody {
  source?: "yahoo" | "stooq";
  offline?: string;
  now?: string;
  no_write?: boolean;
  persist?: boolean;
  symbol?: string;
}

export interface AlertRule {
  id: string;
  type?: string | null;
  symbol?: string | null;
  price?: number | null;
  pct?: number | null;
  direction?: string | null;
  at?: string | null;
  label?: string | null;
  before_close?: boolean | null;
  date?: string | null;
  rearm?: boolean | null;
  note?: string | null;
  status?: "armed" | "triggered" | string;
  rung_at?: string | null;
  engine_fields?: Record<string, unknown>;
}

export interface AlertsPayload {
  rules: AlertRule[];
  rule_count: number;
  triggered_count: number;
  empty: boolean;
  rung?: Record<string, string>;
  retrieved_at?: string | null;
  note?: string | null;
}

export interface AlertRing {
  id?: string;
  symbol?: string;
  message?: string;
}

export interface AlertsCheckPayload {
  evaluated_at?: string | null;
  market?: Record<string, unknown>;
  rings: AlertRing[];
  rings_all?: AlertRing[];
  ring_count: number;
  errors: string[];
  quotes: Record<string, number | { price?: number } | unknown>;
  quotes_all?: Record<string, unknown>;
  empty_rings: boolean;
  note?: string | null;
}

export interface AlertsListResponse extends TradeEnvelopeBase {
  alerts: AlertsPayload;
  status?: string;
}

export interface AlertsAddResponse extends TradeEnvelopeBase {
  alerts?: AlertsPayload;
  status?: string;
  stdout?: string;
}

export interface AlertsCheckResponse extends TradeEnvelopeBase {
  check: AlertsCheckPayload;
  rang?: boolean;
  status?: string;
  fresh?: boolean;
  from_cache?: boolean;
  stale?: boolean;
}

export interface AlertsHistoryResponse extends TradeEnvelopeBase {
  history: {
    engine_rung_events: Array<{
      source?: string;
      id?: string;
      symbol?: string | null;
      rung_at?: string | null;
    }>;
    app_checks: Array<Record<string, unknown>>;
    latest_check?: Record<string, unknown> | null;
  };
  status?: string;
  fresh?: boolean;
  stale?: boolean;
}

export interface AlertsClockResponse extends TradeEnvelopeBase {
  market: Record<string, unknown>;
  status?: string;
}

export interface AlertsQuoteResponse extends TradeEnvelopeBase {
  quotes: Record<string, { price?: number; prev_close?: number; time?: string; source?: string }>;
  errors: string[];
  status?: string;
}

/** Phase 6.2/6.3 agent conversational API — fields mirror backend AgentTurnResponse. */
export type AgentDataMode = "offline_fixture" | "live_research";

export interface AgentProviderHealth {
  provider?: string;
  model?: string;
  available?: boolean;
  enable_live?: boolean;
  enable_hosted?: boolean;
  has_api_key?: boolean;
  reachable?: boolean;
  research_only?: boolean;
  api?: string;
  note?: string;
  error?: string | null;
  models_seen?: string[];
}

export interface AgentTurnUsage {
  input_tokens?: number;
  output_tokens?: number;
  cached_input_tokens?: number;
  tool_plans?: number;
  model_calls?: number;
  estimated_cost_usd?: number;
}

export interface AgentProviderResponse {
  what?: string;
  why?: string;
  phase?: string;
  health: AgentProviderHealth;
  default_note?: string;
}

export interface AgentSessionInfo {
  session_id: string;
  mode: AgentDataMode | string;
  clock_now?: string | null;
  bound_symbol?: string | null;
  created_at?: string;
  updated_at?: string;
  message_count?: number;
  evidence_ids?: string[];
  last_status?: string | null;
  last_playbook?: string | null;
  last_calculated_values?: Record<string, unknown>;
  restored_from_disk?: boolean;
  recovery_warnings?: string[];
  research_episode_count?: number;
  assisted_composition_armed?: boolean;
  assisted_composition_remaining?: number;
  assisted_composition_attempts?: number;
  estimated_spend_usd?: number;
  last_data_mode?: string | null;
}

export interface AgentConversationListItem {
  session_id: string;
  mode: AgentDataMode | string;
  title: string;
  bound_symbol?: string | null;
  created_at?: string;
  updated_at?: string;
  last_status?: string | null;
  last_playbook?: string | null;
  last_data_mode?: string | null;
  schema_version?: number;
}

export interface AgentConversationsResponse {
  what?: string;
  why?: string;
  phase?: string;
  access_model?: string;
  note?: string;
  conversations: AgentConversationListItem[];
}

export interface AgentHistoryMessage {
  seq: number;
  role: string;
  content: string;
  content_kind?: string;
  turn?: AgentTurn | null;
}

export interface AgentResumeResponse {
  what?: string;
  why?: string;
  phase?: string;
  access_model?: string;
  session: AgentSessionInfo;
  messages: AgentHistoryMessage[];
  research_memory?: {
    episode_count?: number;
    selected_symbols?: string[];
    active_report_id?: string | null;
    active_episode_id?: string | null;
    data_mode?: string | null;
    captured_at?: string | null;
    not_current?: boolean;
  };
  recovery?: {
    ok?: boolean;
    restored?: boolean;
    warnings?: string[];
    not_current?: boolean;
    paid_authorizations_restored?: boolean;
    episodes_loaded?: number;
  };
}

export interface AgentSessionCreateResponse {
  what?: string;
  why?: string;
  phase?: string;
  session: AgentSessionInfo;
}

export interface AgentSessionGetResponse {
  what?: string;
  session: AgentSessionInfo;
}

export interface AgentToolExecutionRecord {
  kind: string;
  name: string;
  params?: Record<string, unknown>;
  ok: boolean;
  error_code?: string | null;
  error_message?: string | null;
  evidence_ids?: string[];
}

export interface AgentEvidenceRecord {
  evidence_id?: string;
  captured_at?: string;
  tool_registry_id?: string;
  engine_skill?: string | null;
  engine_sha?: string | null;
  api_route?: string | null;
  symbol?: string | null;
  timeframe?: string | null;
  market_session_date?: string | null;
  source_type?: string;
  data_as_of?: string | null;
  requested_data_mode?: string | null;
  actual_data_mode?: string | null;
  freshness_class?: string;
  calculated_values?: Record<string, unknown>;
  warnings?: string[];
  errors?: string[];
  result_status?: string;
  artifact_fingerprint?: string | null;
}

export interface AgentVerificationInfo {
  ok?: boolean;
  verified?: boolean;
  status?: string | null;
  bound_symbol?: string | null;
  warnings?: string[];
  rejected_claims?: Array<Record<string, unknown>>;
  accepted_claims?: Array<Record<string, unknown>>;
  safe_answer_markdown?: string;
  used_structured_fallback?: boolean;
}

export interface AgentTurn {
  session_id: string;
  correlation_id: string;
  provider: string;
  model: string;
  answer_markdown: string;
  verified: boolean;
  status?: string | null;
  bound_symbol?: string | null;
  mode: string;
  requested_symbol?: string | null;
  requested_data_mode?: string | null;
  actual_data_mode?: string | null;
  request_kind?: string | null;
  tools_executed: AgentToolExecutionRecord[];
  evidence: AgentEvidenceRecord[];
  calculated_values: Record<string, unknown>;
  warnings: string[];
  errors: string[];
  verification?: AgentVerificationInfo | null;
  playbook_result?: Record<string, unknown> | null;
  cancelled?: boolean;
  usage?: AgentTurnUsage | null;
  research_only?: boolean;
  fallback_deterministic?: boolean;
  /** Phase 7.3B — ResearchMemory follow-up provenance */
  memory_decision?: string | null;
  answer_source?: string | null;
  research_episode_id?: string | null;
  research_report_id?: string | null;
  reused_research?: boolean;
  /** Phase 7.4B — inspectable multi-task plan (backend-authoritative) */
  composite_plan?: Record<string, unknown> | null;
  /** Phase 7.4J — multi-news comparison accounting (requested symbols retained) */
  news_compare_accounting?: Record<string, unknown> | null;
  symbols?: string[];
  /** Phase 7.4L — assisted composition lifecycle (server-authorized; not prompt-controlled) */
  assisted_composition_armed?: boolean;
  assisted_composition_remaining?: number;
  assisted_composition_attempted?: boolean;
  composition_model_calls?: number;
}

export interface AgentMessageResponse {
  what?: string;
  why?: string;
  phase?: string;
  turn: AgentTurn;
}

export interface AgentResetResponse {
  what?: string;
  why?: string;
  session_id: string;
  bound_symbol?: string | null;
  message_count?: number;
}
