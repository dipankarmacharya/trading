import Link from "next/link";

export function EmptyState({
  title,
  detail,
  action,
}: {
  title: string;
  detail?: string;
  /** Optional next step, e.g. { href: "/scanner", label: "Find stocks" }. */
  action?: { href: string; label: string };
}) {
  return (
    <div className="rounded-lg border border-dashed border-terminal-border bg-terminal-panel/40 px-4 py-10 text-center">
      <p className="text-xs font-medium text-terminal-muted">Nothing here yet</p>
      <p className="mt-2 text-sm font-medium text-terminal-text">{title}</p>
      {detail ? (
        <p className="mx-auto mt-1.5 max-w-md text-sm leading-relaxed text-terminal-muted">
          {detail}
        </p>
      ) : null}
      {action ? (
        <Link href={action.href} className="btn-secondary mt-4">
          {action.label}
        </Link>
      ) : null}
    </div>
  );
}
