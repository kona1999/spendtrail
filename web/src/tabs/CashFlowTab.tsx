import { useMemo } from "react";
import Plot from "../components/Plot";
import { useGold } from "../hooks/useGold";
import { CATEGORY_PALETTE, makeBaseLayout } from "../lib/palette";
import { fmtMoney, getCurrencySymbol } from "../lib/format";
import { useTheme } from "../lib/useTheme";

type Row = Record<string, any>;

export default function CashFlowTab({ months }: { months: string[] }) {
  const sym = getCurrencySymbol();
  const baseLayout = makeBaseLayout(useTheme());
  const m = months.length ? months : undefined;
  const income = useGold("income_summary", m);
  // Cash Flow is account-cash only — excludes accrual sources like Splitwise
  // owed-shares (which stay in Overview/Budget). See cashflow_summary on the API.
  const summary = useGold("cashflow_summary", m);

  const incomeRows = (income.data?.rows ?? []) as Row[];
  const summaryRows = (summary.data?.rows ?? []) as Row[];

  const { incomeTotal, catSpend, netSavings } = useMemo(() => {
    const incomeTotal = incomeRows.reduce(
      (s, r) => s + Number(r.total_income ?? 0),
      0,
    );
    const byCat = new Map<string, number>();
    for (const r of summaryRows) {
      const cat = String(r.category ?? "Other");
      if (cat === "Refund/Credit") continue;
      byCat.set(cat, (byCat.get(cat) ?? 0) + Number(r.total_spend ?? 0));
    }
    const catSpend = [...byCat.entries()]
      .filter(([, v]) => v > 0)
      .map(([category, spend]) => ({ category, spend }))
      .sort((a, b) => b.spend - a.spend);
    const totalSpend = catSpend.reduce((s, r) => s + r.spend, 0);
    const netSavings = Math.max(0, incomeTotal - totalSpend);
    return { incomeTotal, catSpend, netSavings };
  }, [incomeRows, summaryRows]);

  if (income.error || summary.error) {
    return (
      <div className="panel text-danger">
        Failed to load: {(income.error || summary.error)?.message}
      </div>
    );
  }

  if (income.isLoading || summary.isLoading) {
    return <div className="panel text-muted">Loading…</div>;
  }

  if (incomeTotal <= 0) {
    return (
      <div className="panel text-muted text-center py-12">
        No income data in the selected period. Try a wider period above, or add
        income via Manual Entry.
      </div>
    );
  }

  const nodeLabels = ["Income", ...catSpend.map((c) => c.category), "Net Savings"];
  const nodeColors = [
    "#7c6aff",
    ...catSpend.map((_, i) => CATEGORY_PALETTE[i % CATEGORY_PALETTE.length]),
    "#2ecc71",
  ];
  const sourceIdx = 0;
  const savingsIdx = nodeLabels.length - 1;

  const sources: number[] = [];
  const targets: number[] = [];
  const values: number[] = [];
  const linkColors: string[] = [];
  catSpend.forEach((c, i) => {
    sources.push(sourceIdx);
    targets.push(i + 1);
    values.push(Number(c.spend.toFixed(2)));
    linkColors.push("rgba(124,106,255,0.20)");
  });
  if (netSavings > 0) {
    sources.push(sourceIdx);
    targets.push(savingsIdx);
    values.push(Number(netSavings.toFixed(2)));
    linkColors.push("rgba(46,204,113,0.30)");
  }

  return (
    <div className="space-y-4">
      <section className="panel">
        <h3 className="font-semibold">💧 Cash Flow</h3>
        <p className="text-xs text-muted mt-1">
          Where your money comes from and where it goes — actual account cash
          only. Shared/Splitwise balances are excluded here (they’re in your
          spending &amp; net worth, not account cash flow).
        </p>
        <div className="mt-3 flex flex-wrap gap-3 text-xs text-muted">
          <span>
            Income:{" "}
            <span className="text-text font-semibold">
              {fmtMoney(incomeTotal, sym)}
            </span>
          </span>
          <span>·</span>
          <span>
            Spent:{" "}
            <span className="text-text font-semibold">
              {fmtMoney(incomeTotal - netSavings, sym)}
            </span>
          </span>
          <span>·</span>
          <span>
            Net Savings:{" "}
            <span className="text-success font-semibold">
              {fmtMoney(netSavings, sym)}
            </span>
          </span>
        </div>
      </section>

      <section className="panel">
        <Plot
          data={[
            {
              type: "sankey",
              orientation: "h",
              node: {
                pad: 18,
                thickness: 22,
                line: { color: "rgba(255,255,255,0.07)", width: 0.5 },
                label: nodeLabels,
                color: nodeColors,
              },
              link: {
                source: sources,
                target: targets,
                value: values,
                color: linkColors,
              },
            } as any,
          ]}
          layout={
            {
              ...baseLayout,
              font: { ...baseLayout.font, size: 13 },
              height: 480,
              margin: { t: 20, b: 20, l: 20, r: 20 },
            } as any
          }
          useResizeHandler
          style={{ width: "100%", height: 480 }}
          config={{ displayModeBar: false }}
        />
      </section>
    </div>
  );
}
