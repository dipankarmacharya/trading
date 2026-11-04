export type NavAvailability =
  | "live" // Overview / settings health wired in 2.1
  | "api_ready" // Backend endpoint exists; UI interactions deferred (2.2+)
  | "deferred"; // Backend wrap not implemented yet

export interface NavItem {
  href: string;
  label: string;
  short: string;
  availability: NavAvailability;
  description: string;
}

export const NAV_ITEMS: NavItem[] = [
  {
    href: "/",
    label: "Overview",
    short: "OV",
    availability: "live",
    description: "System health, workspace status, and recent execution history.",
  },
  {
    href: "/agent",
    label: "AI Assistant",
    short: "AI",
    availability: "live",
    description:
      "Conversational research agent — plain English over allowlisted playbooks (Phase 6.3).",
  },
  {
    href: "/scanner",
    label: "Market Scanner",
    short: "SC",
    availability: "live",
    description: "Universe / daily / ORB scans via original scan.py (Phase 2.2).",
  },
  {
    href: "/signals",
    label: "Signals",
    short: "SG",
    availability: "live",
    description: "Entry check via trader-entry (Phase 2.3 guided desk).",
  },
  {
    href: "/analyze",
    label: "Stock Analysis",
    short: "AN",
    availability: "live",
    description: "Per-symbol research: entry → exit → size → risk (Phase 2.3).",
  },
  {
    href: "/charts",
    label: "Charts",
    short: "CH",
    availability: "live",
    description: "OHLCV candlesticks with plan overlays (Phase 3.1).",
  },
  {
    href: "/plan",
    label: "Trade Planner",
    short: "PL",
    availability: "live",
    description: "Stop / target plans from trader-exit (Phase 2.3).",
  },
  {
    href: "/risk",
    label: "Risk & Sizing",
    short: "RS",
    availability: "live",
    description: "Budget sizing and risk PASS/BLOCK (Phase 2.3).",
  },
  {
    href: "/timemachine",
    label: "Time Machine",
    short: "TM",
    availability: "live",
    description: "Monte Carlo vs historical firings via trader-timemachine (Phase 3.2).",
  },
  {
    href: "/news",
    label: "News & Catalysts",
    short: "NW",
    availability: "live",
    description: "Yahoo headlines + SEC 8-Ks via original trader-news (Phase 4.1).",
  },
  {
    href: "/analyst",
    label: "Company Analyst",
    short: "CA",
    availability: "live",
    description: "SEC XBRL facts via original trader-analyst/facts.py (Phase 4.2).",
  },
  {
    href: "/alerts",
    label: "Alerts & Monitoring",
    short: "AL",
    availability: "live",
    description: "Price/clock rules via original trader-alerts — manual check only (Phase 4.3).",
  },
  {
    href: "/congress",
    label: "Congressional Disclosures",
    short: "CD",
    availability: "live",
    description: "House Clerk PTRs via original trader-pelosi/ptr.py (Phase 4.4).",
  },
  {
    href: "/tickets",
    label: "Paper Tickets",
    short: "TK",
    availability: "live",
    description: "ticket.py show/approve/decline/flatten — local ticket ledger; mock fills on /broker (Phase 5.5).",
  },
  {
    href: "/broker",
    label: "Paper Broker",
    short: "BR",
    availability: "live",
    description:
      "SIMULATED mock execution + historical ledger (Phase 5.3/5.3.1). Real submit stays 403.",
  },
  {
    href: "/journal",
    label: "Trading Journal",
    short: "JN",
    availability: "live",
    description: "SIMULATED mock fills journal (live vs historical ledgers).",
  },
  {
    href: "/settings",
    label: "Settings & Health",
    short: "ST",
    availability: "live",
    description: "Paper lock, CORS notes, and live API health.",
  },
];

export function availabilityLabel(a: NavAvailability): string {
  switch (a) {
    case "live":
      return "Live";
    case "api_ready":
      return "API ready";
    case "deferred":
      return "Not wired";
  }
}
