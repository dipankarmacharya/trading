"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChartExplanation } from "@/components/charts/ChartExplanation";
import type { OhlcReadout } from "@/components/charts/CandlestickChart";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { SymbolPicker } from "@/components/ui/SymbolPicker";
import { api } from "@/lib/api/client";
import type { ChartResponse } from "@/lib/api/types";
import {
  CHART_DEFAULT_RANGE,
  CHART_INTERVALS,
  CHART_OFFLINE_FIXTURE,
  CHART_RANGES,
  type ChartIntervalOption,
} from "@/lib/charts/constants";
import { formatSessionClock } from "@/lib/charts/nyTime";

const CandlestickChart = dynamic(
  () =>
    import("@/components/charts/CandlestickChart").then((m) => m.CandlestickChart),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full min-h-[320px] items-center justify-center text-sm text-terminal-muted">
        Loading chart engine…
      </div>
    ),
  },
);

function normalizeSymbol(raw: string): string {
  return raw.trim().toUpperCase().replace(/[^A-Z.]/g, "");
}

function formatOhlc(v: OhlcReadout, timezone: string): string {
  if (!v) return "—";
  const t = formatSessionClock(v.time, timezone, { withZone: true });
  return `${t}  O ${v.open.toFixed(2)}  H ${v.high.toFixed(2)}  L ${v.low.toFixed(2)}  C ${v.close.toFixed(2)}  V ${v.volume.toLocaleString()}`;
}

export function ChartWorkbench({ initialSymbol }: { initialSymbol?: string }) {
  const bootSymbol = normalizeSymbol(initialSymbol || "TSLA");
  const [symbolInput, setSymbolInput] = useState(bootSymbol || "TSLA");
  const [symbol, setSymbol] = useState(bootSymbol);
  const [interval, setInterval] = useState<ChartIntervalOption>("5m");
  const [range, setRange] = useState(CHART_DEFAULT_RANGE["5m"]);
  const [offline, setOffline] = useState(bootSymbol === "TSLA" || !bootSymbol);
  const [includeOverlays, setIncludeOverlays] = useState(true);
  const [includeIncomplete, setIncludeIncomplete] = useState(false);
  const [fitTradeLevels, setFitTradeLevels] = useState(true);

  const [data, setData] = useState<ChartResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  // Auto-load when URL/prop provides a symbol — avoid empty "Bind a symbol" flash.
  const [loading, setLoading] = useState(Boolean(bootSymbol));
  const [ohlc, setOhlc] = useState<OhlcReadout>(null);
  const [fetchedAt, setFetchedAt] = useState<string | null>(null);
  const fetchGen = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  const ranges = useMemo(() => CHART_RANGES[interval], [interval]);

  // Keep workbench in sync when navigating /charts → /charts/TSLA (or symbol changes).
  useEffect(() => {
    const next = normalizeSymbol(initialSymbol || "");
    if (!next) return;
    setSymbolInput(next);
    setSymbol((prev) => (prev === next ? prev : next));
    if (next === "TSLA") setOffline(true);
  }, [initialSymbol]);

  useEffect(() => {
    if (!ranges.includes(range)) {
      setRange(CHART_DEFAULT_RANGE[interval]);
    }
  }, [interval, range, ranges]);

  const load = useCallback(async () => {
    const sym = normalizeSymbol(symbol);
    if (!sym) {
      setError("Enter a valid symbol");
      setErrorCode("validation");
      setData(null);
      setLoading(false);
      return;
    }
    fetchGen.current += 1;
    const gen = fetchGen.current;
    if (abortRef.current) {
      try {
        abortRef.current.abort();
      } catch {
        /* ignore */
      }
    }
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError(null);
    setErrorCode(null);
    const res = await api.chart(
      sym,
      {
        interval,
        range: offline ? undefined : range,
        offline: offline ? CHART_OFFLINE_FIXTURE : undefined,
        include_overlays: includeOverlays,
        include_incomplete: includeIncomplete,
      },
      { signal: controller.signal },
    );
    if (gen !== fetchGen.current) return;
    if (!res.ok && res.error.code === "aborted") return;
    setFetchedAt(res.fetchedAt);
    setLoading(false);
    if (!res.ok) {
      setData(null);
      setError(res.error.message);
      setErrorCode(res.error.code || null);
      return;
    }
    setData(res.data);
  }, [symbol, interval, range, offline, includeOverlays, includeIncomplete]);

  useEffect(() => {
    if (!symbol) return;
    void load();
  }, [load, symbol]);

  const bind = () => {
    const next = normalizeSymbol(symbolInput);
    if (typeof window !== "undefined" && next) {
      window.history.replaceState(null, "", `/charts/${encodeURIComponent(next)}`);
    }
    if (next === symbol) {
      void load();
      return;
    }
    setSymbol(next);
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title={symbol ? `${symbol} chart` : "Charts"}
        subtitle="Read-only OHLCV from Yahoo v8 (same family as trader-entry). Overlays come only from workspace entry/plan — never invented."
        badges={
          <>
            <StatusBadge tone="pass">Phase 3.1</StatusBadge>
            {data?.source === "offline" ? (
              <StatusBadge tone="wait">Offline fixture</StatusBadge>
            ) : data ? (
              <StatusBadge tone="neutral">Yahoo live path</StatusBadge>
            ) : null}
          </>
        }
        meta={
          <div className="font-mono text-[10px] text-terminal-muted">
            GET /api/charts/{"{symbol}"}
            {fetchedAt ? <div className="mt-0.5">Fetched {fetchedAt}</div> : null}
          </div>
        }
      />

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
                if (!next) return;
                if (typeof window !== "undefined") {
                  window.history.replaceState(
                    null,
                    "",
                    `/charts/${encodeURIComponent(next)}`,
                  );
                }
                if (next === "TSLA") setOffline(true);
                if (next === symbol) void load();
                else setSymbol(next);
              }}
            />
          </label>
          <button
            type="button"
            onClick={bind}
            className="rounded border border-terminal-pass/40 bg-terminal-pass/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-pass hover:bg-terminal-pass/20"
          >
            Load
          </button>
          <label className="block space-y-1">
            <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
              Interval
            </span>
            <select
              className="field w-auto"
              value={interval}
              onChange={(e) => setInterval(e.target.value as ChartIntervalOption)}
            >
              {CHART_INTERVALS.map((iv) => (
                <option key={iv} value={iv}>
                  {iv}
                </option>
              ))}
            </select>
          </label>
          <label className="block space-y-1">
            <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
              Range
            </span>
            <select
              className="field w-auto"
              value={range}
              disabled={offline}
              onChange={(e) => setRange(e.target.value)}
            >
              {ranges.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 pb-1.5 text-xs text-terminal-muted">
            <input
              type="checkbox"
              checked={offline}
              onChange={(e) => {
                setOffline(e.target.checked);
                if (e.target.checked) {
                  setInterval("5m");
                  setSymbolInput("TSLA");
                  setSymbol("TSLA");
                }
              }}
            />
            Offline TSLA 5m fixture
          </label>
          <label className="flex items-center gap-2 pb-1.5 text-xs text-terminal-muted">
            <input
              type="checkbox"
              checked={includeOverlays}
              onChange={(e) => setIncludeOverlays(e.target.checked)}
            />
            Workspace overlays
          </label>
          <label className="flex items-center gap-2 pb-1.5 text-xs text-terminal-muted">
            <input
              type="checkbox"
              checked={includeIncomplete}
              onChange={(e) => setIncludeIncomplete(e.target.checked)}
            />
            Include incomplete bar
          </label>
          <label className="flex items-center gap-2 pb-1.5 text-xs text-terminal-muted">
            <input
              type="checkbox"
              checked={fitTradeLevels}
              onChange={(e) => setFitTradeLevels(e.target.checked)}
            />
            Fit trade levels
          </label>
          <button
            type="button"
            disabled={loading}
            onClick={() => void load()}
            className="rounded border border-terminal-border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text disabled:opacity-40"
          >
            {loading ? "Refreshing…" : "Refresh"}
          </button>
          {symbol ? (
            <Link
              href={`/analyze?symbol=${encodeURIComponent(symbol)}`}
              className="rounded border border-terminal-border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
            >
              Analyze {symbol}
            </Link>
          ) : null}
          {symbol ? (
            <Link
              href={`/timemachine?symbol=${encodeURIComponent(symbol)}`}
              className="rounded border border-terminal-border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text"
            >
              Time Machine
            </Link>
          ) : null}
        </div>
      </section>

      {error ? (
        <ErrorDisplay
          title={errorCode ? `Chart failed (${errorCode})` : "Chart failed"}
          error={error}
        />
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="flex min-h-[420px] flex-col overflow-hidden rounded border border-terminal-border bg-[#0a0d11]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-terminal-border px-3 py-2">
            <div className="font-mono text-[11px] text-terminal-text">
              {formatOhlc(ohlc, data?.timezone || "America/New_York")}
            </div>
            <div className="font-mono text-[10px] text-terminal-muted">
              Axis = {data?.timezone || "America/New_York"} · scroll zoom · drag pan
            </div>
          </div>
          <div className="relative min-h-[360px] flex-1">
            {loading && !data ? (
              <div className="flex h-full min-h-[360px] items-center justify-center text-sm text-terminal-muted">
                Loading candles…
              </div>
            ) : data && data.candle_count === 0 ? (
              <div className="flex h-full min-h-[360px] flex-col items-center justify-center gap-2 px-4 text-center text-sm text-terminal-muted">
                <p>No complete candles in this window.</p>
                <p className="text-xs">
                  Dropped: {JSON.stringify(data.dropped)}. Try another range or include incomplete.
                </p>
              </div>
            ) : data ? (
              <CandlestickChart
                candles={data.candles}
                overlays={includeOverlays ? data.overlays : null}
                timezone={data.timezone}
                fitTradeLevels={fitTradeLevels}
                onCrosshair={setOhlc}
              />
            ) : loading ? (
              <div className="flex h-full min-h-[360px] items-center justify-center text-sm text-terminal-muted">
                Loading candles…
              </div>
            ) : !error ? (
              <div className="flex h-full min-h-[360px] items-center justify-center text-sm text-terminal-muted">
                Enter a symbol and press Load, or open /charts/TSLA for the offline fixture.
              </div>
            ) : null}
            {loading && data ? (
              <div className="pointer-events-none absolute right-3 top-3 rounded border border-terminal-border bg-terminal-panel/90 px-2 py-1 font-mono text-[10px] text-terminal-muted">
                Refreshing…
              </div>
            ) : null}
          </div>
          {data?.overlays?.levels?.length ? (
            <div className="flex flex-wrap gap-2 border-t border-terminal-border px-3 py-2">
              {data.overlays.levels.map((lv) => (
                <span
                  key={lv.id}
                  className="rounded border border-terminal-border px-2 py-0.5 font-mono text-[10px] text-terminal-muted"
                >
                  {lv.label} {lv.price.toFixed(2)}{" "}
                  <span className={lv.kind === "proposed" ? "text-terminal-wait" : "text-terminal-pass"}>
                    {lv.kind}
                  </span>
                </span>
              ))}
            </div>
          ) : null}
        </div>

        <ChartExplanation data={data} overlays={data?.overlays || null} />
      </div>
    </div>
  );
}
