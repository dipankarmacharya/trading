"use client";

import { useEffect, useId, useRef, useState } from "react";
import { GLOSSARY, type GlossaryKey } from "@/lib/glossary";

/**
 * A small ⓘ button that explains a word in plain English.
 * Opens on hover, keyboard focus, or tap (for phones); Esc or tapping outside closes it.
 */
export function InfoTip({
  term,
  text,
  label,
  align = "center",
}: {
  /** Glossary entry to show. */
  term?: GlossaryKey;
  /** Custom explanation (used when no glossary term fits). */
  text?: string;
  /** Accessible name, e.g. "What is a stop-loss?" */
  label?: string;
  align?: "start" | "center" | "end";
}) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const ref = useRef<HTMLSpanElement>(null);
  const id = useId();
  const body = text ?? (term ? GLOSSARY[term] : "");

  useEffect(() => {
    if (!pinned) return;
    const onDown = (e: MouseEvent | TouchEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setPinned(false);
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPinned(false);
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("touchstart", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("touchstart", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [pinned]);

  if (!body) return null;
  const pos =
    align === "start" ? "left-0" : align === "end" ? "right-0" : "left-1/2 -translate-x-1/2";

  return (
    <span
      ref={ref}
      className="relative inline-flex align-middle normal-case tracking-normal"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => !pinned && setOpen(false)}
    >
      <button
        type="button"
        aria-label={label ?? "What does this mean?"}
        aria-describedby={open ? id : undefined}
        aria-expanded={open}
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          const next = !pinned;
          setPinned(next);
          setOpen(next);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => !pinned && setOpen(false)}
        className="ml-1 inline-flex h-4 w-4 items-center justify-center rounded-full border border-accent/50 text-[10px] font-bold leading-none text-accent transition-colors hover:bg-accent/20"
      >
        i
      </button>
      {open ? (
        <span
          id={id}
          role="tooltip"
          className={`absolute top-6 z-50 w-64 whitespace-normal rounded-lg border border-terminal-border bg-[#1b2230] px-3 py-2.5 text-left font-sans text-[13px] font-normal leading-relaxed text-terminal-text shadow-card ${pos}`}
        >
          {body}
        </span>
      ) : null}
    </span>
  );
}
