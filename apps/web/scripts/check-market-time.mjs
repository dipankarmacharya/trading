/** Midnight + session-boundary assertions for America/New_York market time. */
import assert from "node:assert/strict";

const ET_ZONE = "America/New_York";
const WEEKDAY_MAP = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };

function dig(parts, type) {
  return parts.find((p) => p.type === type)?.value ?? "00";
}

function normalizeEtHour(raw) {
  let h = typeof raw === "number" ? raw : Number(raw);
  if (!Number.isFinite(h)) h = 0;
  if (h === 24) h = 0;
  return h;
}

function pad2(n) {
  return String(n).padStart(2, "0");
}

function etWallParts(now) {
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
  return {
    weekday: WEEKDAY_MAP[weekdayShort] ?? 0,
    minutesOfDay: hour * 60 + minute,
    time,
    label: `${weekdayShort} ${time}`,
  };
}

function sessionPhase(now) {
  const { weekday, minutesOfDay: minutes, label } = etWallParts(now);
  if (weekday === 0 || weekday === 6) {
    return { phase: "weekend", hint: `${label} ET · Cash market closed.` };
  }
  if (minutes >= 9 * 60 + 30 && minutes < 16 * 60) {
    return { phase: "regular", hint: `${label} ET · In-session` };
  }
  if (minutes >= 4 * 60 && minutes < 9 * 60 + 30) {
    return { phase: "pre_market", hint: `${label} ET · Pre-market` };
  }
  if (minutes >= 16 * 60 && minutes < 20 * 60) {
    return { phase: "after_hours", hint: `${label} ET · After hours` };
  }
  return { phase: "closed_overnight", hint: `${label} ET · Cash session closed.` };
}

// Midnight EST / EDT
const midnightEST = new Date("2024-01-01T05:00:00.000Z"); // Mon 00:00 EST
const midnightEDT = new Date("2024-07-01T04:00:00.000Z"); // Mon 00:00 EDT
assert.equal(etWallParts(midnightEST).time, "00:00:00");
assert.equal(etWallParts(midnightEDT).time, "00:00:00");
assert.ok(!etWallParts(midnightEST).time.startsWith("24"));
assert.ok(!sessionPhase(midnightEST).hint.includes("24:"));

// Legacy hour12:false often emits 24 at midnight — document the bug we fixed
const legacy = midnightEST.toLocaleTimeString("en-US", {
  timeZone: ET_ZONE,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});
assert.ok(legacy.startsWith("24:") || legacy.startsWith("00:"));

// Session boundaries (weekday Monday)
// 2024-01-02 09:00 ET = 14:00 UTC
assert.equal(sessionPhase(new Date("2024-01-02T14:00:00.000Z")).phase, "pre_market");
// 09:30 ET open
assert.equal(sessionPhase(new Date("2024-01-02T14:30:00.000Z")).phase, "regular");
// 15:59 ET still regular
assert.equal(sessionPhase(new Date("2024-01-02T20:59:00.000Z")).phase, "regular");
// 16:00 ET after hours
assert.equal(sessionPhase(new Date("2024-01-02T21:00:00.000Z")).phase, "after_hours");
// 20:00 ET overnight
assert.equal(sessionPhase(new Date("2024-01-03T01:00:00.000Z")).phase, "closed_overnight");
// Saturday
assert.equal(sessionPhase(new Date("2024-01-06T15:00:00.000Z")).phase, "weekend");

// normalizeEtHour guard
assert.equal(normalizeEtHour(24), 0);
assert.equal(normalizeEtHour("24"), 0);
assert.equal(normalizeEtHour(0), 0);

console.log("check-market-time: PASS");
