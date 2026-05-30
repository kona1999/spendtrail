import { lazy, Suspense } from "react";
import type { ComponentProps } from "react";

// Plotly is ~5 MB. Load it lazily so it lands in its own chunk and only
// downloads when a chart actually renders — the launcher Home and other
// chart-free views no longer pay for it on initial load.
const LazyPlot = lazy(() => import("./PlotImpl"));

type PlotProps = ComponentProps<typeof LazyPlot>;

export default function Plot(props: PlotProps) {
  return (
    <Suspense
      fallback={<div className="text-muted text-sm py-8 text-center">Loading chart…</div>}
    >
      <LazyPlot {...props} />
    </Suspense>
  );
}
