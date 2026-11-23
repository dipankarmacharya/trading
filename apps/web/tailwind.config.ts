import type { Config } from "tailwindcss";

/**
 * Colour tokens. The `terminal-*` names are kept so every existing screen picks
 * up the new palette automatically; the values are a softer, friendlier dark theme.
 */
const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        terminal: {
          bg: "#0D1117",
          panel: "#151B24",
          border: "#262F3D",
          muted: "#97A3B6",
          text: "#EDF1F7",
          pass: "#34D399", // good / success (green)
          wait: "#FBBF24", // caution (amber)
          block: "#F87171", // problem / loss (red)
        },
        accent: {
          DEFAULT: "#7C8CF8", // primary actions and highlights (soft indigo)
          strong: "#6366F1",
          soft: "rgba(124, 140, 248, 0.14)",
        },
      },
      borderRadius: {
        DEFAULT: "0.5rem",
        md: "0.625rem",
        lg: "0.875rem",
        xl: "1.125rem",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "ui-sans-serif", "system-ui"],
        mono: ["var(--font-mono)", "ui-monospace", "SFMono-Regular"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(0,0,0,0.25), 0 8px 24px -12px rgba(0,0,0,0.45)",
      },
    },
  },
  plugins: [],
};

export default config;
