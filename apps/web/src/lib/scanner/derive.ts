import type { ScanHit } from "@/lib/api/types";

/** Derived client-side for display only — not an upstream field. */
export function dollarVolume(hit: ScanHit): number | null {
  const price = typeof hit.price === "number" ? hit.price : null;
  const volume = typeof hit.volume === "number" ? hit.volume : null;
  if (price == null || volume == null) return null;
  return price * volume;
}

export function formatDollars(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return "—";
  if (n >= 1_000_000_000) return `$${(n / 1_000_000_000).toFixed(2)}B`;
  if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `$${(n / 1_000).toFixed(1)}K`;
  return `$${n.toFixed(0)}`;
}

export function formatPrice(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function formatVolume(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-US");
}

export function formatRsi(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return "—";
  return n.toFixed(1);
}

export function parseSymbolsInput(raw: string): string[] {
  return raw
    .toUpperCase()
    .split(/[\s,]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}
