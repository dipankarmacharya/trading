"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useState } from "react";
import type { OhlcReadout } from "@/components/charts/CandlestickChart";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { api } from "@/lib/api/client";
import type { ChartResponse } from "@/lib/api/types";
import { CHART_OFFLINE_FIXTURE } from "@/lib/charts/constants";
import { formatSessionClock } from "@/lib/charts/nyTime";

const CandlestickChart = dynamic(
  () =>
    import("@/components/charts/CandlestickChart").then((m) => m.CandlestickChart),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-[280px] items-center justify-center text-xs text-terminal-muted">
        Loading chart…
      </div>
    ),
  },
);

export function ChartEmbed({
  symbol,
  offline = false,
  interval = "5m",
}: {
  symbol: string;
  offline?: boolean;
  interval?: "5m" | "1m" | "15m" | "1d";
}) {
  const [data, setData] = useState<ChartResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [ohlc, setOhlc] = useState<OhlcReadout>(null);
  const [fitTradeLevels, setFitTradeLevels] = useState(true);

  const load = useCallback(async () => {
    if (!symbol) return;
    setLoading(true);
    setError(null);
    const res = await api.chart(symbol, {
      interval: offline ? "5m" : interval,
      range: offline ? undefined : interval === "1d" ? "3mo" : "1d",
      offline: offline ? CHART_OFFLINE_FIXTURE : undefined,
      include_overlays: true,
      include_incomplete: false,
    });
    setLoading(false);
    if (!res.ok) {
      setData(null);
      setError(res.error.message);
      return;
    }
    setData(res.data);
  }, [symbol, offline, interval]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!symbol) return null;

  return (
    <section className="overflow-hidden rounded border border-terminal-border bg-terminal-panel/30">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-terminal-border px-3 py-2">
        <div>
          <h2 className="text-sm font-medium text-terminal-text">Price chart · {symbol}</h2>
          <p className="font-mono text-[10px] text-terminal-muted">
            GET /api/charts/{symbol}
            {data ? ` · ${data.source} · ${data.candle_count} bars` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 font-mono text-[10px] text-terminal-muted">
            <input
              type="checkbox"
              checked={fitTradeLevels}
              onChange={(e) => setFitTradeLevels(e.target.checked)}
            />
            Fit levels
          </label>
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="rounded border border-terminal-border px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text disabled:opacity-40"
          >
            {loading ? "…" : "Refresh"}
          </button>
          <Link
            href={`/charts/${encodeURIComponent(symbol)}`}
            className="rounded border border-terminal-pass/30 px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-terminal-pass hover:bg-terminal-pass/10"
          >
            Full chart
          </Link>
        </div>
      </div>
      {error ? (
        <div className="p-3">
          <ErrorDisplay title="Chart unavailable" error={error} />
        </div>
      ) : null}
      <div className="border-b border-terminal-border px-3 py-1 font-mono text-[10px] text-terminal-muted">
        {ohlc
          ? `${formatSessionClock(ohlc.time, data?.timezone || "America/New_York", { withZone: true })}  O ${ohlc.open.toFixed(2)} H ${ohlc.high.toFixed(2)} L ${ohlc.low.toFixed(2)} C ${ohlc.close.toFixed(2)}`
          : `Crosshair for OHLC · axis ${data?.timezone || "America/New_York"}`}
      </div>
      <div className="h-[300px]">
        {loading && !data ? (
          <div className="flex h-full items-center justify-center text-xs text-terminal-muted">
            Loading candles…
          </div>
        ) : data && data.candle_count > 0 ? (
          <CandlestickChart
            candles={data.candles}
            overlays={data.overlays}
            timezone={data.timezone}
            fitTradeLevels={fitTradeLevels}
            onCrosshair={setOhlc}
          />
        ) : data ? (
          <div className="flex h-full items-center justify-center text-xs text-terminal-muted">
            No complete candles.
          </div>
        ) : null}
      </div>
      {data?.overlays?.entry || data?.overlays?.plan ? (
        <div className="space-y-1 border-t border-terminal-border px-3 py-2 text-xs text-terminal-muted">
          {data.overlays.entry ? (
            <p>
              <span className="text-terminal-pass">Observed</span>{" "}
              {data.overlays.entry.setup || "entry"} · {data.overlays.entry.status || "—"}
              {data.overlays.entry.reason ? ` — ${data.overlays.entry.reason}` : ""}
            </p>
          ) : (
            <p>No entry overlay for this symbol in workspace.</p>
          )}
          {data.overlays.plan ? (
            <p>
              <span className="text-terminal-wait">Proposed</span> stop{" "}
              {data.overlays.plan.stop?.toFixed?.(2) ?? data.overlays.plan.stop} · target{" "}
              {data.overlays.plan.target?.toFixed?.(2) ?? data.overlays.plan.target}
              {data.overlays.plan.stop_label ? ` (${data.overlays.plan.stop_label})` : ""}
            </p>
          ) : (
            <p>No plan overlay — run exit plan after entry.</p>
          )}
        </div>
      ) : data ? (
        <p className="border-t border-terminal-border px-3 py-2 text-xs text-terminal-muted">
          Overlays appear when trader/entry.json and trader/plan.json match {symbol}.
        </p>
      ) : null}
    </section>
  );
}
