/** Display helpers — never invent values; only format what the API returned. */

export function shortSha(sha: string | null | undefined): string {
  if (!sha) return "—";
  return sha.length > 7 ? sha.slice(0, 7) : sha;
}

export function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    // Fixed en-US + h23 so SSR/client never disagree on locale or midnight "24".
    const parts = new Intl.DateTimeFormat("en-US", {
      year: "numeric",
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
    }).formatToParts(d);
    const get = (t: Intl.DateTimeFormatPartTypes) =>
      parts.find((p) => p.type === t)?.value ?? "";
    let hour = get("hour");
    if (hour === "24") hour = "00";
    return `${get("month")} ${get("day")}, ${get("year")}, ${hour.padStart(2, "0")}:${get("minute").padStart(2, "0")}:${get("second").padStart(2, "0")}`;
  } catch {
    return iso;
  }
}

export function formatDurationMs(ms: number | null | undefined): string {
  if (ms == null) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

/** Hide absolute filesystem roots from the UI; show basename or relative trader/ path. */
export function safePathLabel(path: string | null | undefined): string {
  if (!path) return "—";
  const normalized = path.replace(/\\/g, "/");
  const traderIdx = normalized.lastIndexOf("/trader/");
  if (traderIdx >= 0) return normalized.slice(traderIdx + 1);
  const engineIdx = normalized.lastIndexOf("/engine/");
  if (engineIdx >= 0) return normalized.slice(engineIdx + 1);
  const parts = normalized.split("/");
  return parts[parts.length - 1] || normalized;
}

export { etClockParts } from "@/lib/marketTime";
