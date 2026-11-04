"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/client";
import type { UniverseSymbolRow } from "@/lib/api/types";

export type UniverseOption = UniverseSymbolRow & {
  group: "favorites" | "recent" | "universe";
};

let cache: {
  options: UniverseOption[];
  count: number;
  exists: boolean;
  loadedAt: number;
} | null = null;

const CACHE_MS = 60_000;

export function useUniverseSymbols() {
  const [options, setOptions] = useState<UniverseOption[]>(cache?.options ?? []);
  const [count, setCount] = useState(cache?.count ?? 0);
  const [exists, setExists] = useState(cache?.exists ?? false);
  const [loading, setLoading] = useState(!cache);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async (force = false) => {
    if (!force && cache && Date.now() - cache.loadedAt < CACHE_MS) {
      setOptions(cache.options);
      setCount(cache.count);
      setExists(cache.exists);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    const res = await api.universe();
    if (!res.ok) {
      setError(res.error.message);
      setLoading(false);
      return;
    }
    const doc = res.data.universe;
    const favSyms = new Set((doc.favorites || []).map((r) => r.symbol));
    const recentSyms = new Set((doc.recent || []).map((r) => r.symbol));
    const merged: UniverseOption[] = [
      ...(doc.favorites || []).map((r) => ({ ...r, group: "favorites" as const })),
      ...(doc.recent || [])
        .filter((r) => !favSyms.has(r.symbol))
        .map((r) => ({ ...r, group: "recent" as const })),
      ...(doc.symbols || [])
        .filter((s) => !favSyms.has(s.symbol) && !recentSyms.has(s.symbol))
        .map((s) => ({ ...s, group: "universe" as const })),
    ];
    cache = {
      options: merged,
      count: doc.count,
      exists: doc.exists,
      loadedAt: Date.now(),
    };
    setOptions(merged);
    setCount(doc.count);
    setExists(doc.exists);
    setLoading(false);
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { options, count, exists, loading, error, reload };
}

/** Invalidate client cache after Refresh stock universe completes. */
export function invalidateUniverseCache() {
  cache = null;
}
