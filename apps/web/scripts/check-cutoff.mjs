/** Phase 3.4.1 — cutoff resolver mirrors apps/web/src/lib/timemachine/cutoff.ts */
import assert from "node:assert/strict";

const ENGINE_DEFAULT_UNTIL = "16:00";
const EXIT_DEFAULT_FLAT_BY = "15:55";

function resolveTimemachineCutoff({ requestedUntil, planFlatBy }) {
  const req = (requestedUntil || "").trim() || null;
  const plan = (planFlatBy || "").trim() || null;
  if (req) {
    return {
      engine_default: ENGINE_DEFAULT_UNTIL,
      exit_default_flat_by: EXIT_DEFAULT_FLAT_BY,
      plan_flat_by: plan,
      requested_until: req,
      effective_until: req,
      argv_passes_until: true,
      source: "explicit",
    };
  }
  if (plan) {
    return {
      engine_default: ENGINE_DEFAULT_UNTIL,
      exit_default_flat_by: EXIT_DEFAULT_FLAT_BY,
      plan_flat_by: plan,
      requested_until: null,
      effective_until: plan,
      argv_passes_until: true,
      source: "plan_flat_by",
    };
  }
  return {
    engine_default: ENGINE_DEFAULT_UNTIL,
    exit_default_flat_by: EXIT_DEFAULT_FLAT_BY,
    plan_flat_by: null,
    requested_until: null,
    effective_until: ENGINE_DEFAULT_UNTIL,
    argv_passes_until: false,
    source: "engine_default",
  };
}

const fromPlan = resolveTimemachineCutoff({ requestedUntil: null, planFlatBy: "15:55" });
assert.equal(fromPlan.source, "plan_flat_by");
assert.equal(fromPlan.effective_until, "15:55");
assert.equal(fromPlan.argv_passes_until, true);

const explicit = resolveTimemachineCutoff({ requestedUntil: "16:00", planFlatBy: "15:55" });
assert.equal(explicit.source, "explicit");
assert.equal(explicit.effective_until, "16:00");
assert.equal(explicit.plan_flat_by, "15:55");

const engine = resolveTimemachineCutoff({ requestedUntil: null, planFlatBy: null });
assert.equal(engine.source, "engine_default");
assert.equal(engine.effective_until, "16:00");
assert.equal(engine.argv_passes_until, false);
assert.equal(engine.exit_default_flat_by, "15:55");

console.log("check-cutoff: ok");
