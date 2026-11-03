export function BeginnerGuide({
  title = "What this screen means",
  children,
}: {
  title?: string;
  children: React.ReactNode;
}) {
  return (
    <aside className="rounded border border-terminal-border bg-terminal-panel/50 px-4 py-3">
      <h2 className="font-mono text-[10px] uppercase tracking-[0.18em] text-terminal-muted">
        {title}
      </h2>
      <div className="mt-2 space-y-2 text-sm leading-relaxed text-terminal-muted [&_strong]:text-terminal-text">
        {children}
      </div>
    </aside>
  );
}
