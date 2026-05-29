import { useMemo } from "react";
import Plot from "../components/Plot";
import KpiCard from "../components/KpiCard";
import { useGold } from "../hooks/useGold";
import { fmtMoney, getCurrencySymbol } from "../lib/format";

type Row = Record<string, any>;

const INCOME_PALETTE = [
  "#2ecc71", "#27ae60", "#1abc9c", "#16a085",
  "#00d4ff", "#3498db", "#9b59b6",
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
      <div className="min-h-[280px]">{children}</div>
    </section>
  );
}

function Empty({ msg }: { msg: string }) {
  return <div className="text-muted text-sm py-8 text-center">{msg}</div>;
}

export default function IncomeExpenseTab({ months }: { months: string[] }) {
  const sym = getCurrencySymbol();
  const m = months.length ? months : undefined;
  const incomeSummary = useGold("income_summary", m);
  const monthlyTotals = useGold("monthly_totals", m);
  const monthlySummary = useGold("monthly_summary", m);

  const incomeRows = (incomeSummary.data?.rows ?? []) as Row[];
  const totalsRows = (monthlyTotals.data?.rows ?? []) as Row[];
  const summaryRows = (monthlySummary.data?.rows ?? []) as Row[];

  const combined = useMemo(() => {
    const incomeByMonth = new Map<string, number>();
    for (const r of incomeRows) {
      const ym = String(r.year_month ?? "");
      incomeByMonth.set(ym, (incomeByMonth.get(ym) ?? 0) + Number(r.total_income ?? 0));
    }
    const expByMonth = new Map<string, number>();
    if (totalsRows.length > 0) {
      for (const r of totalsRows) {
        expByMonth.set(String(r.year_month ?? ""), Number(r.debit ?? 0));
      }
    } else {
      for (const r of summaryRows) {
        const ym = String(r.year_month ?? "");
        expByMonth.set(ym, (expByMonth.get(ym) ?? 0) + Number(r.total_spend ?? 0));
      }
    }
    const allMonths = [...new Set([...incomeByMonth.keys(), ...expByMonth.keys()])].sort();
    return allMonths.map((ym) => {
      const income = incomeByMonth.get(ym) ?? 0;
      const expenses = expByMonth.get(ym) ?? 0;
      return { year_month: ym, income, expenses, net: income - expenses };
    });
  }, [incomeRows, totalsRows, summaryRows]);

  const incomeBySource = useMemo(() => {
    const acc = new Map<string, number>();
    for (const r of incomeRows) {
      const cat = String(r.category ?? "Other");
      acc.set(cat, (acc.get(cat) ?? 0) + Number(r.total_income ?? 0));
    }
    return [...acc.entries()]
      .map(([category, amount]) => ({ category, amount }))
      .sort((a, b) => b.amount - a.amount);
  }, [incomeRows]);

  const expenseByCategory = useMemo(() => {
    const acc = new Map<string, number>();
    for (const r of summaryRows) {
      const cat = String(r.category ?? "Other");
      acc.set(cat, (acc.get(cat) ?? 0) + Number(r.total_spend ?? 0));
    }
    return [...acc.entries()]
      .map(([category, total_spend]) => ({ category, total_spend }))
      .sort((a, b) => a.total_spend - b.total_spend);
  }, [summaryRows]);

  const totals = useMemo(() => {
    const inc = combined.reduce((s, r) => s + r.income, 0);
    const exp = combined.reduce((s, r) => s + r.expenses, 0);
    const net = inc - exp;
    const rate = inc > 0 ? (net / inc) * 100 : 0;
    return { income: inc, expenses: exp, net, rate };
  }, [combined]);

  const isLoading =
    incomeSummary.isLoading || monthlyTotals.isLoading || monthlySummary.isLoading;
  const anyError = incomeSummary.error || monthlyTotals.error || monthlySummary.error;

  if (anyError) {
    return (
      <div className="panel text-danger">
        Failed to load data: {(anyError as Error).message}
      </div>
    );
  }

  if (!isLoading && combined.length === 0) {
    return (
      <div className="panel text-muted text-center py-12">
        No income data yet. Add manual entries from the home screen to track salary, freelance, etc.
      </div>
    );
  }

  const netTone = totals.net >= 0 ? "success" : "danger";
  const rateTone =
    totals.rate >= 20 ? "success" : totals.rate >= 0 ? "warn" : "danger";

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <KpiCard label="💰 Total Income" value={fmtMoney(totals.income, sym)} />
        <KpiCard label="💸 Total Expenses" value={fmtMoney(totals.expenses, sym)} />
        <KpiCard
          label="Net Savings"
          value={fmtMoney(Math.abs(totals.net), sym)}
          sub={totals.net >= 0 ? "surplus" : "deficit"}
          tone={netTone}
        />
        <KpiCard
          label="Savings Rate"
          value={`${totals.rate.toFixed(1)}%`}
          sub={totals.rate >= 20 ? "healthy ✓" : "keep it up"}
          tone={rateTone}
        />
      </div>

      <Panel title="Monthly Income vs Expenses">
        {isLoading ? (
          <Empty msg="Loading…" />
        ) : (
          <Plot
            data={[
              {
                type: "bar",
                name: "Income",
                x: combined.map((r) => r.year_month),
                y: combined.map((r) => r.income),
                marker: { color: "#2ecc71", opacity: 0.85 },
              },
              {
                type: "bar",
                name: "Expenses",
                x: combined.map((r) => r.year_month),
                y: combined.map((r) => r.expenses),
                marker: { color: "#7c6aff", opacity: 0.85 },
              },
            ] as any}
            layout={
              {
                ...baseLayout,
                barmode: "group",
                height: 360,
                xaxis: { title: "Month", type: "category" },
                yaxis: { title: `Amount (${sym})` },
                legend: { orientation: "h", y: 1.1 },
              } as any
            }
            useResizeHandler
            style={{ width: "100%", height: 360 }}
            config={{ displayModeBar: false }}
          />
        )}
      </Panel>

      <Panel title="Net Savings Over Time">
        {isLoading ? (
          <Empty msg="Loading…" />
        ) : (
          <Plot
            data={[
              {
                type: "bar",
                name: "Net Savings",
                x: combined.map((r) => r.year_month),
                y: combined.map((r) => r.net),
                marker: {
                  color: combined.map((r) =>
                    r.net >= 0 ? "#2ecc71" : "#e74c3c",
                  ),
                },
                text: combined.map((r) => fmtMoney(r.net, sym)),
                textposition: "outside",
              },
            ] as any}
            layout={
              {
                ...baseLayout,
                height: 300,
                xaxis: { title: "Month", type: "category" },
                yaxis: { title: `Net (${sym})`, zeroline: true, zerolinecolor: "#30363d" },
                shapes: [
                  {
                    type: "line",
                    x0: -0.5,
                    x1: combined.length - 0.5,
                    y0: 0,
                    y1: 0,
                    line: { color: "#30363d", dash: "dot" },
                  },
                ],
              } as any
            }
            useResizeHandler
            style={{ width: "100%", height: 300 }}
            config={{ displayModeBar: false }}
          />
        )}
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Panel title="Income by Source">
          {isLoading ? (
            <Empty msg="Loading…" />
          ) : incomeBySource.length === 0 ? (
            <Empty msg="No income recorded in the selected period." />
          ) : (
            <Plot
              data={[
                {
                  type: "pie",
                  hole: 0.45,
                  labels: incomeBySource.map((r) => r.category),
                  values: incomeBySource.map((r) => r.amount),
                  marker: { colors: INCOME_PALETTE },
                  textposition: "inside",
                  textinfo: "percent+label",
                  hovertemplate: `<b>%{label}</b><br>${sym}%{value:,.2f}<extra></extra>`,
                } as any,
              ]}
              layout={{ ...baseLayout, height: 320, showlegend: false } as any}
              useResizeHandler
              style={{ width: "100%", height: 320 }}
              config={{ displayModeBar: false }}
            />
          )}
        </Panel>

        <Panel title="Expense Breakdown">
          {isLoading ? (
            <Empty msg="Loading…" />
          ) : expenseByCategory.length === 0 ? (
            <Empty msg="No expense data yet." />
          ) : (
            <Plot
              data={[
                {
                  type: "bar",
                  orientation: "h",
                  x: expenseByCategory.map((r) => r.total_spend),
                  y: expenseByCategory.map((r) => r.category),
                  marker: { color: "#7c6aff" },
                  text: expenseByCategory.map((r) => fmtMoney(r.total_spend, sym)),
                  textposition: "auto",
                } as any,
              ]}
              layout={
                {
                  ...baseLayout,
                  height: 320,
                  xaxis: { title: `(${sym})` },
                } as any
              }
              useResizeHandler
              style={{ width: "100%", height: 320 }}
              config={{ displayModeBar: false }}
            />
          )}
        </Panel>
      </div>
    </div>
  );
}
