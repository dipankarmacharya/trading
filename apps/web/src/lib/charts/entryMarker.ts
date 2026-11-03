/**
 * Match engine bar_start / trigger display times (e.g. "10:10", "10:15 AM")
 * to a candle unix timestamp in the chart timezone. Uses real candle times only.
 */

function parseClock(raw: string | null | undefined): { h: number; m: number } | null {
  if (!raw) return null;
  const s = raw.trim();
  const m12 = s.match(/^(\d{1,2}):(\d{2})\s*(AM|PM)$/i);
  if (m12) {
    let h = Number(m12[1]);
    const m = Number(m12[2]);
    const ap = m12[3].toUpperCase();
    if (ap === "PM" && h < 12) h += 12;
    if (ap === "AM" && h === 12) h = 0;
    return { h, m };
  }
  const m24 = s.match(/^(\d{1,2}):(\d{2})$/);
  if (m24) return { h: Number(m24[1]), m: Number(m24[2]) };
  return null;
}

export function findCandleTimeForClock(
  candles: { time: number }[],
  clock: string | null | undefined,
  timezone: string,
): number | null {
  const parsed = parseClock(clock);
  if (!parsed || !candles.length) return null;

  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone || "America/New_York",
    hour: "numeric",
    minute: "2-digit",
    hour12: false,
  });

  // Prefer the last session day that has a matching bar (intraday reel).
  for (let i = candles.length - 1; i >= 0; i--) {
    const t = candles[i].time;
    const parts = fmt.formatToParts(new Date(t * 1000));
    const hour = Number(parts.find((p) => p.type === "hour")?.value);
    const minute = Number(parts.find((p) => p.type === "minute")?.value);
    // hour12:false still can yield "24" in some engines — normalize
    const h = hour === 24 ? 0 : hour;
    if (h === parsed.h && minute === parsed.m) return t;
  }
  return null;
}
