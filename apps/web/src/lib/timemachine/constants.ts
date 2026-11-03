/** Offline 60d×5m Yahoo fixture used by upstream trader-timemachine tests. */
export const TM_OFFLINE_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-timemachine/TSLA-60d5m.json.gz";

export const TM_OFFLINE_NOW = "2026-10-19 10:50";

export const TM_DEFAULT_REPLAYS = 10000;
export const TM_DEFAULT_SEED = 19;
export const TM_DEFAULT_WINDOW = 2;

export const TM_STOP_RULES = [
  "auto",
  "or_mid",
  "or_low",
  "or_high",
  "pct",
] as const;

export function pct(p: number | null | undefined): string {
  if (p == null || Number.isNaN(Number(p))) return "—";
  return `${(Number(p) * 100).toFixed(1)} %`;
}

export function fmtR(v: number | null | undefined): string {
  if (v == null || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  const sign = n > 0 ? "+" : "";
  return `${sign}${n.toFixed(3)}`;
}
