import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        terminal: {
          bg: "#0B0E11",
          panel: "#12161C",
          border: "#1E2530",
          muted: "#8B95A5",
          text: "#E8EDF5",
          pass: "#2DD4BF",
          wait: "#F59E0B",
          block: "#F04343",
        },
      },
      fontFamily: {
        sans: ["var(--font-geist-sans)", "ui-sans-serif", "system-ui"],
        mono: ["var(--font-geist-mono)", "ui-monospace", "SFMono-Regular"],
      },
    },
  },
  plugins: [],
};

export default config;
