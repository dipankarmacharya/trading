"use client";

import { useEtClockParts } from "@/hooks/useHydratedMarketTime";
import { MARKET_TIME_PLACEHOLDERS } from "@/lib/marketTime";

export function MarketClock() {
  const parts = useEtClockParts(1000);

  return (
    <div
      className="text-right"
      title="Local wall clock shown in America/New_York (not a live exchange feed)"
      aria-live="polite"
    >
      <div className="font-mono text-sm tabular-nums text-terminal-text">
        {parts?.time ?? MARKET_TIME_PLACEHOLDERS.time}
      </div>
      <div className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
        {parts ? `${parts.date} · ET` : MARKET_TIME_PLACEHOLDERS.dateLine}
      </div>
    </div>
  );
}
