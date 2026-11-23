"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { HistoryPanel } from "@/components/timemachine/HistoryPanel";
import { MonteCarloPanel } from "@/components/timemachine/MonteCarloPanel";
import { SimVsHistory } from "@/components/timemachine/SimVsHistory";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { SymbolPicker } from "@/components/ui/SymbolPicker";
import { useJobPoller, isTerminalStatus } from "@/hooks/useJobPoller";
import { api } from "@/lib/api/client";
import type {
  PlanDocument,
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
  TM_STOP_RULES,
} from "@/lib/timemachine/constants";
import {
  ENGINE_DEFAULT_UNTIL,
  EXIT_DEFAULT_FLAT_BY,
  formatCutoffLabel,
  resolveTimemachineCutoff,
} from "@/lib/timemachine/cutoff";

function normalizeSymbol(raw: string): string {
  return raw.trim().toUpperCase().replace(/[^A-Z.]/g, "");
}

export function TimeMachineWorkbench({ initialSymbol }: { initialSymbol?: string }) {
  const [symbolInput, setSymbolInput] = useState(initialSymbol || "TSLA");
  const [symbol, setSymbol] = useState(() => normalizeSymbol(initialSymbol || "TSLA"));
  const [offline, setOffline] = useState(true);
  const [replays, setReplays] = useState(String(TM_DEFAULT_REPLAYS));
  const [seed, setSeed] = useState(String(TM_DEFAULT_SEED));
  const [windowBars, setWindowBars] = useState(String(TM_DEFAULT_WINDOW));
  const [until, setUntil] = useState("");
  const [now, setNow] = useState(TM_OFFLINE_NOW);
  const [entryTime, setEntryTime] = useState("10:15 AM");
  const [stopRule, setStopRule] = useState<string>("");
  const [writeArtifact, setWriteArtifact] = useState(true);
  const [useWorkspacePlan, setUseWorkspacePlan] = useState(true);
  const [lastRequest, setLastRequest] = useState<{
    seed: number;
    window: number;
    until?: string;
    replays: number;
  } | null>(null);

  const [plan, setPlan] = useState<PlanDocument | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const [latest, setLatest] = useState<TimeMachineDocument | null>(null);
  const [mcSummary, setMcSummary] = useState<TimeMachineMcSummary | null>(null);
  const [histSummary, setHistSummary] = useState<TimeMachineHistorySummary | null>(null);
  const [verdict, setVerdict] = useState<string | null>(null);
  const [verdictNotes, setVerdictNotes] = useState<string | string[] | null>(null);
  const [latestError, setLatestError] = useState<string | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const { job, error: pollError, watch, stop } = useJobPoller(800);

  const planMatches = useMemo(() => {
    if (!plan?.symbol || !symbol) return false;
    return String(plan.symbol).toUpperCase() === symbol;
  }, [plan, symbol]);

  const refreshPlan = useCallback(async () => {
    const res = await api.getPlan(symbol || undefined);
    if (!res.ok) {
      setPlan(null);
      setPlanError(res.error.message);
      return;
    }
    setPlanError(null);
    const p = res.data.plan || null;
    setPlan(p);
    const flat = p?.flat_by;
    if (flat && !until) setUntil(String(flat));
    if (p?.entry_time) setEntryTime(String(p.entry_time));
  }, [symbol, until]);

  const refreshLatest = useCallback(async () => {
    const res = await api.timemachineLatest(symbol || undefined);
    if (!res.ok) {
      setLatest(null);
      setMcSummary(null);
      setHistSummary(null);
      setVerdict(null);
      setVerdictNotes(null);
      setLatestError(res.error.code === "missing_data" ? null : res.error.message);
      return;
    }
    setLatestError(null);
    setLatest(res.data.timemachine);
    setMcSummary(res.data.mc_summary);
    setHistSummary(res.data.history_summary);
    setVerdict(res.data.verdict || res.data.timemachine?.verdict || null);
    setVerdictNotes(res.data.verdict_notes || res.data.timemachine?.verdict_notes || null);
  }, [symbol]);

  useEffect(() => {
    void refreshPlan();
    void refreshLatest();
  }, [refreshPlan, refreshLatest]);

  useEffect(() => {
    if (!job || !isTerminalStatus(job.status)) return;
    setBusy(false);
    if (job.status === "completed") {
      const result = job.result as {
        timemachine?: TimeMachineDocument;
        mc_summary?: TimeMachineMcSummary;
        history_summary?: TimeMachineHistorySummary;
        verdict?: string;
        verdict_notes?: string | string[];
      } | null;
      if (result?.timemachine) {
        setLatest(result.timemachine);
        setMcSummary(result.mc_summary || (result.timemachine.mc as TimeMachineMcSummary) || null);
        setHistSummary(
          result.history_summary || (result.timemachine.history as TimeMachineHistorySummary) || null,
        );
        setVerdict(result.verdict || result.timemachine.verdict || null);
        setVerdictNotes(result.verdict_notes || result.timemachine.verdict_notes || null);
      }
      void refreshLatest();
    } else if (job.status === "failed") {
      setRunError(
        (typeof job.error?.message === "string" && job.error.message) ||
          "Time Machine job failed",
      );
    } else if (job.status === "cancelled") {
      setRunError("Run cancelled");
    }
  }, [job, refreshLatest]);

  const bind = () => {
    const next = normalizeSymbol(symbolInput);
    setSymbol(next);
    if (typeof window !== "undefined" && next) {
      const url = new URL(window.location.href);
      url.searchParams.set("symbol", next);
      window.history.replaceState(null, "", url.pathname + "?" + url.searchParams.toString());
    }
  };

  const runSim = async () => {
    setRunError(null);
    setBusy(true);
    stop();
    const body = {
      symbol: symbol || undefined,
      use_workspace_plan: useWorkspacePlan,
      write: writeArtifact,
      replays: Number(replays) || TM_DEFAULT_REPLAYS,
      seed: Number(seed) || TM_DEFAULT_SEED,
      window: Number(windowBars) || TM_DEFAULT_WINDOW,
      until: until || undefined,
      entry_time: entryTime || undefined,
      now: offline ? now : undefined,
      offline: offline ? TM_OFFLINE_FIXTURE : undefined,
      stop_rule: stopRule || undefined,
    };
    setLastRequest({
      seed: body.seed,
      window: body.window,
      until: body.until,
      replays: body.replays,
    });
    const res = await api.timemachineRun(body);
    if (!res.ok) {
      setBusy(false);
      setRunError(res.error.message);
      return;
    }
    await watch(res.data.job_id);
  };

  const cancel = async () => {
    if (!job?.id) return;
    await api.cancelJob(job.id);
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="Time Machine"
        subtitle="See how a trade could have played out: thousands of replays using the stock's own recent moves, plus every past time the same setup appeared. A practice tool — not a prediction."
        badges={
          <>
            <StatusBadge tone="pass">Phase 3.3</StatusBadge>
            {latest?.source === "offline" ? (
              <StatusBadge tone="wait">Offline fixture</StatusBadge>
            ) : latest ? (
              <StatusBadge tone="neutral">Yahoo path</StatusBadge>
            ) : null}
          </>
        }
        meta={
          <div className="font-mono text-[10px] text-terminal-muted">
            POST /api/timemachine/run
            <div className="mt-0.5">GET /api/timemachine/latest</div>
          </div>
        }
      />

      <BeginnerGuide title="What Time Machine does">
        <p>
          <strong>1. What it calculated.</strong> Odds that this plan hits the target first, stop
          first, or neither by the flat-by / close — plus the same rule on past sessions.
        </p>
        <p>
          <strong>2. Market data.</strong> One Yahoo 60d×5m chart (or the offline TSLA fixture). Only
          full sessions before the plan date enter the pool.
        </p>
        <p>
          <strong>3. How simulation works.</strong> From the entry, each remaining bar draws a past
          bar near the same clock (± window) and scales it. Stop is checked before target.
        </p>
        <p>
          <strong>4. Percentages.</strong> Share of simulated paths with each outcome — not a
          promise and not {Number(replays).toLocaleString()} independent historical trades.
        </p>
        <p>
          <strong>5. History vs MC.</strong> History counts real past firings of the same rule; MC
          reshuffles bar returns into synthetic paths.
        </p>
        <p>
          <strong>6. Unverified.</strong> Earnings, news, and halts outside the 60-day pool; fill
          quality vs bar-by-bar checks; Yahoo lag when live.
        </p>
      </BeginnerGuide>

      <section className="rounded border border-terminal-border bg-terminal-panel/40 p-2.5 sm:p-3">
        <div className="flex flex-wrap items-end gap-2">
          <label className="block min-w-[7rem] flex-1 space-y-1 sm:max-w-[10rem]">
            <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
              Symbol
            </span>
            <SymbolPicker
              value={symbolInput}
              onChange={(s) => {
                setSymbolInput(s);
                const next = normalizeSymbol(s);
                if (next) setSymbol(next);
              }}
            />
          </label>
          <button
            type="button"
            onClick={bind}
            className="rounded border border-terminal-pass/40 bg-terminal-pass/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-pass"
          >
            Bind
          </button>
          <Link
            href={symbol ? `/analyze?symbol=${encodeURIComponent(symbol)}` : "/analyze"}
            className="rounded border border-terminal-border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
          >
            Analyze
          </Link>
          <Link
            href={symbol ? `/charts/${encodeURIComponent(symbol)}` : "/charts"}
            className="rounded border border-terminal-border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
          >
            Chart
          </Link>
          <Link
            href={symbol ? `/plan?symbol=${encodeURIComponent(symbol)}` : "/plan"}
            className="rounded border border-terminal-border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
          >
            Plan desk
          </Link>
        </div>

        <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Replays (engine default 10000)">
            <input className="field" type="number" min={1} max={10000} value={replays} onChange={(e) => setReplays(e.target.value)} />
          </Field>
          <Field label="Seed">
            <input className="field" type="number" value={seed} onChange={(e) => setSeed(e.target.value)} />
          </Field>
          <Field label="Window (± bars)">
            <input className="field" type="number" min={0} max={20} value={windowBars} onChange={(e) => setWindowBars(e.target.value)} />
          </Field>
          <Field label="Until (--until clock)">
            <input
              className="field"
              value={until}
              placeholder="blank → plan flat_by, else engine 16:00"
              onChange={(e) => setUntil(e.target.value)}
            />
          </Field>
          <Field label="Entry time (if plan lacks clock)">
            <input
              className="field"
              value={entryTime}
              placeholder='e.g. 10:15 AM'
              onChange={(e) => setEntryTime(e.target.value)}
            />
          </Field>
          <Field label="Stop rule (optional override)">
            <select className="field" value={stopRule} onChange={(e) => setStopRule(e.target.value)}>
              <option value="">from plan / auto</option>
              {TM_STOP_RULES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </Field>
          {offline ? (
            <Field label="--now (NY)">
              <input className="field" value={now} onChange={(e) => setNow(e.target.value)} />
            </Field>
          ) : null}
        </div>

        <p className="mt-2 font-mono text-[10px] text-terminal-muted">
          Cutoff:{" "}
          {formatCutoffLabel(
            resolveTimemachineCutoff({
              requestedUntil: until || null,
              planFlatBy: plan?.flat_by ? String(plan.flat_by) : null,
            }),
          )}
          . Engine default {ENGINE_DEFAULT_UNTIL}; exit flat_by default {EXIT_DEFAULT_FLAT_BY}.
          Blank Until uses plan flat_by via the API (SKILL), else session close.
        </p>

        <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-terminal-muted">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={offline} onChange={(e) => setOffline(e.target.checked)} />
            Offline TSLA 60d×5m fixture
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={useWorkspacePlan}
              onChange={(e) => setUseWorkspacePlan(e.target.checked)}
            />
            Use workspace plan.json
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={writeArtifact}
              onChange={(e) => setWriteArtifact(e.target.checked)}
            />
            Write trader/timemachine.json
          </label>
        </div>

        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => void runSim()}
            className="rounded border border-terminal-pass/40 bg-terminal-pass/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-pass hover:bg-terminal-pass/20 disabled:opacity-40"
          >
            {busy ? "Running…" : "Run simulation"}
          </button>
          {busy && job?.id ? (
            <button
              type="button"
              onClick={() => void cancel()}
              className="rounded border border-terminal-block/40 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-block"
            >
              Cancel
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => {
              void refreshPlan();
              void refreshLatest();
            }}
            className="rounded border border-terminal-border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
          >
            Refresh plan / latest
          </button>
        </div>

        {job ? (
          <p className="mt-2 font-mono text-[10px] text-terminal-muted">
            Job {job.id.slice(0, 8)}… · {job.status}
            {job.duration_ms != null ? ` · ${job.duration_ms} ms` : ""}
            {job.cancel_requested ? " · cancel requested" : ""}
          </p>
        ) : null}
      </section>

      <section className="rounded border border-terminal-border bg-terminal-panel/30 p-3">
        <h2 className="text-sm font-medium text-terminal-text">Trade plan (workspace)</h2>
        {planError ? <ErrorDisplay title="Plan unavailable" error={planError} /> : null}
        {!plan ? (
          <p className="mt-2 text-sm text-terminal-muted">
            No plan loaded. Run exit plan on the Analyze desk first, or pass inline levels via API.
          </p>
        ) : !planMatches ? (
          <p className="mt-2 text-sm text-terminal-wait">
            Workspace plan is for {String(plan.symbol)} — bind that symbol or rewrite the plan.
            Mismatched symbols are refused.
          </p>
        ) : (
          <div className="mt-2 grid gap-2 font-mono text-xs sm:grid-cols-2 lg:grid-cols-4">
            <div>Entry {plan.entry ?? "—"}</div>
            <div>Stop {plan.stop ?? "—"}</div>
            <div>Target {plan.target ?? "—"}</div>
            <div>Entry time {plan.entry_time ?? "—"}</div>
            <div>Stop rule {plan.stop_rule ?? plan.stop_label ?? "—"}</div>
            <div>Flat-by {plan.flat_by ?? "—"}</div>
            <div>Date {plan.date ?? "—"}</div>
            <div>Setup {plan.setup ?? "—"}</div>
          </div>
        )}
      </section>

      {runError || pollError ? (
        <ErrorDisplay title="Time Machine error" error={runError || pollError || ""} />
      ) : null}
      {latestError ? <ErrorDisplay title="Latest artifact" error={latestError} /> : null}

      <SimVsHistory
        doc={latest}
        summary={mcSummary}
        history={histSummary}
        verdict={verdict}
        verdictNotes={verdictNotes}
        requested={lastRequest}
        symbol={symbol}
      />

      <div className="grid gap-4 xl:grid-cols-2">
        <MonteCarloPanel mc={mcSummary} doc={latest} requested={lastRequest} />
        <HistoryPanel history={histSummary} doc={latest} />
      </div>

      {latest?.created_at || latest?.source ? (
        <p className="font-mono text-[10px] text-terminal-muted">
          Source {latest?.source || "unavailable"} · created {latest?.created_at || "unavailable"} ·
          prefer engine mc for seed/window/until (summary may omit fields on older jobs)
        </p>
      ) : (
        <p className="text-sm text-terminal-muted">
          No saved Time Machine artifact yet. Run a simulation with writes enabled.
        </p>
      )}
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">{label}</span>
      {children}
    </label>
  );
}
