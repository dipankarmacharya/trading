"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { StatusBadge, availabilityTone } from "@/components/ui/StatusBadge";
import { APP_NAME, APP_PHASE } from "@/lib/config";
import { NAV_ITEMS, availabilityLabel } from "@/lib/nav";

export function Sidebar({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const pathname = usePathname();

  return (
    <>
      <div
        className={`fixed inset-0 z-40 bg-black/50 transition-opacity lg:hidden ${
          open ? "opacity-100" : "pointer-events-none opacity-0"
        }`}
        onClick={onClose}
        aria-hidden={!open}
      />
      <aside
        className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col border-r border-terminal-border bg-[#0a0d11] transition-transform lg:static lg:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="border-b border-terminal-border px-4 py-4">
          <Link href="/" className="block" onClick={onClose}>
            <div className="font-mono text-[10px] uppercase tracking-[0.2em] text-terminal-pass">
              {APP_PHASE}
            </div>
            <div className="mt-1 text-base font-semibold tracking-tight text-terminal-text">
              {APP_NAME}
            </div>
            <div className="mt-0.5 font-mono text-[10px] text-terminal-muted">
              Paper research terminal
            </div>
          </Link>
        </div>

        <nav className="flex-1 overflow-y-auto px-2 py-3" aria-label="Primary">
          <ul className="space-y-0.5">
            {NAV_ITEMS.map((item) => {
              const active =
                item.href === "/"
                  ? pathname === "/"
                  : pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    onClick={onClose}
                    className={`group flex items-center gap-2 rounded px-2.5 py-2 text-sm transition-colors ${
                      active
                        ? "bg-white/[0.06] text-terminal-text"
                        : "text-terminal-muted hover:bg-white/[0.03] hover:text-terminal-text"
                    }`}
                  >
                    <span
                      className={`w-6 shrink-0 font-mono text-[10px] ${
                        active ? "text-terminal-pass" : "text-terminal-muted"
                      }`}
                    >
                      {item.short}
                    </span>
                    <span className="min-w-0 flex-1 truncate">{item.label}</span>
                    <StatusBadge tone={availabilityTone(item.availability)}>
                      {availabilityLabel(item.availability) === "Live"
                        ? "Live"
                        : availabilityLabel(item.availability) === "API ready"
                          ? "API"
                          : "Soon"}
                    </StatusBadge>
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="border-t border-terminal-border px-4 py-3 font-mono text-[10px] leading-relaxed text-terminal-muted">
          Original engine calculations only.
          <br />
          No invented strategies.
        </div>
      </aside>
    </>
  );
}
