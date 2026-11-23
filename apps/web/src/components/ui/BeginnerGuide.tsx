export function BeginnerGuide({
  title = "How this works",
  children,
}: {
  title?: string;
  children: React.ReactNode;
}) {
  return (
    <aside className="rounded-xl border border-accent/20 bg-accent/[0.05] px-5 py-4">
      <h2 className="text-sm font-semibold text-accent">
        {title}
      </h2>
      <div className="mt-2 space-y-2 text-sm leading-relaxed text-terminal-muted [&_strong]:text-terminal-text">
        {children}
      </div>
    </aside>
  );
}
