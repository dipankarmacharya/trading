"use client";

import { InfoTip } from "@/components/ui/InfoTip";
import { StatusBadge } from "@/components/ui/StatusBadge";
import type { GlossaryKey } from "@/lib/glossary";
import { formatPrice } from "@/lib/scanner/derive";
import type {
  BudgetSizeResponse,
  EntryCheckResponse,
  PlanDocument,
  RiskCheckResponse,
} from "@/lib/api/types";

type Tone = "pass" | "wait" | "block" | "muted";

const SETUP_NAMES: Record<string, string> = {
  orb: "Opening range breakout",
  level: "Price level breakout",
};

function Cell({
  label,
  value,
  hint,
  tone,
  term,
  big = false,
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: Tone;
  term?: GlossaryKey;
  big?: boolean;
}) {
  const color =
    tone === "pass"
      ? "text-terminal-pass"
      : tone === "wait"
        ? "text-terminal-wait"
        : tone === "block"
          ? "text-terminal-block"
          : value === "—"
            ? "text-terminal-muted"
            : "text-terminal-text";
  return (
    <div className="min-w-0 rounded-lg bg-white/[0.03] px-3 py-2.5">
      <div className="flex items-start text-xs leading-snug text-terminal-muted">
        {label}
        {term ? <InfoTip term={term} label={`About: ${label}`} align="start" /> : null}
      </div>
      <div className={`mt-1 break-words font-semibold tabular-nums ${big ? "text-xl" : "text-[15px] leading-snug"} ${color}`}>
        {value}
      </div>
      {hint ? <div className="mt-0.5 text-xs text-terminal-muted">{hint}</div> : null}
    </div>
  );
}

function money(v: unknown): string | null {
  const n = Number(v);
  if (v == null || Number.isNaN(n)) return null;
  return `$${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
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
  const statusTone: Tone =
    status === "triggered" ? "pass" : status === "waiting" ? "wait" : status ? "block" : "muted";
  const statusText =
    status === "triggered"
      ? "Price reached the entry"
      : status === "waiting"
        ? "Waiting — not reached yet"
        : status
          ? String(status)
          : "—";
  const labeled = budget?.budget?.labeled;
  const sizing = (budget?.budget?.upstream as { sizing?: Record<string, unknown> } | undefined)
    ?.sizing;
  const shares = labeled?.shares ?? sizing?.qty;
  const plannedRisk = labeled?.planned_risk_usd ?? sizing?.max_loss;
  const verdicts = risk?.risk?.summary?.verdicts;
  const allPass = risk?.risk?.summary?.all_pass;
  const blocked = Boolean(risk && !allPass && verdicts?.some((v) => v.verdict === "BLOCK"));

  const entryPrice = entry?.entry?.trigger?.price != null ? formatPrice(entry.entry.trigger.price) : null;
  const stop = plan?.stop != null ? formatPrice(plan.stop) : null;
  const target = plan?.target != null ? formatPrice(plan.target) : null;
  const riskMoney = money(plannedRisk);
  const complete = Boolean(entryPrice && stop && target && shares != null);

  return (
    <section className="rounded-xl border border-terminal-border bg-terminal-panel/80 p-4 shadow-card sm:p-5">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold text-terminal-text">
          Your plan{symbol ? ` for ${symbol}` : ""}
        </h2>
        <StatusBadge tone={offline ? "wait" : "neutral"}>
          {offline ? "Classroom data" : "Today's market"}
        </StatusBadge>
        {risk ? (
          <StatusBadge tone={allPass ? "pass" : "block"}>{allPass ? "PASS" : "BLOCK"}</StatusBadge>
        ) : null}
      </div>

      {complete ? (
        <p className="mb-3 rounded-lg bg-accent/[0.08] px-3 py-2.5 text-sm leading-relaxed text-terminal-text">
          Buy <strong>{String(shares)}</strong> shares at about <strong>{entryPrice}</strong>. If it
          falls to <strong>{stop}</strong>, sell to cut the loss
          {riskMoney ? (
            <>
              {" "}
              (about <strong>{riskMoney}</strong>)
            </>
          ) : null}
          . If it rises to <strong>{target}</strong>, sell to take the profit.
          <span className="mt-1 block text-xs text-terminal-muted">
            This is the tools&apos; plan to practice with — not advice to buy.
          </span>
        </p>
      ) : (
        <p className="mb-3 text-sm text-terminal-muted">
          {entry || plan || budget || risk
            ? "Some steps are still missing — the empty boxes fill in as each step finishes."
            : "Press “Make my plan” and the boxes below fill in."}
        </p>
      )}

      <div className="grid grid-cols-2 gap-2">
        <Cell label="Buy at (entry)" value={entryPrice ?? "—"} term="entry" big />
        <Cell label="Cut loss at (stop-loss)" value={stop ?? "—"} term="stopLoss" big tone={stop ? "block" : undefined} />
        <Cell label="Take profit at (target)" value={target ?? "—"} term="target" big tone={target ? "pass" : undefined} />
        <Cell label="Shares" value={shares != null ? String(shares) : "—"} term="positionSize" />
        <Cell label="Most you'd lose" value={riskMoney ?? "—"} term="plannedRisk" />
        <Cell
          label="Risk check"
          value={!risk ? "—" : allPass ? "Within your limits" : blocked ? "Over your limits" : "Unclear"}
          term="riskCheck"
          tone={risk ? (allPass ? "pass" : "block") : undefined}
        />
        <Cell
          label="Entry status"
          value={statusText}
          hint={entry?.entry?.trigger?.time || undefined}
          tone={statusTone === "muted" ? undefined : statusTone}
        />
        <Cell label="Pattern" value={SETUP_NAMES[setup] ?? (setup || "—")} term="setup" />
        <Cell
          label="Data from"
          value={asOf || (entry?.as_of ? entry.as_of.slice(0, 16).replace("T", " ") : "—")}
          term="dataAsOf"
        />
      </div>
    </section>
  );
}
