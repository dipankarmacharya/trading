"use client";

import { useEffect, useState } from "react";
import {
  etClockParts,
  sessionPhase,
  type SessionPhase,
} from "@/lib/marketTime";

/**
 * Client-only ticking Date. Returns null during SSR and the first client render
 * so server HTML and hydration markup stay identical.
 */
export function useClientNow(intervalMs = 1000): Date | null {
  const [now, setNow] = useState<Date | null>(null);

  useEffect(() => {
    setNow(new Date());
    if (intervalMs <= 0) return;
    const id = window.setInterval(() => setNow(new Date()), intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);

  return now;
}

export function useEtClockParts(intervalMs = 1000): {
  time: string;
  date: string;
  zone: string;
} | null {
  const now = useClientNow(intervalMs);
  return now ? etClockParts(now) : null;
}

export function useMarketSession(intervalMs = 30_000): {
  phase: SessionPhase;
  title: string;
  hint: string;
} | null {
  const now = useClientNow(intervalMs);
  return now ? sessionPhase(now) : null;
}
