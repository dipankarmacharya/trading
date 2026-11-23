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
  READY: { label: "Ready for your decision", meaning: "Waiting for your yes or no." },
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
  // Engine entry states (lowercase in the engine output)
  TRIGGERED: { label: "Triggered", meaning: "Price reached the setup's entry point." },
  WAITING: { label: "Waiting", meaning: "The setup hasn't reached its entry point yet." },
  INVALIDATED: { label: "Cancelled", meaning: "The setup broke down, so it no longer applies." },
};

/** Labels that only mattered to developers; hide them in the UI. */
export function isDeveloperBadge(text: string): boolean {
  return /^Phase\s+\d/i.test(text.trim());
}

/** Friendly version of a known status code; null when the text isn't one. */
export function friendlyStatus(raw: string): FriendlyStatus | null {
  const key = raw.trim().toUpperCase().replace(/[\s-]+/g, "_");
  return MAP[key] ?? null;
}

/** Friendly label when known, otherwise the original text unchanged. */
export function friendlyLabel(raw: string): string {
  return friendlyStatus(raw)?.label ?? raw;
}
