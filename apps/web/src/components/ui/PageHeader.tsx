import type { ReactNode } from "react";

export function PageHeader({
  title,
  subtitle,
  badges,
  meta,
}: {
  title: string;
  subtitle?: string;
  badges?: ReactNode;
  meta?: ReactNode;
}) {
  return (
    <header className="flex flex-col gap-3 border-b border-terminal-border pb-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold tracking-tight text-terminal-text sm:text-2xl">
            {title}
          </h1>
          {badges}
        </div>
        {subtitle ? (
          <p className="mt-1 max-w-2xl text-sm text-terminal-muted">{subtitle}</p>
        ) : null}
      </div>
      {meta ? <div className="shrink-0 text-right">{meta}</div> : null}
    </header>
  );
}
