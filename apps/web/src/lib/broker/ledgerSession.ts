/**
 * Ledger fetch session — generation + AbortSignal so rapid historical/live
 * toggles cannot apply stale responses to the wrong mode label.
 */

export type LedgerMode = "live" | "historical";

export type LedgerBegin = {
  generation: number;
  signal: AbortSignal;
  mode: LedgerMode;
};

export function createLedgerSession() {
  let generation = 0;
  let controller: AbortController | null = null;

  return {
    begin(mode: LedgerMode): LedgerBegin {
      generation += 1;
      if (controller) {
        try {
          controller.abort();
        } catch {
          /* ignore */
        }
      }
      controller = new AbortController();
      return { generation, signal: controller.signal, mode };
    },
    isCurrent(gen: number): boolean {
      return gen === generation;
    },
    currentGeneration(): number {
      return generation;
    },
    currentModeFromHistorical(historical: boolean): LedgerMode {
      return historical ? "historical" : "live";
    },
  };
}

/** True when API account/ledger metadata matches the UI mode checkbox. */
export function ledgerResponseMatchesMode(
  selectedHistorical: boolean,
  meta: {
    historical_simulation?: boolean;
    mode?: string;
    path?: string;
    label?: string;
    account_id?: string;
  } | null | undefined,
): boolean {
  if (!meta) return false;
  const path = String(meta.path || "");
  const mode = String(meta.mode || "");
  const label = String(meta.label || "").toUpperCase();
  const histFlag = meta.historical_simulation === true;
  const looksHistorical =
    histFlag ||
    mode === "historical_simulation" ||
    path.includes("mock_broker_historical") ||
    path.includes("historical_simulation") ||
    label.includes("HISTORICAL");

  if (selectedHistorical) {
    return looksHistorical;
  }
  // Live / normal mock: reject any historical markers
  if (looksHistorical) return false;
  if (meta.account_id && String(meta.account_id).includes("historical")) {
    return false;
  }
  return true;
}

export function clearLedgerViewState(): {
  account: null;
  ledgerMeta: null;
  orders: [];
  positions: [];
  preview: null;
} {
  return {
    account: null,
    ledgerMeta: null,
    orders: [],
    positions: [],
    preview: null,
  };
}
