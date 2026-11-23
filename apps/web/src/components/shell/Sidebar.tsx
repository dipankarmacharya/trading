"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { APP_NAME } from "@/lib/config";
import { NAV_ITEMS, isActivePath, type NavItem } from "@/lib/nav";

const ADVANCED_KEY = "traderos.nav.advancedOpen";

/**
 * Active-route highlight is mount-gated.
 *
 * `usePathname()` can disagree between the SSR markup for the shared root
 * layout and the first client paint, and Next.js <Link> can auto-mark
 * aria-current during hydration. Server + first client paint therefore render
 * every item as inactive; after mount we apply the real active state.
 */
export function Sidebar({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const pathname = usePathname() || "";
  const [mounted, setMounted] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);

  const advanced = NAV_ITEMS.filter((i) => i.group === "advanced");
  const onAdvancedPage = advanced.some((i) => isActivePath(i.href, pathname));

  useEffect(() => {
    setMounted(true);
    try {
      if (window.localStorage.getItem(ADVANCED_KEY) === "1") setAdvancedOpen(true);
    } catch {
      /* storage unavailable — keep collapsed */
    }
  }, []);

  const toggleAdvanced = () => {
    setAdvancedOpen((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(ADVANCED_KEY, next ? "1" : "0");
      } catch {
        /* ignore */
      }
      return next;
    });
  };

  const showAdvanced = advancedOpen || (mounted && onAdvancedPage);
  const active = (item: NavItem) => mounted && isActivePath(item.href, pathname);

  const home = NAV_ITEMS.filter((i) => i.group === "home");
  const steps = NAV_ITEMS.filter((i) => i.group === "steps");
  const assistant = NAV_ITEMS.filter((i) => i.group === "assistant");

  return (
    <>
      <div
        className={`fixed inset-0 z-40 bg-black/60 transition-opacity lg:hidden ${
          open ? "opacity-100" : "pointer-events-none opacity-0"
        }`}
        onClick={onClose}
        aria-hidden={!open}
      />
      <aside
        className={`fixed inset-y-0 left-0 z-50 flex w-72 flex-col border-r border-terminal-border bg-[#0b0f15] transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="px-5 pb-4 pt-5">
          <Link href="/" className="flex items-center gap-3" onClick={onClose}>
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent/15 text-accent">
              <Icon name="chart-up" className="h-5 w-5" strokeWidth={2} />
            </span>
            <span>
              <span className="block text-base font-semibold tracking-tight text-terminal-text">
                {APP_NAME}
              </span>
              <span className="block text-xs text-terminal-muted">Practice trading, safely</span>
            </span>
          </Link>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 pb-4" aria-label="Primary">
          <ul className="space-y-1">
            {home.map((item) => (
              <NavLink key={item.href} item={item} active={active(item)} onClick={onClose} />
            ))}
          </ul>

          <SectionLabel>Daily routine</SectionLabel>
          <ul className="space-y-1">
            {steps.map((item) => (
              <NavLink key={item.href} item={item} active={active(item)} onClick={onClose} />
            ))}
          </ul>

          <SectionLabel>Need help?</SectionLabel>
          <ul className="space-y-1">
            {assistant.map((item) => (
              <NavLink key={item.href} item={item} active={active(item)} onClick={onClose} />
            ))}
          </ul>

          <button
            type="button"
            onClick={toggleAdvanced}
            aria-expanded={showAdvanced}
            className="mt-6 flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-xs font-medium text-terminal-muted transition-colors hover:bg-white/[0.04] hover:text-terminal-text"
          >
            <span>Advanced tools</span>
            <Icon
              name="chevron"
              className={`h-4 w-4 transition-transform ${showAdvanced ? "rotate-90" : ""}`}
            />
          </button>
          {showAdvanced ? (
            <ul className="mt-1 space-y-0.5">
              {advanced.map((item) => (
                <NavLink
                  key={item.href}
                  item={item}
                  active={active(item)}
                  onClick={onClose}
                  compact
                />
              ))}
            </ul>
          ) : null}
        </nav>

        <div className="m-3 rounded-lg border border-terminal-pass/25 bg-terminal-pass/[0.07] px-4 py-3">
          <p className="text-xs font-semibold text-terminal-pass">Practice mode</p>
          <p className="mt-0.5 text-xs leading-relaxed text-terminal-muted">
            Pretend money only. Nothing here can place a real order.
          </p>
        </div>
      </aside>
    </>
  );
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p className="mb-1.5 mt-6 px-3 text-[11px] font-semibold uppercase tracking-wider text-terminal-muted/70">
      {children}
    </p>
  );
}

function NavLink({
  item,
  active,
  onClick,
  compact = false,
}: {
  item: NavItem;
  active: boolean;
  onClick: () => void;
  compact?: boolean;
}) {
  return (
    <li>
      <Link
        href={item.href}
        onClick={onClick}
        aria-current={active ? "page" : undefined}
        title={item.hint}
        className={`group flex items-center gap-3 rounded-md px-3 transition-colors ${
          compact ? "py-1.5 text-[13px]" : "py-2 text-sm"
        } ${
          active
            ? "bg-accent/15 text-terminal-text"
            : "text-terminal-muted hover:bg-white/[0.04] hover:text-terminal-text"
        }`}
      >
        {item.step ? (
          <span
            className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
              active ? "bg-accent text-[#0d1117]" : "bg-white/[0.06] text-terminal-muted group-hover:text-terminal-text"
            }`}
          >
            {item.step}
          </span>
        ) : (
          <Icon
            name={item.icon}
            className={`shrink-0 ${compact ? "h-4 w-4" : "h-5 w-5"} ${
              active ? "text-accent" : ""
            }`}
          />
        )}
        <span className="min-w-0 flex-1 truncate font-medium">{item.label}</span>
      </Link>
    </li>
  );
}
