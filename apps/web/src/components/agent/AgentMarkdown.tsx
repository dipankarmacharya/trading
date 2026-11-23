import {
  parseInlineMarkdown,
  splitMarkdownParagraphs,
} from "@/lib/agent/format";

export function AgentMarkdown({ text }: { text: string }) {
  const paragraphs = splitMarkdownParagraphs(text);
  if (!paragraphs.length) {
    return (
      <p className="text-sm text-terminal-muted">No explanation was returned.</p>
    );
  }
  return (
    <div className="space-y-2 text-sm leading-relaxed text-terminal-text">
      {paragraphs.map((para, i) => {
        const lines = para.split("\n");
        return (
          <div key={i} className="space-y-1">
            {lines.map((line, j) => {
              const trimmed = line.trim();
              if (trimmed.startsWith("### ")) {
                return (
                  <h3
                    key={j}
                    className="text-sm font-semibold text-terminal-text"
                  >
                    {trimmed.slice(4)}
                  </h3>
                );
              }
              if (trimmed.startsWith("#### ")) {
                return (
                  <h4
                    key={j}
                    className="text-sm font-semibold text-terminal-pass"
                  >
                    {trimmed.slice(5)}
                  </h4>
                );
              }
              if (trimmed.startsWith("- ")) {
                return (
                  <div key={j} className="flex gap-2 pl-1">
                    <span className="text-terminal-muted">•</span>
                    <span>
                      {parseInlineMarkdown(trimmed.slice(2)).map((seg, k) => (
                        <Inline key={k} seg={seg} />
                      ))}
                    </span>
                  </div>
                );
              }
              return (
                <p key={j}>
                  {parseInlineMarkdown(line).map((seg, k) => (
                    <Inline key={k} seg={seg} />
                  ))}
                </p>
              );
            })}
          </div>
        );
      })}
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
    return (
      <code className="rounded bg-black/40 px-1 py-0.5 font-mono text-[11px] text-terminal-pass">
        {seg.value}
      </code>
    );
  }
  return <>{seg.value}</>;
}
