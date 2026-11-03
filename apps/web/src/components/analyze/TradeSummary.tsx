"use client";

import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatPrice } from "@/lib/scanner/derive";
import type {
  BudgetSizeResponse,
  EntryCheckResponse,
  PlanDocument,
  RiskCheckResponse,
} from "@/lib/api/types";

function Cell({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: "pass" | "wait" | "block" | "muted";
}) {
  const color =
    tone === "pass"
      ? "text-terminal-pass"
      : tone === "wait"
        ? "text-terminal-wait"
        : tone === "block"
          ? "text-terminal-block"
          : "text-terminal-text";
  return (
    <div className="min-w-0">
      <div className="font-mono text-[9px] uppercase tracking-[0.14em] text-terminal-muted">
        {label}
      </div>
      <div className={`mt-0.5 truncate font-mono text-sm tabular-nums ${color}`}>{value}</div>
      {hint ? (
        <div className="truncate font-mono text-[10px] text-terminal-muted">{hint}</div>
      ) : null}
    </div>
  );
}

export function TradeSummary({
  symbol,
  setup,
  entry,
  plan,
  budget,
  risk,
  offline,
  asOf,
}: {
  symbol: string;
  setup: string;
  entry: EntryCheckResponse | null;
  plan: PlanDocument | null;
  budget: BudgetSizeResponse | null;
  risk: RiskCheckResponse | null;
  offline: boolean;
  asOf?: string | null;
}) {
  const status = entry?.entry?.status;
  const statusTone =
    status === "triggered" ? "pass" : status === "waiting" ? "wait" : status ? "block" : "muted";
  const labeled = budget?.budget?.labeled;
  const sizing = (budget?.budget?.upstream as { sizing?: Record<string, unknown> } | undefined)
    ?.sizing;
  const shares = labeled?.shares ?? sizing?.qty;
  const plannedRisk = labeled?.planned_risk_usd ?? sizing?.max_loss;
  const verdicts = risk?.risk?.summary?.verdicts;
  const allPass = risk?.risk?.summary?.all_pass;
  const riskLabel = !risk
    ? "—"
    : allPass
      ? "PASS (rules)"
      : verdicts?.some((v) => v.verdict === "BLOCK")
        ? "BLOCK"
        : "—";

  const hasAny = Boolean(entry || plan || budget || risk);

  return (
    <section className="rounded border border-terminal-border bg-terminal-panel/70 px-3 py-3 sm:px-4">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
          Trade summary
        </h2>
        <StatusBadge tone="muted">Paper</StatusBadge>
        <StatusBadge tone={offline ? "wait" : "neutral"}>
          {offline ? "Offline fixture" : "Live / engine"}
        </StatusBadge>
        {!hasAny ? <StatusBadge tone="muted">Waiting</StatusBadge> : null}
        {status ? <StatusBadge tone={statusTone}>{String(status).toUpperCase()}</StatusBadge> : null}
        {risk ? (
          <StatusBadge tone={allPass ? "pass" : "block"} title="Rules verdict only — not a BUY">
            {riskLabel}
          </StatusBadge>
        ) : null}
      </div>
      <div className="grid grid-cols-2 gap-x-3 gap-y-2 sm:grid-cols-3">
        <Cell label="Symbol" value={symbol || "—"} hint={setup || undefined} />
        <Cell
          label="Entry status"
          value={status ? String(status).toUpperCase() : "Waiting"}
          hint={entry?.entry?.trigger?.time || entry?.entry?.reason?.slice(0, 40)}
          tone={statusTone === "muted" ? undefined : statusTone}
        />
        <Cell
          label="Entry price"
          value={
            entry?.entry?.trigger?.price != null
              ? formatPrice(entry.entry.trigger.price)
              : "Unavailable"
          }
        />
        <Cell label="Stop-loss" value={plan?.stop != null ? formatPrice(plan.stop) : "Unavailable"} />
        <Cell
          label="Take-profit"
          value={plan?.target != null ? formatPrice(plan.target) : "Unavailable"}
        />
        <Cell
          label="Risk / share"
          value={plan?.risk_per_share != null ? formatPrice(plan.risk_per_share) : "Unavailable"}
        />
        <Cell label="Position size" value={shares != null ? `${shares} sh` : "Unavailable"} />
        <Cell
          label="Planned risk $"
          value={
            plannedRisk != null
              ? `$${Number(plannedRisk).toLocaleString("en-US", {
                  minimumFractionDigits: 2,
                  maximumFractionDigits: 2,
                })}`
              : "Unavailable"
          }
        />
        <Cell
          label="Risk verdict"
          value={riskLabel === "—" ? "Unavailable" : riskLabel}
          hint={allPass ? "Not a BUY · rules only" : undefined}
          tone={risk ? (allPass ? "pass" : "block") : undefined}
        />
        <Cell
          label="Data as-of"
          value={asOf || (entry?.as_of ? entry.as_of.slice(0, 19) : "—")}
          hint={offline ? "Fixture clock" : "Engine / API"}
        />
      </div>
      <p className="mt-2 text-[11px] text-terminal-muted">
        Unavailable cells mean that stage has not completed for this symbol. Risk PASS clears paper
        rules only — never auto-trades.
      </p>
    </section>
  );
}
