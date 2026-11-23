import type { ReactNode } from "react";
import { friendlyStatus, isDeveloperBadge } from "@/lib/friendlyStatus";

type Tone = "pass" | "wait" | "block" | "muted" | "neutral";

const TONE: Record<Tone, string> = {
  pass: "border-terminal-pass/40 text-terminal-pass bg-terminal-pass/10",
  wait: "border-terminal-wait/40 text-terminal-wait bg-terminal-wait/10",
  block: "border-terminal-block/40 text-terminal-block bg-terminal-block/10",
  muted: "border-terminal-border text-terminal-muted bg-terminal-panel",
  neutral: "border-terminal-border text-terminal-text bg-terminal-panel",
};

/**
 * Small status pill. Engine/agent codes passed as plain text (e.g. CONDITIONS_MET)
 * are shown in plain English; the original code stays in the tooltip.
 */
export function StatusBadge({
  tone = "neutral",
  children,
  title,
}: {
  tone?: Tone;
  children: ReactNode;
  title?: string;
}) {
  let content = children;
  let tooltip = title;
  if (typeof children === "string") {
    if (isDeveloperBadge(children)) return null;
    const friendly = friendlyStatus(children);
    if (friendly) {
      content = friendly.label;
      tooltip = [title, friendly.meaning, `(${children})`].filter(Boolean).join("\n");
    }
  }
  return (
    <span
      title={tooltip}
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide ${TONE[tone]}`}
    >
      {content}
    </span>
  );
}

export function availabilityTone(
  availability: "live" | "api_ready" | "deferred",
): Tone {
  if (availability === "live") return "pass";
  if (availability === "api_ready") return "wait";
  return "muted";
}
