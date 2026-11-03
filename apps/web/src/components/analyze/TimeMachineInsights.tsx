"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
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
import {
  ENGINE_DEFAULT_UNTIL,
  formatCutoffLabel,
  resolveTimemachineCutoff,
} from "@/lib/timemachine/cutoff";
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
  stale?: boolean;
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
  const [stalePrior, setStalePrior] = useState(false);
  const [lastRequest, setLastRequest] = useState<{
    seed: number;
    window: number;
    until?: string;
    replays: number;
  } | null>(null);

  const loadGen = useRef(0);
  const symbolRef = useRef(symbol);
  const hasDocRef = useRef(false);
  symbolRef.current = symbol;

  const { job, watch, stop } = useJobPoller(900);

  const applyPayload = useCallback(
    (payload: {
      timemachine: TimeMachineDocument;
      mc_summary?: TimeMachineMcSummary | null;
      history_summary?: TimeMachineHistorySummary | null;
      verdict?: string | null;
      verdict_notes?: string | string[] | null;
    }) => {
      setDoc(payload.timemachine);
      setSummary(payload.mc_summary || null);
      setHistory(payload.history_summary || null);
      setVerdict(payload.verdict || payload.timemachine?.verdict || null);
      setVerdictNotes(
        payload.verdict_notes || payload.timemachine?.verdict_notes || null,
      );
      setStalePrior(false);
      hasDocRef.current = true;
    },
    [],
  );

  const load = useCallback(async () => {
    if (!symbol) return;
    const gen = ++loadGen.current;
    const forSymbol = symbol;
    const res = await api.timemachineLatest(forSymbol);
    if (gen !== loadGen.current || symbolRef.current !== forSymbol) return;
    if (!res.ok) {
      if (res.error.code === "aborted") return;
      if (res.error.code === "symbol_mismatch") {
        // Do not show another symbol's artifact under this symbol.
        setError(res.error.message);
        setDoc(null);
        setSummary(null);
        setHistory(null);
        setVerdict(null);
        setStalePrior(false);
        hasDocRef.current = false;
        return;
      }
      if (res.error.code === "missing_data") {
        setError(null);
        // Keep prior successful panel only if it already matches this symbol.
        return;
      }
      // Failed refresh: keep prior successful results and label them stale.
      setError(res.error.message);
      if (hasDocRef.current) setStalePrior(true);
      return;
    }
    setError(null);
    applyPayload(res.data);
  }, [symbol, applyPayload]);

  useEffect(() => {
    loadGen.current += 1;
    stop();
    setBusy(false);
    setError(null);
    setDoc(null);
    setSummary(null);
    setHistory(null);
    setVerdict(null);
    setVerdictNotes(null);
    setStalePrior(false);
    hasDocRef.current = false;
    setLastRequest(null);
    void load();
    // Intentionally only on symbol change — load is recreated often.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol]);

  useEffect(() => {
    return () => {
      loadGen.current += 1;
      stop();
    };
  }, [stop]);

  useEffect(() => {
    if (!job || !isTerminalStatus(job.status)) return;
    setBusy(false);
    if (job.status === "completed") {
      void load();
    } else if (job.status === "failed" || job.status === "cancelled" || job.status === "interrupted") {
      setError(
        (typeof job.error?.message === "string" && job.error.message) ||
          `Time Machine ${job.status}`,
      );
      // Preserve previous successful artifact; mark as prior/stale.
      if (hasDocRef.current) setStalePrior(true);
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
      stale: stalePrior,
    };
    onStatus(next);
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
    stalePrior,
  ]);

  const run = async () => {
    const forSymbol = symbol;
    setBusy(true);
    setError(null);
    stop();
    // Prefer plan flat_by; omit until so API maps workspace plan → --until (SKILL).
    // Do not hardcode 15:55 here — that would mask engine default 16:00 when no plan exists.
    const cutoff = resolveTimemachineCutoff({
      requestedUntil: null,
      planFlatBy: planFlatBy || null,
    });
    const req = {
      seed: TM_DEFAULT_SEED,
      window: TM_DEFAULT_WINDOW,
      until: cutoff.argv_passes_until ? cutoff.effective_until : undefined,
      // Full canonical 10k replays (seed 19) for offline + live — matches engine reel.
      replays: TM_DEFAULT_REPLAYS,
    };
    setLastRequest(req);
    const res = await api.timemachineRun({
      symbol: forSymbol,
      use_workspace_plan: true,
      write: true,
      ...req,
      // When until omitted, API still maps trader/plan.json flat_by → --until.
      entry_time: planEntryTime || "10:15 AM",
      now: offline ? TM_OFFLINE_NOW : undefined,
      offline: offline ? TM_OFFLINE_FIXTURE : undefined,
    });
    if (symbolRef.current !== forSymbol) {
      setBusy(false);
      return;
    }
    if (!res.ok) {
      setBusy(false);
      setError(res.error.message);
      if (hasDocRef.current) setStalePrior(true);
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
            {TM_DEFAULT_REPLAYS.toLocaleString("en-US")} replays · seed {TM_DEFAULT_SEED} · symbol{" "}
            {symbol}
          </p>
          <p className="font-mono text-[10px] text-terminal-muted">
            {formatCutoffLabel(
              resolveTimemachineCutoff({
                requestedUntil: lastRequest?.until || null,
                planFlatBy: planFlatBy || null,
              }),
            )}
            {" · "}engine default {ENGINE_DEFAULT_UNTIL}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {stalePrior ? <StatusBadge tone="wait">Prior result (stale)</StatusBadge> : null}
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
      {stalePrior && doc ? (
        <p className="rounded border border-terminal-wait/30 bg-terminal-wait/5 px-2 py-1 text-[11px] text-terminal-wait">
          Showing last successful artifact for {symbol}. New run failed or was interrupted — figures
          are prior, not a fresh simulation.
        </p>
      ) : null}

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
