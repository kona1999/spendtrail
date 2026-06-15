import { ForecastStatus } from "../../lib/api";
import { fmtMoney, getCurrencySymbol } from "../../lib/format";
import { useForecast } from "../../hooks/useHome";

const STATUS_TONE: Record<ForecastStatus, string> = {
  under: "#2ecc71",
  pace: "#8b949e",
  over: "#ff6b6b",
  no_budget: "#8b949e",
};

const STATUS_LABEL: Record<ForecastStatus, string> = {
  under: "Under budget",
  pace: "On pace",
  over: "Projected over",
  no_budget: "No budget set",
};

const CONFIDENCE_LABEL = { low: "Low", medium: "Medium", high: "High" } as const;

export default function ForecastStrip() {
  const sym = getCurrencySymbol();
  const q = useForecast();

  if (q.isLoading || q.error || !q.data) return null;
  const f = q.data;

  // Day 1 has no spend pace to project from — hide rather than show noise.
  if (f.day_of_month <= 1) return null;

  const tone = STATUS_TONE[f.total.status];

  return (
    <div className="panel flex flex-wrap items-center gap-x-6 gap-y-2">
      <div>
        <div className="text-xs text-muted">
          Projected spend · {f.year_month}
        </div>
        <div className="text-2xl font-bold mt-0.5" style={{ color: tone }}>
          {fmtMoney(f.total.projected, sym)}
        </div>
      </div>
      <div className="text-sm">
        <span style={{ color: tone }} className="font-medium">
          {STATUS_LABEL[f.total.status]}
        </span>
        {f.total.budget > 0 && (
          <span className="text-muted">
            {" "}
            · budget {fmtMoney(f.total.budget, sym)}
          </span>
        )}
      </div>
      {f.total.seasonal_adjustment_pct != null &&
        Math.abs(f.total.seasonal_adjustment_pct) > 15 && (
          <div className="text-xs text-muted" title="Based on same month last year vs your 12-month average">
            {f.total.seasonal_adjustment_pct > 0 ? "↑" : "↓"}
            {Math.abs(f.total.seasonal_adjustment_pct).toFixed(0)}% seasonal
          </div>
        )}
      <div className="ml-auto flex items-center gap-2 text-xs text-muted">
        <span>
          Day {f.day_of_month}/{f.days_in_month}
        </span>
        <span
          className="px-2 py-0.5 rounded-full border border-border"
          title="Forecast confidence grows as the month progresses"
        >
          {CONFIDENCE_LABEL[f.confidence]} confidence
        </span>
      </div>
    </div>
  );
}
