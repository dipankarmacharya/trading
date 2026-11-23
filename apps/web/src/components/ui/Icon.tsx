import type { NavIconName } from "@/lib/nav";

/** Small outline icons (24×24, stroke-based) so the app needs no icon library. */
const PATHS: Record<NavIconName | "chevron" | "arrow-right" | "check" | "info" | "menu", string[]> = {
  home: ["M3 10.5 12 3l9 7.5", "M5 9.5V21h14V9.5", "M10 21v-6h4v6"],
  search: ["M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14Z", "m20 20-4.2-4.2"],
  clipboard: [
    "M9 4h6a1 1 0 0 1 1 1v1H8V5a1 1 0 0 1 1-1Z",
    "M8 5H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2",
    "M8.5 12.5 11 15l4.5-4.5",
  ],
  ticket: [
    "M4 7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v2a2 2 0 0 0 0 4v2a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-2a2 2 0 0 0 0-4Z",
    "M14 5v12",
  ],
  "chart-up": ["M4 20h16", "M4 16l5-5 4 3 7-8", "M15 6h5v5"],
  chat: [
    "M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.4A8 8 0 1 1 21 12Z",
    "M8.5 12h.01M12 12h.01M15.5 12h.01",
  ],
  candles: ["M7 4v16", "M5 8h4v7H5z", "M17 3v18", "M15 7h4v9h-4z"],
  bolt: ["M13 2 4 14h7l-1 8 9-12h-7l1-8Z"],
  flag: ["M5 21V4", "M5 4h11l-2 4 2 4H5"],
  shield: ["M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6l-7-3Z"],
  clock: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z", "M12 7v5l3 2"],
  news: [
    "M5 5h11v14H6a1 1 0 0 1-1-1Z",
    "M16 9h3v9a1 1 0 0 1-1 1h-2",
    "M8 9h5M8 12h5M8 15h3",
  ],
  building: ["M4 21h16", "M6 21V8l6-4 6 4v13", "M10 21v-4h4v4", "M9 11h.01M15 11h.01M9 14h.01M15 14h.01"],
  bell: ["M6 16V11a6 6 0 1 1 12 0v5l2 2H4l2-2Z", "M10 20a2 2 0 0 0 4 0"],
  landmark: ["M3 21h18", "M5 21V10M9.5 21V10M14.5 21V10M19 21V10", "M2.5 10 12 4l9.5 6Z"],
  wallet: [
    "M4 7a2 2 0 0 1 2-2h11v4",
    "M4 7v11a2 2 0 0 0 2 2h14V9H6a2 2 0 0 1-2-2Z",
    "M16 14.5h.01",
  ],
  pulse: ["M3 12h4l3-7 4 14 3-7h4"],
  gear: [
    "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z",
    "M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z",
  ],
  chevron: ["m9 6 6 6-6 6"],
  "arrow-right": ["M5 12h14", "m13 6 6 6-6 6"],
  check: ["m5 12.5 4.5 4.5L19 7.5"],
  info: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z", "M12 11v5", "M12 8h.01"],
  menu: ["M4 7h16M4 12h16M4 17h16"],
};

export type IconName = keyof typeof PATHS;

export function Icon({
  name,
  className = "h-5 w-5",
  strokeWidth = 1.8,
}: {
  name: IconName;
  className?: string;
  strokeWidth?: number;
}) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      {PATHS[name].map((d, i) => (
        <path key={i} d={d} />
      ))}
    </svg>
  );
}
