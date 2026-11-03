import type { TimeMachineDocument, TimeMachineMcSummary } from "@/lib/api/types";

export type McRunRequest = {
  seed?: number | null;
  window?: number | null;
  until?: string | null;
  replays?: number | null;
};

export type ResolvedMcField<T> = {
  value: T | null;
  source: "engine" | "requested" | "unavailable";
};

function pickEngine<T>(
  engine: TimeMachineMcSummary | null | undefined,
  summary: TimeMachineMcSummary | null | undefined,
  key: keyof TimeMachineMcSummary,
): T | null {
  const fromEngine = engine?.[key];
  if (fromEngine != null && fromEngine !== "") return fromEngine as T;
  const fromSummary = summary?.[key];
  if (fromSummary != null && fromSummary !== "") return fromSummary as T;
  return null;
}

/**
 * Prefer full `timemachine.mc` (engine-confirmed) over incomplete job/latest summaries.
 * Never invent window/until — if absent, mark unavailable (not blank/zero).
 */
export function resolveMcView(
  doc: TimeMachineDocument | null | undefined,
  summary: TimeMachineMcSummary | null | undefined,
  requested?: McRunRequest | null,
): {
  mc: TimeMachineMcSummary;
  seed: ResolvedMcField<number>;
  window: ResolvedMcField<number>;
  until: ResolvedMcField<string>;
  replays: ResolvedMcField<number>;
  median_close: ResolvedMcField<number>;
  p5_close: ResolvedMcField<number>;
  p95_close: ResolvedMcField<number>;
} {
  const engine = (doc?.mc as TimeMachineMcSummary | undefined) || null;
  const mc: TimeMachineMcSummary = {
    ...(summary || {}),
    ...(engine || {}),
  };

  const seedEng = pickEngine<number>(engine, summary, "seed");
  const windowEng = pickEngine<number>(engine, summary, "window");
  const untilEng = pickEngine<string>(engine, summary, "until");
  const replaysEng = pickEngine<number>(engine, summary, "replays");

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
      value: pickEngine<number>(engine, summary, "median_close"),
      source:
        pickEngine<number>(engine, summary, "median_close") != null ? "engine" : "unavailable",
    },
    p5_close: {
      value: pickEngine<number>(engine, summary, "p5_close"),
      source: pickEngine<number>(engine, summary, "p5_close") != null ? "engine" : "unavailable",
    },
    p95_close: {
      value: pickEngine<number>(engine, summary, "p95_close"),
      source: pickEngine<number>(engine, summary, "p95_close") != null ? "engine" : "unavailable",
    },
  };
}

export function formatResolved(
  field: ResolvedMcField<string | number>,
  opts?: { prefix?: string; unavailableLabel?: string },
): string {
  if (field.source === "unavailable" || field.value == null || field.value === "") {
    return opts?.unavailableLabel || "unavailable";
  }
  const v = `${opts?.prefix || ""}${field.value}`;
  if (field.source === "requested") return `${v} (requested)`;
  return v;
}
