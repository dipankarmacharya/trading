"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { SkeletonTable } from "@/components/ui/Skeleton";
import { StatusBadge } from "@/components/ui/StatusBadge";
import {
  ScannerControls,
  type ScannerControlValues,
  type ScannerTab,
} from "@/components/scanner/ScannerControls";
import { ScannerDetailPanel } from "@/components/scanner/ScannerDetailPanel";
import {
  ScannerIntegrityBanner,
  type ScanIntegrity,
} from "@/components/scanner/ScannerIntegrityBanner";
import { ScannerJobStatus } from "@/components/scanner/ScannerJobStatus";
import { ScannerResultsTable } from "@/components/scanner/ScannerResultsTable";
import { isTerminalStatus, useJobPoller } from "@/hooks/useJobPoller";
import { api } from "@/lib/api/client";
import type {
  JobSummary,
  ScanDocument,
  ScanHit,
  ScannerJobResult,
} from "@/lib/api/types";
import { parseSymbolsInput } from "@/lib/scanner/derive";
import { useMarketSession } from "@/hooks/useHydratedMarketTime";
import { invalidateUniverseCache } from "@/lib/hooks/useUniverseSymbols";
import { MARKET_TIME_PLACEHOLDERS } from "@/lib/marketTime";
import { formatTimestamp } from "@/lib/format";

const OFFLINE_DAILY =
  "engine/day-trader-skill/tests/fixtures/trader-scanner/daily-spark-2026-10-19.json";
const OFFLINE_ORB =
  "engine/day-trader-skill/tests/fixtures/trader-scanner/wall5m-2026-10-19.json.gz";
const OFFLINE_UNIVERSE =
  "engine/day-trader-skill/tests/fixtures/trader-scanner/symdir";

const defaultControls: ScannerControlValues = {
  symbols: "",
  limit: "",
  minPrice: "5",
  minVolume: "",
  orMinutes: "15",
  maxConfirm: "200",
  at: "",
  offlineDemo: false,
};

function asJobResult(job: JobSummary | null): ScannerJobResult | null {
  if (!job?.result || typeof job.result !== "object") return null;
  return job.result as ScannerJobResult;
}

export function ScannerWorkbench() {
  const [tab, setTab] = useState<ScannerTab>("daily");
  const [controls, setControls] = useState<ScannerControlValues>(defaultControls);
  const session = useMarketSession(30_000);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [loadingWatchlist, setLoadingWatchlist] = useState(true);

  /** Authoritative current scan from the latest finished job (or null). */
  const [currentScan, setCurrentScan] = useState<ScanDocument | null>(null);
  const [currentMeta, setCurrentMeta] = useState<{
    zeroMatches: boolean;
    partial: boolean;
    failed: boolean;
    finishedAt: string | null;
    scanId: string | null;
    promoteReason?: string;
    mode: string;
  } | null>(null);

  /** Workspace watchlist (may be preserved across zero-hit runs). */
  const [watchlist, setWatchlist] = useState<ScanDocument | null>(null);
  const [watchlistError, setWatchlistError] = useState<string | null>(null);
  const [historyAsOf, setHistoryAsOf] = useState<string | null>(null);

  const [selected, setSelected] = useState<ScanHit | null>(null);
  const { job, error: pollError, watch, stop, setJob } = useJobPoller(800);
  const [cancelling, setCancelling] = useState(false);

  const busy = Boolean(job && !isTerminalStatus(job.status));

  const refreshWatchlist = useCallback(async () => {
    setLoadingWatchlist(true);
    const res = await api.watchlist();
    if (!res.ok) {
      if (res.error.status === 404) {
        setWatchlist(null);
        setWatchlistError(null);
      } else {
        setWatchlistError(res.error.message);
      }
    } else {
      setWatchlist(res.data.watchlist);
      setWatchlistError(null);
    }
    setLoadingWatchlist(false);
  }, []);

  const refreshHistoryStamp = useCallback(async () => {
    const res = await api.historyScans({ limit: 1 });
    if (res.ok && res.data.scans[0]) {
      const s = res.data.scans[0];
      setHistoryAsOf(s.data_as_of || s.finished_at || s.created_at);
    }
  }, []);

  useEffect(() => {
    void refreshWatchlist();
    void refreshHistoryStamp();
  }, [refreshHistoryStamp, refreshWatchlist]);

  // When a watched job finishes, adopt its scan document as current.
  useEffect(() => {
    if (!job || !isTerminalStatus(job.status)) return;
    const result = asJobResult(job);
    if (job.status === "completed" && result) {
      setCurrentScan(result.scan || { hits: [], mode: tab, as_of: undefined });
      setCurrentMeta({
        zeroMatches: Boolean(result.zero_matches),
        partial: Boolean(result.partial),
        failed: false,
        finishedAt: job.finished_at,
        scanId: result.scan_id || null,
        promoteReason: result.promote?.reason,
        mode: result.scan?.mode || tab,
      });
      setSelected(null);
      void refreshWatchlist();
      void refreshHistoryStamp();
      if (job.kind === "universe" || String(job.kind || "").includes("universe")) {
        invalidateUniverseCache();
      }
      if (result.zero_matches) {
        setNotice(
          "Scan completed with zero matches. Showing the empty current result — not older watchlist hits.",
        );
      } else if (result.partial) {
        setNotice(
          "Scan completed with PARTIAL confirmation (max-confirm cap). Treat unconfirmed names as incomplete.",
        );
      } else {
        setNotice(`Scan completed · ${result.scan?.hits?.length ?? 0} hit(s).`);
      }
    } else if (job.status === "failed" || job.status === "interrupted") {
      setCurrentMeta({
        zeroMatches: false,
        partial: false,
        failed: true,
        finishedAt: job.finished_at,
        scanId: null,
        mode: tab,
      });
      setNotice(null);
      setActionError(
        (job.error && typeof job.error === "object" && "message" in job.error
          ? String((job.error as { message?: string }).message)
          : null) || `Job ${job.status}`,
      );
    } else if (job.status === "cancelled") {
      setNotice("Scan cancelled. Prior completed results are unchanged.");
    }
  }, [job, refreshHistoryStamp, refreshWatchlist, tab]);

  const displayHits: ScanHit[] = useMemo(() => {
    // Prefer authoritative current scan from this session's completed job.
    if (currentMeta && !currentMeta.failed) {
      if (currentMeta.zeroMatches) return [];
      return currentScan?.hits || [];
    }
    // No completed job yet this session: show watchlist if present, marked stale/saved.
    if (currentScan?.hits) return currentScan.hits;
    return watchlist?.hits || [];
  }, [currentMeta, currentScan, watchlist]);

  const integrity: { kind: ScanIntegrity; message: string; asOf?: string | null } =
    useMemo(() => {
      if (busy) {
        return {
          kind: "idle",
          message: "Scanner job is queued or running — not completed yet.",
          asOf: null,
        };
      }
      if (currentMeta?.failed) {
        return {
          kind: "failed",
          message: "Last scan attempt failed. Market data or tool error — not a zero-hit result.",
          asOf: currentMeta.finishedAt,
        };
      }
      if (currentMeta?.zeroMatches) {
        return {
          kind: "zero_hits",
          message:
            "Successful scan with zero matches. Workspace watchlist may still hold a prior successful promote (not shown as current).",
          asOf: currentScan?.as_of || currentMeta.finishedAt,
        };
      }
      if (currentMeta?.partial) {
        return {
          kind: "partial",
          message: "Completed with PARTIAL ORB confirmation. Some candidates were not stage-2 confirmed.",
          asOf: currentScan?.as_of,
        };
      }
      if (currentMeta && (currentScan?.hits?.length || 0) > 0) {
        return {
          kind: "matches",
          message: "Successful scan with matches from the original trader-scanner engine.",
          asOf: currentScan?.as_of,
        };
      }
      if (watchlist?.hits?.length) {
        return {
          kind: "stale_watchlist",
          message:
            "Showing last saved workspace watchlist (not necessarily from this session). Run a scan to refresh the current result.",
          asOf: watchlist.as_of,
        };
      }
      if (!watchlist && !currentScan) {
        return {
          kind: "no_scan",
          message: "You haven't run a scan yet.",
          asOf: historyAsOf,
        };
      }
      return {
        kind: "idle",
        message: "Ready to run a scan against the local FastAPI scanner endpoints.",
        asOf: historyAsOf,
      };
    }, [busy, currentMeta, currentScan, watchlist, historyAsOf]);

  const buildBody = useCallback(() => {
    const symbols = parseSymbolsInput(controls.symbols);
    const limit = controls.limit ? Number(controls.limit) : undefined;
    const min_price = controls.minPrice === "" ? undefined : Number(controls.minPrice);
    const min_volume =
      controls.minVolume === ""
        ? tab === "daily"
          ? 1_000_000
          : 0
        : Number(controls.minVolume);

    const base = {
      ...(symbols.length ? { symbols: symbols.join(",") } : {}),
      ...(limit && Number.isFinite(limit) ? { limit } : {}),
      ...(min_price != null && Number.isFinite(min_price) ? { min_price } : {}),
      ...(min_volume != null && Number.isFinite(min_volume) ? { min_volume } : {}),
      timeout_sec: 600,
    };

    if (tab === "daily") {
      return {
        ...base,
        ...(controls.offlineDemo
          ? { offline: OFFLINE_DAILY, now: "2026-10-19 09:00", min_price: 0, min_volume: 0 }
          : {}),
      };
    }
    return {
      ...base,
      or_minutes: Number(controls.orMinutes) || 15,
      max_confirm:
        controls.maxConfirm === "" ? 200 : Number(controls.maxConfirm),
      ...(controls.at.trim() ? { at: controls.at.trim() } : {}),
      ...(controls.offlineDemo
        ? {
            offline: OFFLINE_ORB,
            now: "2026-10-19 10:15",
            at: controls.at.trim() || "10:15",
            min_price: 0,
            max_confirm: Number(controls.maxConfirm) || 50,
          }
        : {}),
    };
  }, [controls, tab]);

  const startJob = useCallback(
    async (kind: "daily" | "orb" | "universe") => {
      setActionError(null);
      setNotice(null);
      stop();
      setJob(null);

      const enqueue =
        kind === "universe"
          ? api.scannerUniverse(
              controls.offlineDemo
                ? { offline: OFFLINE_UNIVERSE, timeout_sec: 120 }
                : { timeout_sec: 120 },
            )
          : kind === "daily"
            ? api.scannerDaily(buildBody())
            : api.scannerOrb(buildBody());

      const res = await enqueue;
      if (!res.ok) {
        setActionError(res.error.message);
        return;
      }
      setNotice(`Queued ${res.data.job.kind} · ${res.data.job_id.slice(0, 8)}…`);
      await watch(res.data.job_id);
    },
    [buildBody, controls.offlineDemo, setJob, stop, watch],
  );

  const onCancel = useCallback(async () => {
    if (!job) return;
    setCancelling(true);
    const res = await api.cancelJob(job.id);
    setCancelling(false);
    if (!res.ok) {
      setActionError(res.error.message);
      return;
    }
    setJob(res.data.job);
  }, [job, setJob]);

  const displayMode =
    currentMeta?.mode || currentScan?.mode || watchlist?.mode || tab;

  return (
    <div className="space-y-4">
      <PageHeader
        title="Find Stocks"
        subtitle="Step 1 · Check thousands of stocks for chart patterns. A match means “worth a closer look” — it is not a buy list."
        badges={
          <>
            <StatusBadge tone="pass">Live</StatusBadge>
            <StatusBadge tone="muted">Paper</StatusBadge>
          </>
        }
        meta={
          <div className="font-mono text-[10px] text-terminal-muted">
            Last history as-of {formatTimestamp(historyAsOf)}
          </div>
        }
      />

      <ScannerControls
        tab={tab}
        onTab={(t) => {
          if (!busy) setTab(t);
        }}
        values={controls}
        onChange={(patch) => setControls((c) => ({ ...c, ...patch }))}
        busy={busy}
        onRun={() => void startJob(tab)}
        onUniverse={() => void startJob("universe")}
        sessionTitle={session?.title ?? MARKET_TIME_PLACEHOLDERS.sessionTitle}
        sessionHint={session?.hint ?? MARKET_TIME_PLACEHOLDERS.sessionHint}
      />

      <ScannerJobStatus job={job} onCancel={() => void onCancel()} cancelling={cancelling} />

      {actionError ? <ErrorDisplay title="Scanner request failed" error={actionError} /> : null}
      {pollError ? <ErrorDisplay title="Job polling failed" error={pollError} /> : null}
      {watchlistError ? (
        <ErrorDisplay title="Watchlist load failed" error={watchlistError} />
      ) : null}
      {notice ? (
        <p className="rounded border border-terminal-border/80 px-3 py-2 text-xs text-terminal-muted">
          {notice}
        </p>
      ) : null}

      <ScannerIntegrityBanner
        integrity={integrity.kind}
        message={integrity.message}
        asOf={integrity.asOf}
      />

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-3">
          {loadingWatchlist && !displayHits.length && !currentMeta ? (
            <SkeletonTable rows={6} />
          ) : (
            <ScannerResultsTable
              hits={displayHits}
              selectedSymbol={selected?.symbol || null}
              onSelect={setSelected}
              mode={String(displayMode)}
            />
          )}
        </div>
        <ScannerDetailPanel
          hit={selected}
          mode={String(displayMode)}
          scanAsOf={
            currentMeta?.zeroMatches
              ? currentScan?.as_of
              : currentScan?.as_of || watchlist?.as_of
          }
          onClose={() => setSelected(null)}
        />
      </div>

      <BeginnerGuide>
        <p>
          <strong>Daily scan</strong> looks at yesterday&apos;s closing prices — run it before the
          market opens. <strong>Opening range breakout</strong> watches the first minutes after
          9:30am for a stock breaking above its early high — run it after the open.
        </p>
        <p>
          Click any stock in the results to see why it matched. Then go to{" "}
          <strong>Plan a Trade</strong> (step 2) to work out an entry, stop-loss and target for it.
          Sorting or filtering the list only changes what you see — the scanner&apos;s results stay the same.
        </p>
      </BeginnerGuide>
    </div>
  );
}
