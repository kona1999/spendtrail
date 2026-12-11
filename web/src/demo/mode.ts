/** True when built with VITE_DEMO=1 (the static portfolio demo). Vite inlines
 *  this at build time, so demo-only code is tree-shaken out of normal builds. */
export const DEMO = import.meta.env.VITE_DEMO === "1";

export const DEMO_USER_EMAIL = "demo@example.com";
export const DEMO_REPO_URL = "https://github.com/kona1999/spendtrail";
