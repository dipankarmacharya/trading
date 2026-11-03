/** Offline reel fixtures for deterministic paper research (not live quotes). */
export const ENTRY_OFFLINE_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-entry/TSLA-2026-10-19-5m.json";

export const ENTRY_OFFLINE_NOW_WAITING = "2026-10-19 10:12";
export const ENTRY_OFFLINE_NOW_TRIGGERED = "2026-10-19 10:15";

export const NEWS_OFFLINE_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-news";

export const ANALYST_OFFLINE_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-analyst";

export const ALERTS_OFFLINE_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-alerts";

export const CONGRESS_OFFLINE_ZIP =
  "engine/day-trader-skill/tests/fixtures/trader-pelosi/2026FD.zip";

/** Upstream-supported stop / target method lists (TOOL_CONTRACTS / trade.py). */
export const STOP_METHODS = ["or-mid", "or-low"] as const;
export const TARGET_METHODS = ["1R", "1.5R", "2R", "3R"] as const;

export type WorkflowStageId =
  | "research"
  | "news"
  | "analyst"
  | "entry"
  | "exit"
  | "budget"
  | "risk"
  | "timemachine"
  | "alerts"
  | "congress"
  | "tickets"
  | "broker"
  | "mockexec";

export const WORKFLOW_STAGES: {
  id: WorkflowStageId;
  label: string;
  api: string;
}[] = [
  { id: "research", label: "1 · Research context", api: "GET /api/watchlist (optional)" },
  { id: "news", label: "2 · News & catalysts", api: "POST /api/news/check · GET /latest" },
  { id: "analyst", label: "3 · Company Analyst", api: "POST /api/analyst/research · GET /latest" },
  { id: "entry", label: "4 · Entry check", api: "POST /api/entry/check" },
  { id: "exit", label: "5 · Exit plan", api: "POST /api/exit/plan · GET /api/plan" },
  { id: "budget", label: "6 · Position size", api: "POST /api/budget/size" },
  { id: "risk", label: "7 · Risk check", api: "POST /api/risk/check" },
  { id: "timemachine", label: "8 · Time Machine", api: "POST /api/timemachine/run · GET /latest" },
  { id: "alerts", label: "9 · Alerts", api: "GET/POST /api/alerts · POST /check" },
  {
    id: "congress",
    label: "10 · Congress",
    api: "POST /api/congress/research · parse · GET /latest",
  },
  {
    id: "tickets",
    label: "11 · Paper Tickets",
    api: "GET /api/tickets · POST /approve|/decline",
  },
  {
    id: "broker",
    label: "12 · Broker Preview",
    api: "GET /api/broker/* · POST /api/broker/preview",
  },
  {
    id: "mockexec",
    label: "13 · Mock Submit",
    api: "POST /api/broker/mock/preview|/submit",
  },
];
