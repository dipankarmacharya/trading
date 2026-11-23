import type { ReactNode } from "react";

import { friendlyStatus } from "@/lib/friendlyStatus";

import {
  parseInlineMarkdown,
  splitMarkdownParagraphs,
} from "@/lib/agent/format";

/** A markdown table row such as `| a | b |`. */
function isTableLine(line: string): boolean {
  const t = line.trim();
  return t.startsWith("|") && t.endsWith("|") && t.length > 1;
}

/** The `| --- | :---: |` separator under a table header. */
function isTableSeparator(line: string): boolean {
  return /^\|(\s*:?-{3,}:?\s*\|)+$/.test(line.trim());
}

function splitTableCells(line: string): string[] {
  return line
    .trim()
    .slice(1, -1)
    .split("|")
    .map((c) => c.trim());
}

/** A whole line wrapped in single asterisks, e.g. `*Source: …*`. */
function italicLine(line: string): string | null {
  const t = line.trim();
  if (t.length > 2 && t.startsWith("*") && t.endsWith("*") && !t.startsWith("**")) {
    return t.slice(1, -1);
  }
  return null;
}

function InlineText({ text }: { text: string }) {
  return (
    <>
      {parseInlineMarkdown(text).map((seg, k) => (
        <Inline key={k} seg={seg} />
      ))}
    </>
  );
}

function MarkdownTable({ rows }: { rows: string[] }) {
  const hasHeader = rows.length > 1 && isTableSeparator(rows[1]);
  const header = hasHeader ? splitTableCells(rows[0]) : null;
  const body = (hasHeader ? rows.slice(2) : rows)
    .filter((r) => !isTableSeparator(r))
    .map(splitTableCells);
  return (
    <div className="overflow-x-auto rounded border border-terminal-border">
      <table className="w-full border-collapse text-left text-xs">
        {header && (
          <thead className="bg-black/30">
            <tr>
              {header.map((cell, i) => (
                <th
                  key={i}
                  className="border-b border-terminal-border px-2 py-1.5 font-semibold text-terminal-muted"
                >
                  <InlineText text={cell} />
                </th>
              ))}
            </tr>
          </thead>
        )}
        <tbody>
          {body.map((cells, r) => (
            <tr key={r} className="border-b border-terminal-border/60 last:border-0">
              {cells.map((cell, c) => (
                <td key={c} className="px-2 py-1.5 align-top">
                  <InlineText text={cell} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function renderLines(lines: string[]): ReactNode[] {
  const out: ReactNode[] = [];
  for (let j = 0; j < lines.length; j++) {
    const line = lines[j];
    const trimmed = line.trim();

    if (isTableLine(trimmed)) {
      const rows: string[] = [];
      while (j < lines.length && isTableLine(lines[j])) {
        rows.push(lines[j]);
        j++;
      }
      j--; // the for-loop increments past the last table row
      out.push(<MarkdownTable key={`t${j}`} rows={rows} />);
      continue;
    }
    if (trimmed.startsWith("### ")) {
      out.push(
        <h3 key={j} className="text-sm font-semibold text-terminal-text">
          {trimmed.slice(4)}
        </h3>,
      );
      continue;
    }
    if (trimmed.startsWith("#### ")) {
      out.push(
        <h4 key={j} className="text-sm font-semibold text-terminal-pass">
          {trimmed.slice(5)}
        </h4>,
      );
      continue;
    }
    if (trimmed.startsWith("- ")) {
      out.push(
        <div key={j} className="flex gap-2 pl-1">
          <span className="text-terminal-muted">•</span>
          <span>
            <InlineText text={trimmed.slice(2)} />
          </span>
        </div>,
      );
      continue;
    }
    const italic = italicLine(trimmed);
    if (italic !== null) {
      out.push(
        <p key={j} className="italic text-terminal-muted">
          <InlineText text={italic} />
        </p>,
      );
      continue;
    }
    out.push(
      <p key={j}>
        <InlineText text={line} />
      </p>,
    );
  }
  return out;
}

export function AgentMarkdown({ text }: { text: string }) {
  const paragraphs = splitMarkdownParagraphs(text);
  if (!paragraphs.length) {
    return (
      <p className="text-sm text-terminal-muted">No explanation was returned.</p>
    );
  }
  return (
    <div className="space-y-2 text-sm leading-relaxed text-terminal-text">
      {paragraphs.map((para, i) => (
        <div key={i} className="space-y-1">
          {renderLines(para.split("\n"))}
        </div>
      ))}
    </div>
  );
}

function Inline({
  seg,
}: {
  seg: { type: string; value: string };
}) {
  if (seg.type === "bold") {
    return <strong className="font-semibold text-terminal-text">{seg.value}</strong>;
  }
  if (seg.type === "code") {
    const friendly = friendlyStatus(seg.value);
    if (friendly) {
      return (
        <span
          title={`${friendly.meaning} (${seg.value})`}
          className="rounded bg-white/[0.06] px-1.5 py-0.5 text-[13px] font-medium text-terminal-text"
        >
          {friendly.label}
        </span>
      );
    }
    return (
      <code className="rounded bg-black/40 px-1 py-0.5 font-mono text-[11px] text-terminal-pass">
        {seg.value}
      </code>
    );
  }
  return <>{seg.value}</>;
}
