"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import {
  EnvelopeMeta,
  KvGrid,
  StageCard,
  type StageState,
} from "@/components/analyze/StageCard";
import { EvidenceFlow, type EvidenceItem } from "@/components/analyze/EvidenceFlow";
import { TradeSummary } from "@/components/analyze/TradeSummary";
import { TechnicalBrief } from "@/components/analyze/TechnicalBrief";
import {
  TimeMachineInsights,
  type TmInsightStatus,
} from "@/components/analyze/TimeMachineInsights";
import { WorkflowNav } from "@/components/analyze/WorkflowNav";
import { ChartEmbed } from "@/components/charts/ChartEmbed";
import { api } from "@/lib/api/client";
import type {
  BudgetSizeResponse,
  EntryCheckResponse,
  EntryDocument,
  EntrySetup,
  ExitPlanResponse,
  PlanDocument,
  RiskCheckResponse,
  ScanDocument,
  ScanHit,
} from "@/lib/api/types";
import {
  ENTRY_OFFLINE_FIXTURE,
  ENTRY_OFFLINE_NOW_TRIGGERED,
  ENTRY_OFFLINE_NOW_WAITING,
  STOP_METHODS,
  TARGET_METHODS,
  type WorkflowStageId,
} from "@/lib/analyze/constants";
import { explainSetups, setupLabel } from "@/lib/scanner/setupRules";
import {
  formatPrice,
  formatRsi,
  formatVolume,
} from "@/lib/scanner/derive";
import { safePathLabel } from "@/lib/format";
function normalizeSymbol(raw: string): string {
  return raw.trim().toUpperCase().replace(/[^A-Z.]/g, "");
}

type StageResult<T> = {
  data: T;
  fetchedAt: string;
  symbol: string;
} | null;

export function AnalyzeWorkbench({
  initialSymbol,
  initialSetup,
  focus,
}: {
  initialSymbol?: string;
  initialSetup?: string;
  focus?: "entry" | "exit" | "budget" | "risk" | "all";
}) {
  const [symbolInput, setSymbolInput] = useState(initialSymbol || "");
  const [symbol, setSymbol] = useState(() => normalizeSymbol(initialSymbol || ""));
  const [setup, setSetup] = useState<EntrySetup>(
    initialSetup === "level" ? "level" : "orb",
  );
  const [level, setLevel] = useState("");
  const [orMinutes, setOrMinutes] = useState("15");
  const [interval, setInterval] = useState<"5m" | "1m">("5m");
  const [stopMethod, setStopMethod] = useState<string>("or-mid");
  const [targetMethod, setTargetMethod] = useState<string>("2R");
  const [offlineDemo, setOfflineDemo] = useState(false);
  const [offlineNow, setOfflineNow] = useState(ENTRY_OFFLINE_NOW_TRIGGERED);
  const [writeArtifacts, setWriteArtifacts] = useState(true);

  const [watchlist, setWatchlist] = useState<ScanDocument | null>(null);
  const [watchlistError, setWatchlistError] = useState<string | null>(null);
  const [loadingWatchlist, setLoadingWatchlist] = useState(true);

  const [entryRes, setEntryRes] = useState<StageResult<EntryCheckResponse>>(null);
  const [exitRes, setExitRes] = useState<StageResult<ExitPlanResponse>>(null);
  const [planRes, setPlanRes] = useState<StageResult<PlanDocument>>(null);
  const [budgetRes, setBudgetRes] = useState<StageResult<BudgetSizeResponse>>(null);
  const [riskRes, setRiskRes] = useState<StageResult<RiskCheckResponse>>(null);

  const [busy, setBusy] = useState<string | null>(null);
  const [stageError, setStageError] = useState<string | null>(null);
  const [stageErrorCode, setStageErrorCode] = useState<string | null>(null);
  const [activeStage, setActiveStage] = useState<WorkflowStageId>("research");
  const [openStages, setOpenStages] = useState<Record<WorkflowStageId, boolean>>({
    research: true,
    entry: true,
    exit: false,
    budget: false,
    risk: false,
    timemachine: false,
  });
  const [tmStatus, setTmStatus] = useState<TmInsightStatus | null>(null);

  const setStageOpen = useCallback((id: WorkflowStageId, open: boolean) => {
    setOpenStages((prev) => ({ ...prev, [id]: open }));
  }, []);

  const focusStage = useCallback(
    (id: WorkflowStageId) => {
      setActiveStage(id);
      setStageOpen(id, true);
      requestAnimationFrame(() => {
        document.getElementById(`stage-${id}`)?.scrollIntoView({
          behavior: "smooth",
          block: "start",
        });
      });
    },
    [setStageOpen],
  );

  const clearDownstreamFrom = useCallback((from: "entry" | "exit" | "budget" | "risk" | "all") => {
    if (from === "all" || from === "entry") {
      setEntryRes(null);
      setExitRes(null);
      setPlanRes(null);
      setBudgetRes(null);
      setRiskRes(null);
      return;
    }
    if (from === "exit") {
      setExitRes(null);
      setPlanRes(null);
      setBudgetRes(null);
      setRiskRes(null);
      return;
    }
    if (from === "budget") {
      setBudgetRes(null);
      setRiskRes(null);
      return;
    }
    setRiskRes(null);
  }, []);

  const bindSymbol = useCallback(
    (nextRaw: string) => {
      const next = normalizeSymbol(nextRaw);
      if (next !== symbol) {
        clearDownstreamFrom("all");
        setStageError(null);
        setStageErrorCode(null);
        setTmStatus(null);
      }
      setSymbol(next);
      setSymbolInput(next);
    },
    [clearDownstreamFrom, symbol],
  );

  useEffect(() => {
    const s = normalizeSymbol(initialSymbol || "");
    if (s) bindSymbol(s);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- deep-link once on mount
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoadingWatchlist(true);
      const res = await api.watchlist();
      if (cancelled) return;
      if (!res.ok) {
        if (res.error.status !== 404) setWatchlistError(res.error.message);
        setWatchlist(null);
      } else {
        setWatchlist(res.data.watchlist);
        setWatchlistError(null);
      }
      setLoadingWatchlist(false);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const scannerHit: ScanHit | null = useMemo(() => {
    if (!symbol || !watchlist?.hits?.length) return null;
    return watchlist.hits.find((h) => h.symbol.toUpperCase() === symbol) || null;
  }, [symbol, watchlist]);

  const scannerMatched = Boolean(scannerHit);
  const entryForSymbol =
    entryRes && entryRes.symbol === symbol ? entryRes.data : null;
  const exitForSymbol = exitRes && exitRes.symbol === symbol ? exitRes.data : null;
  const planForSymbol = planRes && planRes.symbol === symbol ? planRes.data : null;
  const budgetForSymbol =
    budgetRes && budgetRes.symbol === symbol ? budgetRes.data : null;
  const riskForSymbol = riskRes && riskRes.symbol === symbol ? riskRes.data : null;

  const entryTriggered =
    entryForSymbol?.entry?.status === "triggered" &&
    Boolean(entryForSymbol.entry.trigger?.price);

  const researchState: StageState = !symbol
    ? "idle"
    : loadingWatchlist
      ? "waiting"
      : scannerMatched
        ? "completed"
        : "ready";

  const entryState: StageState = !symbol
    ? "unavailable"
    : busy === "entry"
      ? "running"
      : entryForSymbol
        ? entryForSymbol.entry.status === "triggered"
          ? "completed"
          : entryForSymbol.entry.status === "waiting"
            ? "waiting"
            : "completed"
        : "ready";

  const exitState: StageState = !symbol
    ? "unavailable"
    : busy === "exit"
      ? "running"
      : !entryTriggered && !planForSymbol
        ? entryForSymbol
          ? "blocked"
          : "unavailable"
        : exitForSymbol || planForSymbol
          ? "completed"
          : "ready";

  const budgetState: StageState = !symbol
    ? "unavailable"
    : busy === "budget"
      ? "running"
      : !(exitForSymbol || planForSymbol)
        ? "unavailable"
        : budgetForSymbol
          ? "completed"
          : "ready";

  const riskState: StageState = !symbol
    ? "unavailable"
    : busy === "risk"
      ? "running"
      : !budgetForSymbol
        ? "unavailable"
        : riskForSymbol
          ? riskForSymbol.risk.summary?.all_pass
            ? "completed"
            : "blocked"
          : "ready";

  const tmState: StageState = !symbol
    ? "unavailable"
    : tmStatus && tmStatus.symbol === symbol
      ? tmStatus.state === "ready"
        ? "ready"
        : tmStatus.state
      : "ready";

  const onTmStatus = useCallback((status: TmInsightStatus) => {
    setTmStatus((prev) => {
      if (
        prev &&
        prev.state === status.state &&
        prev.symbol === status.symbol &&
        prev.source === status.source &&
        prev.asOf === status.asOf &&
        prev.verdict === status.verdict &&
        prev.seed === status.seed &&
        prev.window === status.window &&
        prev.until === status.until &&
        prev.runId === status.runId &&
        prev.offlineFixture === status.offlineFixture
      ) {
        return prev;
      }
      return status;
    });
  }, []);

  const runEntry = async () => {
    if (!symbol) return;
    setBusy("entry");
    setStageError(null);
    setStageErrorCode(null);
    clearDownstreamFrom("entry");

    const body = {
      symbol,
      setup,
      side: "buy" as const,
      or_minutes: Number(orMinutes) || 15,
      interval,
      write: writeArtifacts,
      timeout_sec: 90,
      ...(setup === "level" && level ? { level: Number(level) } : {}),
      ...(offlineDemo
        ? {
            offline: ENTRY_OFFLINE_FIXTURE,
            now: offlineNow,
            // Offline reel is TSLA-only — refuse silent cross-symbol demo.
          }
        : {}),
    };

    if (offlineDemo && symbol !== "TSLA") {
      setBusy(null);
      setStageError(
        "Offline entry fixture is the Oct 19 2026 TSLA reel. Bind symbol to TSLA for demo, or turn offline off for live Yahoo bars.",
      );
      setStageErrorCode("fixture_symbol_mismatch");
      return;
    }

    const res = await api.entryCheck(body);
    setBusy(null);
    if (!res.ok) {
      setStageError(res.error.message);
      setStageErrorCode(res.error.code || null);
      return;
    }
    setEntryRes({ data: res.data, fetchedAt: res.fetchedAt, symbol });
  };

  const runExit = async () => {
    if (!symbol) return;
    setBusy("exit");
    setStageError(null);
    setStageErrorCode(null);
    clearDownstreamFrom("exit");

    const entryDoc = entryForSymbol?.entry;
    if (!entryDoc?.trigger?.price && entryDoc?.status !== "triggered") {
      setBusy(null);
      setStageError(
        "Exit plan needs a TRIGGERED entry with price + opening-range levels (or manual prices). Waiting/expired is not enough.",
      );
      setStageErrorCode("prerequisite");
      return;
    }

    const or = entryDoc?.opening_range;
    const body = {
      symbol,
      entry: Number(entryDoc?.trigger?.price),
      or_high: or?.high,
      or_low: or?.low,
      or_minutes: or?.minutes ?? (Number(orMinutes) || 15),
      setup: entryDoc?.setup || setup,
      stop: stopMethod,
      target: targetMethod,
      write: writeArtifacts,
      timeout_sec: 90,
      ...(offlineDemo ? { now: offlineNow } : {}),
    };

    const res = await api.exitPlan(body);
    setBusy(null);
    if (!res.ok) {
      setStageError(res.error.message);
      setStageErrorCode(res.error.code || null);
      return;
    }
    if (res.data.plan.symbol && res.data.plan.symbol.toUpperCase() !== symbol) {
      setStageError(
        `Plan symbol ${res.data.plan.symbol} does not match workspace symbol ${symbol}`,
      );
      setStageErrorCode("symbol_mismatch");
      return;
    }
    setExitRes({ data: res.data, fetchedAt: res.fetchedAt, symbol });
    setPlanRes({ data: res.data.plan, fetchedAt: res.fetchedAt, symbol });
  };

  const loadPlan = async () => {
    if (!symbol) return;
    setBusy("exit");
    setStageError(null);
    const res = await api.getPlan(symbol);
    setBusy(null);
    if (!res.ok) {
      setStageError(res.error.message);
      setStageErrorCode(res.error.code || null);
      return;
    }
    setPlanRes({ data: res.data.plan, fetchedAt: res.fetchedAt, symbol });
  };

  const runBudget = async () => {
    if (!symbol) return;
    setBusy("budget");
    setStageError(null);
    setStageErrorCode(null);
    clearDownstreamFrom("budget");

    if (!exitForSymbol && !planForSymbol) {
      setBusy(null);
      setStageError("Position sizing needs trader/plan.json from a successful exit plan for this symbol.");
      setStageErrorCode("prerequisite");
      return;
    }

    const res = await api.budgetSize({
      symbol,
      write: writeArtifacts,
      timeout_sec: 90,
      ...(offlineDemo ? { now: offlineNow } : {}),
    });
    setBusy(null);
    if (!res.ok) {
      setStageError(res.error.message);
      setStageErrorCode(res.error.code || null);
      return;
    }
    setBudgetRes({ data: res.data, fetchedAt: res.fetchedAt, symbol });
  };

  const runRisk = async () => {
    if (!symbol) return;
    setBusy("risk");
    setStageError(null);
    setStageErrorCode(null);
    clearDownstreamFrom("risk");

    if (!budgetForSymbol) {
      setBusy(null);
      setStageError("Risk check needs trader/orders.json from position sizing for this symbol.");
      setStageErrorCode("prerequisite");
      return;
    }

    const res = await api.riskCheck({
      symbol,
      no_write: !writeArtifacts,
      timeout_sec: 90,
      ...(offlineDemo ? { now: offlineNow } : {}),
    });
    setBusy(null);
    if (!res.ok) {
      setStageError(res.error.message);
      setStageErrorCode(res.error.code || null);
      return;
    }
    setRiskRes({ data: res.data, fetchedAt: res.fetchedAt, symbol });
  };

  const show = (id: string) => {
    if (!focus || focus === "all") return true;
    if (id === "research") return true;
    if (focus === "budget" || focus === "risk") {
      return id === "budget" || id === "risk";
    }
    return focus === id;
  };

  const setupExplain = scannerHit
    ? explainSetups(scannerHit.setups || [])
    : { known: [], unknown: [] as string[] };

  // Auto-expand the next actionable stage; collapse finished ones to cut scrolling.
  useEffect(() => {
    if (entryForSymbol) {
      setStageOpen("research", false);
      setStageOpen("entry", entryState === "waiting" || entryState === "running");
      if (entryTriggered) {
        setStageOpen("exit", true);
        setActiveStage("exit");
      }
    }
  }, [entryForSymbol, entryTriggered, entryState, setStageOpen]);

  useEffect(() => {
    if (exitForSymbol || planForSymbol) {
      setStageOpen("exit", false);
      setStageOpen("budget", true);
      setActiveStage("budget");
    }
  }, [exitForSymbol, planForSymbol, setStageOpen]);

  useEffect(() => {
    if (budgetForSymbol) {
      setStageOpen("budget", false);
      setStageOpen("risk", true);
      setActiveStage("risk");
    }
  }, [budgetForSymbol, setStageOpen]);

  useEffect(() => {
    if (riskForSymbol) {
      setStageOpen("risk", false);
      setStageOpen("timemachine", true);
      setActiveStage("timemachine");
    }
  }, [riskForSymbol, setStageOpen]);

  useEffect(() => {
    if (focus === "entry") {
      setOpenStages({
        research: true,
        entry: true,
        exit: false,
        budget: false,
        risk: false,
        timemachine: false,
      });
      setActiveStage("entry");
    } else if (focus === "exit") {
      setOpenStages({
        research: true,
        entry: false,
        exit: true,
        budget: false,
        risk: false,
        timemachine: false,
      });
      setActiveStage("exit");
    } else if (focus === "budget" || focus === "risk") {
      setOpenStages({
        research: true,
        entry: false,
        exit: false,
        budget: true,
        risk: true,
        timemachine: false,
      });
      setActiveStage(focus === "risk" ? "risk" : "budget");
    }
  }, [focus]);

  const stageStates: Record<WorkflowStageId, StageState> = {
    research: researchState,
    entry: entryState,
    exit: exitState,
    budget: budgetState,
    risk: riskState,
    timemachine: tmState,
  };

  const summaryAsOf =
    (offlineDemo ? offlineNow : null) ||
    entryForSymbol?.as_of ||
    exitForSymbol?.as_of ||
    budgetForSymbol?.as_of ||
    riskForSymbol?.as_of ||
    watchlist?.as_of ||
    null;

  const planView = planForSymbol || exitForSymbol?.plan || null;

  const evidenceItems: EvidenceItem[] = useMemo(() => {
    const items: EvidenceItem[] = [
      {
        id: "research",
        label: "1 · Scanner",
        state: researchState,
        result: scannerHit
          ? `Hit · ${(scannerHit.setups || []).join(", ") || "setups n/a"}`
          : symbol
            ? "No watchlist hit (manual research OK)"
            : "Bind a symbol",
        source: watchlist
          ? watchlist.offline
            ? "Offline fixture watchlist"
            : "Workspace watchlist"
          : "unavailable",
        asOf: watchlist?.as_of || "unavailable",
        rule: scannerHit
          ? "Original scan.py setups on daily/ORB universe"
          : "No scanner claim without a hit",
        missing: scannerHit
          ? "Entry / stop / target / size / risk / TM"
          : "Scanner match (optional)",
        runId: null,
      },
      {
        id: "entry",
        label: "2 · Entry",
        state: entryState,
        result: entryForSymbol
          ? `${String(entryForSymbol.entry.status || "").toUpperCase()} · ${entryForSymbol.entry.reason || "—"}`
          : "Not run",
        source: entryForSymbol?.data_used?.offline
          ? `Offline · ${safePathLabel(String(entryForSymbol.data_used.offline))}`
          : entryForSymbol
            ? "Live Yahoo via entry.py"
            : "unavailable",
        asOf: entryForSymbol?.as_of || entryForSymbol?.entry?.now || "unavailable",
        rule: `setup=${setup} · OR ${orMinutes}m · interval ${interval}`,
        missing: entryTriggered
          ? "None for exit prerequisite"
          : entryForSymbol
            ? "Triggered entry with price + OR levels"
            : "Entry check run",
        runId: entryForSymbol?.run_id || null,
      },
      {
        id: "exit",
        label: "3 · Exit plan",
        state: exitState,
        result: planView
          ? `E ${formatPrice(planView.entry)} · S ${formatPrice(planView.stop)} · T ${formatPrice(planView.target)}`
          : "Not run",
        source: exitForSymbol
          ? "exit.py → trader/plan.json"
          : planForSymbol
            ? "Loaded trader/plan.json"
            : "unavailable",
        asOf: exitForSymbol?.as_of || planRes?.fetchedAt || "unavailable",
        rule: planView
          ? `stop=${planView.stop_rule || stopMethod} · target=${planView.target_label || targetMethod} · flat_by=${planView.flat_by || "—"}`
          : `${stopMethod} / ${targetMethod}`,
        missing: planView ? "None for sizing prerequisite" : "Exit plan or saved plan.json",
        runId: exitForSymbol?.run_id || null,
      },
      {
        id: "budget",
        label: "4 · Budget / size",
        state: budgetState,
        result: budgetForSymbol
          ? `shares ${String(
              budgetForSymbol.budget.labeled?.shares ??
                (budgetForSymbol.budget.upstream as { sizing?: { qty?: unknown } } | undefined)
                  ?.sizing?.qty ??
                "—",
            )}`
          : "Not run",
        source: budgetForSymbol ? "size.py → trader/orders.json" : "unavailable",
        asOf: budgetForSymbol?.as_of || "unavailable",
        rule: "Original size.py against plan + config.json",
        missing: budgetForSymbol ? "None for risk prerequisite" : "Position sizing run + writes",
        runId: budgetForSymbol?.run_id || null,
      },
      {
        id: "risk",
        label: "5 · Risk",
        state: riskState,
        result: riskForSymbol
          ? riskForSymbol.risk.summary?.all_pass
            ? "PASS (rules only)"
            : "BLOCK"
          : "Not run",
        source: riskForSymbol ? "check.py → trader/state/risk.json" : "unavailable",
        asOf: riskForSymbol?.as_of || "unavailable",
        rule: "Configured paper risk gates only — not profitability",
        missing: riskForSymbol ? "None" : "Risk check after sizing",
        runId: riskForSymbol?.run_id || null,
      },
      {
        id: "timemachine",
        label: "6 · Time Machine",
        state: tmState,
        result: tmStatus?.verdict
          ? tmStatus.verdict.slice(0, 120)
          : tmStatus?.state === "completed"
            ? "Artifact loaded (see TM panel)"
            : "Not run / no artifact",
        source: tmStatus?.source
          ? tmStatus.offlineFixture
            ? `Offline fixture · ${tmStatus.source}`
            : String(tmStatus.source)
          : "unavailable",
        asOf: tmStatus?.asOf || "unavailable",
        rule:
          tmStatus?.seed != null || tmStatus?.window != null
            ? `seed=${tmStatus.seed ?? "unavailable"} · window±${tmStatus.window ?? "unavailable"} · until=${tmStatus.until ?? "unavailable"}`
            : "timemachine.py mc ≠ history",
        missing:
          tmState === "completed"
            ? "None"
            : planView
              ? "TM run with writes (or load latest for this symbol)"
              : "Plan + TM run",
        runId: tmStatus?.runId || null,
      },
    ];
    return items;
  }, [
    researchState,
    scannerHit,
    symbol,
    watchlist,
    entryState,
    entryForSymbol,
    entryTriggered,
    setup,
    orMinutes,
    interval,
    exitState,
    planView,
    exitForSymbol,
    planForSymbol,
    planRes,
    stopMethod,
    targetMethod,
    budgetState,
    budgetForSymbol,
    riskState,
    riskForSymbol,
    tmState,
    tmStatus,
  ]);

  return (
    <div className="space-y-3">
      <PageHeader
        title={
          focus === "entry"
            ? symbol
              ? `Signals · ${symbol}`
              : "Signals · Entry"
            : focus === "exit"
              ? symbol
                ? `Trade Planner · ${symbol}`
                : "Trade Planner"
              : focus === "budget" || focus === "risk"
                ? symbol
                  ? `Risk & Sizing · ${symbol}`
                  : "Risk & Sizing"
                : symbol
                  ? `Stock Analysis · ${symbol}`
                  : "Stock Analysis"
        }
        subtitle="Unified research workspace — scanner → entry → chart → plan → size → risk → Time Machine. Nothing auto-buys."
        badges={
          <>
            <StatusBadge tone="pass">Phase 3.3</StatusBadge>
            <StatusBadge tone="muted">Paper</StatusBadge>
            {offlineDemo ? <StatusBadge tone="wait">Offline fixture</StatusBadge> : null}
          </>
        }
        meta={
          <div className="font-mono text-[10px] text-terminal-muted">
            Workspace {symbol || "—"} · as-of {summaryAsOf || "unavailable"}
          </div>
        }
      />

      {focus && focus !== "all" ? (
        <p className="rounded border border-terminal-border/80 px-3 py-1.5 text-xs text-terminal-muted">
          Focused desk.{" "}
          <Link
            href={symbol ? `/analyze?symbol=${encodeURIComponent(symbol)}` : "/analyze"}
            className="text-terminal-pass hover:underline"
          >
            Full guided workspace
          </Link>
        </p>
      ) : null}

      <section className="rounded border border-terminal-border bg-terminal-panel/40 p-2.5 sm:p-3">
        <div className="grid gap-2 sm:grid-cols-[1fr_auto_auto] sm:items-end">
          <label className="block space-y-1">
            <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
              Symbol
            </span>
            <input
              className="field"
              value={symbolInput}
              onChange={(e) => setSymbolInput(e.target.value.toUpperCase())}
              placeholder="e.g. TSLA"
            />
          </label>
          <button
            type="button"
            className="rounded border border-terminal-pass/40 bg-terminal-pass/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-pass hover:bg-terminal-pass/20"
            onClick={() => bindSymbol(symbolInput)}
          >
            Bind symbol
          </button>
          <Link
            href="/scanner"
            className="rounded border border-terminal-border px-3 py-1.5 text-center font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
          >
            Scanner
          </Link>
          <Link
            href={symbol ? `/timemachine?symbol=${encodeURIComponent(symbol)}` : "/timemachine"}
            className="rounded border border-terminal-border px-3 py-1.5 text-center font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
          >
            Time Machine
          </Link>
          <Link
            href={symbol ? `/charts/${encodeURIComponent(symbol)}` : "/charts"}
            className="rounded border border-terminal-border px-3 py-1.5 text-center font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
          >
            Chart
          </Link>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-terminal-muted">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={offlineDemo}
              onChange={(e) => setOfflineDemo(e.target.checked)}
            />
            Offline TSLA Oct 19 reel
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={writeArtifacts}
              onChange={(e) => setWriteArtifacts(e.target.checked)}
            />
            Write artifacts (needed for size/risk)
          </label>
          {!writeArtifacts ? (
            <span className="text-terminal-wait">Writes off — budget/risk blocked.</span>
          ) : null}
          {offlineDemo ? (
            <label className="flex items-center gap-2 font-mono text-[10px]">
              --now
              <select
                className="field w-auto"
                value={offlineNow}
                onChange={(e) => setOfflineNow(e.target.value)}
              >
                <option value={ENTRY_OFFLINE_NOW_WAITING}>10:12 waiting</option>
                <option value={ENTRY_OFFLINE_NOW_TRIGGERED}>10:15 triggered</option>
              </select>
            </label>
          ) : (
            <StatusBadge tone="neutral">Live Yahoo path</StatusBadge>
          )}
        </div>
        {!scannerMatched && symbol ? (
          <p className="mt-2 rounded border border-terminal-wait/30 bg-terminal-wait/5 px-2.5 py-1.5 text-xs text-terminal-wait">
            Manual research for {symbol} — not claiming a scanner pass.
          </p>
        ) : null}
      </section>

      <WorkflowNav
        states={stageStates}
        activeId={activeStage}
        onSelect={focusStage}
        visible={(id) => show(id)}
      />

      {symbol ? (
        <section className="rounded border border-terminal-border bg-terminal-panel/30 px-3 py-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-mono text-sm text-terminal-text">{symbol}</h2>
              <p className="font-mono text-[10px] text-terminal-muted">
                setup {setup} · data as-of {summaryAsOf || "unavailable"} ·{" "}
                {offlineDemo ? "offline TSLA Oct 19 reel" : "live Yahoo path"}
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <StatusBadge tone={entryState === "completed" ? "pass" : "muted"}>
                Entry {entryState}
              </StatusBadge>
              <StatusBadge tone={exitState === "completed" ? "pass" : "muted"}>
                Plan {exitState}
              </StatusBadge>
              <StatusBadge tone={riskState === "completed" ? "pass" : riskState === "blocked" ? "block" : "muted"}>
                Risk {riskState}
              </StatusBadge>
              <StatusBadge tone={tmState === "completed" ? "pass" : "muted"}>
                TM {tmState}
              </StatusBadge>
            </div>
          </div>
        </section>
      ) : null}

      {symbol ? (
        <div className="grid gap-3 xl:grid-cols-[minmax(0,1.65fr)_minmax(280px,1fr)]">
          <ChartEmbed
            symbol={symbol}
            offline={offlineDemo}
            interval={interval === "1m" ? "1m" : "5m"}
          />
          <TradeSummary
            symbol={symbol}
            setup={setup}
            entry={entryForSymbol}
            plan={planView}
            budget={budgetForSymbol}
            risk={riskForSymbol}
            offline={offlineDemo}
            asOf={summaryAsOf}
          />
        </div>
      ) : null}

      {symbol ? <EvidenceFlow items={evidenceItems} /> : null}

      {symbol ? (
        <TimeMachineInsights
          symbol={symbol}
          offline={offlineDemo}
          planFlatBy={planView?.flat_by || null}
          planEntryTime={
            (planView as { entry_time?: string } | null)?.entry_time ||
            entryForSymbol?.entry?.trigger?.time ||
            null
          }
          onStatus={onTmStatus}
        />
      ) : null}

      {symbol ? (
        <details className="rounded border border-terminal-border bg-terminal-panel/20 open:bg-terminal-panel/30">
          <summary className="cursor-pointer px-3 py-2 font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            Explanations · missing data · technical brief
          </summary>
          <div className="border-t border-terminal-border px-3 py-2">
            <TechnicalBrief
              scannerHit={scannerHit}
              entry={entryForSymbol}
              plan={planView}
              budget={budgetForSymbol}
              risk={riskForSymbol}
              offline={offlineDemo}
            />
          </div>
        </details>
      ) : null}

      {stageError ? (
        <ErrorDisplay
          title={stageErrorCode ? `Stage failed (${stageErrorCode})` : "Stage failed"}
          error={stageError}
        />
      ) : null}

      {show("research") ? (
        <StageCard
          id="stage-research"
          step="Stage 1"
          title="Research context"
          api="GET /api/watchlist"
          state={researchState}
          open={openStages.research}
          onToggle={() => {
            setStageOpen("research", !openStages.research);
            setActiveStage("research");
          }}
        >
          {!symbol ? (
            <p className="text-sm text-terminal-muted">Bind a symbol to load optional scanner evidence.</p>
          ) : loadingWatchlist ? (
            <p className="text-sm text-terminal-muted">Loading watchlist…</p>
          ) : watchlistError ? (
            <ErrorDisplay title="Watchlist unavailable" error={watchlistError} />
          ) : scannerHit ? (
            <div className="space-y-3">
              <p className="text-sm text-terminal-text">
                Found in last saved workspace watchlist (mode {watchlist?.mode || "—"}, as-of{" "}
                {watchlist?.as_of || "—"}). This is chart-rule evidence, not a buy list.
              </p>
              <KvGrid
                rows={[
                  { k: "Ticker", v: scannerHit.symbol },
                  {
                    k: "Setups",
                    v: (scannerHit.setups || []).map((s) => setupLabel(s)).join(", ") || "—",
                  },
                  { k: "Last close / price", v: formatPrice(scannerHit.price) },
                  { k: "RSI", v: formatRsi(scannerHit.rsi ?? null) },
                  { k: "Volume", v: formatVolume(scannerHit.volume ?? null) },
                  {
                    k: "Source",
                    v: watchlist?.offline ? "Offline fixture watchlist" : "Workspace watchlist",
                    hint: watchlist?.source ? String(watchlist.source) : undefined,
                  },
                ]}
              />
              {setupExplain.known.map((rule) => (
                <div key={rule.label} className="rounded border border-terminal-border px-3 py-2 text-xs">
                  <p className="font-medium text-terminal-text">{rule.label}</p>
                  <p className="mt-1 text-terminal-muted">Rule: {rule.rule}</p>
                  <p className="mt-1 text-terminal-wait">Needs confirmation: {rule.needsConfirm}</p>
                </div>
              ))}
              <p className="text-xs text-terminal-muted">
                Missing from scanner: entry price, stop, target, size, risk verdict — run stages below
                explicitly.
              </p>
            </div>
          ) : (
            <div className="space-y-2 text-sm text-terminal-muted">
              <p>
                No watchlist hit for <span className="font-mono text-terminal-text">{symbol}</span>.
                You may still run entry/exit/size/risk for paper research.
              </p>
              <p>Do not invent scanner matches. Empty watchlist ≠ failed API when status was 404.</p>
            </div>
          )}
        </StageCard>
      ) : null}

      {show("entry") ? (
        <StageCard
          id="stage-entry"
          step="Stage 2"
          title="Entry confirmation"
          api="POST /api/entry/check"
          state={entryState}
          open={openStages.entry}
          onToggle={() => {
            setStageOpen("entry", !openStages.entry);
            setActiveStage("entry");
          }}
          footer={
            <button
              type="button"
              disabled={!symbol || busy === "entry"}
              onClick={() => void runEntry()}
              className="rounded border border-terminal-pass/40 bg-terminal-pass/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-pass hover:bg-terminal-pass/20 disabled:opacity-40"
            >
              {busy === "entry" ? "Checking…" : "Run entry check"}
            </button>
          }
        >
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Setup (orb | level)">
              <select
                className="field"
                value={setup}
                onChange={(e) => setSetup(e.target.value as EntrySetup)}
              >
                <option value="orb">orb</option>
                <option value="level">level</option>
              </select>
            </Field>
            <Field label="OR minutes">
              <input
                className="field"
                type="number"
                min={5}
                max={120}
                value={orMinutes}
                onChange={(e) => setOrMinutes(e.target.value)}
              />
            </Field>
            <Field label="Interval">
              <select
                className="field"
                value={interval}
                onChange={(e) => setInterval(e.target.value as "5m" | "1m")}
              >
                <option value="5m">5m</option>
                <option value="1m">1m</option>
              </select>
            </Field>
            {setup === "level" ? (
              <Field label="Level price">
                <input
                  className="field"
                  type="number"
                  step="0.01"
                  value={level}
                  onChange={(e) => setLevel(e.target.value)}
                />
              </Field>
            ) : (
              <Field label="Side">
                <input className="field" value="buy (longs only)" disabled />
              </Field>
            )}
          </div>
          <p className="text-xs text-terminal-muted">
            Original statuses: WAITING / TRIGGERED / EXPIRED. TRIGGERED is a bar-close rule — not an
            automatic BUY and not broker submission.
          </p>
          {entryForSymbol ? (
            <EntryResultView entry={entryForSymbol.entry} envelope={entryForSymbol} />
          ) : (
            <p className="text-sm text-terminal-muted">No entry check run yet for this symbol.</p>
          )}
        </StageCard>
      ) : null}

      {show("exit") ? (
        <StageCard
          id="stage-exit"
          step="Stage 3"
          title="Exit plan"
          api="POST /api/exit/plan · GET /api/plan"
          state={exitState}
          open={openStages.exit}
          onToggle={() => {
            setStageOpen("exit", !openStages.exit);
            setActiveStage("exit");
          }}
          footer={
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={!symbol || busy === "exit" || (!entryTriggered && !planForSymbol)}
                onClick={() => void runExit()}
                className="rounded border border-terminal-pass/40 bg-terminal-pass/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-pass hover:bg-terminal-pass/20 disabled:opacity-40"
              >
                {busy === "exit" ? "Planning…" : "Build exit plan"}
              </button>
              <button
                type="button"
                disabled={!symbol || busy === "exit"}
                onClick={() => void loadPlan()}
                className="rounded border border-terminal-border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text disabled:opacity-40"
              >
                Load workspace plan.json
              </button>
            </div>
          }
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Stop method">
              <select
                className="field"
                value={stopMethod}
                onChange={(e) => setStopMethod(e.target.value)}
              >
                {STOP_METHODS.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Target method">
              <select
                className="field"
                value={targetMethod}
                onChange={(e) => setTargetMethod(e.target.value)}
              >
                {TARGET_METHODS.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          {!entryTriggered ? (
            <p className="text-xs text-terminal-wait">
              Prerequisite: a TRIGGERED entry for {symbol || "—"} with opening-range high/low. Do not
              invent ORB levels. Waiting/expired blocks this stage.
            </p>
          ) : null}
          {exitForSymbol || planForSymbol ? (
            <PlanResultView
              plan={(exitForSymbol?.plan || planForSymbol)!}
              envelope={exitForSymbol || undefined}
            />
          ) : (
            <p className="text-sm text-terminal-muted">No plan calculated for this symbol yet.</p>
          )}
        </StageCard>
      ) : null}

      {show("budget") ? (
        <StageCard
          id="stage-budget"
          step="Stage 4"
          title="Position sizing"
          api="POST /api/budget/size"
          state={budgetState}
          open={openStages.budget}
          onToggle={() => {
            setStageOpen("budget", !openStages.budget);
            setActiveStage("budget");
          }}
          footer={
            <button
              type="button"
              disabled={!symbol || busy === "budget" || !(exitForSymbol || planForSymbol)}
              onClick={() => void runBudget()}
              className="rounded border border-terminal-pass/40 bg-terminal-pass/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-pass hover:bg-terminal-pass/20 disabled:opacity-40"
            >
              {busy === "budget" ? "Sizing…" : "Run position size"}
            </button>
          }
        >
          <p className="text-xs text-terminal-muted">
            Uses original trader-budget/size.py against workspace plan + config limits. Share count is
            not a recommendation to trade.
          </p>
          {budgetForSymbol ? (
            <BudgetResultView data={budgetForSymbol} />
          ) : (
            <p className="text-sm text-terminal-muted">
              {exitForSymbol || planForSymbol
                ? "Ready — run sizing explicitly."
                : "Unavailable until an exit plan exists for this symbol."}
            </p>
          )}
        </StageCard>
      ) : null}

      {show("risk") ? (
        <StageCard
          id="stage-risk"
          step="Stage 5"
          title="Risk check"
          api="POST /api/risk/check"
          state={riskState}
          open={openStages.risk}
          onToggle={() => {
            setStageOpen("risk", !openStages.risk);
            setActiveStage("risk");
          }}
          footer={
            <button
              type="button"
              disabled={!symbol || busy === "risk" || !budgetForSymbol}
              onClick={() => void runRisk()}
              className="rounded border border-terminal-pass/40 bg-terminal-pass/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-pass hover:bg-terminal-pass/20 disabled:opacity-40"
            >
              {busy === "risk" ? "Checking…" : "Run risk check"}
            </button>
          }
        >
          <p className="text-xs text-terminal-wait">
            A risk <strong>PASS</strong> means configured paper rules were satisfied — not that the
            trade will be profitable.
          </p>
          {riskForSymbol ? (
            <RiskResultView data={riskForSymbol} />
          ) : (
            <p className="text-sm text-terminal-muted">
              {budgetForSymbol
                ? "Ready — run risk check explicitly."
                : "Unavailable until position sizing wrote orders for this symbol."}
            </p>
          )}
        </StageCard>
      ) : null}

      {show("timemachine") ? (
        <StageCard
          id="stage-timemachine"
          step="Stage 6"
          title="Time Machine"
          api="POST /api/timemachine/run · GET /api/timemachine/latest"
          state={tmState}
          open={openStages.timemachine}
          onToggle={() => {
            setStageOpen("timemachine", !openStages.timemachine);
            setActiveStage("timemachine");
          }}
        >
          <p className="text-xs text-terminal-muted">
            Monte Carlo path odds and historical rule firings stay separate. Results appear in the
            insights panel above — this stage does not auto-run.
          </p>
          <KvGrid
            rows={[
              {
                k: "Artifact source",
                v: tmStatus?.source || "unavailable",
              },
              {
                k: "Created / as-of",
                v: tmStatus?.asOf || "unavailable",
              },
              {
                k: "Seed / window / until",
                v: `seed=${tmStatus?.seed ?? "unavailable"} · ±${tmStatus?.window ?? "unavailable"} · until=${tmStatus?.until ?? "unavailable"}`,
              },
              {
                k: "Verdict",
                v: tmStatus?.verdict || "unavailable",
              },
              {
                k: "Fixture vs live",
                v: tmStatus?.offlineFixture
                  ? "Offline fixture (not live Yahoo)"
                  : offlineDemo
                    ? "Workspace offline mode — artifact may still be missing"
                    : "Live / Yahoo path expected",
              },
            ]}
          />
          <p className="text-xs text-terminal-wait">
            Use Run TM in the insights panel or open the full Time Machine desk. Never treat MC % as
            probability-of-profit.
          </p>
        </StageCard>
      ) : null}

      <BeginnerGuide>
        <p>
          Follow stages in order. Changing the bound symbol clears later-stage results so stale
          TSLA plans cannot ride along with NVDA.
        </p>
        <p>
          Offline reel validates against the original Oct 19 2026 TSLA fixture. Live mode calls Yahoo
          through the unchanged engine — missing bars surface as API errors, not invented prices.
        </p>
        <p>
          Time Machine Monte Carlo and historical counts are shown side-by-side and never merged into
          a single confidence score.
        </p>
      </BeginnerGuide>
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
        {label}
      </span>
      {children}
    </label>
  );
}

function EntryResultView({
  entry,
  envelope,
}: {
  entry: EntryDocument;
  envelope: EntryCheckResponse;
}) {
  const status = String(entry.status || "—").toUpperCase();
  const tone =
    entry.status === "triggered" ? "pass" : entry.status === "waiting" ? "wait" : "block";
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge tone={tone}>{status}</StatusBadge>
        <span className="text-xs text-terminal-muted">{entry.reason || "—"}</span>
      </div>
      <KvGrid
        rows={[
          { k: "Symbol", v: entry.symbol || "—" },
          { k: "Setup", v: entry.setup || "—" },
          { k: "Phase", v: entry.phase || "—" },
          { k: "Data time", v: String(envelope.data_used?.data_time || entry.now || "—") },
          {
            k: "Trigger price",
            v: entry.trigger?.price != null ? formatPrice(entry.trigger.price) : "—",
          },
          { k: "Trigger time", v: entry.trigger?.time || "—" },
          { k: "Bar start", v: entry.trigger?.bar_start || "—" },
          {
            k: "OR high / low",
            v:
              entry.opening_range?.high != null && entry.opening_range?.low != null
                ? `${formatPrice(entry.opening_range.high)} / ${formatPrice(entry.opening_range.low)}`
                : "—",
          },
          {
            k: "Source",
            v: envelope.data_used?.offline
              ? `Offline · ${safePathLabel(String(envelope.data_used.offline))}`
              : entry.source || "Live / engine",
          },
        ]}
      />
      <EnvelopeMeta
        what={envelope.what}
        why={envelope.why}
        dataUsed={envelope.data_used}
        unconfirmed={envelope.unconfirmed}
        note={envelope.note}
        runId={envelope.run_id}
      />
      <p className="text-xs text-terminal-muted">
        Next: if TRIGGERED with OR levels, build an exit plan. If WAITING, inspect the forming bar /
        clock. If EXPIRED, do not force a plan.
      </p>
    </div>
  );
}

function PlanResultView({
  plan,
  envelope,
}: {
  plan: PlanDocument;
  envelope?: ExitPlanResponse;
}) {
  return (
    <div className="space-y-3">
      <KvGrid
        rows={[
          { k: "Symbol", v: plan.symbol || "—" },
          { k: "Entry", v: formatPrice(plan.entry) },
          { k: "Stop", v: formatPrice(plan.stop), hint: plan.stop_label || plan.stop_rule },
          { k: "Target", v: formatPrice(plan.target), hint: plan.target_label },
          {
            k: "Risk / share",
            v: plan.risk_per_share != null ? formatPrice(plan.risk_per_share) : "—",
          },
          {
            k: "Target R",
            v: plan.target_r != null ? String(plan.target_r) : "—",
          },
          { k: "Flat by", v: plan.flat_by || "—" },
          { k: "Reward:risk", v: plan.reward_risk != null ? String(plan.reward_risk) : "—" },
        ]}
      />
      {plan.stop_detail ? (
        <p className="font-mono text-[11px] text-terminal-muted">{plan.stop_detail}</p>
      ) : null}
      {plan.note ? <p className="text-xs text-terminal-wait">{plan.note}</p> : null}
      {envelope ? (
        <EnvelopeMeta
          what={envelope.what}
          why={envelope.why}
          dataUsed={envelope.data_used}
          unconfirmed={envelope.unconfirmed}
          note={envelope.note}
          runId={envelope.run_id}
        />
      ) : (
        <p className="text-xs text-terminal-muted">Loaded from workspace plan.json</p>
      )}
      <p className="text-xs text-terminal-muted">Next: run position sizing against this plan.</p>
    </div>
  );
}

function BudgetResultView({ data }: { data: BudgetSizeResponse }) {
  const labeled = data.budget.labeled || {};
  const upstream = (data.budget.upstream || {}) as Record<string, unknown>;
  const sizing = (upstream.sizing || upstream) as Record<string, unknown>;
  const shares = labeled.shares ?? sizing.qty;
  const notional = labeled.notional_usd ?? sizing.cost;
  const plannedRisk = labeled.planned_risk_usd ?? sizing.max_loss;
  return (
    <div className="space-y-3">
      <KvGrid
        rows={[
          { k: "Shares", v: shares != null ? String(shares) : "—" },
          {
            k: "Notional",
            v: notional != null ? `$${Number(notional).toLocaleString("en-US")}` : "—",
          },
          {
            k: "Planned risk $",
            v:
              plannedRisk != null
                ? `$${Number(plannedRisk).toLocaleString("en-US")}`
                : "—",
          },
          {
            k: "Binding limit",
            v: String(labeled.binding_limit ?? sizing.bound_by ?? "—"),
          },
          {
            k: "Max loss / trade",
            v:
              sizing.max_loss_per_trade_usd != null
                ? `$${String(sizing.max_loss_per_trade_usd)}`
                : "—",
            hint: "From trader/config.json",
          },
          {
            k: "Budget / cash avail",
            v:
              sizing.budget != null
                ? `$${String(sizing.budget)} / $${String(sizing.cash_available ?? "—")}`
                : "—",
          },
        ]}
      />
      <EnvelopeMeta
        what={data.what}
        why={data.why}
        dataUsed={data.data_used}
        unconfirmed={data.unconfirmed}
        note={data.note}
        runId={data.run_id}
      />
      <p className="text-xs text-terminal-muted">Next: run risk check on the sized orders.</p>
    </div>
  );
}

function RiskResultView({ data }: { data: RiskCheckResponse }) {
  const summary = data.risk.summary;
  const verdicts =
    summary?.verdicts ||
    ((data.risk.upstream as { results?: unknown[] } | undefined)?.results as
      | { verdict?: string; reasons?: string[]; info?: string[]; symbol?: string }[]
      | undefined) ||
    [];
  const allPass = summary?.all_pass ?? verdicts.every((v) => v.verdict === "PASS");

  return (
    <div className="space-y-3">
      <StatusBadge tone={allPass ? "pass" : "block"}>
        {allPass ? "PASS (rules only)" : "BLOCK"}
      </StatusBadge>
      <div className="overflow-x-auto rounded border border-terminal-border">
        <table className="w-full min-w-[520px] text-left text-sm">
          <thead className="bg-terminal-panel">
            <tr className="border-b border-terminal-border font-mono text-[10px] uppercase text-terminal-muted">
              <th className="px-3 py-2">Symbol</th>
              <th className="px-3 py-2">Verdict</th>
              <th className="px-3 py-2">Reasons</th>
              <th className="px-3 py-2">Info</th>
            </tr>
          </thead>
          <tbody>
            {verdicts.map((v, i) => (
              <tr key={i} className="border-b border-terminal-border/70">
                <td className="px-3 py-2 font-mono text-xs">{v.symbol || "—"}</td>
                <td className="px-3 py-2">
                  <StatusBadge tone={v.verdict === "PASS" ? "pass" : "block"}>
                    {v.verdict || "—"}
                  </StatusBadge>
                </td>
                <td className="px-3 py-2 text-xs text-terminal-muted">
                  {(v.reasons || []).join("; ") || "—"}
                </td>
                <td className="px-3 py-2 text-xs text-terminal-muted">
                  {(v.info || []).slice(0, 2).join(" · ") || "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <EnvelopeMeta
        what={data.what}
        why={data.why}
        dataUsed={data.data_used}
        unconfirmed={data.unconfirmed}
        note={data.note}
        runId={data.run_id}
      />
      <p className="text-xs text-terminal-muted">
        No brokerage actions from this desk. Tickets / live broker are later phases.
      </p>
    </div>
  );
}
