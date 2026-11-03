import type { ReactNode } from "react";

export function MetricPanel({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  tone?: "default" | "pass" | "wait" | "block";
}) {
  const valueColor =
    tone === "pass"
      ? "text-terminal-pass"
      : tone === "wait"
        ? "text-terminal-wait"
        : tone === "block"
          ? "text-terminal-block"
          : "text-terminal-text";

  return (
    <div className="rounded border border-terminal-border bg-terminal-panel/80 px-3 py-3">
      <div className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
        {label}
      </div>
      <div className={`mt-1.5 font-mono text-lg font-semibold tabular-nums ${valueColor}`}>
        {value}
      </div>
      {hint ? <p className="mt-1 text-xs leading-snug text-terminal-muted">{hint}</p> : null}
    </div>
  );
}
