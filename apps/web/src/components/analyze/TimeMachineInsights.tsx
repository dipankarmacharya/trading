"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { SimVsHistory } from "@/components/timemachine/SimVsHistory";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/lib/api/client";
import type {
  TimeMachineDocument,
  TimeMachineHistorySummary,
  TimeMachineMcSummary,
} from "@/lib/api/types";
import {
  TM_DEFAULT_REPLAYS,
  TM_DEFAULT_SEED,
  TM_DEFAULT_WINDOW,
  TM_OFFLINE_FIXTURE,
  TM_OFFLINE_NOW,
} from "@/lib/timemachine/constants";
import { resolveMcView } from "@/lib/timemachine/resolveMc";
import { useJobPoller, isTerminalStatus } from "@/hooks/useJobPoller";

export type TmInsightStatus = {
  state: "idle" | "ready" | "waiting" | "running" | "completed" | "unavailable" | "blocked";
  symbol: string;
  source: string | null;
  asOf: string | null;
  verdict: string | null;
  seed: number | string | null;
  window: number | string | null;
  until: string | null;
  runId: string | null;
  offlineFixture: boolean;
};

export function TimeMachineInsights({
  symbol,
  offline,
  planFlatBy,
  planEntryTime,
  onStatus,
}: {
  symbol: string;
  offline: boolean;
  planFlatBy?: string | null;
  planEntryTime?: string | null;
  onStatus?: (status: TmInsightStatus) => void;
}) {
  const [doc, setDoc] = useState<TimeMachineDocument | null>(null);
  const [summary, setSummary] = useState<TimeMachineMcSummary | null>(null);
  const [history, setHistory] = useState<TimeMachineHistorySummary | null>(null);
  const [verdict, setVerdict] = useState<string | null>(null);
  const [verdictNotes, setVerdictNotes] = useState<string | string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [lastRequest, setLastRequest] = useState<{
    seed: number;
    window: number;
    until: string;
    replays: number;
  } | null>(null);

  const { job, watch, stop } = useJobPoller(900);

  const load = useCallback(async () => {
    if (!symbol) return;
    const res = await api.timemachineLatest(symbol);
    if (!res.ok) {
      if (res.error.code !== "missing_data" && res.error.code !== "symbol_mismatch") {
        setError(res.error.message);
      } else if (res.error.code === "symbol_mismatch") {
        setError(res.error.message);
        setDoc(null);
        setSummary(null);
        setHistory(null);
        setVerdict(null);
      } else {
        setError(null);
        setDoc(null);
        setSummary(null);
        setHistory(null);
        setVerdict(null);
      }
      return;
    }
    setError(null);
    setDoc(res.data.timemachine);
    setSummary(res.data.mc_summary);
    setHistory(res.data.history_summary);
    setVerdict(res.data.verdict || res.data.timemachine?.verdict || null);
    setVerdictNotes(res.data.verdict_notes || res.data.timemachine?.verdict_notes || null);
  }, [symbol]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!job || !isTerminalStatus(job.status)) return;
    setBusy(false);
    if (job.status === "completed") {
      void load();
    } else if (job.status === "failed") {
      setError(
        (typeof job.error?.message === "string" && job.error.message) || "Time Machine failed",
      );
    }
  }, [job, load]);

  useEffect(() => {
    if (!onStatus) return;
    const resolved = resolveMcView(doc, summary, lastRequest);
    const planSym =
      doc?.plan && typeof doc.plan === "object" && "symbol" in doc.plan
        ? String((doc.plan as { symbol?: string }).symbol || "").toUpperCase()
        : null;
    const mismatch = Boolean(symbol && planSym && planSym !== symbol.toUpperCase());
    let state: TmInsightStatus["state"] = "unavailable";
    if (busy || (job && !isTerminalStatus(job.status))) state = "running";
    else if (mismatch) state = "blocked";
    else if (doc && (verdict || summary || doc.mc)) state = "completed";
    else if (doc) state = "waiting";
    else if (symbol) state = "ready";
    const next: TmInsightStatus = {
      state,
      symbol,
      source: doc?.source ? String(doc.source) : null,
      asOf: doc?.created_at ? String(doc.created_at) : null,
      verdict,
      seed: resolved.seed.value,
      window: resolved.window.value,
      until: resolved.until.value != null ? String(resolved.until.value) : null,
      runId: job?.id || null,
      offlineFixture: doc?.source === "offline" || offline,
    };
    onStatus(next);
    // Intentionally omit `job` object identity — depend on id/status via busy + run completion effects.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- stabilize parent updates
  }, [
    onStatus,
    doc,
    summary,
    lastRequest,
    symbol,
    verdict,
    busy,
    job?.id,
    job?.status,
    offline,
  ]);

  const run = async () => {
    setBusy(true);
    setError(null);
    stop();
    const req = {
      seed: TM_DEFAULT_SEED,
      window: TM_DEFAULT_WINDOW,
      until: planFlatBy || "15:55",
      replays: offline ? 2000 : TM_DEFAULT_REPLAYS,
    };
    setLastRequest(req);
    const res = await api.timemachineRun({
      symbol,
      use_workspace_plan: true,
      write: true,
      ...req,
      entry_time: planEntryTime || "10:15 AM",
      now: offline ? TM_OFFLINE_NOW : undefined,
      offline: offline ? TM_OFFLINE_FIXTURE : undefined,
    });
    if (!res.ok) {
      setBusy(false);
      setError(res.error.message);
      return;
    }
    await watch(res.data.job_id);
  };

  return (
    <section className="space-y-2 rounded border border-terminal-border bg-terminal-panel/30 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-medium text-terminal-text">Time Machine insights</h2>
          <p className="font-mono text-[10px] text-terminal-muted">
            GET /api/timemachine/latest · POST /api/timemachine/run · symbol {symbol}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {doc?.source === "offline" ? (
            <StatusBadge tone="wait">Offline fixture</StatusBadge>
          ) : doc ? (
            <StatusBadge tone="neutral">Live/Yahoo path</StatusBadge>
          ) : (
            <StatusBadge tone="muted">No artifact</StatusBadge>
          )}
          <button
            type="button"
            disabled={busy || !symbol}
            onClick={() => void run()}
            className="rounded border border-terminal-pass/40 bg-terminal-pass/10 px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-terminal-pass disabled:opacity-40"
          >
            {busy ? "Running…" : "Run TM"}
          </button>
          <button
            type="button"
            onClick={() => void load()}
            className="rounded border border-terminal-border px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
          >
            Refresh
          </button>
          <Link
            href={`/timemachine?symbol=${encodeURIComponent(symbol)}`}
            className="rounded border border-terminal-border px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
          >
            Full desk
          </Link>
        </div>
      </div>

      {error ? <ErrorDisplay title="Time Machine" error={error} /> : null}

      <SimVsHistory
        doc={doc}
        summary={summary}
        history={history}
        verdict={verdict}
        verdictNotes={verdictNotes}
        requested={lastRequest}
        symbol={symbol}
      />
    </section>
  );
}
