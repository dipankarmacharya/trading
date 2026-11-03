"use client";

import { useEffect, useRef, useState } from "react";
import {
  ColorType,
  CrosshairMode,
  LineStyle,
  createChart,
  type AutoscaleInfo,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import type { ChartCandle, ChartLevel, ChartOverlays } from "@/lib/api/types";
import { LEVEL_COLORS } from "@/lib/charts/constants";
import { findCandleTimeForClock } from "@/lib/charts/entryMarker";
import {
  expandRangeForLevels,
  makeTickMarkFormatter,
  makeTimeFormatter,
  tradeLevelPrices,
} from "@/lib/charts/nyTime";

export type OhlcReadout = {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
} | null;

function levelColor(id: string, kind: string): string {
  if (LEVEL_COLORS[id]) return LEVEL_COLORS[id];
  return kind === "proposed" ? "#F59E0B" : "#8B95A5";
}

export function CandlestickChart({
  candles,
  overlays,
  timezone,
  fitTradeLevels = true,
  onCrosshair,
}: {
  candles: ChartCandle[];
  overlays: ChartOverlays | null;
  timezone: string;
  /** When true, price scale expands to include OR/entry/stop/target. */
  fitTradeLevels?: boolean;
  onCrosshair?: (v: OhlcReadout) => void;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const priceLinesRef = useRef<IPriceLine[]>([]);
  const timezoneRef = useRef(timezone);
  const fitLevelsRef = useRef(fitTradeLevels);
  const overlayPricesRef = useRef<number[]>([]);
  const [ready, setReady] = useState(false);

  timezoneRef.current = timezone;
  fitLevelsRef.current = fitTradeLevels;
  overlayPricesRef.current = tradeLevelPrices(overlays?.levels);

  // Create chart once
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = createChart(el, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "#0a0d11" },
        textColor: "#8B95A5",
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "#1E2530" },
        horzLines: { color: "#1E2530" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: {
          color: "#8B95A5",
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: "#12161C",
        },
        horzLine: {
          color: "#8B95A5",
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: "#12161C",
        },
      },
      localization: {
        locale: "en-US",
        timeFormatter: makeTimeFormatter(timezoneRef.current),
      },
      rightPriceScale: {
        borderColor: "#1E2530",
        scaleMargins: { top: 0.08, bottom: 0.22 },
      },
      timeScale: {
        borderColor: "#1E2530",
        timeVisible: true,
        secondsVisible: false,
        tickMarkFormatter: makeTickMarkFormatter(timezoneRef.current),
      },
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true },
      handleScale: { axisPressedMouseMove: true, mouseWheel: true, pinch: true },
    });

    const candlesSeries = chart.addCandlestickSeries({
      upColor: "#2DD4BF",
      downColor: "#F04343",
      borderUpColor: "#2DD4BF",
      borderDownColor: "#F04343",
      wickUpColor: "#2DD4BF",
      wickDownColor: "#F04343",
      autoscaleInfoProvider: (original: () => AutoscaleInfo | null) => {
        const base = original();
        if (!base?.priceRange) return base;
        if (!fitLevelsRef.current || overlayPricesRef.current.length === 0) {
          return base;
        }
        const expanded = expandRangeForLevels(
          base.priceRange.minValue,
          base.priceRange.maxValue,
          overlayPricesRef.current,
        );
        return {
          ...base,
          priceRange: expanded,
        };
      },
    });

    const volumeSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
      color: "rgba(139, 149, 165, 0.35)",
    });
    chart.priceScale("").applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    });

    chartRef.current = chart;
    candleSeriesRef.current = candlesSeries;
    volumeSeriesRef.current = volumeSeries;
    setReady(true);

    return () => {
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      volumeSeriesRef.current = null;
      priceLinesRef.current = [];
      setReady(false);
    };
  }, []);

  // Keep formatters on the exchange/session timezone from the API (DST-aware).
  useEffect(() => {
    const chart = chartRef.current;
    if (!ready || !chart) return;
    chart.applyOptions({
      localization: {
        locale: "en-US",
        timeFormatter: makeTimeFormatter(timezone),
      },
      timeScale: {
        tickMarkFormatter: makeTickMarkFormatter(timezone),
      },
    });
  }, [timezone, ready]);

  // Data + overlays + crosshair
  useEffect(() => {
    const chart = chartRef.current;
    const candleSeries = candleSeriesRef.current;
    const volumeSeries = volumeSeriesRef.current;
    if (!ready || !chart || !candleSeries || !volumeSeries) return;

    // Unix UTCTimestamps unchanged — display formatters handle NY labels.
    const ohlc = candles.map((c) => ({
      time: c.time as UTCTimestamp,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    }));
    const vols = candles.map((c) => ({
      time: c.time as UTCTimestamp,
      value: c.volume,
      color:
        c.close >= c.open
          ? "rgba(45, 212, 191, 0.35)"
          : "rgba(240, 67, 67, 0.35)",
    }));
    candleSeries.setData(ohlc);
    volumeSeries.setData(vols);

    for (const pl of priceLinesRef.current) {
      try {
        candleSeries.removePriceLine(pl);
      } catch {
        /* series may be gone */
      }
    }
    priceLinesRef.current = [];

    const levels: ChartLevel[] = overlays?.levels || [];
    for (const lv of levels) {
      if (lv.price == null || Number.isNaN(Number(lv.price))) continue;
      const dashed = lv.kind === "proposed";
      const pl = candleSeries.createPriceLine({
        price: Number(lv.price),
        color: levelColor(lv.id, lv.kind),
        lineWidth: lv.id === "entry" ? 2 : 1,
        lineStyle: dashed ? LineStyle.Dashed : LineStyle.Solid,
        axisLabelVisible: true,
        title: `${lv.label}${dashed ? " (plan)" : ""}`,
      });
      priceLinesRef.current.push(pl);
    }

    // Prefer bar_start (10:10) candle; label with trigger clock (10:15 AM).
    const entry = overlays?.entry;
    const markerTime =
      findCandleTimeForClock(candles, entry?.bar_start || null, timezone) ??
      findCandleTimeForClock(candles, entry?.trigger_time || null, timezone);
    if (markerTime != null) {
      const labelBits = [
        entry?.bar_start ? `bar ${entry.bar_start}` : null,
        entry?.trigger_time ? `trigger ${entry.trigger_time}` : null,
      ].filter(Boolean);
      candleSeries.setMarkers([
        {
          time: markerTime as UTCTimestamp,
          position: "belowBar",
          color: "#2DD4BF",
          shape: "arrowUp",
          text: labelBits.length ? labelBits.join(" · ") : "Entry",
        },
      ]);
    } else {
      candleSeries.setMarkers([]);
    }

    chart.timeScale().fitContent();
    // Re-apply autoscale so Fit Trade Levels picks up new overlay prices.
    candleSeries.priceScale().applyOptions({ autoScale: true });

    const byTime = new Map(candles.map((c) => [c.time, c]));
    const handler = (param: {
      time?: unknown;
      seriesData: Map<unknown, unknown>;
    }) => {
      if (!onCrosshair) return;
      if (param.time == null) {
        onCrosshair(null);
        return;
      }
      const t = Number(param.time);
      const c = byTime.get(t);
      if (!c) {
        onCrosshair(null);
        return;
      }
      onCrosshair({
        time: c.time,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
        volume: c.volume,
      });
    };
    chart.subscribeCrosshairMove(handler as never);
    return () => {
      chart.unsubscribeCrosshairMove(handler as never);
    };
  }, [candles, overlays, timezone, ready, onCrosshair, fitTradeLevels]);

  return (
    <div className="relative h-full min-h-[320px] w-full">
      <div ref={containerRef} className="absolute inset-0" />
    </div>
  );
}
