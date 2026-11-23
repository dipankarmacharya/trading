export function EmptyState({
  title,
  detail,
}: {
  title: string;
  detail?: string;
}) {
  return (
    <div className="rounded-lg border border-dashed border-terminal-border bg-terminal-panel/40 px-4 py-10 text-center">
      <p className="text-xs font-medium text-terminal-muted">Nothing here yet</p>
      <p className="mt-2 text-sm font-medium text-terminal-text">{title}</p>
      {detail ? (
        <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-terminal-muted">
          {detail}
        </p>
      ) : null}
    </div>
  );
}
