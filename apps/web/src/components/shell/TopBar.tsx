"use client";

import { ConnectionStatus } from "@/components/shell/ConnectionStatus";
import { MarketClock } from "@/components/shell/MarketClock";
import { Icon } from "@/components/ui/Icon";
import { useMarketSession } from "@/hooks/useHydratedMarketTime";
import type { ConnectionState } from "@/lib/api/types";
import type { SessionPhase } from "@/lib/marketTime";

const MARKET_LABEL: Record<SessionPhase, { text: string; dot: string; hint: string }> = {
  regular: {
    text: "Market open",
    dot: "bg-terminal-pass",
    hint: "US stock market is open (9:30am–4:00pm New York time).",
  },
  pre_market: {
    text: "Before the open",
    dot: "bg-terminal-wait",
    hint: "Good time to find stocks and plan trades before 9:30am New York time.",
  },
  after_hours: {
    text: "Market closed",
    dot: "bg-terminal-muted",
    hint: "The regular session has ended. Good time to review your results.",
  },
  closed_overnight: {
    text: "Market closed",
    dot: "bg-terminal-muted",
    hint: "The market is closed overnight. Practice mode still works.",
  },
  weekend: {
    text: "Weekend — market closed",
    dot: "bg-terminal-muted",
    hint: "The market is closed. Practice with the classroom examples.",
  },
};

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
  const session = useMarketSession();
  const market = session ? MARKET_LABEL[session.phase] : null;

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-terminal-border bg-[#0d1117]/85 px-4 backdrop-blur sm:px-6">
      <button
        type="button"
        className="-ml-1 rounded-md p-1.5 text-terminal-muted hover:bg-white/[0.05] hover:text-terminal-text lg:hidden"
        onClick={onMenu}
        aria-label="Open navigation"
      >
        <Icon name="menu" className="h-5 w-5" />
      </button>

      <span
        className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
          paper === false
            ? "bg-terminal-block/15 text-terminal-block"
            : "bg-terminal-pass/15 text-terminal-pass"
        }`}
        title={
          paper === false
            ? "Live flag is set in the workspace config — orders are still blocked by TraderOS."
            : "Paper trading: pretend money only."
        }
      >
        {paper === false ? "Live flag set" : "Practice mode"}
      </span>

      {market ? (
        <span
          className="hidden items-center gap-2 text-xs text-terminal-muted sm:inline-flex"
          title={market.hint}
        >
          <span className={`h-2 w-2 rounded-full ${market.dot}`} aria-hidden />
          {market.text}
        </span>
      ) : null}

      <div className="ml-auto flex items-center gap-4">
        <ConnectionStatus state={connection} detail={connectionDetail} />
        <div className="hidden h-6 w-px bg-terminal-border sm:block" />
        <MarketClock />
      </div>
    </header>
  );
}
