"use client";

import type { ConnectionState } from "@/lib/api/types";

const STATE: Record<ConnectionState, { label: string; dot: string; hint: string }> = {
  online: {
    label: "Connected",
    dot: "bg-terminal-pass",
    hint: "The TraderOS engine is running.",
  },
  degraded: {
    label: "Partly working",
    dot: "bg-terminal-wait",
    hint: "The engine is running but reported a problem. See Advanced tools → System Status.",
  },
  offline: {
    label: "Not connected",
    dot: "bg-terminal-block",
    hint: "The TraderOS engine isn't running. Start it with ./scripts/dev-start.sh",
  },
  checking: {
    label: "Connecting…",
    dot: "bg-terminal-muted animate-pulse",
    hint: "Checking the TraderOS engine…",
  },
};

export function ConnectionStatus({
  state,
  detail,
}: {
  state: ConnectionState;
  detail?: string;
}) {
  const s = STATE[state] ?? STATE.checking;
  return (
    <div
      className="flex items-center gap-2 text-xs font-medium text-terminal-muted"
      title={state === "online" ? s.hint : `${s.hint}${detail ? `\n${detail}` : ""}`}
    >
      <span className={`h-2 w-2 rounded-full ${s.dot}`} aria-hidden />
      <span className={state === "offline" ? "text-terminal-block" : ""}>{s.label}</span>
    </div>
  );
}
