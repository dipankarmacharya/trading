"use client";

import type { ReactNode } from "react";
import type {
  BudgetSizeResponse,
  EntryCheckResponse,
  PlanDocument,
  RiskCheckResponse,
  ScanHit,
} from "@/lib/api/types";
import { explainSetups } from "@/lib/scanner/setupRules";
import { formatPrice } from "@/lib/scanner/derive";

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rounded border border-terminal-border/80 px-3 py-2">
      <h3 className="font-mono text-[10px] uppercase tracking-[0.14em] text-terminal-muted">
        {title}
      </h3>
      <div className="mt-1.5 space-y-1 text-xs leading-relaxed text-terminal-text">{children}</div>
    </div>
  );
}

export function TechnicalBrief({
  scannerHit,
  entry,
  plan,
  budget,
  risk,
  offline,
}: {
  scannerHit: ScanHit | null;
  entry: EntryCheckResponse | null;
  plan: PlanDocument | null;
  budget: BudgetSizeResponse | null;
  risk: RiskCheckResponse | null;
  offline: boolean;
}) {
  const setupRules = scannerHit ? explainSetups(scannerHit.setups || []) : { known: [], unknown: [] };
  const missing: string[] = [];
  if (!scannerHit) missing.push("No scanner watchlist hit for this symbol (manual research).");
  if (!entry) missing.push("Entry check not run.");
  else if (entry.entry.status !== "triggered")
    missing.push(`Entry status is ${entry.entry.status} — exit levels not confirmed.`);
  if (!plan) missing.push("Exit plan not calculated.");
  if (!budget) missing.push("Position size not calculated.");
  if (!risk) missing.push("Risk check not run.");

  const labeled = budget?.budget?.labeled;
  const sizing = (budget?.budget?.upstream as { sizing?: Record<string, unknown> } | undefined)
    ?.sizing;
  const verdict = risk?.risk?.summary?.verdicts?.[0];

  return (
    <section className="space-y-2 rounded border border-terminal-border bg-terminal-panel/40 p-3 sm:p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
          Technical explanations
        </h2>
        <span className="font-mono text-[10px] text-terminal-muted">
          Original engine rules only · {offline ? "offline fixture" : "live/engine source"}
        </span>
      </div>
      <div className="grid gap-2 lg:grid-cols-2">
        <Block title="Why this setup was identified">
          {setupRules.known.length ? (
            setupRules.known.map((r) => (
              <p key={r.label}>
                <strong>{r.label}:</strong> {r.rule}
              </p>
            ))
          ) : (
            <p className="text-terminal-muted">
              No scanner classification loaded. Entry may still use orb/level without a watchlist hit.
            </p>
          )}
        </Block>

        <Block title="Why entry was triggered (or not)">
          {entry ? (
            <>
              <p>
                Status <strong>{String(entry.entry.status).toUpperCase()}</strong>
                {entry.entry.reason ? ` — ${entry.entry.reason}` : ""}.
              </p>
              {entry.entry.trigger?.price != null ? (
                <p>
                  Observed trigger {formatPrice(entry.entry.trigger.price)} at{" "}
                  {entry.entry.trigger.time || "—"} (bar {entry.entry.trigger.bar_start || "—"}).
                </p>
              ) : (
                <p className="text-terminal-muted">No trigger price in this result.</p>
              )}
              <p className="text-terminal-wait">
                TRIGGERED is a bar-close rule match — not an automatic BUY.
              </p>
            </>
          ) : (
            <p className="text-terminal-muted">Run entry check to see waiting / triggered / expired.</p>
          )}
        </Block>

        <Block title="How SL and TP were calculated">
          {plan ? (
            <>
              <p>
                Stop {formatPrice(plan.stop)} ({plan.stop_label || plan.stop_rule || "—"})
                {plan.stop_detail ? ` — ${plan.stop_detail}` : ""}.
              </p>
              <p>
                Target {formatPrice(plan.target)} ({plan.target_label || `R=${plan.target_r ?? "—"}`}
                ). Risk/share {formatPrice(plan.risk_per_share)}. Flat-by {plan.flat_by || "—"}.
              </p>
              {plan.note ? <p className="text-terminal-wait">{plan.note}</p> : null}
            </>
          ) : (
            <p className="text-terminal-muted">
              Needs a TRIGGERED entry with opening-range high/low (or explicit levels). No invented
              ORB levels.
            </p>
          )}
        </Block>

        <Block title="How position size was calculated">
          {budget ? (
            <>
              <p>
                Shares {String(labeled?.shares ?? sizing?.qty ?? "—")}, notional $
                {String(labeled?.notional_usd ?? sizing?.cost ?? "—")}, planned risk $
                {String(labeled?.planned_risk_usd ?? sizing?.max_loss ?? "—")}.
              </p>
              <p>
                Binding limit: {String(labeled?.binding_limit ?? sizing?.bound_by ?? "—")}. Limits
                come from trader/config.json via trader-budget/size.py.
              </p>
            </>
          ) : (
            <p className="text-terminal-muted">Requires a written plan.json from the exit stage.</p>
          )}
        </Block>

        <Block title="Why risk passed or failed">
          {risk ? (
            <>
              <p>
                Verdict{" "}
                <strong>{risk.risk.summary?.all_pass ? "PASS (rules only)" : "BLOCK"}</strong>
                {verdict?.reasons?.length ? ` — ${verdict.reasons.join("; ")}` : ""}.
              </p>
              {(verdict?.info || []).slice(0, 3).map((i) => (
                <p key={i} className="text-terminal-muted">
                  {i}
                </p>
              ))}
              <p className="text-terminal-wait">PASS is not a prediction of profitability.</p>
            </>
          ) : (
            <p className="text-terminal-muted">Requires sized orders.json from the budget stage.</p>
          )}
        </Block>

        <Block title="What information is missing">
          {missing.length ? (
            <ul className="list-disc space-y-0.5 pl-4 text-terminal-wait">
              {missing.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          ) : (
            <p>All five stages have results for the bound symbol in this session.</p>
          )}
        </Block>
      </div>
    </section>
  );
}
