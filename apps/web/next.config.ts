import type { NextConfig } from "next";

/**
 * Separate dist dirs so `npm run build` cannot wipe a running `next dev` cache.
 * Evidence (2026-11-03): concurrent build + long-lived next-server left .next without
 * app-paths-manifest.json / routes-manifest.json → HTTP 500; earlier missing './619.js'.
 */
const distDir = process.env.NEXT_DIST_DIR || ".next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  distDir,
  // Hide the floating dev-mode badge; it covered the sidebar's practice-mode note.
  devIndicators: false,
};

export default nextConfig;
