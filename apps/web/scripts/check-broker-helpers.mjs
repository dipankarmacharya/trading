/** Phase 5.2 — mirrors apps/web/src/lib/broker/helpers.ts */
import assert from "node:assert/strict";

function providerLabel(provider) {
  switch ((provider || "").toLowerCase()) {
    case "mock":
      return "Mock paper";
    case "alpaca_paper":
      return "Alpaca paper";
    case "disconnected":
      return "Disconnected";
    default:
      return provider || "Unknown";
  }
}

function eligibilityLabel(eligible) {
  return eligible ? "Eligible for SIMULATED mock submit" : "Not eligible";
}

assert.equal(providerLabel("mock"), "Mock paper");
assert.equal(providerLabel("alpaca_paper"), "Alpaca paper");
assert.equal(eligibilityLabel(false), "Not eligible");
assert.equal(eligibilityLabel(true).includes("SIMULATED"), true);
console.log("check-broker-helpers: ok");
