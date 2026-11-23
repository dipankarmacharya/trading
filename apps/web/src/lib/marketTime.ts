/**
 * America/New_York wall-clock helpers for the trading terminal UI.
 * Midnight is always 00:xx:xx (never 24:xx:xx). Pure functions — safe to unit test.
 */

export const ET_ZONE = "America/New_York";

export type SessionPhase =
  | "weekend"
  | "pre_market"
  | "regular"
  | "after_hours"
  | "closed_overnight";

const WEEKDAY_MAP: Record<string, number> = {
  Sun: 0,
  Mon: 1,
  Tue: 2,
  Wed: 3,
  Thu: 4,
  Fri: 5,
  Sat: 6,
};

function dig(
  parts: Intl.DateTimeFormatPart[],
  type: Intl.DateTimeFormatPartTypes,
): string {
  return parts.find((p) => p.type === type)?.value ?? "00";
}

/** Normalize hour so midnight is 0 / "00", never 24. */
export function normalizeEtHour(raw: string | number): number {
  let h = typeof raw === "number" ? raw : Number(raw);
  if (!Number.isFinite(h)) h = 0;
  if (h === 24) h = 0;
  return h;
}

export function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

/**
 * Structured ET wall time from a Date.
 * Uses hourCycle h23 + an explicit 24→00 guard for engine quirks.
 */
export function etWallParts(now: Date = new Date()): {
  weekday: number;
  weekdayShort: string;
  hour: number;
  minute: number;
  second: number;
  minutesOfDay: number;
  time: string;
  date: string;
  label: string;
  zone: string;
} {
  const timeParts = new Intl.DateTimeFormat("en-US", {
    timeZone: ET_ZONE,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).formatToParts(now);

  const hour = normalizeEtHour(dig(timeParts, "hour"));
  const minute = Number(dig(timeParts, "minute"));
  const second = Number(dig(timeParts, "second"));
  const time = `${pad2(hour)}:${pad2(minute)}:${pad2(second)}`;

  const weekdayShort = new Intl.DateTimeFormat("en-US", {
    timeZone: ET_ZONE,
    weekday: "short",
  }).format(now);

  const date = new Intl.DateTimeFormat("en-US", {
    timeZone: ET_ZONE,
    weekday: "short",
    year: "numeric",
    month: "short",
    day: "2-digit",
  }).format(now);

  return {
    weekday: WEEKDAY_MAP[weekdayShort] ?? 0,
    weekdayShort,
    hour,
    minute,
    second,
    minutesOfDay: hour * 60 + minute,
    time,
    date,
    label: `${weekdayShort} ${time}`,
    zone: ET_ZONE,
  };
}

/** Header clock parts (MarketClock). */
export function etClockParts(now: Date = new Date()): {
  time: string;
  date: string;
  zone: string;
} {
  const w = etWallParts(now);
  return { time: w.time, date: w.date, zone: w.zone };
}

/** Compact ET clock used by session Phase hints. */
export function etClock(now: Date = new Date()): {
  weekday: number;
  minutes: number;
  label: string;
} {
  const w = etWallParts(now);
  return { weekday: w.weekday, minutes: w.minutesOfDay, label: w.label };
}

export function sessionPhase(now: Date = new Date()): {
  phase: SessionPhase;
  title: string;
  hint: string;
} {
  const { weekday, minutes, label } = etClock(now);
  if (weekday === 0 || weekday === 6) {
    return {
      phase: "weekend",
      title: "Weekend — market closed",
      hint: `${label} New York time · Practice with classroom data any time.`,
    };
  }
  if (minutes >= 9 * 60 + 30 && minutes < 16 * 60) {
    return {
      phase: "regular",
      title: "Market open",
      hint: `${label} New York time · Prices are moving now. Today's volume is still building.`,
    };
  }
  if (minutes >= 4 * 60 && minutes < 9 * 60 + 30) {
    return {
      phase: "pre_market",
      title: "Before the market opens",
      hint: `${label} New York time · A good time for a daily scan (the market opens at 9:30).`,
    };
  }
  if (minutes >= 16 * 60 && minutes < 20 * 60) {
    return {
      phase: "after_hours",
      title: "Market closed for the day",
      hint: `${label} New York time · Today's prices are final — a good time to review.`,
    };
  }
  return {
    phase: "closed_overnight",
    title: "Market closed (overnight)",
    hint: `${label} New York time · Practice with classroom data any time.`,
  };
}

/** Stable placeholders for SSR / pre-hydration. */
export const MARKET_TIME_PLACEHOLDERS = {
  time: "--:--:--",
  dateLine: "-- · ET",
  sessionTitle: "Market session (ET)",
  sessionHint: "Resolving America/New_York session…",
} as const;
