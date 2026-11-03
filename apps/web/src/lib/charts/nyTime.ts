/**
 * Display helpers for chart axis / crosshair labels.
 * Underlying candle `time` values stay Unix UTC instants — only labels change.
 * America/New_York via Intl handles EDT/EST (DST) from the timestamp itself.
 */

export function formatSessionClock(
  unixSec: number,
  timezone: string,
  opts?: { withDate?: boolean; withZone?: boolean },
): string {
  const tz = timezone || "America/New_York";
  const d = new Date(unixSec * 1000);
  if (Number.isNaN(d.getTime())) return "—";

  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    ...(opts?.withDate
      ? { year: "numeric", month: "2-digit", day: "2-digit" }
      : {}),
    hour: "numeric",
    minute: "2-digit",
    hour12: false,
    ...(opts?.withZone ? { timeZoneName: "short" } : {}),
  }).formatToParts(d);

  const get = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((p) => p.type === type)?.value ?? "";

  let hour = get("hour");
  if (hour === "24") hour = "00";
  const minute = get("minute");
  const clock = `${hour.padStart(2, "0")}:${minute}`;

  if (opts?.withDate) {
    const date = `${get("year")}-${get("month")}-${get("day")}`;
    const zone = opts.withZone ? ` ${get("timeZoneName")}` : "";
    return `${date} ${clock}${zone}`;
  }
  if (opts?.withZone) return `${clock} ${get("timeZoneName")}`.trim();
  return clock;
}

/** Lightweight Charts tickMarkFormatter — keeps UTCTimestamp data unchanged. */
export function makeTickMarkFormatter(timezone: string) {
  const tz = timezone || "America/New_York";
  return (time: unknown, _tickMarkType?: number, _locale?: string): string => {
    const unix = typeof time === "number" ? time : Number(time);
    if (!Number.isFinite(unix)) return "";
    return formatSessionClock(unix, tz);
  };
}

/** Crosshair time label in session timezone. */
export function makeTimeFormatter(timezone: string) {
  const tz = timezone || "America/New_York";
  return (time: unknown): string => {
    const unix = typeof time === "number" ? time : Number(time);
    if (!Number.isFinite(unix)) return "";
    return formatSessionClock(unix, tz, { withDate: true, withZone: true });
  };
}

export function tradeLevelPrices(levels: { price: number }[] | null | undefined): number[] {
  if (!levels?.length) return [];
  return levels
    .map((l) => Number(l.price))
    .filter((n) => Number.isFinite(n));
}

/** Expand OHLC range so stop/target/OR/entry stay visible without changing candles. */
export function expandRangeForLevels(
  minValue: number,
  maxValue: number,
  levels: number[],
  padRatio = 0.06,
): { minValue: number; maxValue: number } {
  let min = minValue;
  let max = maxValue;
  for (const p of levels) {
    min = Math.min(min, p);
    max = Math.max(max, p);
  }
  const span = Math.max(max - min, 1e-6);
  const pad = span * padRatio;
  return { minValue: min - pad, maxValue: max + pad };
}
