"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/lib/api/client";
import type {
  BrokerAccountResponse,
  BrokerStatusResponse,
} from "@/lib/api/types";
import {
  connectionTone,
  explainBrokerIndependence,
  formatMoney,
  providerLabel,
} from "@/lib/broker/helpers";
import {
  createLedgerSession,
  ledgerResponseMatchesMode,
} from "@/lib/broker/ledgerSession";

const REEL_NOW = "2026-10-19 10:15";

type MockLedgerMeta = {
  mode?: string;
  label?: string;
  path?: string;
  starting_cash?: number;
  cash?: number;
  buying_power?: number;
  buying_power_model?: string;
  realized_pnl_sum?: number;
  realized_pnl_rows?: number;
  open_position_cost_basis?: number;
  note?: string;
  historical_simulation?: boolean;
};

function orderRoleLabel(o: Record<string, unknown>): string {
  const child = String(o.child_role || "");
  if (child === "stop_loss") return "STOP-LOSS";
  if (child === "take_profit") return "TAKE-PROFIT";
  if (String(o.role) === "parent" || String(o.order_class) === "bracket") return "PARENT";
  if (String(o.role) === "child") return "CHILD";
  return String(o.order_class || "simple").toUpperCase();
}

export function BrokerWorkbench({
  initialSymbol = "TSLA",
  embedded = false,
}: {
  initialSymbol?: string;
  embedded?: boolean;
}) {
  const [symbol, setSymbol] = useState(initialSymbol);
  const [historical, setHistorical] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<BrokerStatusResponse | null>(null);
  const [account, setAccount] = useState<BrokerAccountResponse | null>(null);
  const [ledgerMeta, setLedgerMeta] = useState<MockLedgerMeta | null>(null);
  const [accountError, setAccountError] = useState<string | null>(null);
  const [mockOrders, setMockOrders] = useState<Array<Record<string, unknown>>>([]);
  const [mockPositions, setMockPositions] = useState<Array<Record<string, unknown>>>([]);
  const [mockPreview, setMockPreview] = useState<Record<string, unknown> | null>(null);
  const [ackMock, setAckMock] = useState(false);
  const [confirmSubmit, setConfirmSubmit] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [histTicket, setHistTicket] = useState<Record<string, unknown> | null>(null);
  const [histReply, setHistReply] = useState("");
  const [ackHistSim, setAckHistSim] = useState(false);
  const [confirmHistApprove, setConfirmHistApprove] = useState(false);
  /** True only when displayed ledger fields match the selected mode. */
  const [ledgerAligned, setLedgerAligned] = useState(false);
  const sessionRef = useRef(createLedgerSession());

  useEffect(() => {
    if (initialSymbol) setSymbol(initialSymbol);
  }, [initialSymbol]);

  const clearLedgerDisplay = useCallback(() => {
    setAccount(null);
    setLedgerMeta(null);
    setMockOrders([]);
    setMockPositions([]);
    setMockPreview(null);
    setAccountError(null);
    setLedgerAligned(false);
  }, []);

  const refresh = useCallback(async () => {
    const wantHistorical = historical;
    const { generation, signal } = sessionRef.current.begin(
      wantHistorical ? "historical" : "live",
    );
    // Clear immediately so labels never sit over the wrong ledger.
    clearLedgerDisplay();
    setBusy("refresh");
    setError(null);

    try {
      const st = await api.brokerStatus({ signal });
      if (!sessionRef.current.isCurrent(generation) || signal.aborted) return;
      if (!st.ok) {
        if (st.error.code === "aborted") return;
        setError(st.error.message);
        return;
      }
      setStatus(st.data);

      // Phase 5.3.1 / 5.5: balances, orders, positions from the same selected ledger.
      const acct = await api.mockBrokerAccount(
        { historical_simulation: wantHistorical },
        { signal },
      );
      if (!sessionRef.current.isCurrent(generation) || signal.aborted) return;

      if (!acct.ok) {
        if (acct.error.code === "aborted") return;
        setAccount(null);
        setLedgerMeta(null);
        setAccountError(acct.error.message);
        setMockOrders([]);
        setMockPositions([]);
        setLedgerAligned(false);
        return;
      }

      const ledger = (acct.data.ledger || null) as MockLedgerMeta | null;
      const matchMeta = {
        historical_simulation:
          acct.data.historical_simulation === true || ledger?.mode === "historical_simulation",
        mode: ledger?.mode,
        path: ledger?.path,
        label: String(acct.data.label || ledger?.label || ""),
        account_id: acct.data.account?.account_id,
      };
      if (!ledgerResponseMatchesMode(wantHistorical, matchMeta)) {
        setAccount(null);
        setLedgerMeta(null);
        setMockOrders([]);
        setMockPositions([]);
        setAccountError(
          "Ledger response did not match the selected mode — refresh rejected to avoid mixing ledgers.",
        );
        setLedgerAligned(false);
        return;
      }

      setAccount({
        status: acct.data.status,
        paper: acct.data.paper,
        account: acct.data.account,
        as_of: acct.data.as_of,
        source: acct.data.source,
        note: acct.data.note,
      });
      setLedgerMeta({
        ...(ledger || {}),
        historical_simulation: matchMeta.historical_simulation,
      });

      const ord = await api.mockBrokerOrders(
        {
          status: "all",
          symbol: symbol || undefined,
          historical_simulation: wantHistorical,
        },
        { signal },
      );
      if (!sessionRef.current.isCurrent(generation)) return;
      // Same generation + same historical flag as the validated account request.
      setMockOrders(ord.ok ? ord.data.orders || [] : []);

      const pos = await api.mockBrokerPositions(
        {
          symbol: symbol || undefined,
          historical_simulation: wantHistorical,
        },
        { signal },
      );
      if (!sessionRef.current.isCurrent(generation)) return;
      setMockPositions(pos.ok ? pos.data.positions || [] : []);

      if (sessionRef.current.isCurrent(generation)) {
        setLedgerAligned(true);
      }
    } catch (err) {
      if (signal.aborted || !sessionRef.current.isCurrent(generation)) return;
      setError(err instanceof Error ? err.message : "Broker refresh failed");
      setLedgerAligned(false);
    } finally {
      if (sessionRef.current.isCurrent(generation)) {
        setBusy(null);
      }
    }
  }, [symbol, historical, clearLedgerDisplay]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const prepareHistorical = async () => {
    setBusy("hist-prepare");
    setError(null);
    setNote(null);
    const prep = await api.ticketsHistoricalPrepare({
      symbol: symbol.trim().toUpperCase() || "TSLA",
    });
    if (!prep.ok) {
      setError(prep.error.message);
      setBusy(null);
      return;
    }
    const show = await api.ticketsHistoricalShow({
      symbol: symbol.trim().toUpperCase() || "TSLA",
      index: 1,
      now: REEL_NOW,
    });
    if (!show.ok) {
      setError(show.error.message);
      setBusy(null);
      return;
    }
    setHistTicket(show.data);
    setNote(
      "Historical fixture prepared under trader/state/historical_simulation/. Production ledgers untouched.",
    );
    setBusy(null);
  };

  const approveHistorical = async () => {
    setBusy("hist-approve");
    setError(null);
    const body = await api.ticketsHistoricalApprove({
      index: 1,
      reply: histReply,
      confirm: confirmHistApprove,
      acknowledge_historical_simulation: ackHistSim,
      symbol: symbol.trim().toUpperCase() || "TSLA",
      now: REEL_NOW,
    });
    if (!body.ok) {
      setError(body.error.message);
      setBusy(null);
      return;
    }
    setNote(
      "Historical approval recorded in isolated broker.json — authorizes HISTORICAL SIMULATED mock submit only.",
    );
    setHistReply("");
    setAckHistSim(false);
    setConfirmHistApprove(false);
    const show = await api.ticketsHistoricalShow({
      symbol: symbol.trim().toUpperCase() || "TSLA",
      index: 1,
      now: REEL_NOW,
    });
    if (show.ok) setHistTicket(show.data);
    setBusy(null);
  };

  const runMockPreview = async () => {
    setBusy("preview");
    setError(null);
    setNote(null);
    setAckMock(false);
    setConfirmSubmit(false);
    const body = await api.mockBrokerPreview({
      symbol: symbol.trim().toUpperCase() || undefined,
      index: 1,
      historical_simulation: historical,
      now: historical ? REEL_NOW : undefined,
      execution_mode: "fill_parent",
    });
    if (!body.ok) {
      setError(body.error.message);
      setBusy(null);
      return;
    }
    setMockPreview(body.data);
    setBusy(null);
  };

  const runMockSubmit = async () => {
    const token = String(mockPreview?.confirmation_token || "");
    if (!token) {
      setError("Run mock preview first (eligible token required).");
      return;
    }
    setBusy("submit");
    setError(null);
    const body = await api.mockBrokerSubmit({
      confirmation_token: token,
      confirm: confirmSubmit,
      acknowledge_mock_execution: ackMock,
      historical_simulation: historical,
    });
    if (!body.ok) {
      setError(body.error.message);
      setBusy(null);
      return;
    }
    setNote(
      `${String(body.data.label || "SIMULATED")} submit recorded. Parent status: ${String(
        (body.data.result as { order?: { status?: string } } | undefined)?.order?.status || "?",
      )}`,
    );
    setMockPreview(null);
    setAckMock(false);
    setConfirmSubmit(false);
    setBusy(null);
    await refresh();
  };

  const cancelOrder = async (id: string) => {
    setBusy("cancel");
    const body = await api.mockBrokerCancel(id, {
      confirm: true,
      historical_simulation: historical,
    });
    if (!body.ok) setError(body.error.message);
    setBusy(null);
    await refresh();
  };

  const b = status?.broker;
  const proposed = mockPreview?.proposed as Record<string, unknown> | undefined;
  const blocked = (mockPreview?.blocked_reasons as string[] | undefined) || [];

  return (
    <div className="space-y-4">
      {!embedded ? (
        <PageHeader
          title="Paper Broker"
          subtitle="SIMULATED mock execution (Phase 5.3–5.4). Historical and live ledgers stay separate. Real broker submit stays disabled."
        />
      ) : null}

      <p className="text-xs text-terminal-muted">{explainBrokerIndependence()}</p>

      <div className="flex flex-wrap gap-3 items-end">
        <label className="block">
          <span className="font-mono text-[10px] uppercase text-terminal-muted">Symbol</span>
          <input
            className="mt-1 block w-28 rounded border border-terminal-border bg-terminal-bg px-2 py-1.5 font-mono text-sm"
            value={symbol}
            onChange={(e) => setSymbol(e.target.value.toUpperCase())}
            disabled={Boolean(busy)}
          />
        </label>
        <label className="flex items-center gap-2 text-xs text-terminal-wait pb-1">
          <input
            type="checkbox"
            checked={historical}
            onChange={(e) => {
              // Abort in-flight fetches and blank the panel before the new mode label paints.
              sessionRef.current.begin(e.target.checked ? "historical" : "live");
              clearLedgerDisplay();
              setHistorical(e.target.checked);
              setHistTicket(null);
              setHistReply("");
              setAckHistSim(false);
              setConfirmHistApprove(false);
              setBusy("refresh");
            }}
            disabled={Boolean(busy) && busy !== "refresh"}
          />
          HISTORICAL SIMULATION ({REEL_NOW})
        </label>
        <button
          type="button"
          className="rounded border border-terminal-border px-3 py-1.5 text-xs disabled:opacity-40"
          disabled={Boolean(busy)}
          onClick={() => void refresh()}
        >
          {busy === "refresh" ? "Refreshing…" : "Refresh"}
        </button>
        <button
          type="button"
          className="rounded border border-terminal-pass/50 bg-terminal-pass/10 px-3 py-1.5 text-xs text-terminal-pass disabled:opacity-40"
          disabled={Boolean(busy)}
          onClick={() => void runMockPreview()}
        >
          {busy === "preview" ? "Previewing…" : "1 · Mock preview"}
        </button>
      </div>

      {historical ? (
        <section className="space-y-3 rounded border border-terminal-wait/50 bg-terminal-wait/10 px-3 py-3">
          <p className="text-xs text-terminal-wait">
            HISTORICAL SIMULATION uses isolated ledgers under{" "}
            <span className="font-mono">trader/state/historical_simulation/</span> (orders, risk,
            broker approvals) plus an isolated mock journal. Production{" "}
            <span className="font-mono">trader/orders.json</span>, risk, broker, and live mock
            ledger stay unchanged. Approvals here never authorize current-day mock submit.
          </p>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="rounded border border-terminal-border px-3 py-1.5 text-xs disabled:opacity-40"
              disabled={Boolean(busy)}
              onClick={() => void prepareHistorical()}
            >
              {busy === "hist-prepare" ? "Preparing…" : "0 · Prepare historical fixture"}
            </button>
          </div>
          {histTicket ? (
            <p className="font-mono text-[11px] text-terminal-muted">
              status={String((histTicket as { status?: string }).status || "—")} · ready_count=
              {String(
                (
                  (histTicket.tickets as { ready_count?: number } | undefined) || {}
                ).ready_count ?? "—",
              )}
            </p>
          ) : null}
          <div className="flex flex-wrap gap-3 items-end">
            <label className="block">
              <span className="font-mono text-[10px] uppercase text-terminal-muted">
                Typed reply (must start with yes)
              </span>
              <input
                className="mt-1 block w-40 rounded border border-terminal-border bg-terminal-bg px-2 py-1.5 font-mono text-sm"
                value={histReply}
                onChange={(e) => setHistReply(e.target.value)}
                placeholder="yes"
                disabled={Boolean(busy)}
              />
            </label>
            <label className="flex items-center gap-2 text-xs text-terminal-muted pb-1">
              <input
                type="checkbox"
                checked={confirmHistApprove}
                onChange={(e) => setConfirmHistApprove(e.target.checked)}
                disabled={Boolean(busy)}
              />
              Confirm approve
            </label>
            <label className="flex items-center gap-2 text-xs text-terminal-wait pb-1">
              <input
                type="checkbox"
                checked={ackHistSim}
                onChange={(e) => setAckHistSim(e.target.checked)}
                disabled={Boolean(busy)}
              />
              Acknowledge HISTORICAL SIMULATION fixture (isolated ledger only)
            </label>
            <button
              type="button"
              className="rounded border border-terminal-pass/50 bg-terminal-pass/10 px-3 py-1.5 text-xs text-terminal-pass disabled:opacity-40"
              disabled={
                Boolean(busy) || !histReply.trim() || !confirmHistApprove || !ackHistSim
              }
              onClick={() => void approveHistorical()}
            >
              {busy === "hist-approve" ? "Recording…" : "0b · Approve historical ticket"}
            </button>
          </div>
        </section>
      ) : null}

      {error ? <ErrorDisplay error={error} /> : null}
      {note ? <p className="text-xs text-terminal-pass">{note}</p> : null}

      <section className="space-y-2 rounded border border-terminal-border/80 p-3">
        <div className="flex flex-wrap gap-2 items-center">
          <StatusBadge tone={connectionTone(b?.connection)}>
            {providerLabel(b?.provider)} · {b?.connection || "—"}
          </StatusBadge>
          <span className="font-mono text-[10px] text-terminal-muted">
            {historical ? "HISTORICAL SIMULATION" : "SIMULATED"} · as_of={b?.as_of || "—"}
          </span>
        </div>
        <p className="text-xs text-terminal-muted">{b?.message}</p>
      </section>

      <section className="grid gap-3 md:grid-cols-2">
        <div className="rounded border border-terminal-border/80 p-3 space-y-1">
          <h3 className="font-mono text-[11px] uppercase tracking-wider text-terminal-muted">
            {historical ? "HISTORICAL SIMULATION account" : "SIMULATED account"}
          </h3>
          {accountError ? (
            <p className="text-xs text-terminal-wait">{accountError}</p>
          ) : !ledgerAligned || busy === "refresh" ? (
            <p className="text-xs text-terminal-muted">
              Loading {historical ? "historical" : "live mock"} ledger…
            </p>
          ) : account?.account ? (
            <>
              <p className="font-mono text-sm">
                cash {formatMoney(account.account.cash)} · BP{" "}
                {formatMoney(account.account.buying_power)}
              </p>
              <p className="font-mono text-[10px] text-terminal-muted">
                portfolio {formatMoney(account.account.portfolio_value)} (cash + cost basis, not
                MTM) · id={account.account.account_id}
              </p>
              <p className="font-mono text-[10px] text-terminal-muted">
                ledger={ledgerMeta?.path || "—"} · mode={ledgerMeta?.mode || "—"} · as_of=
                {account.as_of || "—"} · source={account.source || "—"}
              </p>
              <p className="font-mono text-[10px] text-terminal-muted">
                starting={formatMoney(ledgerMeta?.starting_cash ?? null)} · simulated realized
                P&amp;L {formatMoney(ledgerMeta?.realized_pnl_sum ?? 0)} ·{" "}
                {ledgerMeta?.buying_power_model || "cash=BP"}
              </p>
            </>
          ) : (
            <EmptyState title="No account" detail="Mock ledger unavailable." />
          )}
        </div>
        <div className="rounded border border-terminal-border/80 p-3 space-y-2">
          <h3 className="font-mono text-[11px] uppercase tracking-wider text-terminal-muted">
            Real broker Submit
          </h3>
          <button
            type="button"
            disabled
            className="rounded border border-terminal-border px-3 py-1.5 text-xs opacity-40 cursor-not-allowed"
          >
            Submit to real/paper broker (disabled)
          </button>
          <p className="text-[11px] text-terminal-muted">
            `/api/broker/submit` remains 403. Account balances above come from{" "}
            <span className="font-mono">/api/broker/mock/account</span> for the selected ledger —
            not the generic factory adapter.
          </p>
        </div>
      </section>

      {mockPreview ? (
        <section className="rounded border border-terminal-border/80 p-3 space-y-2">
          <div className="flex flex-wrap gap-2 items-center">
            <StatusBadge tone={mockPreview.eligible ? "pass" : "wait"}>
              {mockPreview.eligible ? "Eligible for SIMULATED submit" : "Not eligible"}
            </StatusBadge>
            <span className="font-mono text-[10px] text-terminal-muted">
              {String(mockPreview.label)} · token=
              {mockPreview.confirmation_token ? "issued" : "none"}
            </span>
          </div>
          {proposed ? (
            <p className="font-mono text-[11px]">
              {String(proposed.side)} {String(proposed.qty)} {String(proposed.symbol)} · entry=
              {String(proposed.entry)} stop={String(proposed.stop)} tgt={String(proposed.target)} ·
              risk={String(proposed.max_loss)} · fp={String(proposed.fingerprint)}
            </p>
          ) : null}
          {blocked.length ? (
            <ul className="list-disc pl-4 text-xs text-terminal-wait">
              {blocked.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          ) : null}
          <label className="flex items-center gap-2 text-xs text-terminal-muted">
            <input
              type="checkbox"
              checked={confirmSubmit}
              onChange={(e) => setConfirmSubmit(e.target.checked)}
              disabled={!mockPreview.eligible || Boolean(busy)}
            />
            Confirm this exact previewed SIMULATED order
          </label>
          <label className="flex items-center gap-2 text-xs text-terminal-wait">
            <input
              type="checkbox"
              checked={ackMock}
              onChange={(e) => setAckMock(e.target.checked)}
              disabled={!mockPreview.eligible || Boolean(busy)}
            />
            Acknowledge SIMULATED mock execution (not a real brokerage order)
          </label>
          <button
            type="button"
            className="rounded border border-terminal-pass/60 bg-terminal-pass/10 px-3 py-1.5 text-xs text-terminal-pass disabled:opacity-40"
            disabled={
              Boolean(busy) || !mockPreview.eligible || !confirmSubmit || !ackMock
            }
            onClick={() => void runMockSubmit()}
          >
            {busy === "submit" ? "Submitting…" : "2 · Confirm SIMULATED submit"}
          </button>
        </section>
      ) : null}

      <section className="grid gap-3 md:grid-cols-2">
        <div className="rounded border border-terminal-border/80 p-3">
          <h3 className="font-mono text-[11px] uppercase text-terminal-muted mb-2">
            {historical ? "HISTORICAL" : "SIMULATED"} orders (
            {ledgerAligned ? mockOrders.length : "…"})
          </h3>
          {!ledgerAligned || busy === "refresh" ? (
            <p className="text-xs text-terminal-muted">Loading orders for selected ledger…</p>
          ) : mockOrders.length === 0 ? (
            <p className="text-xs text-terminal-muted">None on this ledger.</p>
          ) : (
            <ul className="space-y-2 font-mono text-[11px]">
              {mockOrders.slice(0, 16).map((o) => (
                <li key={String(o.id)} className="space-y-0.5">
                  <div className="flex flex-wrap gap-2 items-center justify-between">
                    <span>
                      [{orderRoleLabel(o)}] {String(o.symbol)} {String(o.side).toUpperCase()} qty=
                      {String(o.qty)} filled={String(o.filled_qty ?? "0")} rem=
                      {String(o.remaining_qty ?? "—")} · {String(o.status)}
                    </span>
                    {["accepted", "partially_filled", "new"].includes(String(o.status)) ? (
                      <button
                        type="button"
                        className="text-[10px] text-terminal-wait underline disabled:opacity-40"
                        disabled={Boolean(busy)}
                        onClick={() => void cancelOrder(String(o.id))}
                      >
                        Cancel
                      </button>
                    ) : null}
                  </div>
                  <p className="text-[10px] text-terminal-muted">
                    id={String(o.id)}
                    {o.parent_id ? ` · parent=${String(o.parent_id)}` : ""}
                    {o.oco_group ? ` · oco=${String(o.oco_group)}` : ""}
                    {o.stop_price ? ` · stop=${String(o.stop_price)}` : ""}
                    {o.limit_price ? ` · limit=${String(o.limit_price)}` : ""}
                    {o.filled_avg_price ? ` · avg=${String(o.filled_avg_price)}` : ""}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="rounded border border-terminal-border/80 p-3">
          <h3 className="font-mono text-[11px] uppercase text-terminal-muted mb-2">
            {historical ? "HISTORICAL" : "SIMULATED"} positions (
            {ledgerAligned ? mockPositions.length : "…"})
          </h3>
          {!ledgerAligned || busy === "refresh" ? (
            <p className="text-xs text-terminal-muted">Loading positions for selected ledger…</p>
          ) : mockPositions.length === 0 ? (
            <p className="text-xs text-terminal-muted">Flat.</p>
          ) : (
            <ul className="space-y-1 font-mono text-[11px]">
              {mockPositions.map((p) => (
                <li key={String(p.symbol)}>
                  {String(p.symbol)} qty={String(p.qty)} avg={String(p.avg_entry_price)} · cost
                  basis only (no invented mark / unrealized P&amp;L)
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>

      {!embedded ? (
        <BeginnerGuide>
          <p>
            For HISTORICAL SIMULATION: prepare the fixture, type yes + acknowledge isolated ledger,
            then mock preview. That approval never qualifies normal current-day mock submit.
          </p>
          <p>
            Step 1 preview issues a short-lived confirmation token bound to fingerprint/qty/side.
            Step 2 requires explicit confirm + SIMULATED acknowledgement. Ticket yes alone never
            submits. Bracket children arm after parent fill. Journal is at /journal.
          </p>
        </BeginnerGuide>
      ) : null}
    </div>
  );
}
