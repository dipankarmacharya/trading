/** Chart intervals / ranges mirrored from apps/api/app/charts.py ALLOWED. */
export const CHART_INTERVALS = ["1m", "5m", "15m", "1d"] as const;
export type ChartIntervalOption = (typeof CHART_INTERVALS)[number];

export const CHART_RANGES: Record<ChartIntervalOption, readonly string[]> = {
  "1m": ["1d", "5d"],
  "5m": ["1d", "5d", "1mo", "60d"],
  "15m": ["1d", "5d", "1mo", "60d"],
  "1d": ["1mo", "3mo", "6mo", "1y", "2y"],
};

export const CHART_DEFAULT_RANGE: Record<ChartIntervalOption, string> = {
  "1m": "1d",
  "5m": "1d",
  "15m": "5d",
  "1d": "3mo",
};

export const CHART_OFFLINE_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-entry/TSLA-2026-10-19-5m.json";

/** Overlay colors — observed vs proposed. */
export const LEVEL_COLORS: Record<string, string> = {
  or_high: "#8B95A5",
  or_low: "#8B95A5",
  entry: "#2DD4BF",
  stop: "#F04343",
  target: "#34D399",
};
