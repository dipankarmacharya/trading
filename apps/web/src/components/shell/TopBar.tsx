"use client";

import { ConnectionStatus } from "@/components/shell/ConnectionStatus";
import { MarketClock } from "@/components/shell/MarketClock";
import { StatusBadge } from "@/components/ui/StatusBadge";
import type { ConnectionState } from "@/lib/api/types";

export function TopBar({
  connection,
  connectionDetail,
  paper,
  onMenu,
}: {
  connection: ConnectionState;
  connectionDetail?: string;
  paper: boolean | null;
  onMenu: () => void;
}) {
  return (
    <header className="sticky top-0 z-30 flex h-12 items-center gap-3 border-b border-terminal-border bg-[#0b0e11]/95 px-3 backdrop-blur sm:px-4">
      <button
        type="button"
        className="rounded border border-terminal-border px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text lg:hidden"
        onClick={onMenu}
        aria-label="Open navigation"
      >
        Menu
      </button>

      <div className="hidden items-center gap-2 sm:flex">
        <StatusBadge tone={paper === false ? "block" : "pass"}>
          {paper === false ? "LIVE FLAG" : "PAPER"}
        </StatusBadge>
        <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
          Local workstation
        </span>
      </div>

      <div className="ml-auto flex items-center gap-3 sm:gap-4">
        <ConnectionStatus state={connection} detail={connectionDetail} />
        <div className="hidden h-6 w-px bg-terminal-border sm:block" />
        <MarketClock />
      </div>
    </header>
  );
}
