export function EmptyState({
  title,
  detail,
}: {
  title: string;
  detail?: string;
}) {
  return (
    <div className="rounded border border-dashed border-terminal-border bg-terminal-panel/40 px-4 py-8 text-center">
      <p className="font-mono text-xs uppercase tracking-[0.16em] text-terminal-muted">
        No data
      </p>
      <p className="mt-2 text-sm text-terminal-text">{title}</p>
      {detail ? (
        <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-terminal-muted">
          {detail}
        </p>
      ) : null}
    </div>
  );
}
