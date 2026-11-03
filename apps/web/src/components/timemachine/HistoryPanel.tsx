"use client";

import type { TimeMachineDocument, TimeMachineHistorySummary } from "@/lib/api/types";
import { fmtR } from "@/lib/timemachine/constants";

export function HistoryPanel({
  history,
  doc,
}: {
  history: TimeMachineHistorySummary | null;
  doc: TimeMachineDocument | null;
}) {
  const trades =
    doc?.history && Array.isArray(doc.history.trades) ? doc.history.trades : [];

  if (!history) {
    return (
      <section className="rounded border border-terminal-border bg-terminal-panel/40 p-3">
        <h2 className="text-sm font-medium text-terminal-text">Historical evidence</h2>
        <p className="mt-2 text-sm text-terminal-muted">No history block yet — run a simulation.</p>
      </section>
    );
  }

  const missing: string[] = [];
  if (history.triggered == null) missing.push("Triggered count missing from engine output.");
  if (!trades.length && (history.trade_count == null || history.trade_count === 0)) {
    missing.push("No per-session trade list in this payload (may be omitted from job meta).");
  }
  if (history.avg_R == null) missing.push("Average R not provided for history.");
  // Never invent a win rate — only show counts the engine returned.
  const hasWinRateFields =
    history.triggered != null &&
    history.target != null &&
    Number(history.triggered) > 0;

  return (
    <section className="space-y-3 rounded border border-terminal-border bg-terminal-panel/40 p-3">
      <h2 className="text-sm font-medium text-terminal-text">Historical evidence</h2>
      <p className="text-xs text-terminal-muted">
        Separate from Monte Carlo: the plan&apos;s own rule re-run on each past full session in the
        pool. These are observed firings, not simulated paths.
      </p>

      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Pool sessions" value={String(history.sessions ?? "—")} />
        <Stat label="Rule triggered" value={String(history.triggered ?? "—")} />
        <Stat label="Target first" value={String(history.target ?? "—")} tone="pass" />
        <Stat label="Stop first" value={String(history.stop ?? "—")} tone="block" />
        <Stat label="Neither / close" value={String(history.close ?? "—")} tone="wait" />
        <Stat label="Green" value={String(history.green ?? "—")} />
        <Stat label="Average R" value={fmtR(history.avg_R)} />
        <Stat
          label="Lookback"
          value={
            doc?.mc && typeof doc.mc === "object" && "pool_from" in doc.mc
              ? `${String(doc.mc.pool_from)} → ${String(doc.mc.pool_to)}`
              : "—"
          }
        />
      </div>

      {history.rule ? (
        <p className="font-mono text-[10px] text-terminal-muted">
          Rule: {JSON.stringify(history.rule)}
        </p>
      ) : null}

      {hasWinRateFields ? (
        <p className="text-xs text-terminal-muted">
          Of {history.triggered} historical triggers: {history.target} target, {history.stop} stop,{" "}
          {history.close ?? 0} neither. Counts only — no invented “win rate” beyond these numbers.
        </p>
      ) : (
        <p className="text-xs text-terminal-wait">
          Observed win rate not stated as a single engine field; use the counts above.
        </p>
      )}

      {trades.length > 0 ? (
        <div className="max-h-56 overflow-auto rounded border border-terminal-border">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-[#0a0d11] font-mono text-[10px] uppercase text-terminal-muted">
              <tr>
                <th className="px-2 py-1.5">Date</th>
                <th className="px-2 py-1.5">Time</th>
                <th className="px-2 py-1.5">Outcome</th>
                <th className="px-2 py-1.5">R</th>
              </tr>
            </thead>
            <tbody>
              {trades.slice(0, 80).map((t, i) => (
                <tr key={i} className="border-t border-terminal-border/60">
                  <td className="px-2 py-1 font-mono">{String(t.date ?? "—")}</td>
                  <td className="px-2 py-1 font-mono">{String(t.time ?? "—")}</td>
                  <td className="px-2 py-1">{String(t.outcome ?? "—")}</td>
                  <td className="px-2 py-1 font-mono">{fmtR(typeof t.R === "number" ? t.R : null)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {missing.length ? (
        <ul className="list-inside list-disc text-xs text-terminal-wait">
          {missing.map((m) => (
            <li key={m}>{m}</li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

function Stat({
  label,
  value,
  tone = "neutral",
}: {
  label: string;
  value: string;
  tone?: "pass" | "block" | "wait" | "neutral";
}) {
  const color =
    tone === "pass"
      ? "text-terminal-pass"
      : tone === "block"
        ? "text-terminal-block"
        : tone === "wait"
          ? "text-terminal-wait"
          : "text-terminal-text";
  return (
    <div className="rounded border border-terminal-border px-2.5 py-2">
      <div className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">{label}</div>
      <div className={`mt-1 font-mono text-base tabular-nums ${color}`}>{value}</div>
    </div>
  );
}
