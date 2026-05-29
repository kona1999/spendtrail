export const CATEGORY_PALETTE = [
  "#3b82f6", "#ef4444", "#10b981", "#f59e0b", "#8b5cf6",
  "#ec4899", "#14b8a6", "#f97316", "#84cc16", "#06b6d4",
];

export function colorForCategory(cat: string, index: number): string {
  return CATEGORY_PALETTE[index % CATEGORY_PALETTE.length];
}

export const baseLayout = {
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  font: { color: "#e6edf3", family: "ui-sans-serif, system-ui, sans-serif" },
  margin: { t: 20, b: 40, l: 50, r: 20 },
};
