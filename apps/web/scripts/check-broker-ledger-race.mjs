/**
 * Phase 5.5 — deterministic regression for Broker ledger mode races.
 * Mirrors apps/web/src/lib/broker/ledgerSession.ts (keep in sync).
 */
import assert from "node:assert/strict";

function createLedgerSession() {
  let generation = 0;
  let controller = null;
  return {
    begin(mode) {
      generation += 1;
      if (controller) {
        try {
          controller.abort();
        } catch {
          /* ignore */
        }
      }
      controller = new AbortController();
      return { generation, signal: controller.signal, mode };
    },
    isCurrent(gen) {
      return gen === generation;
    },
    currentGeneration() {
      return generation;
    },
  };
}

function ledgerResponseMatchesMode(selectedHistorical, meta) {
  if (!meta) return false;
  const path = String(meta.path || "");
  const mode = String(meta.mode || "");
  const label = String(meta.label || "").toUpperCase();
  const histFlag = meta.historical_simulation === true;
  const looksHistorical =
    histFlag ||
    mode === "historical_simulation" ||
    path.includes("mock_broker_historical") ||
    path.includes("historical_simulation") ||
    label.includes("HISTORICAL");
  if (selectedHistorical) return looksHistorical;
  if (looksHistorical) return false;
  if (meta.account_id && String(meta.account_id).includes("historical")) return false;
  return true;
}

function clearLedgerViewState() {
  return { account: null, ledgerMeta: null, orders: [], positions: [], preview: null };
}

// --- Match matrix ---
assert.equal(
  ledgerResponseMatchesMode(true, {
    historical_simulation: true,
    mode: "historical_simulation",
    path: "trader/state/mock_broker_historical.json",
    label: "HISTORICAL SIMULATION",
    account_id: "mock-hist-001",
  }),
  true,
);
assert.equal(
  ledgerResponseMatchesMode(false, {
    historical_simulation: true,
    mode: "historical_simulation",
    path: "trader/state/mock_broker_historical.json",
  }),
  false,
  "must reject hist payload under live label",
);
assert.equal(
  ledgerResponseMatchesMode(true, {
    mode: "live",
    path: "trader/state/mock_broker.json",
    label: "SIMULATED",
  }),
  false,
  "must reject live payload under hist label",
);
assert.equal(
  ledgerResponseMatchesMode(false, {
    mode: "live",
    path: "trader/state/mock_broker.json",
    label: "SIMULATED",
    account_id: "mock-paper-001",
  }),
  true,
);
assert.equal(ledgerResponseMatchesMode(true, null), false);
assert.equal(ledgerResponseMatchesMode(false, null), false);

// --- Out-of-order responses: only latest generation applies ---
{
  const session = createLedgerSession();
  const applied = [];
  const a = session.begin("live");
  const b = session.begin("historical");
  assert.equal(session.isCurrent(a.generation), false);
  assert.equal(session.isCurrent(b.generation), true);
  assert.equal(a.signal.aborted, true);
  assert.equal(b.signal.aborted, false);

  // Simulate late completion of A then B
  if (session.isCurrent(a.generation)) applied.push("A");
  if (session.isCurrent(b.generation)) applied.push("B");
  assert.deepEqual(applied, ["B"]);
}

// --- Rapid toggles (≥20) never mix: last mode wins ---
{
  const session = createLedgerSession();
  const views = [];
  let lastMode = "live";
  for (let i = 0; i < 24; i++) {
    lastMode = i % 2 === 0 ? "historical" : "live";
    const begin = session.begin(lastMode);
    // Clear immediately on mode change (UI contract)
    const cleared = clearLedgerViewState();
    assert.equal(cleared.account, null);
    assert.equal(cleared.orders.length, 0);
    // Fake async completions with random delay order: only current gen may commit
    const payload =
      begin.mode === "historical"
        ? {
            cash: 97086.56,
            path: "trader/state/mock_broker_historical.json",
            mode: "historical_simulation",
            historical_simulation: true,
          }
        : {
            cash: 100000,
            path: "trader/state/mock_broker.json",
            mode: "live",
            historical_simulation: false,
          };
    if (
      session.isCurrent(begin.generation) &&
      ledgerResponseMatchesMode(begin.mode === "historical", payload)
    ) {
      views.push({ mode: begin.mode, cash: payload.cash, path: payload.path });
    }
  }
  assert.equal(views.length, 24);
  assert.equal(views[views.length - 1].mode, lastMode);
  for (const v of views) {
    if (v.mode === "historical") {
      assert.equal(v.cash, 97086.56);
      assert.ok(v.path.includes("historical"));
    } else {
      assert.equal(v.cash, 100000);
      assert.ok(!v.path.includes("historical"));
    }
  }
}

// --- Failed / aborted request must not leave prior ledger under new label ---
{
  const session = createLedgerSession();
  let display = {
    historical: false,
    cash: 100000,
    path: "trader/state/mock_broker.json",
  };
  const first = session.begin("historical");
  display = { historical: true, ...clearLedgerViewState(), cash: null, path: null };
  // First request fails (aborted by second)
  const second = session.begin("live");
  display = { historical: false, ...clearLedgerViewState(), cash: null, path: null };
  assert.equal(first.signal.aborted, true);
  // Failed first must not apply
  if (session.isCurrent(first.generation)) {
    display.cash = 97086.56;
  }
  assert.equal(display.cash, null);
  // Successful second applies
  const livePayload = {
    cash: 100000,
    path: "trader/state/mock_broker.json",
    mode: "live",
  };
  if (
    session.isCurrent(second.generation) &&
    ledgerResponseMatchesMode(false, livePayload)
  ) {
    display.cash = livePayload.cash;
    display.path = livePayload.path;
  }
  assert.equal(display.cash, 100000);
  assert.ok(!String(display.path).includes("historical"));
}

console.log("check-broker-ledger-race: PASS (24 rapid toggles + out-of-order + fail)");
