/** Offline reel fixtures for deterministic paper research (not live quotes). */
export const ENTRY_OFFLINE_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-entry/TSLA-2026-10-19-5m.json";

export const ENTRY_OFFLINE_NOW_WAITING = "2026-10-19 10:12";
export const ENTRY_OFFLINE_NOW_TRIGGERED = "2026-10-19 10:15";

/** Upstream-supported stop / target method lists (TOOL_CONTRACTS / trade.py). */
export const STOP_METHODS = ["or-mid", "or-low"] as const;
export const TARGET_METHODS = ["1R", "1.5R", "2R", "3R"] as const;

export type WorkflowStageId =
  | "research"
  | "entry"
  | "exit"
  | "budget"
  | "risk"
  | "timemachine";

export const WORKFLOW_STAGES: {
  id: WorkflowStageId;
  label: string;
  api: string;
}[] = [
  { id: "research", label: "1 · Research context", api: "GET /api/watchlist (optional)" },
  { id: "entry", label: "2 · Entry check", api: "POST /api/entry/check" },
  { id: "exit", label: "3 · Exit plan", api: "POST /api/exit/plan · GET /api/plan" },
  { id: "budget", label: "4 · Position size", api: "POST /api/budget/size" },
  { id: "risk", label: "5 · Risk check", api: "POST /api/risk/check" },
  { id: "timemachine", label: "6 · Time Machine", api: "POST /api/timemachine/run · GET /latest" },
];
