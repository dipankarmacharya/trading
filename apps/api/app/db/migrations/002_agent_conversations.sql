-- Persistent agent conversations + ResearchMemory (local SQLite)
-- Trusted structured evidence is stored separately from model/assistant prose.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS agent_conversations (
  session_id TEXT PRIMARY KEY,
  schema_version INTEGER NOT NULL,
  mode TEXT NOT NULL,
  clock_now TEXT,
  bound_symbol TEXT,
  title TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  last_status TEXT,
  last_playbook TEXT,
  last_data_mode TEXT,
  last_tool_ids_json TEXT,
  last_calculated_values_json TEXT,
  last_playbook_result_json TEXT,
  research_focus_json TEXT,
  evidence_ids_json TEXT,
  recovery_warnings_json TEXT,
  archived INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS agent_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  seq INTEGER NOT NULL,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  content_kind TEXT NOT NULL DEFAULT 'prose',
  turn_snapshot_json TEXT,
  created_at TEXT NOT NULL,
  UNIQUE(session_id, seq),
  FOREIGN KEY (session_id) REFERENCES agent_conversations(session_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS agent_research_episodes (
  episode_id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  schema_version INTEGER NOT NULL,
  playbook TEXT NOT NULL,
  report_id TEXT,
  captured_at TEXT NOT NULL,
  expires_at TEXT,
  ttl_sec INTEGER,
  data_mode TEXT,
  clock_now TEXT,
  selected_symbols_json TEXT NOT NULL,
  overall_status TEXT,
  verification_status TEXT,
  evidence_ids_json TEXT,
  report_json TEXT NOT NULL,
  FOREIGN KEY (session_id) REFERENCES agent_conversations(session_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS agent_evidence_items (
  session_id TEXT NOT NULL,
  evidence_id TEXT NOT NULL,
  evidence_json TEXT NOT NULL,
  PRIMARY KEY (session_id, evidence_id),
  FOREIGN KEY (session_id) REFERENCES agent_conversations(session_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_agent_conversations_updated
  ON agent_conversations(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_conversations_mode_updated
  ON agent_conversations(mode, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_messages_session_seq
  ON agent_messages(session_id, seq);
CREATE INDEX IF NOT EXISTS idx_agent_episodes_session
  ON agent_research_episodes(session_id, captured_at DESC);
