import { useEffect, useState } from "react";

export type Theme = "light" | "dark";

function readTheme(): Theme {
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}

/**
 * Tracks the active color theme by observing the `.dark` class on <html>
 * (toggled by ThemeToggle). Components that render Plotly charts use this so
 * the chart re-renders with theme-appropriate text/grid colors — Plotly draws
 * to a canvas/SVG and does not inherit our CSS variables.
 */
export function useTheme(): Theme {
  const [theme, setTheme] = useState<Theme>(readTheme);
  useEffect(() => {
    const obs = new MutationObserver(() => setTheme(readTheme()));
    obs.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class"],
    });
    return () => obs.disconnect();
  }, []);
  return theme;
}
