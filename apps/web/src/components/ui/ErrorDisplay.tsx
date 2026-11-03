import { ApiClientError } from "@/lib/api/types";

export function ErrorDisplay({
  title = "Request failed",
  error,
  fetchedAt,
}: {
  title?: string;
  error: Error | ApiClientError | string;
  fetchedAt?: string;
}) {
  const message = typeof error === "string" ? error : error.message;
  const code = error instanceof ApiClientError ? error.code : undefined;
  const status = error instanceof ApiClientError ? error.status : undefined;

  return (
    <div
      role="alert"
      className="rounded border border-terminal-block/40 bg-terminal-block/10 px-4 py-3"
    >
      <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-block">
        API failure
      </p>
      <p className="mt-1 text-sm font-medium text-terminal-text">{title}</p>
      <p className="mt-1 text-xs leading-relaxed text-terminal-muted">{message}</p>
      <div className="mt-2 flex flex-wrap gap-3 font-mono text-[10px] text-terminal-muted">
        {code ? <span>code: {code}</span> : null}
        {status != null && status > 0 ? <span>http: {status}</span> : null}
        {fetchedAt ? <span>as of: {fetchedAt}</span> : null}
      </div>
      <p className="mt-2 text-[11px] text-terminal-muted">
        This is an API or network failure — not the same as an empty history or a zero-hit scan.
      </p>
    </div>
  );
}
