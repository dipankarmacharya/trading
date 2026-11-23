"use client";

import type { AgentTurn } from "@/lib/api/types";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { statusTone } from "@/lib/agent/format";

type CompositeStep = {
  step_id?: string;
  intent?: string;
  tool_or_playbook?: string | null;
  symbol?: string | null;
  evidence_symbol?: string | null;
  symbol_resolution_source?: string | null;
  status?: string;
  skip_reason?: string | null;
  reuse?: boolean;
  risk_provenance?: string | null;
};

type CompositePlan = {
  plan_id?: string;
  requested_tasks?: string[];
  symbols?: string[];
  symbol_resolution_source?: string;
  data_mode?: string;
  steps?: CompositeStep[];
  notes?: string[];
};

function asPlan(turn: AgentTurn): CompositePlan | null {
  const raw = turn.composite_plan;
  if (!raw || typeof raw !== "object") return null;
  return raw as CompositePlan;
}

export function AgentCompositePlanCard({ turn }: { turn: AgentTurn }) {
  const plan = asPlan(turn);
  if (!plan?.steps?.length) return null;

  const gaps = plan.steps.filter(
    (s) =>
      s.status &&
      ["SKIPPED", "CANNOT_VERIFY", "FAILED"].includes(s.status) &&
      !s.reuse,
  );
  const overall = gaps.length ? "PARTIAL" : "ACCOUNTED";

  return (
    <div className="mt-3 space-y-2 rounded border border-terminal-border/70 bg-[#0a0e14] p-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
          Composite research plan
        </p>
        <StatusBadge tone={gaps.length ? "wait" : "pass"}>{overall}</StatusBadge>
        {plan.data_mode ? (
          <StatusBadge tone="neutral">{plan.data_mode}</StatusBadge>
        ) : null}
      </div>
      {plan.requested_tasks?.length ? (
        <p className="text-[11px] text-terminal-muted">
          Requested: {plan.requested_tasks.join(" · ")}
          {plan.symbols?.length ? ` · ${plan.symbols.join(", ")}` : ""}
        </p>
      ) : null}
      <ul className="space-y-1.5">
        {plan.steps.map((s) => (
          <li
            key={s.step_id || `${s.intent}-${s.symbol}`}
            className="flex flex-wrap items-baseline gap-2 text-[12px] text-terminal-text"
          >
            <StatusBadge tone={statusTone(s.status)}>{s.status || "?"}</StatusBadge>
            <span className="font-mono text-[11px]">{s.intent}</span>
            {(s.evidence_symbol || s.symbol) ? (
              <span className="text-terminal-muted">
                {s.evidence_symbol || s.symbol}
                {s.symbol_resolution_source
                  ? ` · ${s.symbol_resolution_source}`
                  : ""}
              </span>
            ) : null}
            {s.risk_provenance && s.risk_provenance !== "NONE" ? (
              <span className="text-terminal-muted">{s.risk_provenance}</span>
            ) : null}
            {s.tool_or_playbook ? (
              <span className="text-terminal-muted">→ {s.tool_or_playbook}</span>
            ) : null}
            {s.reuse ? (
              <span className="text-terminal-muted">reused</span>
            ) : null}
            {s.skip_reason ? (
              <span className="w-full text-[11px] text-terminal-muted">
                {s.skip_reason}
              </span>
            ) : null}
          </li>
        ))}
      </ul>
      {plan.notes?.length ? (
        <p className="text-[11px] text-terminal-muted">{plan.notes.join(" ")}</p>
      ) : null}
    </div>
  );
}
