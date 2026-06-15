import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Plot from "../components/Plot";
import { fetchHealthScore, HealthScore } from "../lib/api";
import { CHART_COLORS } from "../lib/palette";
import { useTheme } from "../lib/useTheme";

const COMPONENT_META: { key: string; label: string; weight: string }[] = [
  { key: "savings_rate",   label: "💰 Savings Rate",    weight: "25%" },
  { key: "goal_adherence", label: "🎯 Goal Adherence",  weight: "20%" },
  { key: "spend_trend",    label: "📈 Spend Trend",     weight: "20%" },
  { key: "emergency_fund", label: "🛡️ Emergency Fund",  weight: "20%" },
  { key: "debt_to_income", label: "💳 Debt-to-Income",  weight: "15%" },
];

function scoreColor(score: number): string {
  if (score >= 75) return "#2ecc71";
  if (score >= 60) return "#f39c12";
  if (score >= 45) return "#e67e22";
  return "#e74c3c";
}

function ComponentBar({
  label,
  weight,
  raw,
  weighted,
}: {
  label: string;
  weight: string;
  raw: number;
  weighted: number;
}) {
  const barColor =
    raw >= 75 ? "#2ecc71" : raw >= 50 ? "#f39c12" : "#e74c3c";
  return (
    <div className="mb-5">
      <div className="flex justify-between items-baseline mb-1.5">
        <span className="font-semibold text-sm">{label}</span>
        <span className="text-xs text-muted">
          weight {weight} · weighted {weighted.toFixed(1)}
        </span>
      </div>
      <div className="w-full h-2 rounded-full bg-border overflow-hidden">
        <div
          className="h-full rounded-full transition-all"
          style={{ width: `${Math.min(100, Math.max(0, raw))}%`, background: barColor }}
        />
      </div>
      <div className="text-xs mt-1" style={{ color: barColor }}>
        {raw.toFixed(0)} / 100
      </div>
    </div>
  );
}

export default function HealthTab() {
  const chartText = CHART_COLORS[useTheme()].text;
  const [nMonths, setNMonths] = useState(3);
  const q = useQuery<HealthScore>({
    queryKey: ["health_score", nMonths],
    queryFn: () => fetchHealthScore(nMonths),
  });

  if (q.error) {
    return (
      <div className="panel text-danger">
        Failed to load: {(q.error as Error).message}
      </div>
    );
  }

  if (q.isLoading || !q.data) {
    return <div className="panel text-muted">Loading…</div>;
  }

  const { score, grade, components, insights, emergency_fund_months, debt_to_income_pct } = q.data;
  const color = scoreColor(score);

  return (
    <div className="space-y-4">
      <section className="panel flex items-start justify-between gap-3 flex-wrap">
        <div>
          <h3 className="font-semibold">🏥 Financial Health Score</h3>
          <p className="text-xs text-muted mt-1">
            Weighted across savings rate (25%), goal adherence (20%), spend trend (20%),
            emergency fund (20%), and debt-to-income (15%) — computed from your last {nMonths} months.
          </p>
        </div>
        <label className="text-xs text-muted flex items-center gap-2">
          Window:
          <select
            value={nMonths}
            onChange={(e) => setNMonths(Number(e.target.value))}
            className="text-sm"
          >
            {[1, 3, 6, 12].map((m) => (
              <option key={m} value={m}>
                {m} mo
              </option>
            ))}
          </select>
        </label>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
        <section className="panel lg:col-span-2">
          <Plot
            data={[
              {
                type: "indicator",
                mode: "gauge+number",
                value: score,
                number: { font: { size: 52, color } },
                title: {
                  text: `Grade <b>${grade}</b>`,
                  font: { size: 18, color: chartText },
                },
                gauge: {
                  axis: {
                    range: [0, 100],
                    tickwidth: 1,
                    tickcolor: "#8b949e",
                    tickvals: [0, 25, 50, 75, 100],
                  },
                  bar: { color, thickness: 0.28 },
                  bgcolor: "rgba(0,0,0,0)",
                  borderwidth: 0,
                  steps: [
                    { range: [0, 45], color: "rgba(231,76,60,0.12)" },
                    { range: [45, 60], color: "rgba(230,126,34,0.12)" },
                    { range: [60, 75], color: "rgba(243,156,18,0.12)" },
                    { range: [75, 100], color: "rgba(46,204,113,0.12)" },
                  ],
                },
              } as any,
            ]}
            layout={
              {
                paper_bgcolor: "rgba(0,0,0,0)",
                plot_bgcolor: "rgba(0,0,0,0)",
                font: { color: chartText, size: 13 },
                margin: { t: 20, b: 10, l: 20, r: 20 },
                height: 280,
              } as any
            }
            useResizeHandler
            style={{ width: "100%", height: 280 }}
            config={{ displayModeBar: false }}
          />
        </section>

        <section className="panel lg:col-span-3">
          <div className="text-xs uppercase tracking-widest text-muted mb-4">
            Score breakdown
          </div>
          {COMPONENT_META.map((m) => {
            const c = components[m.key];
            if (!c) return null;
            return (
              <ComponentBar
                key={m.key}
                label={m.label}
                weight={m.weight}
                raw={c.raw}
                weighted={c.weighted}
              />
            );
          })}
          {emergency_fund_months > 0 && (
            <p className="text-xs text-muted mt-1">
              🛡️ Emergency fund covers{" "}
              <span className="font-semibold">
                {emergency_fund_months.toFixed(1)} month{emergency_fund_months !== 1 ? "s" : ""}
              </span>{" "}
              of expenses
              {emergency_fund_months >= 6
                ? " — excellent buffer."
                : emergency_fund_months >= 3
                ? " — target is 3–6 months."
                : " — aim for at least 3 months."}
            </p>
          )}
          {debt_to_income_pct > 0 && (
            <p className="text-xs text-muted mt-1">
              💳 Debt payments are{" "}
              <span className="font-semibold">{debt_to_income_pct.toFixed(1)}%</span> of income
              {debt_to_income_pct < 28
                ? " — healthy range."
                : debt_to_income_pct < 36
                ? " — approaching the 36% caution threshold."
                : " — above the 36% recommended limit."}
            </p>
          )}
        </section>
      </div>

      {insights.length > 0 && (
        <section className="panel">
          <div className="text-xs uppercase tracking-widest text-muted mb-2">
            Insights
          </div>
          <ul className="space-y-2">
            {insights.map((s, i) => (
              <li key={i} className="flex gap-2 text-sm">
                <span style={{ color }}>•</span>
                <span>{s}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
