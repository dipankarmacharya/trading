import {
  displayValue,
  freshnessLabel,
  modeLabel,
  statusTone,
  type ResearchLevels,
} from "@/lib/agent/format";
import { InfoTip } from "@/components/ui/InfoTip";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { friendlyLabel } from "@/lib/friendlyStatus";
import type { GlossaryKey } from "@/lib/glossary";

export function AgentResearchCard({
  levels,
  status,
  verified,
  historical,
}: {
  levels: ResearchLevels;
  status?: string | null;
  verified: boolean;
  historical: boolean;
}) {
  const rows: Array<{ label: string; value: string; term?: GlossaryKey; tip?: string }> = [
    { label: "Stock", value: displayValue(levels.symbol), term: "tickers" },
    { label: "Pattern", value: setupName(levels.setup), term: "setup" },
    { label: "Entry status", value: friendlyLabel(displayValue(levels.entryStatus)), tip: "Whether the price has reached the entry point yet." },
    { label: "Entry (buy at)", value: displayValue(levels.entry), term: "entry" },
    { label: "Stop-loss (cut loss at)", value: displayValue(levels.stop), term: "stopLoss" },
    { label: "Target (take profit at)", value: displayValue(levels.target), term: "target" },
    { label: "Shares", value: displayValue(levels.shares), term: "positionSize" },
    { label: "Planned risk ($)", value: displayValue(levels.plannedRisk), term: "plannedRisk" },
    { label: "Plan ID", value: displayValue(levels.fingerprint), term: "fingerprint" },
    { label: "Data from", value: displayValue(levels.dataAsOf), term: "dataAsOf" },
    { label: "Data age", value: freshnessLabel(levels.freshness) },
    { label: "Data type", value: modeLabel(levels.dataMode), term: "classroom" },
  ];

  return (
    <div className="mt-3 rounded-lg border border-terminal-border bg-[#0f141c]">
      <div className="flex flex-wrap items-center gap-2 border-b border-terminal-border px-3 py-2">
        <span className="text-xs font-semibold text-terminal-text">Trade plan from the tools</span>
        {status ? (
          <StatusBadge tone={statusTone(status)}>{status}</StatusBadge>
        ) : null}
        <StatusBadge tone={verified ? "pass" : "wait"}>
          {verified ? "✓ Numbers checked" : "Not fully checked"}
        </StatusBadge>
        {historical ? (
          <StatusBadge tone="wait" title="Saved example data — not today's market">
            Classroom data
          </StatusBadge>
        ) : null}
      </div>
      {historical ? (
        <p className="border-b border-terminal-border bg-terminal-wait/5 px-3 py-2 text-xs text-terminal-wait">
          These numbers come from classroom (example) data, not today&apos;s market. They are{" "}
          <strong>not</strong> a recommendation to buy.
        </p>
      ) : null}
      <dl className="grid grid-cols-1 gap-px sm:grid-cols-2">
        {rows.map((row) => (
          <div
            key={row.label}
            className="flex items-baseline justify-between gap-3 px-3 py-2 sm:even:border-l sm:even:border-terminal-border/60"
          >
            <dt className="flex items-center text-xs text-terminal-muted">
              {row.label}
              {row.term || row.tip ? (
                <InfoTip term={row.term} text={row.tip} label={`About: ${row.label}`} align="start" />
              ) : null}
            </dt>
            <dd className="text-sm font-medium text-terminal-text tabular-nums">
              {row.value}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

const SETUP_NAMES: Record<string, string> = {
  orb: "Opening range breakout",
  breakout_20d: "20-day breakout",
  bull_flag: "Bull flag",
  reclaim_ma20: "Back above 20-day average",
  oversold: "Oversold",
  oversold_bounce: "Oversold bounce",
};

function setupName(raw: unknown): string {
  const v = displayValue(raw as never);
  return SETUP_NAMES[v.toLowerCase()] ?? v;
}
