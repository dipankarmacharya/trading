/**
 * Turns engine/agent status codes (e.g. CONDITIONS_MET) into words a beginner
 * understands. The original code is kept for tooltips so nothing is hidden.
 */
export interface FriendlyStatus {
  label: string;
  meaning: string;
}

const MAP: Record<string, FriendlyStatus> = {
  CONDITIONS_MET: {
    label: "✓ Setup found",
    meaning: "The tools' rules for this setup were met. That's a research result, not a reason to buy.",
  },
  CONDITIONS_NOT_MET: {
    label: "No setup yet",
    meaning: "The tools' rules for this setup were not met.",
  },
  CANNOT_VERIFY: {
    label: "⚠ Not enough info",
    meaning: "The tools couldn't confirm this with the data available, so no answer is given.",
  },
  PARTIAL: {
    label: "Partly done",
    meaning: "Some steps finished and some didn't. Check what's missing before relying on it.",
  },
  VERIFIED: { label: "✓ Checked", meaning: "The numbers match what the tools returned." },
  VERIFIED_EVIDENCE: { label: "✓ Checked", meaning: "Backed by results from the tools." },
  VERIFIED_TOOLS: { label: "✓ Checked", meaning: "Backed by results from the tools." },
  VERIFIED_REUSE: { label: "✓ From saved results", meaning: "Reused earlier, checked results." },
  NEWS_EVIDENCE_VERIFIED: { label: "✓ News checked", meaning: "News results came from the news tool." },
  HISTORICAL: {
    label: "Classroom data",
    meaning: "Saved example data, not today's market.",
  },
  PASS: {
    label: "✓ Within your limits",
    meaning: "The trade fits your risk rules. That is not approval to trade.",
  },
  BLOCK: {
    label: "✕ Over your limits",
    meaning: "The trade breaks one of your risk rules, so it's stopped.",
  },
  RISK_BLOCKED: {
    label: "✕ Over your limits",
    meaning: "The trade breaks one of your risk rules, so it's stopped.",
  },
  TOOL_ERROR: { label: "Tool problem", meaning: "A tool failed to run. Try again, or check System Status." },
  CLARIFICATION_REQUIRED: {
    label: "Needs more detail",
    meaning: "The assistant needs a bit more information to answer.",
  },
  ANSWER_FROM_MEMORY: {
    label: "From earlier results",
    meaning: "Answered from results already in this chat — no tools were re-run.",
  },
  COMPLETED_SCAN_ONLY: { label: "Scan done", meaning: "The scan finished; no deeper analysis ran." },
  ANALYSIS_TOOLS_COMPLETED: { label: "Analysis done", meaning: "The analysis tools finished." },
  SCANNER_THESIS_UNCONFIRMED: {
    label: "Pattern not confirmed",
    meaning: "The analysis didn't confirm the pattern the scanner originally found.",
  },
  DIFFERENT_SETUP: {
    label: "Different pattern",
    meaning: "The scanner and the analysis looked at different patterns, so one doesn't confirm the other.",
  },
  SAME_SETUP: { label: "Same pattern", meaning: "The scanner and the analysis looked at the same pattern." },
  NEW_RESEARCH_REQUIRED: { label: "Needs a new check", meaning: "Earlier results can't answer this." },
  NOT_STARTED: { label: "Not started", meaning: "This step hasn't run yet." },
  OFFLINE_FIXTURE: { label: "Classroom data", meaning: "Saved example data, not today's market." },
  HISTORICAL_FIXTURE: { label: "Classroom data", meaning: "Saved example data, not today's market." },
  PAPER: { label: "Practice", meaning: "Pretend money only — nothing real is bought or sold." },
  // Engine entry states (lowercase in the engine output)
  TRIGGERED: { label: "Triggered", meaning: "Price reached the setup's entry point." },
  WAITING: { label: "Waiting", meaning: "The setup hasn't reached its entry point yet." },
  INVALIDATED: { label: "Cancelled", meaning: "The setup broke down, so it no longer applies." },
};

/** Exact-case codes whose meaning depends on capitalisation. */
const EXACT: Record<string, FriendlyStatus> = {
  // Ticket state from the engine (uppercase).
  READY: { label: "Ready for your decision", meaning: "Risk rules passed; waiting for your yes or no." },
  // Workflow step states (lowercase).
  ready: { label: "Ready", meaning: "This step can run now." },
  completed: { label: "Done", meaning: "This step finished." },
  running: { label: "Working…", meaning: "This step is running." },
  unavailable: { label: "Not yet", meaning: "An earlier step needs to finish first." },
  blocked: { label: "Can't continue", meaning: "Something earlier stopped this step." },
  idle: { label: "Not started", meaning: "This step hasn't run yet." },
};

/** Labels that only mattered to developers; hide them in the UI. */
export function isDeveloperBadge(text: string): boolean {
  return /^Phase\s+\d/i.test(text.trim());
}

/** Friendly version of a known status code; null when the text isn't one. */
export function friendlyStatus(raw: string): FriendlyStatus | null {
  const exact = EXACT[raw.trim()];
  if (exact) return exact;
  const key = raw.trim().toUpperCase().replace(/[\s-]+/g, "_");
  return MAP[key] ?? null;
}

/** Friendly label when known, otherwise the original text unchanged. */
export function friendlyLabel(raw: string): string {
  return friendlyStatus(raw)?.label ?? raw;
}
