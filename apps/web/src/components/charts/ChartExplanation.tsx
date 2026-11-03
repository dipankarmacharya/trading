"use client";

import type { ChartOverlays, ChartResponse } from "@/lib/api/types";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";

function fmtPrice(n: number | null | undefined): string {
  if (n == null || Number.isNaN(Number(n))) return "—";
  return Number(n).toFixed(2);
}

export function ChartExplanation({
  data,
  overlays,
}: {
  data: ChartResponse | null;
  overlays: ChartOverlays | null;
}) {
  const entry = overlays?.entry;
  const plan = overlays?.plan;
  const notes = overlays?.notes || [];
  const missing: string[] = [];

  if (!entry) missing.push("No matching trader/entry.json for this symbol — OR / entry overlays omitted.");
  if (!plan) missing.push("No matching trader/plan.json for this symbol — stop / target overlays omitted.");
  if (entry && entry.status && String(entry.status).toLowerCase() !== "triggered") {
    missing.push(`Entry status is ${entry.status} — trigger may not have fired yet.`);
  }
  if (data?.source === "offline") {
    missing.push("Showing offline fixture candles — not live market quotes.");
  }
  if (data && data.candle_count === 0) {
    missing.push("No complete candles in this window.");
  }

  return (
    <div className="space-y-3">
      <BeginnerGuide title="How to read this chart">
        <p>
          Each candlestick is one completed bar of <strong>open / high / low / close</strong>{" "}
          from Yahoo Finance v8 (same unofficial family as trader-entry). The stem shows the
          high–low range; the body is open→close. Green-up / red-down colors are visual only.
        </p>
        <p>
          The volume histogram under the price pane is reported volume per bar — not a new
          indicator. Null-close bars are dropped; missing prices are never invented.
        </p>
      </BeginnerGuide>

      <section className="rounded border border-terminal-border bg-terminal-panel/40 px-3 py-2.5">
        <h3 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
          Engine condition
        </h3>
        {entry ? (
          <div className="mt-2 space-y-1.5 text-sm text-terminal-muted">
            <p>
              Setup: <strong>{entry.setup || "—"}</strong> · Status:{" "}
              <strong className="text-terminal-text">{entry.status || "—"}</strong>
            </p>
            <p>
              {entry.reason
                ? entry.reason
                : "No reason string in workspace entry.json."}
            </p>
            {entry.trigger_time || entry.bar_start ? (
              <p className="font-mono text-xs text-terminal-text">
                Entry time (engine): {entry.trigger_time || "—"}
                {entry.bar_start ? ` · bar start ${entry.bar_start}` : ""}
                {entry.trigger_price != null ? ` · ${fmtPrice(entry.trigger_price)}` : ""}
              </p>
            ) : null}
            {entry.opening_range ? (
              <p className="font-mono text-xs">
                Opening range ({entry.opening_range.minutes ?? "?"}m): high{" "}
                {fmtPrice(entry.opening_range.high)} / low {fmtPrice(entry.opening_range.low)}{" "}
                — <span className="text-terminal-pass">observed</span> from entry check
              </p>
            ) : null}
          </div>
        ) : (
          <p className="mt-2 text-sm text-terminal-muted">
            Run an entry check for this symbol (and write artifacts) so the chart can show the
            original repository condition. Levels are never invented here.
          </p>
        )}
      </section>

      <section className="rounded border border-terminal-border bg-terminal-panel/40 px-3 py-2.5">
        <h3 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
          Stop &amp; target (proposed)
        </h3>
        {plan ? (
          <div className="mt-2 space-y-1.5 text-sm text-terminal-muted">
            <p>
              Stop <strong className="text-terminal-block">{fmtPrice(plan.stop)}</strong>
              {plan.stop_label ? ` — ${plan.stop_label}` : ""}{" "}
              <span className="text-terminal-wait">(plan arithmetic, not a fill)</span>
            </p>
            <p>
              Target <strong className="text-terminal-pass">{fmtPrice(plan.target)}</strong>
              {plan.target_label ? ` — ${plan.target_label}` : ""}
            </p>
            {plan.risk_per_share != null ? (
              <p className="font-mono text-xs">Risk/share {fmtPrice(plan.risk_per_share)}</p>
            ) : null}
            {plan.flat_by ? (
              <p className="font-mono text-xs">Flat-by (engine): {plan.flat_by}</p>
            ) : null}
          </div>
        ) : (
          <p className="mt-2 text-sm text-terminal-muted">
            No plan for this symbol yet. Run exit plan after a triggered entry to attach stop /
            target lines from trader-exit.
          </p>
        )}
      </section>

      {(missing.length > 0 || notes.length > 0 || (data?.unconfirmed?.length ?? 0) > 0) && (
        <section className="rounded border border-terminal-wait/30 bg-terminal-wait/5 px-3 py-2.5">
          <h3 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-wait">
            Missing / unconfirmed
          </h3>
          <ul className="mt-2 list-inside list-disc space-y-1 text-xs text-terminal-muted">
            {missing.map((m) => (
              <li key={m}>{m}</li>
            ))}
            {notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
            {(data?.unconfirmed || []).slice(0, 4).map((u) => (
              <li key={u}>{u}</li>
            ))}
          </ul>
        </section>
      )}

      {data ? (
        <p className="font-mono text-[10px] text-terminal-muted">
          Source {data.source}
          {data.offline ? ` · ${data.offline}` : ""} · {data.candle_count} candles · tz{" "}
          {data.timezone} · as_of {data.as_of}
        </p>
      ) : null}
    </div>
  );
}
