/** Chart timezone + trade-level fit helpers (no network). */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

function parseClock(raw) {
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

function formatSessionClock(unixSec, timezone, opts = {}) {
  const tz = timezone || "America/New_York";
  const d = new Date(unixSec * 1000);
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    ...(opts.withDate ? { year: "numeric", month: "2-digit", day: "2-digit" } : {}),
    hour: "numeric",
    minute: "2-digit",
    hour12: false,
    ...(opts.withZone ? { timeZoneName: "short" } : {}),
  }).formatToParts(d);
  const get = (type) => parts.find((p) => p.type === type)?.value ?? "";
  let hour = get("hour");
  if (hour === "24") hour = "00";
  const clock = `${hour.padStart(2, "0")}:${get("minute")}`;
  if (opts.withDate) {
    return `${get("year")}-${get("month")}-${get("day")} ${clock}${opts.withZone ? ` ${get("timeZoneName")}` : ""}`;
  }
  return opts.withZone ? `${clock} ${get("timeZoneName")}`.trim() : clock;
}

function expandRangeForLevels(minValue, maxValue, levels, padRatio = 0.06) {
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

function findCandleTimeForClock(candles, clock, timezone) {
  const parsed = parseClock(clock);
  if (!parsed || !candles.length) return null;
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone || "America/New_York",
    hour: "numeric",
    minute: "2-digit",
    hour12: false,
  });
  for (let i = candles.length - 1; i >= 0; i--) {
    const t = candles[i].time;
    const parts = fmt.formatToParts(new Date(t * 1000));
    let h = Number(parts.find((p) => p.type === "hour")?.value);
    const minute = Number(parts.find((p) => p.type === "minute")?.value);
    if (h === 24) h = 0;
    if (h === parsed.h && minute === parsed.m) return t;
  }
  return null;
}

assert.deepEqual(parseClock("10:15 AM"), { h: 10, m: 15 });
assert.deepEqual(parseClock("10:10"), { h: 10, m: 10 });

// Fixture first bar: 1792416600 = 13:30 UTC = 09:30 EDT
const FIRST = 1792416600;
assert.equal(formatSessionClock(FIRST, "America/New_York"), "09:30");
assert.match(formatSessionClock(FIRST, "America/New_York", { withZone: true }), /09:30 EDT/);
// Must NOT label as UTC wall clock
assert.notEqual(formatSessionClock(FIRST, "America/New_York"), "13:30");

const BAR_1010 = 1792419000;
const BAR_1015 = 1792419300;
assert.equal(formatSessionClock(BAR_1010, "America/New_York"), "10:10");
assert.equal(formatSessionClock(BAR_1015, "America/New_York"), "10:15");

const root = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const fixture = JSON.parse(
  readFileSync(
    join(
      root,
      "engine/day-trader-skill/tests/fixtures/trader-entry/TSLA-2026-10-19-5m.json",
    ),
    "utf8",
  ),
);
const stamps = fixture.chart.result[0].timestamp;
const candles = stamps.map((time) => ({ time }));
assert.equal(findCandleTimeForClock(candles, "10:10", "America/New_York"), BAR_1010);
assert.equal(findCandleTimeForClock(candles, "10:15 AM", "America/New_York"), BAR_1015);

// Raw unix unchanged vs NY label (display-only contract)
assert.equal(stamps[0], FIRST);
assert.equal(formatSessionClock(stamps[0], "America/New_York"), "09:30");

const fit = expandRangeForLevels(354.47, 366.07, [362.18, 354.47, 364.18, 358.32, 370.04]);
assert.ok(fit.maxValue >= 370.04, "target must fit in expanded range");
assert.ok(fit.minValue <= 354.47, "OR low must fit");

console.log("chart helpers ok");
