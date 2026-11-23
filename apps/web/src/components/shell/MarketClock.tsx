"use client";

import { useEtClockParts } from "@/hooks/useHydratedMarketTime";
import { MARKET_TIME_PLACEHOLDERS } from "@/lib/marketTime";

export function MarketClock() {
  const parts = useEtClockParts(1000);

  return (
    <div
      className="hidden text-right sm:block"
      title="New York time (the US stock market's clock)"
      aria-live="polite"
    >
      <div className="text-sm font-medium tabular-nums text-terminal-text">
        {parts?.time ?? MARKET_TIME_PLACEHOLDERS.time}
      </div>
      <div className="text-[11px] text-terminal-muted">
        {parts ? `${parts.date} · New York` : MARKET_TIME_PLACEHOLDERS.dateLine}
      </div>
    </div>
  );
}
