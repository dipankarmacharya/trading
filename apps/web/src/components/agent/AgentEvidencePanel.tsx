"use client";

import { useState } from "react";
import type { AgentTurn } from "@/lib/api/types";
import { freshnessLabel, modeLabel } from "@/lib/agent/format";

export function AgentEvidencePanel({ turn }: { turn: AgentTurn }) {
  const [open, setOpen] = useState(false);
  const tools = turn.tools_executed || [];
  const evidence = turn.evidence || [];
  const warnings = turn.warnings || [];
  const errors = turn.errors || [];

  return (
    <div className="mt-3 rounded border border-terminal-border/80 bg-terminal-panel/40">
      <button
        type="button"
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs text-terminal-muted hover:text-terminal-text"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="font-mono uppercase tracking-wider">
          Technical details
        </span>
        <span className="font-mono text-[10px]">
          {open ? "Hide" : "Show"} · {tools.length} tool
          {tools.length === 1 ? "" : "s"} · {evidence.length} evidence
        </span>
      </button>
      {open ? (
        <div className="space-y-3 border-t border-terminal-border px-3 py-3 text-xs">
          <section>
            <h4 className="mb-1 font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
              Session context
            </h4>
            <ul className="space-y-0.5 text-terminal-text">
              <li>
                Mode: <code className="text-terminal-pass">{modeLabel(turn.mode)}</code>
              </li>
              <li>
                Symbol:{" "}
                <code className="text-terminal-pass">
                  {turn.bound_symbol || "—"}
                </code>
              </li>
              <li>
                Provider:{" "}
                <code className="text-terminal-pass">
                  {turn.provider}/{turn.model}
                </code>
                {turn.fallback_deterministic ? (
                  <span className="ml-1 text-terminal-wait">
                    (deterministic fallback — not live OpenAI)
                  </span>
                ) : null}
              </li>
              <li>
                Research only:{" "}
                <code className="text-terminal-pass">
                  {turn.research_only === false ? "no" : "yes"}
                </code>
              </li>
              <li>
                Data freshness / mode:{" "}
                <code className="text-terminal-pass">
                  {modeLabel(turn.actual_data_mode || turn.mode)}
                </code>
                {turn.requested_data_mode
                  ? ` (requested ${turn.requested_data_mode})`
                  : ""}
              </li>
              <li>
                Correlation:{" "}
                <code className="text-terminal-muted">{turn.correlation_id}</code>
              </li>
              <li>
                Verified by backend:{" "}
                <strong>{turn.verified ? "yes" : "no"}</strong>
                {turn.verification?.used_structured_fallback
                  ? " (structured fallback used)"
                  : ""}
              </li>
              {turn.usage ? (
                <li>
                  Usage est.:{" "}
                  <code className="text-terminal-pass">
                    in={turn.usage.input_tokens ?? 0} out=
                    {turn.usage.output_tokens ?? 0} calls=
                    {turn.usage.model_calls ?? 0}
                    {typeof turn.composition_model_calls === "number"
                      ? ` composition=${turn.composition_model_calls}`
                      : ""}{" "}
                    ≈${(turn.usage.estimated_cost_usd ?? 0).toFixed(6)}
                  </code>
                  {turn.assisted_composition_attempted === false &&
                  (turn.usage.model_calls ?? 0) === 0 ? (
                    <span className="ml-1 text-terminal-muted">
                      (no paid model authorization this turn)
                    </span>
                  ) : null}
                </li>
              ) : null}
            </ul>
          </section>

          <section>
            <h4 className="mb-1 font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
              Tools / playbooks executed
            </h4>
            {tools.length === 0 ? (
              <p className="text-terminal-muted">No tools ran for this turn.</p>
            ) : (
              <ul className="space-y-2">
                {tools.map((t, i) => (
                  <li
                    key={`${t.name}-${i}`}
                    className="rounded border border-terminal-border/70 bg-[#0a0d11] px-2 py-1.5"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-terminal-pass">
                        {t.kind}:{t.name}
                      </span>
                      <span
                        className={
                          t.ok ? "text-terminal-pass" : "text-terminal-block"
                        }
                      >
                        {t.ok ? "ok" : "failed"}
                      </span>
                    </div>
                    {t.error_message ? (
                      <p className="mt-1 text-terminal-block">{t.error_message}</p>
                    ) : null}
                    {t.params && Object.keys(t.params).length > 0 ? (
                      <pre className="mt-1 overflow-x-auto font-mono text-[10px] text-terminal-muted">
                        {JSON.stringify(t.params, null, 0)}
                      </pre>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </section>

          {(warnings.length > 0 || errors.length > 0) && (
            <section>
              <h4 className="mb-1 font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                Warnings / errors
              </h4>
              <ul className="space-y-1">
                {warnings.map((w, i) => (
                  <li key={`w-${i}`} className="text-terminal-wait">
                    {w}
                  </li>
                ))}
                {errors.map((e, i) => (
                  <li key={`e-${i}`} className="text-terminal-block">
                    {e}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section>
            <h4 className="mb-1 font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
              Evidence citations
            </h4>
            {evidence.length === 0 ? (
              <p className="text-terminal-muted">No evidence records on this turn.</p>
            ) : (
              <ul className="max-h-48 space-y-2 overflow-y-auto">
                {evidence.map((ev) => (
                  <li
                    key={ev.evidence_id || Math.random().toString(36)}
                    className="rounded border border-terminal-border/60 px-2 py-1.5 font-mono text-[10px] text-terminal-muted"
                  >
                    <div className="text-terminal-text">
                      {ev.tool_registry_id} · {ev.evidence_id}
                    </div>
                    <div>
                      symbol={ev.symbol || "—"} · as-of={ev.data_as_of || "—"} ·{" "}
                      {freshnessLabel(ev.freshness_class)} · mode=
                      {ev.actual_data_mode || "—"}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      ) : null}
    </div>
  );
}
