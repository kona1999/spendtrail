export const CATEGORY_PALETTE = [
  "#3b82f6", "#ef4444", "#10b981", "#f59e0b", "#8b5cf6",
  "#ec4899", "#14b8a6", "#f97316", "#84cc16", "#06b6d4",
];

export function colorForCategory(cat: string, index: number): string {
  return CATEGORY_PALETTE[index % CATEGORY_PALETTE.length];
}

import type { Theme } from "./useTheme";

/** Plotly text/grid colors per theme. Mirrors --color-text / --color-border. */
export const CHART_COLORS = {
  light: { text: "#0f172a", grid: "#e2e8f0" },
  dark: { text: "#e6edf3", grid: "#30363d" },
} as const;

/**
 * Theme-aware base Plotly layout. Plotly renders to its own canvas/SVG and does
 * not inherit CSS variables, so chart text would otherwise stay locked to the
 * dark-mode color and wash out on the light background. Pass the value from
 * useTheme() and spread the result into each chart's `layout`.
 */
export function makeBaseLayout(theme: Theme) {
  const { text } = CHART_COLORS[theme];
  return {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { color: text, family: "ui-sans-serif, system-ui, sans-serif" },
    margin: { t: 20, b: 40, l: 50, r: 20 },
  };
}
