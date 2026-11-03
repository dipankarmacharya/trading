/** Phase 4.3 — mirrors apps/web/src/lib/alerts/helpers.ts */
import assert from "node:assert/strict";

function filterRulesForSymbol(rules, symbol) {
  const want = symbol.trim().toUpperCase();
  if (!want) return rules;
  return rules.filter((r) => String(r.symbol || "").toUpperCase() === want);
}

function formatRuleSummary(rule) {
  const t = rule.type || "?";
  if (t === "opening_bell") return "NYSE opening bell (once per trading day)";
  if (t === "time") {
    return `Time ${rule.at || "—"} NY${rule.label ? ` · ${rule.label}` : ""}`;
  }
  if (t === "pct_move") {
    return `${rule.symbol || "?"} ±${rule.pct ?? "—"}% vs prev close`;
  }
  return `${rule.symbol || "?"} ${t} ${rule.price ?? "—"}`;
}

assert.deepEqual(
  filterRulesForSymbol(
    [{ symbol: "TSLA", type: "stop" }, { symbol: "AAPL", type: "above" }],
    "tsla",
  ),
  [{ symbol: "TSLA", type: "stop" }],
);
assert.equal(
  formatRuleSummary({ type: "stop", symbol: "TSLA", price: 358.32 }),
  "TSLA stop 358.32",
);
assert.equal(
  formatRuleSummary({ type: "opening_bell" }),
  "NYSE opening bell (once per trading day)",
);
console.log("check-alerts-helpers: ok");
