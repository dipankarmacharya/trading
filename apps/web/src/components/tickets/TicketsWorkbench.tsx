"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { SymbolPicker } from "@/components/ui/SymbolPicker";
import { api } from "@/lib/api/client";
import type { TicketItem, TicketsShowResponse } from "@/lib/api/types";
import {
  approveEffectsSummary,
  explainTicketIndependence,
  flattenEffectsSummary,
  formatMoney,
  formatShares,
  lifecycleLabel,
} from "@/lib/tickets/helpers";

const REEL_NOW = "2026-10-19 10:15";

export function TicketsWorkbench({
  initialSymbol = "",
  embedded = false,
  requireRiskPass = false,
}: {
  initialSymbol?: string;
  embedded?: boolean;
  /** When true (analyze stage), hide approve until a ticket is READY. */
  requireRiskPass?: boolean;
}) {
  const [symbolInput, setSymbolInput] = useState(initialSymbol);
  /** Default off so /tickets never looks live-READY from a pinned reel clock. */
  const [offlineDemo, setOfflineDemo] = useState(false);
  const [ackHistorical, setAckHistorical] = useState(false);
  const [reply, setReply] = useState("");
  const [confirmApprove, setConfirmApprove] = useState(false);
  const [confirmDecline, setConfirmDecline] = useState(false);
  const [confirmFlatten, setConfirmFlatten] = useState(false);
  const [confirmReplace, setConfirmReplace] = useState(false);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [bound, setBound] = useState<TicketsShowResponse | null>(null);
  const [actionNote, setActionNote] = useState<string | null>(null);
  const [logText, setLogText] = useState<string | null>(null);

  useEffect(() => {
    if (initialSymbol) setSymbolInput(initialSymbol);
  }, [initialSymbol]);

  const symbol = symbolInput.trim().toUpperCase();
  const now = offlineDemo ? REEL_NOW : undefined;

  const load = useCallback(async () => {
    setBusy("load");
    setError(null);
    const res = await api.ticketsPreview({
      symbol: symbol || undefined,
      now,
      persist: true,
    });
    setBusy(null);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setBound(res.data);
    const first = res.data.tickets.tickets[0];
    setSelectedIndex(first?.index ?? null);
  }, [symbol, now]);

  useEffect(() => {
    if (embedded && symbol) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load when symbol binds in analyze
  }, [embedded, symbol]);

  const tickets: TicketItem[] = bound?.tickets?.tickets || [];
  const selected = tickets.find((t) => t.index === selectedIndex) || tickets[0] || null;

  const approve = async () => {
    if (!selected) return;
    if (!confirmApprove) {
      setError("Check the confirmation box — risk PASS alone is not authorization.");
      return;
    }
    setBusy("approve");
    setError(null);
    const res = await api.ticketsApprove({
      index: selected.index,
      reply,
      confirm: true,
      acknowledge_historical_fixture: selected.historical_fixture ? ackHistorical : false,
      symbol: selected.symbol || symbol || undefined,
      now,
    });
    setBusy(null);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setActionNote(res.data.what || "Yes recorded (ledger only).");
    setConfirmApprove(false);
    setReply("");
    await load();
  };

  const decline = async () => {
    if (!selected) return;
    if (!confirmDecline) {
      setError("Confirm decline before recording.");
      return;
    }
    setBusy("decline");
    setError(null);
    const res = await api.ticketsDecline({
      index: selected.index,
      confirm: true,
      reply: reply || "no",
      symbol: selected.symbol || undefined,
      now,
    });
    setBusy(null);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setActionNote(res.data.what || "Declined.");
    setConfirmDecline(false);
    await load();
  };

  const flatten = async () => {
    const sym = selected?.symbol || symbol;
    if (!sym) {
      setError("Symbol required for flatten.");
      return;
    }
    if (!confirmFlatten || !confirmReplace) {
      setError("Flatten replaces orders.json — confirm both checkboxes.");
      return;
    }
    setBusy("flatten");
    setError(null);
    const res = await api.ticketsFlatten({
      symbol: sym,
      qty: selected?.qty ?? undefined,
      confirm: true,
      confirm_replace_orders: true,
      now,
    });
    setBusy(null);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setActionNote(
      `${res.data.what || "Flatten wrote sell proposal."} Backup: ${String(res.data.effects?.backup || "n/a")}`,
    );
    setConfirmFlatten(false);
    setConfirmReplace(false);
    await load();
  };

  const loadLog = async () => {
    setBusy("log");
    const res = await api.ticketsLog({ now, all: true });
    setBusy(null);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setLogText(res.data.log?.text || "(empty engine log)");
  };

  const chrome = !embedded;
  const canApprove = Boolean(selected?.ready) && (!requireRiskPass || selected?.ready);

  return (
    <div className={embedded ? "space-y-3" : "space-y-5"}>
      {chrome ? (
        <PageHeader
          title="Practice Trades"
          subtitle="Step 3 · Review a planned trade and say yes or no. Approved trades are practiced with pretend money — nothing real is ever bought or sold."
          badges={
            <>
              <StatusBadge tone="pass">Phase 5.5</StatusBadge>
              <StatusBadge tone="muted">No real broker submit</StatusBadge>
            </>
          }
        />
      ) : null}

      {chrome ? (
        <BeginnerGuide title="How practice trades work">
          <ol className="list-decimal space-y-1 pl-5">
            <li>
              <strong>Plan a trade</strong> first (step 2) — that creates the trade to review here.
            </li>
            <li>
              Press <strong>Preview tickets</strong> to see it. A <em>ticket</em> is the trade
              written down, waiting for your decision.
            </li>
            <li>
              Type <strong>yes</strong> to approve or <strong>no</strong> to decline. Approving
              only records your decision.
            </li>
            <li>
              To practice the trade with pretend money, open <strong>Paper Account</strong> (in
              Advanced tools). Nothing is ever sent to a real broker.
            </li>
          </ol>
          <p>
            “Within your limits” means the trade fits your risk rules — it does <strong>not</strong>{" "}
            mean it&apos;s a good trade.
          </p>
        </BeginnerGuide>
      ) : (
        <div className="rounded border border-terminal-border/80 bg-[#0a0d11]/50 px-3 py-2 text-xs text-terminal-muted">
          <strong className="text-terminal-text">Independent of auto-trade.</strong>{" "}
          {explainTicketIndependence()}{" "}
          <Link href="/tickets" className="text-terminal-pass underline-offset-2 hover:underline">
            Full Tickets desk
          </Link>
        </div>
      )}

      <section className="space-y-3 rounded-xl border border-terminal-border bg-terminal-panel/60 p-4 sm:p-5">
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1.5 text-xs font-medium text-terminal-muted">
            Stock
            <SymbolPicker
              className="w-40"
              value={symbolInput}
              onChange={setSymbolInput}
              allowEmpty
              emptyLabel="All stocks"
              disabled={Boolean(busy) || (embedded && Boolean(initialSymbol))}
            />
          </label>
          <label className="flex items-center gap-2 pb-2 text-sm text-terminal-muted">
            <input
              type="checkbox"
              checked={offlineDemo}
              onChange={(e) => setOfflineDemo(e.target.checked)}
              disabled={Boolean(busy)}
            />
            <span>
              Use classroom data <span className="text-terminal-muted/70">({REEL_NOW})</span>
            </span>
          </label>
          <button
            type="button"
            className="btn-primary"
            disabled={Boolean(busy)}
            onClick={() => void load()}
          >
            {busy === "load" ? "Loading…" : "Preview tickets"}
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={Boolean(busy)}
            onClick={() => void loadLog()}
            title="Show the raw log of ticket decisions"
          >
            Decision log
          </button>
        </div>
        <p className="text-xs text-terminal-muted">
          Trades appear here after you plan them in step 2 (Plan a Trade).
        </p>
      </section>

      {error ? <ErrorDisplay title="Ticket action failed" error={error} /> : null}
      {actionNote ? <p className="text-xs text-terminal-pass">{actionNote}</p> : null}

      {!bound && !error ? (
        <EmptyState
          title="No planned trades to review yet"
          detail="First plan a trade for a stock (entry, stop-loss, target and size). Then come back and press Preview tickets to review it here."
          action={{ href: "/analyze", label: "Plan a trade first" }}
        />
      ) : null}

      {bound ? (
        <section className="space-y-3">
          <div className="flex flex-wrap gap-2 items-center">
            <StatusBadge
              tone={
                (bound.tickets.live_ready_count || 0) > 0
                  ? "pass"
                  : (bound.tickets.historical_fixture_count || 0) > 0
                    ? "wait"
                    : "wait"
              }
            >
              {bound.status || "unknown"}
            </StatusBadge>
            <span className="font-mono text-[10px] text-terminal-muted">
              engine_ready={bound.tickets.ready_count}/{bound.tickets.ticket_count} · live=
              {bound.tickets.live_ready_count ?? 0} · historical=
              {bound.tickets.historical_fixture_count ?? 0} · broker_http=
              {String(bound.broker_http)}
            </span>
          </div>
          {bound.tickets.clock ? (
            <p className="text-[11px] text-terminal-muted font-mono">
              clock: pinned={String(bound.tickets.clock.clock_pinned)} · eval_today=
              {bound.tickets.clock.evaluation_today || "—"} · real_NY=
              {bound.tickets.clock.real_today_ny || "—"} · risk_date=
              {bound.tickets.clock.risk_date || "—"} · risk_now=
              {bound.tickets.clock.risk_now_new_york || "—"}
            </p>
          ) : null}
          {(bound.tickets.historical_fixture_count || 0) > 0 ? (
            <p className="rounded border border-terminal-wait/50 bg-terminal-wait/10 px-3 py-2 text-xs text-terminal-wait">
              HISTORICAL FIXTURE READY only — risk PASS is for the pinned/fixture day, not real NY
              today. Uncheck the pin and re-run risk for today before treating this as a live paper
              ticket.
            </p>
          ) : null}

          {bound.tickets.empty ? (
            <EmptyState title="No trades in this plan" detail="The plan didn't produce any trades to review. Try planning a trade again." />
          ) : (
            <div className="overflow-x-auto rounded border border-terminal-border">
              <table className="min-w-full text-left text-xs">
                <thead className="bg-[#0a0d11] font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                  <tr>
                    <th className="px-2 py-2">#</th>
                    <th className="px-2 py-2">Symbol</th>
                    <th className="px-2 py-2">Qty</th>
                    <th className="px-2 py-2">Entry</th>
                    <th className="px-2 py-2">Stop</th>
                    <th className="px-2 py-2">Target</th>
                    <th className="px-2 py-2">Risk</th>
                    <th className="px-2 py-2">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {tickets.map((t) => (
                    <tr
                      key={t.index}
                      className={`border-t border-terminal-border/60 cursor-pointer ${
                        selected?.index === t.index ? "bg-terminal-pass/5" : ""
                      }`}
                      onClick={() => setSelectedIndex(t.index)}
                    >
                      <td className="px-2 py-1.5 font-mono">{t.index}</td>
                      <td className="px-2 py-1.5 font-mono text-terminal-text">{t.symbol || "—"}</td>
                      <td className="px-2 py-1.5 font-mono">{formatShares(t.qty)}</td>
                      <td className="px-2 py-1.5 font-mono">{formatMoney(t.entry)}</td>
                      <td className="px-2 py-1.5 font-mono">{formatMoney(t.stop as number)}</td>
                      <td className="px-2 py-1.5 font-mono">{formatMoney(t.target as number)}</td>
                      <td className="px-2 py-1.5 font-mono">{formatMoney(t.max_loss as number)}</td>
                      <td className="px-2 py-1.5">
                        {lifecycleLabel(t.lifecycle, t.ready, {
                          historical_fixture: t.historical_fixture,
                          live_ready: t.live_ready,
                          status_display: t.status_display,
                        })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {selected ? (
            <div className="rounded border border-terminal-border px-3 py-3 space-y-3">
              <h3 className="text-sm font-semibold text-terminal-text">
                Ticket {selected.index} · {selected.symbol || "—"}
              </h3>
              <p className="text-xs text-terminal-muted leading-relaxed">{selected.plain}</p>
              <p className="text-[11px] text-terminal-wait">
                {selected.status_display || selected.status}
              </p>
              <p className="font-mono text-[10px] text-terminal-muted">
                fingerprint={selected.fingerprint || "—"} · match_risk=
                {String(selected.fingerprint_match_risk)} · live_ready=
                {String(selected.live_ready)} · historical={String(selected.historical_fixture)}
              </p>
              <dl className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                <div>
                  <dt className="text-terminal-muted">Notional</dt>
                  <dd className="font-mono">{formatMoney(selected.notional_usd)}</dd>
                </div>
                <div>
                  <dt className="text-terminal-muted">Setup</dt>
                  <dd className="font-mono">{selected.setup || "—"}</dd>
                </div>
                <div>
                  <dt className="text-terminal-muted">Fingerprint</dt>
                  <dd className="font-mono text-[10px]">{selected.fingerprint || "—"}</dd>
                </div>
                <div>
                  <dt className="text-terminal-muted">Flat by</dt>
                  <dd className="font-mono">{selected.flat_by || "—"}</dd>
                </div>
              </dl>
              {selected.tool_input ? (
                <pre className="overflow-x-auto rounded bg-[#0a0d11] p-2 font-mono text-[10px] text-terminal-muted">
                  {JSON.stringify(selected.tool_input, null, 2)}
                </pre>
              ) : null}

              <div className="space-y-2 border-t border-terminal-border/60 pt-3">
                <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                  Explicit confirmation
                </p>
                <ul className="list-disc pl-5 text-[11px] text-terminal-muted space-y-0.5">
                  {approveEffectsSummary().map((x) => (
                    <li key={x}>{x}</li>
                  ))}
                </ul>
                <label className="flex flex-col gap-1 text-xs text-terminal-muted">
                  Typed reply (word for word — engine rejects “sure” / “yes to all”)
                  <input
                    className="field font-mono"
                    value={reply}
                    onChange={(e) => setReply(e.target.value)}
                    placeholder='e.g. yes'
                    disabled={Boolean(busy)}
                  />
                </label>
                <label className="flex items-center gap-2 text-xs text-terminal-muted">
                  <input
                    type="checkbox"
                    checked={confirmApprove}
                    onChange={(e) => setConfirmApprove(e.target.checked)}
                    disabled={Boolean(busy) || !canApprove}
                  />
                  I confirm recording this yes in broker.json (no broker HTTP)
                </label>
                {selected.historical_fixture ? (
                  <label className="flex items-center gap-2 text-xs text-terminal-wait">
                    <input
                      type="checkbox"
                      checked={ackHistorical}
                      onChange={(e) => setAckHistorical(e.target.checked)}
                      disabled={Boolean(busy)}
                    />
                    Acknowledge HISTORICAL FIXTURE READY (offline demo ledger only — not live today)
                  </label>
                ) : null}
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className="rounded border border-terminal-pass/60 bg-terminal-pass/10 px-3 py-1.5 text-xs text-terminal-pass disabled:opacity-40"
                    disabled={
                      Boolean(busy) ||
                      !canApprove ||
                      !reply.trim() ||
                      (Boolean(selected.historical_fixture) && !ackHistorical)
                    }
                    onClick={() => void approve()}
                  >
                    {busy === "approve" ? "Recording…" : "Record yes"}
                  </button>
                  <label className="flex items-center gap-2 text-xs text-terminal-muted">
                    <input
                      type="checkbox"
                      checked={confirmDecline}
                      onChange={(e) => setConfirmDecline(e.target.checked)}
                      disabled={Boolean(busy)}
                    />
                    Confirm decline
                  </label>
                  <button
                    type="button"
                    className="rounded border border-terminal-border px-3 py-1.5 text-xs text-terminal-text disabled:opacity-40"
                    disabled={Boolean(busy) || !confirmDecline}
                    onClick={() => void decline()}
                  >
                    Decline
                  </button>
                </div>
                {!selected.ready ? (
                  <p className="text-[11px] text-terminal-wait">
                    Not READY — fix risk / fingerprint match before approve. Decline still allowed.
                  </p>
                ) : null}
              </div>

              <div className="space-y-2 border-t border-terminal-border/60 pt-3">
                <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                  Flatten (destructive to orders.json)
                </p>
                <ul className="list-disc pl-5 text-[11px] text-terminal-muted space-y-0.5">
                  {flattenEffectsSummary().map((x) => (
                    <li key={x}>{x}</li>
                  ))}
                </ul>
                <label className="flex items-center gap-2 text-xs text-terminal-muted">
                  <input
                    type="checkbox"
                    checked={confirmFlatten}
                    onChange={(e) => setConfirmFlatten(e.target.checked)}
                    disabled={Boolean(busy)}
                  />
                  I understand flatten rewrites proposals
                </label>
                <label className="flex items-center gap-2 text-xs text-terminal-muted">
                  <input
                    type="checkbox"
                    checked={confirmReplace}
                    onChange={(e) => setConfirmReplace(e.target.checked)}
                    disabled={Boolean(busy)}
                  />
                  confirm_replace_orders
                </label>
                <button
                  type="button"
                  className="rounded border border-terminal-block/50 px-3 py-1.5 text-xs text-terminal-block disabled:opacity-40"
                  disabled={Boolean(busy) || !confirmFlatten || !confirmReplace}
                  onClick={() => void flatten()}
                >
                  {busy === "flatten" ? "Flattening…" : "Write flatten sell proposal"}
                </button>
              </div>
            </div>
          ) : null}

          {logText ? (
            <pre className="max-h-48 overflow-auto rounded border border-terminal-border bg-[#0a0d11] p-2 font-mono text-[10px] text-terminal-muted whitespace-pre-wrap">
              {logText}
            </pre>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
