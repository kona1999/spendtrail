import { useMemo, useState } from "react";
import Plot from "../components/Plot";
import { useGold } from "../hooks/useGold";
import { CATEGORY_PALETTE, makeBaseLayout } from "../lib/palette";
import { fmtMoney, getCurrencySymbol } from "../lib/format";
import { useTheme } from "../lib/useTheme";

type Row = Record<string, any>;

const SPLITWISE_COLOR = "rgba(245,158,11,0.85)";   // amber — distinct from cash palette
const SPLITWISE_LINK  = "rgba(245,158,11,0.20)";

export default function CashFlowTab({ months }: { months: string[] }) {
  const sym = getCurrencySymbol();
  const baseLayout = makeBaseLayout(useTheme());
  const m = months.length ? months : undefined;

  const [showShared, setShowShared] = useState(() => {
    try { return localStorage.getItem("spendtrail.cashflow.showShared") === "true"; }
    catch { return false; }
  });

  const income   = useGold("income_summary", m);
  const summary  = useGold("cashflow_summary", m);
  const splitwise = useGold("splitwise_summary", m);

  const incomeRows    = (income.data?.rows   ?? []) as Row[];
  const summaryRows   = (summary.data?.rows  ?? []) as Row[];
  const spRows        = (splitwise.data?.rows ?? []) as Row[];

  const { incomeTotal, cashCats, spCats, netSavings, sharedTotal } = useMemo(() => {
    const incomeTotal = incomeRows.reduce((s, r) => s + Number(r.total_income ?? 0), 0);

    // Cash categories (excluding Splitwise)
    const cashMap = new Map<string, number>();
    for (const r of summaryRows) {
      const cat = String(r.category ?? "Other");
      if (cat === "Refund/Credit") continue;
      cashMap.set(cat, (cashMap.get(cat) ?? 0) + Number(r.total_spend ?? 0));
    }
    const cashCats = [...cashMap.entries()]
      .filter(([, v]) => v > 0)
      .map(([category, spend]) => ({ category, spend }))
      .sort((a, b) => b.spend - a.spend);

    // Splitwise categories
    const spMap = new Map<string, number>();
    for (const r of spRows) {
      const cat = String(r.category ?? "Other");
      if (cat === "Refund/Credit") continue;
      spMap.set(cat, (spMap.get(cat) ?? 0) + Number(r.total_spend ?? 0));
    }
    const spCats = [...spMap.entries()]
      .filter(([, v]) => v > 0)
      .map(([category, spend]) => ({ category, spend }))
      .sort((a, b) => b.spend - a.spend);

    const sharedTotal = spCats.reduce((s, r) => s + r.spend, 0);
    const totalSpend  = cashCats.reduce((s, r) => s + r.spend, 0);
    const netSavings  = Math.max(0, incomeTotal - totalSpend);

    return { incomeTotal, cashCats, spCats, netSavings, sharedTotal };
  }, [incomeRows, summaryRows, spRows]);

  const toggleShared = () => {
    const next = !showShared;
    setShowShared(next);
    try { localStorage.setItem("spendtrail.cashflow.showShared", String(next)); } catch {}
  };

  const isLoading = income.isLoading || summary.isLoading || splitwise.isLoading;
  const hasError  = income.error || summary.error || splitwise.error;

  if (hasError) {
    return (
      <div className="panel text-danger">
        Failed to load: {(income.error || summary.error || splitwise.error)?.message}
      </div>
    );
  }
  if (isLoading) return <div className="panel text-muted">Loading…</div>;

  if (incomeTotal <= 0) {
    return (
      <div className="panel text-muted text-center py-12">
        No income data in the selected period. Try a wider period above, or add
        income via Manual Entry.
      </div>
    );
  }

  // ── Build Sankey nodes & links ─────────────────────────────────────────────
  const activeSp = showShared ? spCats : [];

  const nodeLabels: string[] = ["Income", ...cashCats.map((c) => c.category)];
  const nodeColors: string[] = [
    "#7c6aff",
    ...cashCats.map((_, i) => CATEGORY_PALETTE[i % CATEGORY_PALETTE.length]),
  ];

  // Splitwise nodes use "Shared: Category" label and amber color
  const spOffset = nodeLabels.length;
  for (const s of activeSp) {
    nodeLabels.push(`Shared: ${s.category}`);
    nodeColors.push(SPLITWISE_COLOR);
  }

  nodeLabels.push("Net Savings");
  nodeColors.push("#2ecc71");
  const savingsIdx = nodeLabels.length - 1;

  const sources: number[] = [];
  const targets: number[] = [];
  const values:  number[] = [];
  const linkColors: string[] = [];

  // Cash flow links: Income → each cash category
  cashCats.forEach((c, i) => {
    sources.push(0);
    targets.push(i + 1);
    values.push(Number(c.spend.toFixed(2)));
    linkColors.push("rgba(124,106,255,0.20)");
  });

  // Splitwise links: Income → each shared category (amber, visually distinct)
  activeSp.forEach((s, i) => {
    sources.push(0);
    targets.push(spOffset + i);
    values.push(Number(s.spend.toFixed(2)));
    linkColors.push(SPLITWISE_LINK);
  });

  if (netSavings > 0) {
    sources.push(0);
    targets.push(savingsIdx);
    values.push(Number(netSavings.toFixed(2)));
    linkColors.push("rgba(46,204,113,0.30)");
  }

  const totalCommitted = cashCats.reduce((s, c) => s + c.spend, 0) +
                         (showShared ? sharedTotal : 0);

  return (
    <div className="space-y-4">
      <section className="panel">
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div>
            <h3 className="font-semibold">💧 Cash Flow</h3>
            <p className="text-xs text-muted mt-1">
              Where your money comes from and where it goes.{" "}
              {showShared
                ? "Amber nodes are shared/Splitwise expenses — not direct account cash."
                : "Splitwise shared expenses are hidden — toggle to include them."}
            </p>
          </div>
          <label className="flex items-center gap-2 text-xs cursor-pointer select-none">
            <span className="text-muted">Show shared expenses</span>
            <span
              role="switch"
              aria-checked={showShared}
              onClick={toggleShared}
              className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors ${
                showShared ? "bg-amber-400" : "bg-border"
              }`}
            >
              <span
                className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition-transform ${
                  showShared ? "translate-x-4" : "translate-x-1"
                }`}
              />
            </span>
          </label>
        </div>

        <div className="mt-3 flex flex-wrap gap-3 text-xs text-muted">
          <span>
            Income:{" "}
            <span className="text-text font-semibold">{fmtMoney(incomeTotal, sym)}</span>
          </span>
          <span>·</span>
          <span>
            Spent:{" "}
            <span className="text-text font-semibold">
              {fmtMoney(totalCommitted, sym)}
            </span>
          </span>
          {showShared && sharedTotal > 0 && (
            <>
              <span>·</span>
              <span>
                Shared:{" "}
                <span className="font-semibold" style={{ color: "#d97706" }}>
                  {fmtMoney(sharedTotal, sym)}
                </span>
              </span>
            </>
          )}
          <span>·</span>
          <span>
            Net Savings:{" "}
            <span className="text-success font-semibold">{fmtMoney(netSavings, sym)}</span>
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
