"use client";

import type {
  TimeMachineDocument,
  TimeMachineHistorySummary,
  TimeMachineMcSummary,
} from "@/lib/api/types";
import { fmtR, pct } from "@/lib/timemachine/constants";
import { formatResolved, resolveMcView, type McRunRequest } from "@/lib/timemachine/resolveMc";

export function SimVsHistory({
  doc,
  summary,
  history,
  verdict,
  verdictNotes,
  requested,
  symbol,
}: {
  doc: TimeMachineDocument | null;
  summary: TimeMachineMcSummary | null;
  history: TimeMachineHistorySummary | null;
  verdict?: string | null;
  verdictNotes?: string | string[] | null;
  requested?: McRunRequest | null;
  symbol?: string | null;
}) {
  const resolved = resolveMcView(doc, summary, requested);
  const mc = resolved.mc;
  const planSym =
    doc?.plan && typeof doc.plan === "object" && "symbol" in doc.plan
      ? String((doc.plan as { symbol?: string }).symbol || "").toUpperCase()
      : null;
  const mismatch =
    symbol && planSym && planSym !== symbol.toUpperCase()
      ? `Artifact is for ${planSym}, not ${symbol}`
      : null;

  const notes = Array.isArray(verdictNotes)
    ? verdictNotes
    : verdictNotes
      ? [String(verdictNotes)]
      : [];

  return (
    <section className="space-y-3 rounded border border-terminal-border bg-terminal-panel/40 p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-medium text-terminal-text">Simulation vs history</h2>
        <p className="font-mono text-[10px] text-terminal-muted">
          seed {formatResolved(resolved.seed)} · window ±
          {formatResolved(resolved.window)} · until {formatResolved(resolved.until)} · source{" "}
          {doc?.source || "unavailable"}
        </p>
      </div>

      {mismatch ? (
        <p className="rounded border border-terminal-block/40 bg-terminal-block/10 px-2 py-1.5 text-xs text-terminal-block">
          {mismatch} — panels not combined across symbols.
        </p>
      ) : null}

      <div className="grid gap-3 lg:grid-cols-2">
        <div className="rounded border border-terminal-border/80 px-2.5 py-2">
          <h3 className="font-mono text-[10px] uppercase tracking-wider text-terminal-pass">
            Monte Carlo (simulated paths)
          </h3>
          <p className="mt-1 text-[11px] text-terminal-muted">
            {formatResolved(resolved.replays, { unavailableLabel: "unavailable" })} paths — not
            independent historical trades.
          </p>
          <dl className="mt-2 grid grid-cols-2 gap-1.5 font-mono text-xs">
            <Row k="Target first" v={pct(mc.p_target)} />
            <Row k="Stop first" v={pct(mc.p_stop)} />
            <Row k="Neither" v={pct(mc.p_neither)} />
            <Row k="Avg R" v={fmtR(mc.avg_R)} />
            <Row
              k="Pool"
              v={
                mc.pool_sessions != null
                  ? `${mc.pool_sessions} sessions${
                      mc.pool_from && mc.pool_to ? ` · ${mc.pool_from}→${mc.pool_to}` : ""
                    }`
                  : "unavailable"
              }
            />
            <Row
              k="Median close"
              v={
                resolved.median_close.source === "engine"
                  ? Number(resolved.median_close.value).toFixed(2)
                  : "Not provided by engine"
              }
            />
            <Row
              k="5–95% band"
              v={
                resolved.p5_close.source === "engine" && resolved.p95_close.source === "engine"
                  ? `${Number(resolved.p5_close.value).toFixed(2)} – ${Number(resolved.p95_close.value).toFixed(2)}`
                  : "Not provided by engine"
              }
            />
          </dl>
        </div>

        <div className="rounded border border-terminal-border/80 px-2.5 py-2">
          <h3 className="font-mono text-[10px] uppercase tracking-wider text-terminal-wait">
            Historical evidence (observed)
          </h3>
          <p className="mt-1 text-[11px] text-terminal-muted">
            Same rule on past full sessions — counts, not a simulated probability score.
          </p>
          {!history ? (
            <p className="mt-2 text-xs text-terminal-muted">History unavailable for this symbol.</p>
          ) : (
            <dl className="mt-2 grid grid-cols-2 gap-1.5 font-mono text-xs">
              <Row k="Pool sessions" v={String(history.sessions ?? "unavailable")} />
              <Row k="Triggered" v={String(history.triggered ?? "unavailable")} />
              <Row k="Target" v={String(history.target ?? "unavailable")} />
              <Row k="Stop" v={String(history.stop ?? "unavailable")} />
              <Row k="Neither" v={String(history.close ?? "unavailable")} />
              <Row k="Avg R" v={fmtR(history.avg_R)} />
            </dl>
          )}
        </div>
      </div>

      {verdict ? (
        <div className="rounded border border-terminal-pass/30 bg-terminal-pass/5 px-2.5 py-2">
          <h3 className="font-mono text-[10px] uppercase tracking-wider text-terminal-pass">
            Engine verdict (verbatim)
          </h3>
          <p className="mt-1 text-sm text-terminal-text">{verdict}</p>
          {notes.map((n) => (
            <p key={n} className="mt-1 text-xs text-terminal-muted">
              {n}
            </p>
          ))}
        </div>
      ) : (
        <p className="text-xs text-terminal-muted">Verdict unavailable — run Time Machine for this symbol.</p>
      )}
    </section>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <>
      <dt className="text-terminal-muted">{k}</dt>
      <dd className="text-right tabular-nums text-terminal-text">{v}</dd>
    </>
  );
}
