/** Frontend runtime config. Never put secrets here. */

export const API_BASE_URL =
  (typeof process !== "undefined" && process.env.NEXT_PUBLIC_TRADEROS_API_URL) ||
  "http://127.0.0.1:8000";

export const APP_NAME = "TraderOS AI";
export const APP_PHASE = "Phase 5.5";
