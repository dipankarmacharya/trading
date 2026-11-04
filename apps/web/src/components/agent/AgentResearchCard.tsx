import {
  displayValue,
  freshnessLabel,
  modeLabel,
  statusTone,
  type ResearchLevels,
} from "@/lib/agent/format";
import { StatusBadge } from "@/components/ui/StatusBadge";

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
  const rows: Array<{ label: string; value: string }> = [
    { label: "Symbol", value: displayValue(levels.symbol) },
    { label: "Setup", value: displayValue(levels.setup) },
    { label: "Entry status", value: displayValue(levels.entryStatus) },
    { label: "Entry", value: displayValue(levels.entry) },
    { label: "Stop-loss", value: displayValue(levels.stop) },
    { label: "Take-profit", value: displayValue(levels.target) },
    { label: "Position size", value: displayValue(levels.shares) },
    { label: "Planned risk (USD)", value: displayValue(levels.plannedRisk) },
    { label: "Fingerprint", value: displayValue(levels.fingerprint) },
    { label: "Data as-of", value: displayValue(levels.dataAsOf) },
    { label: "Freshness", value: freshnessLabel(levels.freshness) },
    { label: "Data mode", value: modeLabel(levels.dataMode) },
  ];

  return (
    <div className="mt-3 overflow-hidden rounded border border-terminal-border bg-[#0a0d11]">
      <div className="flex flex-wrap items-center gap-2 border-b border-terminal-border px-3 py-2">
        <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
          Engine levels
        </span>
        {status ? (
          <StatusBadge tone={statusTone(status)}>{status}</StatusBadge>
        ) : null}
        <StatusBadge tone={verified ? "pass" : "wait"}>
          {verified ? "Verified numbers" : "Not fully verified"}
        </StatusBadge>
        {historical ? (
          <StatusBadge tone="wait" title="Classroom / fixture data — not a live buy signal">
            Historical fixture
          </StatusBadge>
        ) : null}
      </div>
      {historical ? (
        <p className="border-b border-terminal-border bg-terminal-wait/5 px-3 py-2 text-xs text-terminal-wait">
          These levels come from a historical classroom fixture. They are{" "}
          <strong>not</strong> a current buy recommendation.
        </p>
      ) : null}
      <dl className="grid grid-cols-1 gap-px sm:grid-cols-2">
        {rows.map((row) => (
          <div
            key={row.label}
            className="flex items-baseline justify-between gap-3 px-3 py-2 sm:even:border-l sm:even:border-terminal-border/60"
          >
            <dt className="text-[11px] text-terminal-muted">{row.label}</dt>
            <dd className="font-mono text-xs text-terminal-text tabular-nums">
              {row.value}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
