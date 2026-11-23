"use client";

import { useCallback, useEffect, useState } from "react";
import { Sidebar } from "@/components/shell/Sidebar";
import { TopBar } from "@/components/shell/TopBar";
import { api } from "@/lib/api/client";
import type { ConnectionState, HealthResponse } from "@/lib/api/types";

export function AppShell({ children }: { children: React.ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [connection, setConnection] = useState<ConnectionState>("checking");
  const [connectionDetail, setConnectionDetail] = useState<string>();
  const [paper, setPaper] = useState<boolean | null>(null);

  const refreshConnection = useCallback(async () => {
    const result = await api.health();
    if (!result.ok) {
      setConnection("offline");
      setConnectionDetail(result.error.message);
      setPaper(null);
      return;
    }
    const health: HealthResponse = result.data;
    setPaper(health.workspace?.paper ?? health.paper_default);
    if (!health.ok) {
      setConnection("degraded");
      setConnectionDetail(health.note || "Health reported ok=false");
    } else {
      setConnection("online");
      setConnectionDetail(
        `phase1_step=${health.phase1_step}; engine=${health.engine_sha?.slice(0, 7) || "n/a"}`,
      );
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const tick = async () => {
      if (cancelled) return;
      await refreshConnection();
    };
    void tick();
    const id = window.setInterval(() => void tick(), 15000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [refreshConnection]);

  return (
    <div className="flex min-h-screen bg-terminal-bg text-terminal-text">
      <Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          connection={connection}
          connectionDetail={connectionDetail}
          paper={paper}
          onMenu={() => setMenuOpen(true)}
        />
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">{children}</main>
      </div>
    </div>
  );
}
