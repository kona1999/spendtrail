// The heavy Plotly bundle (~5 MB) lives here, isolated so it can be code-split
// into its own chunk and loaded on demand. Import it only via the lazy wrapper
// in Plot.tsx — never import this module directly.
import createPlotlyComponent from "react-plotly.js/factory";
import Plotly from "plotly.js-dist-min";

const Plot = createPlotlyComponent(Plotly as unknown as Parameters<typeof createPlotlyComponent>[0]);

export default Plot;
