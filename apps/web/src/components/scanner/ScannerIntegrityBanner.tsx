"use client";

import { StatusBadge } from "@/components/ui/StatusBadge";

export type ScanIntegrity =
  | "idle"
  | "matches"
  | "zero_hits"
  | "failed"
  | "partial"
  | "stale_watchlist"
  | "no_scan";

export function ScannerIntegrityBanner({
  integrity,
  message,
  asOf,
}: {
  integrity: ScanIntegrity;
  message: string;
  asOf?: string | null;
}) {
  const tone =
    integrity === "matches"
      ? "pass"
      : integrity === "zero_hits" || integrity === "partial" || integrity === "stale_watchlist"
        ? "wait"
        : integrity === "failed"
          ? "block"
          : "muted";

  const label =
    integrity === "matches"
      ? "Matches"
      : integrity === "zero_hits"
        ? "Zero hits"
        : integrity === "failed"
          ? "Failed"
          : integrity === "partial"
            ? "Partial"
            : integrity === "stale_watchlist"
              ? "Saved watchlist"
              : integrity === "no_scan"
                ? "No scan"
                : "Idle";

  return (
    <div className="flex flex-col gap-2 rounded border border-terminal-border bg-terminal-panel/60 px-3 py-2.5 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-2">
        <StatusBadge tone={tone}>{label}</StatusBadge>
        <p className="text-sm text-terminal-text">{message}</p>
      </div>
      {asOf ? (
        <p className="shrink-0 font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
          Data as-of · {asOf}
        </p>
      ) : null}
    </div>
  );
}
