"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { InfoTip } from "@/components/ui/InfoTip";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/lib/api/client";
import { createLedgerSession } from "@/lib/broker/ledgerSession";

const JOURNAL_MODE_KEY = "traderos.journal.historical";
const GOAL_TRADES = 50;

interface Closed {
  key: string;
  symbol: string;
  pnl: number;
  at: string;
}

/** Unique realized (closed) trades from the paper broker's journal rows. */
function closedTrades(rows: Array<Record<string, unknown>>): Closed[] {
  const seen = new Map<string, Closed>();
  for (const row of rows) {
    const list = Array.isArray(row.realized_pnl) ? (row.realized_pnl as Array<Record<string, unknown>>) : [];
    for (const p of list) {
      const pnl = Number(p.realized_pnl);
      if (!Number.isFinite(pnl)) continue;
      const key = [p.at, p.order_id, p.symbol, p.qty, p.exit_price, p.realized_pnl].join("|");
      if (!seen.has(key)) {
        seen.set(key, { key, symbol: String(p.symbol ?? "—"), pnl, at: String(p.at ?? "") });
      }
    }
  }
  return Array.from(seen.values()).sort((a, b) => b.at.localeCompare(a.at));
}

function usd(n: number): string {
  const sign = n < 0 ? "-" : n > 0 ? "+" : "";
  return `${sign}$${Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function when(iso: unknown): string {
  if (!iso) return "—";
  const d = new Date(String(iso));
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

const STATUS_WORDS: Record<string, string> = {
  filled: "Completed",
  partially_filled: "Partly completed",
  new: "Waiting",
  accepted: "Waiting",
  pending_new: "Waiting",
  canceled: "Cancelled",
  cancelled: "Cancelled",
  rejected: "Rejected",
  expired: "Expired",
};

function readSessionHistorical(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.sessionStorage.getItem(JOURNAL_MODE_KEY) === "1";
  } catch {
    return false;
  }
}

function writeSessionHistorical(historical: boolean) {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(JOURNAL_MODE_KEY, historical ? "1" : "0");
  } catch {
    /* ignore quota / private mode */
  }
}

export function JournalWorkbench() {
  const [historical, setHistorical] = useState(false);
  const [modeReady, setModeReady] = useState(false);
  const [rows, setRows] = useState<Array<Record<string, unknown>>>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [aligned, setAligned] = useState(false);
  const [label, setLabel] = useState("SIMULATED");
  const [pathHint, setPathHint] = useState<string | null>(null);
  const sessionRef = useRef(createLedgerSession());

  // Restore mode once on the client (session-scoped persistence).
  useEffect(() => {
    setHistorical(readSessionHistorical());
    setModeReady(true);
  }, []);

  const load = useCallback(async () => {
    if (!modeReady) return;
    const wantHistorical = historical;
    const { generation, signal } = sessionRef.current.begin(
      wantHistorical ? "historical" : "live",
    );
    setBusy(true);
    setError(null);
    setAligned(false);
    setRows([]);
    setLabel(wantHistorical ? "HISTORICAL SIMULATION" : "SIMULATED");
    setPathHint(null);

    try {
      const res = await api.mockBrokerJournal(
        { historical_simulation: wantHistorical },
        { signal },
      );
      if (!sessionRef.current.isCurrent(generation)) return;
      if (!res.ok) {
        setError(res.error.message);
        setAligned(false);
        return;
      }
      const nextLabel = String(
        res.data.label || (wantHistorical ? "HISTORICAL SIMULATION" : "SIMULATED"),
      );
      const upper = nextLabel.toUpperCase();
      const looksHist = upper.includes("HISTORICAL");
      if (wantHistorical !== looksHist && nextLabel) {
        // Reject cross-ledger labeling even if the request used the right flag.
        setError("Journal response label did not match the selected ledger mode.");
        setRows([]);
        setAligned(false);
        return;
      }
      setRows(res.data.journal || []);
      setLabel(nextLabel);
      setPathHint(
        wantHistorical
          ? "trader/state/mock_broker_historical.json"
          : "trader/state/mock_broker.json",
      );
      setAligned(true);
    } catch (err) {
      if (signal.aborted || !sessionRef.current.isCurrent(generation)) return;
      setError(err instanceof Error ? err.message : "Journal load failed");
      setAligned(false);
    } finally {
      if (sessionRef.current.isCurrent(generation)) setBusy(false);
    }
  }, [historical, modeReady]);

  useEffect(() => {
    void load();
  }, [load]);

  const onToggleHistorical = (checked: boolean) => {
    sessionRef.current.begin(checked ? "historical" : "live");
    setRows([]);
    setAligned(false);
    setError(null);
    setLabel(checked ? "HISTORICAL SIMULATION" : "SIMULATED");
    setPathHint(null);
    writeSessionHistorical(checked);
    setHistorical(checked);
    setBusy(true);
  };

  const closed = useMemo(() => closedTrades(rows), [rows]);
  const stats = useMemo(() => {
    const wins = closed.filter((t) => t.pnl > 0);
    const losses = closed.filter((t) => t.pnl < 0);
    const total = closed.reduce((a, t) => a + t.pnl, 0);
    const avg = (xs: Closed[]) => (xs.length ? xs.reduce((a, t) => a + t.pnl, 0) / xs.length : null);
    return {
      n: closed.length,
      wins: wins.length,
      losses: losses.length,
      winRate: closed.length ? (wins.length / closed.length) * 100 : null,
      total,
      avgWin: avg(wins),
      avgLoss: avg(losses),
      perTrade: closed.length ? total / closed.length : null,
    };
  }, [closed]);

  return (
    <div className="space-y-5">
      <PageHeader
        title="My Results"
        subtitle="Every practice trade you've completed, and whether it made or lost (pretend) money."
      />
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm text-terminal-muted">
          <input
            type="checkbox"
            checked={historical}
            onChange={(e) => onToggleHistorical(e.target.checked)}
            disabled={!modeReady}
          />
          Show trades made with classroom data
        </label>
        <button
          type="button"
          className="btn-secondary py-1.5"
          disabled={!modeReady || busy}
          onClick={() => void load()}
        >
          {busy ? "Loading…" : "Refresh"}
        </button>
        <StatusBadge tone="wait" title={pathHint ? `${label} · ${pathHint}` : label}>
          {historical ? "Classroom data" : "Pretend money"}
        </StatusBadge>
      </div>
      {error ? <ErrorDisplay error={error} /> : null}
      {aligned && !busy ? (
        <section className="space-y-4 rounded-xl border border-terminal-border bg-terminal-panel/70 p-4 shadow-card sm:p-5">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-terminal-text">Your scoreboard</h2>
              <p className="text-sm text-terminal-muted">
                Based only on practice trades that have been closed (bought and then sold).
              </p>
            </div>
            <div className="min-w-[220px] flex-1 sm:max-w-xs">
              <p className="flex justify-between text-xs text-terminal-muted">
                <span>
                  Progress to {GOAL_TRADES} trades
                  <InfoTip
                    text={`After about ${GOAL_TRADES} closed practice trades, your results start to show whether this approach works for you. Fewer than that is mostly luck.`}
                    align="end"
                  />
                </span>
                <span>
                  {Math.min(stats.n, GOAL_TRADES)} / {GOAL_TRADES}
                </span>
              </p>
              <div className="mt-1.5 h-2 rounded-full bg-white/[0.07]">
                <div
                  className="h-2 rounded-full bg-accent"
                  style={{ width: `${Math.min(100, (stats.n / GOAL_TRADES) * 100)}%` }}
                />
              </div>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
            <Stat
              label="Closed trades"
              value={String(stats.n)}
              tip="Practice trades that were bought and then sold."
            />
            <Stat
              label="Win rate"
              value={stats.winRate == null ? "—" : `${stats.winRate.toFixed(0)}%`}
              sub={stats.n ? `${stats.wins} won · ${stats.losses} lost` : undefined}
              tip="The share of closed trades that made money. A low win rate can still be fine if wins are bigger than losses."
            />
            <Stat
              label="Average win vs loss"
              value={
                stats.avgWin == null && stats.avgLoss == null
                  ? "—"
                  : `${stats.avgWin == null ? "—" : usd(stats.avgWin)} / ${stats.avgLoss == null ? "—" : usd(stats.avgLoss)}`
              }
              tip="How much a typical winning trade made, compared with how much a typical losing trade lost."
            />
            <Stat
              label="Total (pretend money)"
              value={stats.n ? usd(stats.total) : "—"}
              sub={stats.perTrade == null ? undefined : `${usd(stats.perTrade)} per trade on average`}
              tone={stats.n ? (stats.total > 0 ? "pass" : stats.total < 0 ? "block" : undefined) : undefined}
              tip="Profit or loss across all closed practice trades. The 'per trade' number (also called expectancy) is the one that matters most: it needs to stay above zero over many trades."
            />
          </div>
          {closed.length ? (
            <ul className="divide-y divide-terminal-border/60 rounded-lg border border-terminal-border/60">
              {closed.slice(0, 10).map((t) => (
                <li key={t.key} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                  <span className="font-medium text-terminal-text">{t.symbol}</span>
                  <span className="text-xs text-terminal-muted">{when(t.at)}</span>
                  <span className={t.pnl > 0 ? "font-semibold text-terminal-pass" : t.pnl < 0 ? "font-semibold text-terminal-block" : "text-terminal-muted"}>
                    {usd(t.pnl)}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ) : null}
      {!aligned || busy ? (
        <p className="text-sm text-terminal-muted">Loading your results…</p>
      ) : rows.length === 0 ? (
        <EmptyState
          title="No finished practice trades yet"
          detail={
            historical
              ? "Practice trades made with classroom data will show up here once they're completed in Paper Account."
              : "Once you approve a practice trade and it's completed in Paper Account, it shows up here with its result."
          }
          action={{ href: "/tickets", label: "Go to Practice Trades" }}
        />
      ) : (
        <div className="space-y-2">
          <h2 className="text-sm font-semibold text-terminal-text">All practice orders</h2>
          <div className="overflow-x-auto rounded-lg border border-terminal-border">
            <table className="min-w-full text-left text-sm">
              <thead className="bg-white/[0.03] text-xs text-terminal-muted">
                <tr>
                  <th className="px-3 py-2 font-medium">Stock</th>
                  <th className="px-3 py-2 font-medium">Buy / sell</th>
                  <th className="px-3 py-2 font-medium">Shares</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2 font-medium">Price</th>
                  <th className="px-3 py-2 font-medium">When</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={String(r.order_id)} className="border-t border-terminal-border/50" title={`Order ${String(r.order_id)}${r.fingerprint ? ` · plan ${String(r.fingerprint)}` : ""}`}>
                    <td className="px-3 py-2 font-medium text-terminal-text">{String(r.symbol)}</td>
                    <td className="px-3 py-2 capitalize">{String(r.side)}</td>
                    <td className="px-3 py-2 tabular-nums">{String(r.qty)}</td>
                    <td className="px-3 py-2">{STATUS_WORDS[String(r.status)] ?? String(r.status)}</td>
                    <td className="px-3 py-2 tabular-nums">{r.filled_avg_price ? `$${String(r.filled_avg_price)}` : "—"}</td>
                    <td className="px-3 py-2 text-terminal-muted">{when(r.submitted_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <p className="text-xs text-terminal-muted">
        Profit and loss only count once a practice position is closed (sold). Nothing here is real
        money, and past practice results don&apos;t guarantee future ones.
      </p>
    </div>
  );
}

function Stat({
  label,
  value,
  sub,
  tip,
  tone,
}: {
  label: string;
  value: string;
  sub?: string;
  tip?: string;
  tone?: "pass" | "block";
}) {
  return (
    <div className="rounded-lg bg-white/[0.03] px-3 py-3">
      <p className="flex items-center text-xs text-terminal-muted">
        {label}
        {tip ? <InfoTip text={tip} label={`About: ${label}`} align="start" /> : null}
      </p>
      <p
        className={`mt-1 text-xl font-semibold tabular-nums ${
          tone === "pass" ? "text-terminal-pass" : tone === "block" ? "text-terminal-block" : "text-terminal-text"
        }`}
      >
        {value}
      </p>
      {sub ? <p className="mt-0.5 text-xs text-terminal-muted">{sub}</p> : null}
    </div>
  );
}
