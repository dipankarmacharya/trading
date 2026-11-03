-- TraderOS Phase 1 Step 4 — initial schema
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
  version TEXT PRIMARY KEY,
  applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  duration_ms INTEGER,
  request_json TEXT NOT NULL,
  result_meta_json TEXT,
  error_json TEXT,
  warnings_json TEXT,
  cancel_requested INTEGER NOT NULL DEFAULT 0,
  tool_run_id TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tool_runs (
  id TEXT PRIMARY KEY,
  tool TEXT NOT NULL,
  job_id TEXT,
  input_fingerprint TEXT,
  argv_json TEXT NOT NULL,
  cwd TEXT,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  duration_ms INTEGER,
  exit_code INTEGER,
  success INTEGER NOT NULL DEFAULT 0,
  classification TEXT NOT NULL,
  data_as_of TEXT,
  stderr_redacted TEXT,
  parse_error TEXT,
  timed_out INTEGER NOT NULL DEFAULT 0,
  cancelled INTEGER NOT NULL DEFAULT 0,
  artifact_refs_json TEXT,
  output_meta_json TEXT,
  created_at TEXT NOT NULL,
  FOREIGN KEY (job_id) REFERENCES jobs(id)
);

CREATE TABLE IF NOT EXISTS scan_history (
  id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  tool_run_id TEXT,
  mode TEXT NOT NULL,
  status TEXT NOT NULL,
  zero_hits INTEGER NOT NULL DEFAULT 0,
  hit_count INTEGER,
  partial INTEGER NOT NULL DEFAULT 0,
  input_fingerprint TEXT,
  data_as_of TEXT,
  argv_json TEXT,
  snapshot_path TEXT,
  snapshot_json TEXT,
  promote_json TEXT,
  error_json TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT,
  FOREIGN KEY (job_id) REFERENCES jobs(id),
  FOREIGN KEY (tool_run_id) REFERENCES tool_runs(id)
);

CREATE TABLE IF NOT EXISTS app_meta (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_status_kind ON jobs(status, kind);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tool_runs_tool_started ON tool_runs(tool, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_tool_runs_fingerprint ON tool_runs(input_fingerprint);
CREATE INDEX IF NOT EXISTS idx_tool_runs_job ON tool_runs(job_id);
CREATE INDEX IF NOT EXISTS idx_scan_history_mode_created ON scan_history(mode, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_scan_history_job ON scan_history(job_id);
CREATE INDEX IF NOT EXISTS idx_scan_history_created ON scan_history(created_at DESC);
