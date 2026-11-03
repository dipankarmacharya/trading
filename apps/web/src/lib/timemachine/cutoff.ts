/**
 * Time Machine cutoff semantics (mirrors apps/api timemachine_api.resolve_timemachine_cutoff).
 *
 * Engine (timemachine.py): --until ends each MC replay; "neither" = still open then.
 * Engine default when flag omitted: 16:00 (session close).
 * Exit planner flat_by default: 15:55 (exit.py / config).
 * SKILL: pass plan flat_by as --until so neither matches the exit flat-by.
 */

export const ENGINE_DEFAULT_UNTIL = "16:00";
export const EXIT_DEFAULT_FLAT_BY = "15:55";

export type CutoffSource = "explicit" | "plan_flat_by" | "engine_default";

export type CutoffResolution = {
  engine_default: string;
  exit_default_flat_by: string;
  plan_flat_by: string | null;
  requested_until: string | null;
  effective_until: string;
  argv_passes_until: boolean;
  source: CutoffSource;
  note: string;
};

export function resolveTimemachineCutoff(opts: {
  requestedUntil?: string | null;
  planFlatBy?: string | null;
}): CutoffResolution {
  const req = (opts.requestedUntil || "").trim() || null;
  const plan = (opts.planFlatBy || "").trim() || null;
  if (req) {
    return {
      engine_default: ENGINE_DEFAULT_UNTIL,
      exit_default_flat_by: EXIT_DEFAULT_FLAT_BY,
      plan_flat_by: plan,
      requested_until: req,
      effective_until: req,
      argv_passes_until: true,
      source: "explicit",
      note: "Caller --until overrides plan flat_by and engine default 16:00",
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
      note: "Mapped plan flat_by → --until so neither matches exit flat-by (SKILL)",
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
    note: "No --until flag; timemachine.py uses session close 16:00",
  };
}

export function formatCutoffLabel(c: CutoffResolution): string {
  if (c.source === "explicit") {
    return `until ${c.effective_until} (explicit · overrides plan ${c.plan_flat_by || "n/a"})`;
  }
  if (c.source === "plan_flat_by") {
    return `until ${c.effective_until} (from plan flat_by · engine default ${c.engine_default})`;
  }
  return `until ${c.effective_until} (engine default · no --until flag)`;
}
