"use client";

import { StatusBadge } from "@/components/ui/StatusBadge";
import type { ConnectionState } from "@/lib/api/types";

export function ConnectionStatus({
  state,
  detail,
}: {
  state: ConnectionState;
  detail?: string;
}) {
  const tone =
    state === "online"
      ? "pass"
      : state === "degraded"
        ? "wait"
        : state === "offline"
          ? "block"
          : "muted";

  const label =
    state === "online"
      ? "API online"
      : state === "degraded"
        ? "API degraded"
        : state === "offline"
          ? "API offline"
          : "Checking…";

  return (
    <div className="flex items-center gap-2" title={detail}>
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          state === "online"
            ? "bg-terminal-pass"
            : state === "degraded"
              ? "bg-terminal-wait"
              : state === "offline"
                ? "bg-terminal-block"
                : "bg-terminal-muted animate-pulse"
        }`}
        aria-hidden
      />
      <StatusBadge tone={tone}>{label}</StatusBadge>
    </div>
  );
}
