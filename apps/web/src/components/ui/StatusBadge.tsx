import type { ReactNode } from "react";

type Tone = "pass" | "wait" | "block" | "muted" | "neutral";

const TONE: Record<Tone, string> = {
  pass: "border-terminal-pass/40 text-terminal-pass bg-terminal-pass/10",
  wait: "border-terminal-wait/40 text-terminal-wait bg-terminal-wait/10",
  block: "border-terminal-block/40 text-terminal-block bg-terminal-block/10",
  muted: "border-terminal-border text-terminal-muted bg-terminal-panel",
  neutral: "border-terminal-border text-terminal-text bg-terminal-panel",
};

export function StatusBadge({
  tone = "neutral",
  children,
  title,
}: {
  tone?: Tone;
  children: ReactNode;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide ${TONE[tone]}`}
    >
      {children}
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
