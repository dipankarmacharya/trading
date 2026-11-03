/** Phase 3.3 — resolveMc prefers engine mc over incomplete summaries. */
import assert from "node:assert/strict";

/**
 * Mirrors apps/web/src/lib/timemachine/resolveMc.ts (keep in sync).
 */
function pickEngine(engine, summary, key) {
  const fromEngine = engine?.[key];
  if (fromEngine != null && fromEngine !== "") return fromEngine;
  const fromSummary = summary?.[key];
  if (fromSummary != null && fromSummary !== "") return fromSummary;
  return null;
}

function resolveMcView(doc, summary, requested) {
  const engine = doc?.mc || null;
  const mc = { ...(summary || {}), ...(engine || {}) };
  const seedEng = pickEngine(engine, summary, "seed");
  const windowEng = pickEngine(engine, summary, "window");
  const untilEng = pickEngine(engine, summary, "until");
  const replaysEng = pickEngine(engine, summary, "replays");
  return {
    mc,
    seed: {
      value: seedEng ?? (requested?.seed != null ? Number(requested.seed) : null),
      source: seedEng != null ? "engine" : requested?.seed != null ? "requested" : "unavailable",
    },
    window: {
      value: windowEng ?? (requested?.window != null ? Number(requested.window) : null),
      source:
        windowEng != null ? "engine" : requested?.window != null ? "requested" : "unavailable",
    },
    until: {
      value: untilEng ?? (requested?.until ? String(requested.until) : null),
      source: untilEng != null ? "engine" : requested?.until ? "requested" : "unavailable",
    },
    replays: {
      value: replaysEng ?? (requested?.replays != null ? Number(requested.replays) : null),
      source:
        replaysEng != null ? "engine" : requested?.replays != null ? "requested" : "unavailable",
    },
    median_close: {
      value: pickEngine(engine, summary, "median_close"),
      source: pickEngine(engine, summary, "median_close") != null ? "engine" : "unavailable",
    },
    p5_close: {
      value: pickEngine(engine, summary, "p5_close"),
      source: pickEngine(engine, summary, "p5_close") != null ? "engine" : "unavailable",
    },
    p95_close: {
      value: pickEngine(engine, summary, "p95_close"),
      source: pickEngine(engine, summary, "p95_close") != null ? "engine" : "unavailable",
    },
  };
}

function formatResolved(field, opts = {}) {
  if (field.source === "unavailable" || field.value == null || field.value === "") {
    return opts.unavailableLabel || "unavailable";
  }
  const v = `${opts.prefix || ""}${field.value}`;
  if (field.source === "requested") return `${v} (requested)`;
  return v;
}

// Incomplete summary (the Phase 3.2 UI bug): seed present, window/until missing → showed ±—
const incompleteSummary = {
  seed: 19,
  replays: 10000,
  p_target: 0.292,
  p_stop: 0.242,
  p_neither: 0.466,
  avg_R: 0.045,
};

const fullEngineMc = {
  seed: 19,
  window: 2,
  until: "15:55",
  replays: 10000,
  p_target: 0.292,
  p_stop: 0.242,
  p_neither: 0.466,
  avg_R: 0.045,
  pool_sessions: 59,
};

const fromDoc = resolveMcView({ mc: fullEngineMc, source: "offline" }, incompleteSummary, null);
assert.equal(fromDoc.window.value, 2);
assert.equal(fromDoc.window.source, "engine");
assert.equal(fromDoc.until.value, "15:55");
assert.equal(fromDoc.until.source, "engine");
assert.equal(formatResolved(fromDoc.window), "2");
assert.equal(formatResolved(fromDoc.until), "15:55");
assert.equal(fromDoc.median_close.source, "unavailable");
assert.equal(formatResolved(fromDoc.median_close, { unavailableLabel: "Not provided by engine" }), "Not provided by engine");

const summaryOnly = resolveMcView(null, incompleteSummary, {
  seed: 19,
  window: 2,
  until: "15:55",
  replays: 10000,
});
assert.equal(summaryOnly.window.source, "requested");
assert.equal(formatResolved(summaryOnly.window), "2 (requested)");
assert.equal(summaryOnly.until.source, "requested");
assert.equal(formatResolved(summaryOnly.until), "15:55 (requested)");

const missing = resolveMcView(null, { seed: 19 }, null);
assert.equal(missing.window.source, "unavailable");
assert.equal(formatResolved(missing.window), "unavailable");
assert.equal(formatResolved(missing.until), "unavailable");

// Odds stay engine values — never invent a PoP score
assert.equal(fromDoc.mc.p_target, 0.292);
assert.equal(fromDoc.mc.avg_R, 0.045);

console.log("check-resolve-mc: ok");
