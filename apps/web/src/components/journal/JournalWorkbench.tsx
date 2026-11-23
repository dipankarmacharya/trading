"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/lib/api/client";
import { createLedgerSession } from "@/lib/broker/ledgerSession";

const JOURNAL_MODE_KEY = "traderos.journal.historical";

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

  return (
    <div className="space-y-4">
      <PageHeader
        title="My Results"
        subtitle="Every practice trade you've completed, and whether it made or lost (pretend) money."
      />
      <div className="flex flex-wrap gap-3 items-center">
        <label className="flex items-center gap-2 text-xs text-terminal-wait">
          <input
            type="checkbox"
            checked={historical}
            onChange={(e) => onToggleHistorical(e.target.checked)}
            disabled={!modeReady}
          />
          Show HISTORICAL SIMULATION ledger
        </label>
        <button
          type="button"
          className="rounded border border-terminal-border px-3 py-1.5 text-xs"
          disabled={!modeReady || busy}
          onClick={() => void load()}
        >
          {busy ? "Loading…" : "Refresh"}
        </button>
        <StatusBadge tone="wait">{label}</StatusBadge>
        {pathHint ? (
          <span className="font-mono text-[10px] text-terminal-muted">source={pathHint}</span>
        ) : null}
      </div>
      {error ? <ErrorDisplay error={error} /> : null}
      {!aligned || busy ? (
        <p className="text-xs text-terminal-muted">
          Loading {historical ? "historical" : "live mock"} journal…
        </p>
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
        <div className="overflow-x-auto rounded border border-terminal-border/80">
          <table className="min-w-full text-left font-mono text-[11px]">
            <thead className="text-terminal-muted uppercase text-[10px]">
              <tr>
                <th className="px-2 py-1.5">Order</th>
                <th className="px-2 py-1.5">Symbol</th>
                <th className="px-2 py-1.5">Side</th>
                <th className="px-2 py-1.5">Qty</th>
                <th className="px-2 py-1.5">Status</th>
                <th className="px-2 py-1.5">Fill avg</th>
                <th className="px-2 py-1.5">Submitted</th>
                <th className="px-2 py-1.5">Fingerprint</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={String(r.order_id)} className="border-t border-terminal-border/40">
                  <td className="px-2 py-1.5">{String(r.order_id)}</td>
                  <td className="px-2 py-1.5">{String(r.symbol)}</td>
                  <td className="px-2 py-1.5">{String(r.side)}</td>
                  <td className="px-2 py-1.5">{String(r.qty)}</td>
                  <td className="px-2 py-1.5">{String(r.status)}</td>
                  <td className="px-2 py-1.5">{String(r.filled_avg_price || "—")}</td>
                  <td className="px-2 py-1.5">{String(r.submitted_at || "—")}</td>
                  <td className="px-2 py-1.5">{String(r.fingerprint || "—")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-xs text-terminal-muted">
        Realized SIMULATED P&amp;L appears only after a closing fill is recorded on the mock ledger.
        Mode choice is remembered for this browser tab session only.
      </p>
    </div>
  );
}
