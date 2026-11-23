"use client";

import { useState } from "react";
import type { AgentTurn } from "@/lib/api/types";
import {
  displayValue,
  modeLabel,
  researchDataFreshnessBadge,
  statusTone,
} from "@/lib/agent/format";
import { StatusBadge } from "@/components/ui/StatusBadge";

type SymbolSection = {
  symbol?: string;
  analysis_status?: string;
  verification_status?: string;
  tool_chain_status?: string;
  selection_reason?: string;
  completion_label?: string | null;
  thesis_plain_english?: string | null;
  scanner_setup?: string | null;
  scanner_setups?: string[];
  scanner_session_date?: string | null;
  scanner_timeframe?: string | null;
  scanner_source?: string | null;
  analysis_setup?: string | null;
  analysis_session_date?: string | null;
  analysis_timeframe?: string | null;
  analysis_source?: string | null;
  setup_relationship?: string | null;
  scanner_thesis_confirmed?: boolean;
  entry?: {
    status?: string | null;
    trigger_time?: string | null;
    trigger_price?: unknown;
    or_high?: unknown;
    or_low?: unknown;
  } | null;
  exit?: Record<string, unknown> | null;
  sizing?: Record<string, unknown> | null;
  risk?: {
    risk_all_pass?: boolean | null;
    fingerprint?: string | null;
    status?: string | null;
  } | null;
  calculated_values?: Record<string, unknown>;
  missing_prerequisites?: string[];
  warnings?: string[];
  steps?: Array<{
    name?: string;
    status?: string;
    tool_registry_id?: string | null;
    detail?: string | null;
  }>;
  data_as_of?: string | null;
  freshness_class?: string | null;
  scanner?: { setups?: unknown; price?: unknown; close_date?: unknown } | null;
};

type ResearchReport = {
  playbook?: string;
  overall_status?: string;
  verification_status?: string;
  data_mode?: string;
  data_freshness_label?: string;
  summary_voice?: string;
  summary_markdown_technical?: string;
  clock_now?: string | null;
  scan?: {
    mode?: string;
    status?: string;
    hit_count?: number;
    data_as_of?: string | null;
    source?: string;
    timeframe?: string;
    zero_matches?: boolean;
  };
  selection?: {
    rule?: string;
    max_symbols?: number;
    selected?: Array<{ symbol?: string; reason?: string }>;
    not_selected?: Array<{ symbol?: string; reason?: string }>;
    total_matches?: number;
    unique_eligible_symbols?: number;
    duplicate_hit_count?: number;
  };
  counts?: {
    raw_scanner_hits?: number;
    eligible_setup_hits?: number;
    total_matches?: number;
    unique_eligible_symbols?: number;
    duplicate_hit_count?: number;
    dropped_ineligible_hits?: Array<{ symbol?: string | null }>;
    selected?: number;
    fully_analyzed?: number;
    tool_chains_completed?: number;
    scanner_theses_confirmed?: number;
    different_setup_count?: number;
    partially_analyzed?: number;
    skipped?: number;
    failed?: number;
  };
  display_counts?: {
    raw_scanner_hits?: number;
    eligible_setup_hits?: number;
    unique_eligible_symbols?: number;
    selected?: number;
  };
  symbols?: SymbolSection[];
  warnings?: string[];
};

function stripMd(text: string): string {
  return text
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}

function analysisStatusPlain(status: string | null | undefined): string {
  const s = String(status || "").toUpperCase();
  if (s === "SKIPPED") return "Additional analysis not run";
  if (s === "PARTIAL") return "Partly finished";
  if (s === "COMPLETED" || s === "CONDITIONS_MET") return "Analysis tools finished";
  if (s === "FAILED") return "Analysis failed";
  if (s === "CANNOT_VERIFY") return "Could not verify";
  return status || "unknown";
}

function asReport(turn: AgentTurn): ResearchReport | null {
  const pb = turn.playbook_result as ResearchReport | null | undefined;
  if (!pb || pb.playbook !== "market_research_workflow") return null;
  return pb;
}

function relationshipTone(
  rel: string | null | undefined,
): "pass" | "wait" | "block" | "muted" | "neutral" {
  if (rel === "SAME_SETUP") return "pass";
  if (rel === "DIFFERENT_SETUP") return "wait";
  if (rel === "CANNOT_VERIFY") return "wait";
  return "muted";
}

function relationshipPlain(rel: string | null | undefined): string {
  if (rel === "SAME_SETUP") return "Scanner pattern and later analysis matched";
  if (rel === "DIFFERENT_SETUP") return "A different trading pattern was analyzed";
  if (rel === "CANNOT_VERIFY") return "Could not link scanner pattern to completed analysis";
  return rel || "Setup link unknown";
}

function selectionPlain(rule: string | null | undefined): string {
  const r = String(rule || "");
  if (/scan_order|scanner_order|first|order|cap/i.test(r) && !/rank/i.test(r)) {
    return "Scanner order (not a ranked shortlist)";
  }
  return r || "n/a";
}

export function AgentResearchWorkflowCard({ turn }: { turn: AgentTurn }) {
  const report = asReport(turn);
  const [openSym, setOpenSym] = useState<string | null>(null);
  const [showTechnical, setShowTechnical] = useState(false);
  if (!report) return null;

  const overall = report.overall_status || turn.status || "PARTIAL";
  const counts = report.counts || {};
  const display = report.display_counts || {};
  const scan = report.scan || {};
  const sel = report.selection || {};
  const freshness = researchDataFreshnessBadge(turn) || "HISTORICAL";
  const rawHits =
    display.raw_scanner_hits ??
    counts.raw_scanner_hits ??
    scan.hit_count ??
    counts.total_matches;
  const eligibleHits =
    display.eligible_setup_hits ??
    counts.eligible_setup_hits ??
    counts.total_matches ??
    rawHits;
  const uniqueEligible =
    display.unique_eligible_symbols ??
    counts.unique_eligible_symbols ??
    sel.unique_eligible_symbols;
  const isPartial =
    overall === "PARTIAL" ||
    overall === "COMPLETED_SCAN_ONLY" ||
    report.verification_status === "PARTIAL" ||
    report.verification_status === "CANNOT_VERIFY" ||
    Number(counts.different_setup_count || 0) > 0 ||
    Number(counts.scanner_theses_confirmed || 0) === 0 ||
    Number(counts.skipped || 0) > 0;

  const toolsDone =
    counts.tool_chains_completed ?? counts.fully_analyzed ?? 0;

  return (
    <div className="mt-3 space-y-2 overflow-hidden rounded border border-terminal-border bg-[#0a0d11]">
      <div className="flex flex-wrap items-center gap-2 border-b border-terminal-border px-3 py-2">
        <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
          Research candidates
        </span>
        <StatusBadge tone={statusTone(overall)}>{overall}</StatusBadge>
        <StatusBadge tone={freshness === "CURRENT" ? "neutral" : "wait"}>
          {freshness}
        </StatusBadge>
        {isPartial ? (
          <StatusBadge tone="wait">Partial / unverified research</StatusBadge>
        ) : (
          <StatusBadge tone="pass">Analysis tools completed</StatusBadge>
        )}
        {Number(counts.different_setup_count || 0) > 0 ? (
          <StatusBadge tone="wait">Scanner ≠ analysis setup</StatusBadge>
        ) : null}
      </div>

      {isPartial ? (
        <p className="border-b border-terminal-border bg-terminal-wait/5 px-3 py-2 text-xs leading-relaxed text-terminal-wait">
          Not every research claim is complete. Finishing a separate ORB (or other)
          tool chain does <strong className="font-medium">not</strong> confirm a
          different scanner setup. Numbers below come only from tools that ran.
        </p>
      ) : null}

      <dl className="grid grid-cols-1 gap-px border-b border-terminal-border sm:grid-cols-2 lg:grid-cols-3">
        <Meta
          label="Raw scanner hits"
          value={displayValue(rawHits)}
        />
        <Meta
          label="Eligible / unique symbols"
          value={`${displayValue(eligibleHits)} / ${displayValue(uniqueEligible)}`}
        />
        <Meta
          label="Candidates selected"
          value={displayValue(counts.selected)}
        />
        <Meta
          label="Theses confirmed"
          value={displayValue(counts.scanner_theses_confirmed ?? 0)}
        />
        <Meta label="Scanner as-of" value={displayValue(scan.data_as_of)} />
        <Meta
          label="Analysis clock"
          value={
            report.clock_now
              ? displayValue(report.clock_now)
              : Number(counts.skipped || 0) > 0 && toolsDone === 0
                ? "Not run (no compatible recent chart)"
                : "Unavailable"
          }
        />
        <Meta label="How selected" value={selectionPlain(sel.rule)} />
        <Meta label="Data mode" value={modeLabel(report.data_mode || turn.mode)} />
        <Meta label="Scanner source" value={displayValue(scan.source)} />
        <Meta
          label="Tool chains done"
          value={displayValue(toolsDone)}
        />
      </dl>
      {(counts.dropped_ineligible_hits || []).length > 0 ? (
        <p className="border-b border-terminal-border px-3 py-2 text-[11px] text-terminal-muted">
          Unsupported ticker format excluded from selection:{" "}
          {(counts.dropped_ineligible_hits || [])
            .map((d) => d.symbol || "?")
            .join(", ")}
        </p>
      ) : null}

      <div className="px-3 py-2">
        <p className="mb-2 font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
          Candidates
        </p>
        <div className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3">
          {(report.symbols || []).map((sec) => {
            const sym = sec.symbol || "?";
            const open = openSym === sym;
            const calc = sec.calculated_values || {};
            const confirmed = Boolean(sec.scanner_thesis_confirmed);
            return (
              <div
                key={sym}
                className="rounded border border-terminal-border/70 bg-[#0c1016]"
              >
                <button
                  type="button"
                  className="flex w-full flex-col gap-1.5 px-3 py-2.5 text-left"
                  onClick={() => setOpenSym(open ? null : sym)}
                  aria-expanded={open}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-sm font-semibold text-terminal-text">
                      {sym}
                    </span>
                    <StatusBadge tone={statusTone(sec.analysis_status)}>
                      {analysisStatusPlain(sec.analysis_status)}
                    </StatusBadge>
                    <StatusBadge tone={confirmed ? "pass" : "wait"}>
                      {confirmed
                        ? "Pattern confirmed"
                        : "Original pattern not confirmed"}
                    </StatusBadge>
                    <span className="ml-auto font-mono text-[10px] text-terminal-muted">
                      {open ? "Hide" : "Details"}
                    </span>
                  </div>
                  <p className="text-xs leading-relaxed text-terminal-text/90">
                    {stripMd(
                      sec.thesis_plain_english ||
                        `Scanner setup ${sec.scanner_setup || "n/a"} on ${sec.scanner_session_date || "n/a"}`,
                    )}
                  </p>
                  <p className="text-[11px] text-terminal-muted">
                    {relationshipPlain(sec.setup_relationship)}
                    {sec.risk?.risk_all_pass === false
                      ? " · Risk checks did not all pass"
                      : sec.risk?.risk_all_pass === true
                        ? " · Paper risk checks passed"
                        : ""}
                  </p>
                </button>
                {open ? (
                  <div className="space-y-2 border-t border-terminal-border/60 px-3 py-2 text-xs">
                    <dl className="grid grid-cols-1 gap-1 sm:grid-cols-2">
                      <Meta
                        label="Scanner setup"
                        value={displayValue(sec.scanner_setup)}
                      />
                      <Meta
                        label="Scanner session"
                        value={displayValue(sec.scanner_session_date)}
                      />
                      <Meta
                        label="Analysis setup"
                        value={displayValue(sec.analysis_setup)}
                      />
                      <Meta
                        label="Analysis session"
                        value={displayValue(sec.analysis_session_date)}
                      />
                      <Meta
                        label="Entry / stop / target"
                        value={[
                          displayValue(calc.entry),
                          displayValue(calc.stop),
                          displayValue(calc.target),
                        ].join(" / ")}
                      />
                      <Meta
                        label="Shares / planned risk $"
                        value={`${displayValue(calc.shares)} / ${displayValue(calc.planned_risk_usd)}`}
                      />
                      <Meta
                        label="OR high / low"
                        value={`${displayValue(sec.entry?.or_high ?? calc.or_high)} / ${displayValue(sec.entry?.or_low ?? calc.or_low)}`}
                      />
                      <Meta
                        label="Risk all pass"
                        value={displayValue(sec.risk?.risk_all_pass)}
                      />
                    </dl>
                    {(sec.missing_prerequisites || []).length > 0 ? (
                      <ul className="list-disc pl-4 text-terminal-wait">
                        {(sec.missing_prerequisites || []).map((m) => (
                          <li key={m}>{m}</li>
                        ))}
                      </ul>
                    ) : null}
                    {(sec.warnings || []).slice(0, 4).map((w) => (
                      <p key={w} className="text-terminal-wait">
                        {w}
                      </p>
                    ))}
                    <details className="rounded border border-terminal-border/50 bg-black/20 px-2 py-1.5">
                      <summary className="cursor-pointer font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                        Technical codes
                      </summary>
                      <dl className="mt-2 grid grid-cols-1 gap-1">
                        <Meta
                          label="Selection reason"
                          value={displayValue(sec.selection_reason)}
                        />
                        <Meta
                          label="Verification"
                          value={displayValue(sec.verification_status)}
                        />
                        <Meta
                          label="Tool chain"
                          value={displayValue(sec.tool_chain_status)}
                        />
                        <Meta
                          label="Fingerprint"
                          value={displayValue(
                            sec.risk?.fingerprint ?? calc.fingerprint,
                          )}
                        />
                        <Meta
                          label="Completion label"
                          value={displayValue(sec.completion_label)}
                        />
                      </dl>
                      {(sec.steps || []).length > 0 ? (
                        <ul className="mt-2 space-y-0.5 font-mono text-[11px] text-terminal-muted">
                          {(sec.steps || []).map((st, i) => (
                            <li key={`${st.name}-${i}`}>
                              {st.name}: {st.status}
                              {st.tool_registry_id
                                ? ` (${st.tool_registry_id})`
                                : ""}
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </details>
                  </div>
                ) : null}
              </div>
            );
          })}
          {(report.symbols || []).length === 0 ? (
            <p className="text-xs text-terminal-muted md:col-span-2 xl:col-span-3">
              No candidates selected for deeper analysis
              {scan.zero_matches || counts.total_matches === 0
                ? " (scanner found zero setup matches)."
                : "."}
            </p>
          ) : null}
        </div>
      </div>

      {typeof report.summary_markdown_technical === "string" &&
      report.summary_markdown_technical.trim() ? (
        <div className="border-t border-terminal-border px-3 py-2">
          <button
            type="button"
            className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-pass"
            onClick={() => setShowTechnical((v) => !v)}
            aria-expanded={showTechnical}
          >
            {showTechnical ? "Hide" : "Show"} full technical narrative
          </button>
          {showTechnical ? (
            <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded border border-terminal-border/60 bg-black/30 p-2 font-mono text-[11px] text-terminal-muted">
              {report.summary_markdown_technical}
            </pre>
          ) : null}
        </div>
      ) : null}

      {(sel.not_selected || []).length > 0 ? (
        <p className="border-t border-terminal-border px-3 py-2 text-[11px] text-terminal-muted">
          Not analyzed ({Math.min((sel.not_selected || []).length, 8)} shown):{" "}
          {(sel.not_selected || [])
            .slice(0, 8)
            .map((n) => n.symbol || "?")
            .join(", ")}
          {(sel.not_selected || []).length > 8 ? "…" : ""}
        </p>
      ) : null}
    </div>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 px-3 py-1.5">
      <dt className="text-[11px] text-terminal-muted">{label}</dt>
      <dd className="max-w-[70%] break-words text-right font-mono text-xs text-terminal-text tabular-nums">
        {value}
      </dd>
    </div>
  );
}
