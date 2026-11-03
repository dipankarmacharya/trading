/** Phase 5.1 — mirrors apps/web/src/lib/tickets/helpers.ts */
import assert from "node:assert/strict";

function filterTicketsForSymbol(tickets, symbol) {
  const want = symbol.trim().toUpperCase();
  if (!want) return tickets;
  return tickets.filter((t) => String(t.symbol || "").toUpperCase() === want);
}

function formatMoney(n) {
  if (n == null || Number.isNaN(Number(n))) return "Unavailable";
  return `$${Number(n).toFixed(2)}`;
}

assert.deepEqual(
  filterTicketsForSymbol([{ symbol: "TSLA" }, { symbol: "AAPL" }], "tsla"),
  [{ symbol: "TSLA" }],
);
assert.equal(formatMoney(46.88), "$46.88");
assert.equal(formatMoney(null), "Unavailable");

function lifecycleLabel(lifecycle, ready, opts = {}) {
  if (opts.historical_fixture || lifecycle === "historical_fixture_ready") {
    return "HISTORICAL FIXTURE READY — not live today";
  }
  if (opts.live_ready || lifecycle === "ready" || (ready && !opts.historical_fixture)) {
    return "READY — waiting for typed yes (live clock)";
  }
  if (lifecycle === "not_ready") return "Not ready";
  return lifecycle || "Unknown";
}
assert.equal(
  lifecycleLabel("historical_fixture_ready", true, { historical_fixture: true }),
  "HISTORICAL FIXTURE READY — not live today",
);
assert.equal(lifecycleLabel("not_ready", false), "Not ready");
console.log("check-tickets-helpers: ok");
