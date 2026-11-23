import type { AgentEvidenceRecord, AgentTurn } from "@/lib/api/types";

/** Display missing engine fields as unavailable — never coerce to 0. */
export function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "Unavailable";
  if (typeof value === "number" && Number.isNaN(value)) return "Unavailable";
  return String(value);
}

export function statusTone(
  status: string | null | undefined,
): "pass" | "wait" | "block" | "muted" | "neutral" {
  switch (status) {
    case "CONDITIONS_MET":
    case "COMPLETED":
    case "VERIFIED_TOOLS":
    case "ANALYSIS_TOOLS_COMPLETED":
    case "SAME_SETUP":
      return "pass";
    case "CONDITIONS_NOT_MET":
    case "PARTIAL":
    case "COMPLETED_SCAN_ONLY":
    case "SKIPPED":
    case "CANNOT_VERIFY":
    case "DIFFERENT_SETUP":
    case "SCANNER_THESIS_UNCONFIRMED":
      return "wait";
    case "RISK_BLOCKED":
    case "TOOL_ERROR":
    case "FAILED":
      return "block";
    default:
      return "muted";
  }
}

export function freshnessLabel(freshness: string | null | undefined): string {
  switch (freshness) {
    case "historical_fixture":
      return "Saved example (not today)";
    case "live":
      return "Today, live";
    case "delayed":
      return "Today, a few minutes delayed";
    case "stale_artifact":
      return "Old result — may be out of date";
    default:
      return freshness || "Unknown";
  }
}

export function modeLabel(mode: string | null | undefined): string {
  if (mode === "offline_fixture") return "Classroom data";
  if (mode === "live_research") return "Today's market";
  return mode || "Unknown";
}

export function isHistoricalMode(mode: string | null | undefined): boolean {
  return mode === "offline_fixture";
}

/** Trusted CURRENT / DELAYED / HISTORICAL label from workflow report or mode. */
export function researchDataFreshnessBadge(
  turn: AgentTurn | null | undefined,
): "CURRENT" | "DELAYED" | "HISTORICAL" | null {
  if (!turn) return null;
  // Failed / empty ResearchMemory lookups have no market evidence — do not
  // invent a HISTORICAL badge from session mode alone.
  if (
    turn.answer_source === "research_memory_unavailable" ||
    (String(turn.request_kind || "").startsWith("report_") &&
      !turn.reused_research &&
      !turn.playbook_result)
  ) {
    return null;
  }
  const pb = turn.playbook_result as
    | {
        data_freshness_label?: string;
        data_mode?: string;
        scan?: { source?: string };
        scan_source?: string;
        playbook?: string;
      }
    | null
    | undefined;
  const labeled = String(pb?.data_freshness_label || "").toUpperCase();
  if (labeled === "CURRENT" || labeled === "DELAYED" || labeled === "HISTORICAL") {
    return labeled;
  }
  if (pb?.data_mode === "offline_fixture") {
    return "HISTORICAL";
  }
  if (
    String(pb?.scan?.source || pb?.scan_source || "")
      .toLowerCase()
      .includes("fixture")
  ) {
    return "HISTORICAL";
  }
  // Only infer from session mode when a research playbook actually ran.
  const ranResearch = Boolean(
    pb?.playbook ||
      turn.tools_executed?.some(
        (t) =>
          t.ok &&
          t.kind === "playbook" &&
          (t.name === "market_scan" ||
            t.name === "market_research_workflow" ||
            t.name === "stock_analysis"),
      ),
  );
  if (!ranResearch) return null;
  if (turn.mode === "offline_fixture") return "HISTORICAL";
  if (pb?.data_mode === "live_research" || turn.mode === "live_research") {
    return "DELAYED";
  }
  return null;
}

export type ResearchLevels = {
  symbol: string | null;
  entryStatus: string | null;
  entry: unknown;
  stop: unknown;
  target: unknown;
  shares: unknown;
  plannedRisk: unknown;
  fingerprint: unknown;
  setup: string | null;
  dataAsOf: string | null;
  freshness: string | null;
  dataMode: string | null;
};

export function isMarketResearchWorkflow(turn: AgentTurn): boolean {
  const pb = turn.playbook_result as { playbook?: string } | null | undefined;
  const kind = turn.request_kind || "";
  // Follow-up Q&A over a saved report should not re-render the full workflow card
  // as if a new scan just ran (Phase 7.3B).
  if (
    kind.startsWith("report_") ||
    turn.reused_research ||
    turn.answer_source === "research_memory"
  ) {
    return false;
  }
  return (
    kind === "market_research_workflow" ||
    pb?.playbook === "market_research_workflow"
  );
}

export function researchProvenanceLabel(turn: AgentTurn): string | null {
  if (turn.answer_source === "assisted_composition") {
    const calls = turn.composition_model_calls ?? turn.usage?.model_calls ?? 0;
    return calls > 0
      ? "Assisted composition (authorized model call)"
      : "Assisted composition";
  }
  if (turn.reused_research || turn.answer_source === "research_memory") {
    return "Reused research report";
  }
  if (turn.answer_source === "research_memory_unavailable") {
    return "Research memory unavailable";
  }
  if (turn.memory_decision === "CANNOT_VERIFY") {
    return null;
  }
  if (
    turn.tools_executed?.some(
      (t) => t.kind === "playbook" && t.name === "market_research_workflow" && t.ok
    )
  ) {
    return "Newly calculated";
  }
  return null;
}

export function extractResearchLevels(turn: AgentTurn): ResearchLevels | null {
  // Multi-symbol workflow uses AgentResearchWorkflowCard instead
  if (isMarketResearchWorkflow(turn)) {
    return null;
  }
  // Never show a research card for mode-conflict / cannot-verify turns without levels
  if (turn.request_kind === "current_entry" && turn.status === "CANNOT_VERIFY") {
    return null;
  }
  if (turn.status === "CANNOT_VERIFY" && !turn.playbook_result) {
    return null;
  }

  const calc = turn.calculated_values || {};
  const pb = (turn.playbook_result || {}) as Record<string, unknown>;
  const turnSym = (
    turn.requested_symbol ||
    (pb.symbol as string) ||
    turn.bound_symbol ||
    ""
  )
    .toString()
    .toUpperCase();

  // Reject card if playbook symbol disagrees with requested symbol
  if (
    pb.symbol &&
    turn.requested_symbol &&
    String(pb.symbol).toUpperCase() !== String(turn.requested_symbol).toUpperCase()
  ) {
    return null;
  }

  const hasLevels =
    calc.entry != null ||
    calc.stop != null ||
    calc.target != null ||
    calc.shares != null;

  // Explain turns may show levels when this turn's calc matches the symbol
  const allowExplainCard =
    turn.request_kind === "explain_entry_risk" && hasLevels;

  if (!hasLevels && !(pb.playbook === "stock_analysis" && pb.entry_status)) {
    if (!allowExplainCard) return null;
  }

  // Do not render empty/zero-filled cards for failed foreign-symbol analyses
  if (!hasLevels && turn.status === "CANNOT_VERIFY") {
    return null;
  }

  const evidence: AgentEvidenceRecord[] = (turn.evidence || []).filter(
    (e) => !turnSym || !e.symbol || String(e.symbol).toUpperCase() === turnSym,
  );
  const primary =
    evidence.find((e) => e.tool_registry_id === "entry_check") ||
    evidence.find((e) => e.symbol) ||
    evidence[0];

  const plan = (pb.plan as Record<string, unknown> | undefined) || {};

  return {
    symbol: turnSym || primary?.symbol || null,
    entryStatus:
      (pb.entry_status as string) ||
      (calc.entry_status as string) ||
      null,
    entry: calc.entry ?? plan.entry ?? null,
    stop: calc.stop ?? plan.stop ?? null,
    target: calc.target ?? plan.target ?? null,
    shares: calc.shares ?? null,
    plannedRisk: calc.planned_risk_usd ?? null,
    fingerprint: calc.fingerprint ?? pb.fingerprint ?? null,
    setup: typeof pb.setup === "string" ? pb.setup : "orb",
    dataAsOf:
      (pb.data_as_of as string) ||
      primary?.data_as_of ||
      null,
    freshness: primary?.freshness_class || null,
    dataMode:
      turn.actual_data_mode ||
      (pb.data_mode as string) ||
      primary?.actual_data_mode ||
      turn.mode ||
      null,
  };
}

/** Lightweight markdown → React-safe segments (bold + inline code + paragraphs). */
export type TextSegment =
  | { type: "text"; value: string }
  | { type: "bold"; value: string }
  | { type: "code"; value: string };

export function parseInlineMarkdown(line: string): TextSegment[] {
  const segments: TextSegment[] = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(line)) !== null) {
    if (m.index > last) {
      segments.push({ type: "text", value: line.slice(last, m.index) });
    }
    const token = m[0];
    if (token.startsWith("**")) {
      segments.push({ type: "bold", value: token.slice(2, -2) });
    } else {
      segments.push({ type: "code", value: token.slice(1, -1) });
    }
    last = m.index + token.length;
  }
  if (last < line.length) {
    segments.push({ type: "text", value: line.slice(last) });
  }
  return segments.length ? segments : [{ type: "text", value: line }];
}

export function splitMarkdownParagraphs(md: string): string[] {
  return (md || "")
    .replace(/\r\n/g, "\n")
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean);
}
