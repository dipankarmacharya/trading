"use client";

import type { TimeMachineDocument, TimeMachineMcSummary } from "@/lib/api/types";
import { fmtR, pct } from "@/lib/timemachine/constants";
import {
  formatResolved,
  resolveMcView,
  type McRunRequest,
} from "@/lib/timemachine/resolveMc";

export function MonteCarloPanel({
  mc: summary,
  doc,
  requested,
}: {
  mc: TimeMachineMcSummary | null;
  doc?: TimeMachineDocument | null;
  requested?: McRunRequest | null;
}) {
  if (!summary && !doc?.mc) {
    return (
      <section className="rounded border border-terminal-border bg-terminal-panel/40 p-3">
        <h2 className="text-sm font-medium text-terminal-text">Monte Carlo (simulated paths)</h2>
        <p className="mt-2 text-sm text-terminal-muted">No mc block yet — run a simulation.</p>
      </section>
    );
  }

  const resolved = resolveMcView(doc || null, summary, requested);
  const mc = resolved.mc;
  const bins = Array.isArray(mc.hist?.bins) ? mc.hist!.bins! : [];
  const maxBin = bins.reduce((a, b) => Math.max(a, b), 0) || 1;
  const replays = resolved.replays.value ?? 0;

  return (
    <section className="space-y-3 rounded border border-terminal-border bg-terminal-panel/40 p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-medium text-terminal-text">Monte Carlo (simulated paths)</h2>
        <p className="font-mono text-[10px] text-terminal-muted">
          seed {formatResolved(resolved.seed)} · window ±{formatResolved(resolved.window)} · until{" "}
          {formatResolved(resolved.until)}
        </p>
      </div>
      <p className="text-[10px] text-terminal-muted">
        Header values marked <em>engine</em> come from timemachine.mc;{" "}
        <em>(requested)</em> are run inputs when the engine field was absent;{" "}
        <em>unavailable</em> means neither confirmed nor requested.
      </p>

      <p className="text-xs text-terminal-muted">
        {resolved.replays.source === "unavailable"
          ? "Replay count unavailable."
          : `${Number(replays).toLocaleString()} simulated paths`}{" "}
        of the rest of the session from the stock&apos;s own 5-minute bars (
        {mc.pool_sessions ?? "unavailable"} full sessions
        {mc.pool_from && mc.pool_to ? `, ${mc.pool_from} → ${mc.pool_to}` : ""}). This is{" "}
        <strong className="text-terminal-text">not</strong>{" "}
        {resolved.replays.source === "unavailable"
          ? "N"
          : Number(replays).toLocaleString()}{" "}
        independent historical trades.
      </p>

      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Target first" value={pct(mc.p_target)} tone="pass" />
        <Stat label="Stop first" value={pct(mc.p_stop)} tone="block" />
        <Stat label="Neither (still open)" value={pct(mc.p_neither)} tone="wait" />
        <Stat label="Green (target or above entry)" value={pct(mc.p_green)} tone="neutral" />
      </div>

      <div className="grid gap-2 sm:grid-cols-3">
        <Stat label="Average R" value={fmtR(mc.avg_R)} />
        <Stat
          label={`Median close @ ${
            resolved.until.source === "unavailable" ? "until" : String(resolved.until.value)
          }`}
          value={
            resolved.median_close.source === "engine"
              ? Number(resolved.median_close.value).toFixed(2)
              : "Not provided by engine"
          }
        />
        <Stat
          label="5–95% close band"
          value={
            resolved.p5_close.source === "engine" && resolved.p95_close.source === "engine"
              ? `${Number(resolved.p5_close.value).toFixed(2)} – ${Number(resolved.p95_close.value).toFixed(2)}`
              : "Not provided by engine"
          }
        />
      </div>

      {bins.length > 0 ? (
        <div>
          <h3 className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            Close-price histogram ({bins.length} bins
            {mc.hist?.lo != null && mc.hist?.hi != null
              ? ` · ${Number(mc.hist.lo).toFixed(2)}–${Number(mc.hist.hi).toFixed(2)}`
              : ""}
            )
          </h3>
          <div className="mt-2 flex h-24 items-end gap-px">
            {bins.map((count, i) => (
              <div
                key={i}
                title={`${count} paths`}
                className="min-w-0 flex-1 rounded-t bg-terminal-pass/40"
                style={{ height: `${Math.max(4, (count / maxBin) * 100)}%` }}
              />
            ))}
          </div>
          <p className="mt-1 text-[10px] text-terminal-muted">
            Bin heights are path counts at the simulated close — engine hist only, not a new model.
          </p>
        </div>
      ) : null}

      <aside className="rounded border border-terminal-border/80 px-2.5 py-2 text-xs text-terminal-muted">
        <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-wait">
          Sampling assumptions (engine)
        </p>
        <ul className="mt-1 list-inside list-disc space-y-0.5">
          <li>Pool = full NY sessions before the plan date (78 five-minute bars).</li>
          <li>
            Each next bar draws a past bar near the same time of day (± window) and scales it to the
            current price.
          </li>
          <li>Within a bar, stop is checked before target; both-touched counts as stop.</li>
          <li>Same plan + data + seed → same numbers (Python random.Random).</li>
        </ul>
      </aside>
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
      <div className={`mt-1 font-mono text-lg tabular-nums ${color}`}>{value}</div>
    </div>
  );
}
