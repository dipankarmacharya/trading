/**
 * Informational US equity session context in America/New_York.
 * Wall-clock only — not a live exchange feed.
 *
 * Canonical implementation lives in `@/lib/marketTime` (midnight-safe h23).
 */

export {
  etClock,
  sessionPhase,
  type SessionPhase,
} from "@/lib/marketTime";
