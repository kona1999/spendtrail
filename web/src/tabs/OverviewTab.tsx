import { useMemo } from "react";
import Plot from "../components/Plot";
import { useGold } from "../hooks/useGold";
import { fmtMoney, getCurrencySymbol } from "../lib/format";

type Row = Record<string, any>;

const CATEGORY_COLORS = [
  "#3b82f6", "#ef4444", "#10b981", "#f59e0b", "#8b5cf6",
  "#ec4899", "#14b8a6", "#f97316", "#84cc16", "#06b6d4",
];

const baseLayout = {
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  font: { color: "#e6edf3", family: "ui-sans-serif, system-ui, sans-serif" },
  margin: { t: 20, b: 40, l: 50, r: 20 },
};

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="panel">
      <h3 className="font-semibold mb-3">{title}</h3>
      <div className="min-h-[320px]">{children}</div>
    </section>
  );
}

function Empty({ msg }: { msg: string }) {
  return <div className="text-muted text-sm py-8 text-center">{msg}</div>;
}

export default function OverviewTab({ months }: { months: string[] }) {
  const sym = getCurrencySymbol();
  const m = months.length ? months : undefined;
  const monthlySummary = useGold("monthly_summary", m);
  const monthlyTotals = useGold("monthly_totals", m);
  const topMerchants = useGold("top_merchants");

  const summaryRows = (monthlySummary.data?.rows ?? []) as Row[];
  const totalsRows = (monthlyTotals.data?.rows ?? []) as Row[];
  const merchantRows = (topMerchants.data?.rows ?? []) as Row[];

  const categoryAgg = useMemo(() => {
    const acc = new Map<string, number>();
    for (const r of summaryRows) {
      const key = String(r.category ?? "Other");
      acc.set(key, (acc.get(key) ?? 0) + Number(r.total_spend ?? 0));
    }
    return [...acc.entries()]
      .map(([category, total_spend]) => ({ category, total_spend }))
      .sort((a, b) => b.total_spend - a.total_spend);
  }, [summaryRows]);

  const stacked = useMemo(() => {
    const byCat: Record<string, { x: string[]; y: number[] }> = {};
    const monthsSet = new Set<string>();
    for (const r of summaryRows) {
      const cat = String(r.category ?? "Other");
      const ym = String(r.year_month ?? "");
      monthsSet.add(ym);
      if (!byCat[cat]) byCat[cat] = { x: [], y: [] };
      byCat[cat].x.push(ym);
      byCat[cat].y.push(Number(r.total_spend ?? 0));
    }
    return { byCat, months: [...monthsSet].sort() };
  }, [summaryRows]);

  const isLoading =
    monthlySummary.isLoading || monthlyTotals.isLoading || topMerchants.isLoading;

  const anyError = monthlySummary.error || monthlyTotals.error || topMerchants.error;
  if (anyError) {
    return (
      <div className="panel text-danger">
        Failed to load data:{" "}
        {(anyError as Error).message ??
          "Check that the FastAPI server is running on port 8000."}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      <div className="lg:col-span-5">
        <Panel title="🏷️ Spend by Category">
          {isLoading ? (
            <Empty msg="Loading…" />
          ) : categoryAgg.length === 0 ? (
            <Empty msg="No data available." />
          ) : (
            <Plot
              data={[
                {
                  type: "pie",
                  hole: 0.45,
                  labels: categoryAgg.map((r) => r.category),
                  values: categoryAgg.map((r) => r.total_spend),
                  marker: { colors: CATEGORY_COLORS },
                  textposition: "inside",
                  textinfo: "percent+label",
                  hovertemplate: `<b>%{label}</b><br>${sym}%{value:,.2f}<extra></extra>`,
                } as any,
              ]}
              layout={{ ...baseLayout, height: 360, showlegend: true } as any}
              useResizeHandler
              style={{ width: "100%", height: 360 }}
              config={{ displayModeBar: false }}
            />
          )}
        </Panel>
      </div>

      <div className="lg:col-span-7">
        <Panel title="📅 Monthly Spend by Category">
          {isLoading ? (
            <Empty msg="Loading…" />
          ) : Object.keys(stacked.byCat).length === 0 ? (
            <Empty msg="No data available." />
          ) : (
            <Plot
              data={Object.entries(stacked.byCat).map(([cat, d], i) => ({
                type: "bar",
                name: cat,
                x: d.x,
                y: d.y,
                marker: { color: CATEGORY_COLORS[i % CATEGORY_COLORS.length] },
              })) as any}
              layout={
                {
                  ...baseLayout,
                  barmode: "stack",
                  height: 360,
                  xaxis: { type: "category", tickangle: -30 },
                  yaxis: { title: `Amount (${sym})` },
                  legend: { orientation: "v" },
                } as any
              }
              useResizeHandler
              style={{ width: "100%", height: 360 }}
              config={{ displayModeBar: false }}
            />
          )}
        </Panel>
      </div>

      <div className="lg:col-span-6">
        <Panel title="💡 Category Breakdown">
          {isLoading ? (
            <Empty msg="Loading…" />
          ) : categoryAgg.length === 0 ? (
            <Empty msg="No data available." />
          ) : (
            <Plot
              data={[
                {
                  type: "bar",
                  orientation: "h",
                  x: [...categoryAgg].reverse().map((r) => r.total_spend),
                  y: [...categoryAgg].reverse().map((r) => r.category),
                  marker: { color: CATEGORY_COLORS[0] },
                  text: [...categoryAgg]
                    .reverse()
                    .map((r) => fmtMoney(r.total_spend, sym)),
                  textposition: "auto",
                } as any,
              ]}
              layout={
                {
                  ...baseLayout,
                  height: 340,
                  xaxis: { title: `Total Spend (${sym})` },
                } as any
              }
              useResizeHandler
              style={{ width: "100%", height: 340 }}
              config={{ displayModeBar: false }}
            />
          )}
        </Panel>
      </div>

      <div className="lg:col-span-6">
        <Panel title="🏪 Top 10 Merchants">
          {isLoading ? (
            <Empty msg="Loading…" />
          ) : merchantRows.length === 0 ? (
            <Empty msg="No data available." />
          ) : (
            (() => {
              const top10 = [...merchantRows]
                .sort(
                  (a, b) =>
                    Number(b.total_spend ?? 0) - Number(a.total_spend ?? 0),
                )
                .slice(0, 10)
                .reverse();
              return (
                <Plot
                  data={[
                    {
                      type: "bar",
                      orientation: "h",
                      x: top10.map((r) => Number(r.total_spend ?? 0)),
                      y: top10.map((r) => String(r.description ?? "").slice(0, 30)),
                      marker: {
                        color: top10.map((r) => Number(r.total_spend ?? 0)),
                        colorscale: "Blues",
                      },
                      text: top10.map((r) => fmtMoney(r.total_spend as number, sym)),
                      textposition: "auto",
                    } as any,
                  ]}
                  layout={
                    {
                      ...baseLayout,
                      height: 340,
                      xaxis: { title: `Total Spend (${sym})` },
                    } as any
                  }
                  useResizeHandler
                  style={{ width: "100%", height: 340 }}
                  config={{ displayModeBar: false }}
                />
              );
            })()
          )}
        </Panel>
      </div>

      <div className="lg:col-span-12">
        <Panel title="📈 Monthly Spend Trend">
          {isLoading ? (
            <Empty msg="Loading…" />
          ) : totalsRows.length === 0 ? (
            <Empty msg="No data available." />
          ) : (
            (() => {
              const sorted = [...totalsRows].sort((a, b) =>
                String(a.year_month).localeCompare(String(b.year_month)),
              );
              const x = sorted.map((r) => String(r.year_month));
              const debit = sorted.map((r) => Number(r.debit ?? 0));
              const income = sorted.map((r) => Number(r.income ?? r.credit ?? 0));
              const hasIncome = income.some((v) => v > 0);
              return (
                <Plot
                  data={[
                    {
                      type: "scatter",
                      mode: "lines+markers+text",
                      name: "Expenses",
                      x,
                      y: debit,
                      line: { color: "#ff6b6b", width: 3 },
                      marker: { size: 8 },
                      text: debit.map((v) => fmtMoney(v, sym)),
                      textposition: "top center",
                    },
                    ...(hasIncome
                      ? [
                          {
                            type: "scatter",
                            mode: "lines+markers",
                            name: "Income",
                            x,
                            y: income,
                            line: { color: "#2ecc71", width: 2 },
                            marker: { size: 7 },
                          },
                        ]
                      : []),
                  ] as any}
                  layout={
                    {
                      ...baseLayout,
                      height: 320,
                      xaxis: { title: "Month", type: "category" },
                      yaxis: { title: `Amount (${sym})` },
                      legend: { orientation: "h", y: 1.15 },
                    } as any
                  }
                  useResizeHandler
                  style={{ width: "100%", height: 320 }}
                  config={{ displayModeBar: false }}
                />
              );
            })()
          )}
        </Panel>
      </div>
    </div>
  );
}
