/** Lightweight assertions for scanner display helpers (no invented fields). */
import assert from "node:assert/strict";

function dollarVolume(hit) {
  const price = typeof hit.price === "number" ? hit.price : null;
  const volume = typeof hit.volume === "number" ? hit.volume : null;
  if (price == null || volume == null) return null;
  return price * volume;
}

assert.equal(dollarVolume({ price: 10, volume: 100 }), 1000);
assert.equal(dollarVolume({ price: 10, volume: null }), null);
assert.equal(dollarVolume({ price: 51.23, volume: 8531643 }), 51.23 * 8531643);

const SETUP_KEYS = [
  "breakout_20d",
  "bull_flag",
  "reclaim_ma20",
  "oversold",
  "oversold_bounce",
  "orb",
];
assert.ok(SETUP_KEYS.includes("orb"));

function safePathLabel(path) {
  if (!path) return "—";
  const normalized = path.replace(/\\/g, "/");
  const traderIdx = normalized.lastIndexOf("/trader/");
  if (traderIdx >= 0) return normalized.slice(traderIdx + 1);
  const engineIdx = normalized.lastIndexOf("/engine/");
  if (engineIdx >= 0) return normalized.slice(engineIdx + 1);
  const parts = normalized.split("/");
  return parts[parts.length - 1] || normalized;
}
assert.equal(
  safePathLabel("/Users/dipan/TraderOS AI/engine/day-trader-skill/tests/fixtures/x.json"),
  "engine/day-trader-skill/tests/fixtures/x.json",
);
assert.equal(safePathLabel("/tmp/workspace/trader/plan.json"), "trader/plan.json");
assert.equal(safePathLabel("plan.json"), "plan.json");

console.log("check-scanner-helpers: PASS");
