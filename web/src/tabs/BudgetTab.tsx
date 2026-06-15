import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Plot from "../components/Plot";
import KpiCard from "../components/KpiCard";
import { useBudgets, useBudgetActuals, useSaveBudgets } from "../hooks/useBudget";
import { fmtMoney, getCurrencySymbol } from "../lib/format";
import { BudgetActualRow, fetchRollover, setRollover } from "../lib/api";
import { makeBaseLayout } from "../lib/palette";
import { useTheme } from "../lib/useTheme";

type Status = BudgetActualRow["status"];

const STATUS_COLOR: Record<Status, string> = {
  "On Track": "#2ecc71",
  "Near Limit": "#f39c12",
  "Over Budget": "#e74c3c",
  "No Budget": "#95a5a6",
};

function CategoryBar({ row, sym }: { row: BudgetActualRow; sym: string }) {
  const pct = Math.min(row.pct_used, 100);
  const color = STATUS_COLOR[row.status];
  const varianceStr =
    row.variance < 0
      ? `${fmtMoney(Math.abs(row.variance), sym)} over`
      : `${fmtMoney(row.variance, sym)} left`;

  const rolloverAmt = row.rollover_amount ?? 0;
  const hasRollover = row.rollover_enabled && rolloverAmt !== 0;

  return (
    <div className="space-y-1">
      <div className="flex justify-between text-sm">
        <span className="font-medium flex items-center gap-1.5">
          {row.category}
          {hasRollover && (
            <span
              className="text-xs px-1.5 py-0.5 rounded-full border border-border"
              style={{ color: rolloverAmt > 0 ? "#2ecc71" : "#e74c3c" }}
              title={`Rolled over from last month`}
            >
              {rolloverAmt > 0 ? "+" : ""}{fmtMoney(rolloverAmt, sym)} rollover
            </span>
          )}
        </span>
        <span className="text-muted">
          {fmtMoney(row.actual, sym)} / {fmtMoney(row.budget, sym)}
        </span>
      </div>
      <div className="w-full h-2 rounded-full bg-border overflow-hidden">
        <div
          className="h-full rounded-full transition-all"
          style={{ width: `${pct}%`, backgroundColor: color }}
        />
      </div>
      <div className="text-xs" style={{ color }}>
        {row.status} · {varianceStr}
      </div>
    </div>
  );
}

export default function BudgetTab({
  months,
  availableMonths,
}: {
  months: string[];
  availableMonths: string[];
}) {
  const sym = getCurrencySymbol();
  const baseLayout = { ...makeBaseLayout(useTheme()), margin: { t: 20, b: 60, l: 50, r: 20 } };
  const effectiveMonths = months.length ? months : availableMonths;

  const qc = useQueryClient();
  const budgets = useBudgets();
  const actuals = useBudgetActuals(effectiveMonths);
  const saveBudgets = useSaveBudgets();

  const rolloverQ = useQuery({ queryKey: ["budget-rollover"], queryFn: fetchRollover });
  const rolloverToggle = useMutation({
    mutationFn: ({ cat, enabled }: { cat: string; enabled: boolean }) =>
      setRollover(cat, enabled),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["budget-rollover"] });
      qc.invalidateQueries({ queryKey: ["budget-actuals"] });
    },
  });

  const [editOpen, setEditOpen] = useState(false);
  const [tableOpen, setTableOpen] = useState(false);
  const [draft, setDraft] = useState<Record<string, string>>({});

  useEffect(() => {
    if (budgets.data && Object.keys(draft).length === 0) {
      const init: Record<string, string> = {};
      for (const [cat, v] of Object.entries(budgets.data.budgets)) {
        init[cat] = String(v);
      }
      setDraft(init);
    }
  }, [budgets.data]);

  const rows = actuals.data ?? [];

  const totals = useMemo(() => {
    const totalBudget = rows.reduce((s, r) => s + r.budget, 0);
    const totalActual = rows.reduce((s, r) => s + r.actual, 0);
    const variance = totalBudget - totalActual;
    const overCount = rows.filter((r) => r.status === "Over Budget").length;
    return { totalBudget, totalActual, variance, overCount };
  }, [rows]);

  const activeRows = rows.filter((r) => r.budget > 0);

  if (budgets.error || actuals.error) {
    return (
      <div className="panel text-danger">
        Failed to load budgets: {(budgets.error || actuals.error)?.message}
      </div>
    );
  }

  const onSave = async () => {
    const payload: Record<string, number> = {};
    for (const [cat, v] of Object.entries(draft)) {
      payload[cat] = Number(v) || 0;
    }
    await saveBudgets.mutateAsync(payload);
    setEditOpen(false);
  };

  return (
    <div className="space-y-4">
      <div className="panel">
        <button
          className="w-full text-left flex items-center justify-between"
          onClick={() => setEditOpen((v) => !v)}
        >
          <span className="font-medium">⚙️ Edit Monthly Budgets</span>
          <span className="text-muted text-sm">{editOpen ? "▾" : "▸"}</span>
        </button>
        {editOpen && (
          <div className="mt-4 space-y-3">
            <p className="text-xs text-muted">
              Set your monthly spending limit per category.
            </p>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {Object.keys(draft).map((cat) => (
                <label key={cat} className="block">
                  <div className="text-xs text-muted mb-1">{cat}</div>
                  <input
                    type="number"
                    min={0}
                    step={10}
                    value={draft[cat]}
                    onChange={(e) =>
                      setDraft((d) => ({ ...d, [cat]: e.target.value }))
                    }
                    className="w-full"
                  />
                </label>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <button
                className="btn-primary"
                disabled={saveBudgets.isPending}
                onClick={onSave}
              >
                {saveBudgets.isPending ? "Saving…" : "💾 Save Budgets"}
              </button>
              {saveBudgets.isSuccess && (
                <span className="text-success text-sm">Saved.</span>
              )}
              {saveBudgets.isError && (
                <span className="text-danger text-sm">
                  {(saveBudgets.error as Error)?.message}
                </span>
              )}
            </div>

            {/* Rollover toggles */}
            {rolloverQ.data && (
              <div className="border-t border-border pt-3 space-y-2">
                <p className="text-xs font-medium text-muted">
                  Rollover — unspent balance carries to next month
                </p>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                  {Object.keys(draft).map((cat) => {
                    const rd = rolloverQ.data[cat];
                    const enabled = rd?.rollover_enabled ?? false;
                    return (
                      <label
                        key={cat}
                        className="flex items-center gap-2 text-xs cursor-pointer select-none"
                      >
                        <input
                          type="checkbox"
                          checked={enabled}
                          onChange={(e) =>
                            rolloverToggle.mutate({ cat, enabled: e.target.checked })
                          }
                          disabled={rolloverToggle.isPending}
                          className="w-3.5 h-3.5"
                        />
                        {cat}
                      </label>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <KpiCard label="Total Budget" value={fmtMoney(totals.totalBudget, sym)} />
        <KpiCard label="Total Actual" value={fmtMoney(totals.totalActual, sym)} />
        <KpiCard
          label="Variance"
          value={
            totals.variance >= 0
              ? `+${fmtMoney(totals.variance, sym)} saved`
              : `-${fmtMoney(Math.abs(totals.variance), sym)} over`
          }
          tone={totals.variance >= 0 ? "success" : "danger"}
        />
        <KpiCard
          label="Over-Budget Categories"
          value={String(totals.overCount)}
          tone={totals.overCount > 0 ? "danger" : "success"}
        />
      </div>

      <section className="panel">
        <h3 className="font-semibold mb-4">Category Progress</h3>
        {actuals.isLoading ? (
          <div className="text-muted text-sm py-4">Loading…</div>
        ) : rows.length === 0 ? (
          <div className="text-muted text-sm py-4">
            No category data yet. Upload a statement or set budgets above.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {rows.map((r) => (
              <CategoryBar key={r.category} row={r} sym={sym} />
            ))}
          </div>
        )}
      </section>

      <section className="panel">
        <h3 className="font-semibold mb-3">Budget vs Actual by Category</h3>
        {actuals.isLoading ? (
          <div className="text-muted text-sm py-8 text-center">Loading…</div>
        ) : activeRows.length === 0 ? (
          <div className="text-muted text-sm py-8 text-center">
            Set budgets above to see the comparison chart.
          </div>
        ) : (
          <Plot
            data={[
              {
                type: "bar",
                name: "Budget",
                x: activeRows.map((r) => r.category),
                y: activeRows.map((r) => r.budget),
                marker: { color: "#4A90D9", opacity: 0.6 },
              },
              {
                type: "bar",
                name: "Actual",
                x: activeRows.map((r) => r.category),
                y: activeRows.map((r) => r.actual),
                marker: {
                  color: activeRows.map((r) => STATUS_COLOR[r.status]),
                },
              },
            ] as any}
            layout={
              {
                ...baseLayout,
                barmode: "group",
                height: 380,
                xaxis: { title: "Category", type: "category" },
                yaxis: { title: `Amount (${sym})` },
                legend: { orientation: "h", y: 1.1 },
              } as any
            }
            useResizeHandler
            style={{ width: "100%", height: 380 }}
            config={{ displayModeBar: false }}
          />
        )}
      </section>

      <div className="panel">
        <button
          className="w-full text-left flex items-center justify-between"
          onClick={() => setTableOpen((v) => !v)}
        >
          <span className="font-medium">📋 Full Budget Table</span>
          <span className="text-muted text-sm">{tableOpen ? "▾" : "▸"}</span>
        </button>
        {tableOpen && rows.length > 0 && (
          <div className="overflow-x-auto mt-3">
            <table className="w-full text-sm">
              <thead className="text-muted text-left">
                <tr>
                  <th className="py-2 pr-4">Category</th>
                  <th className="py-2 pr-4">Budget</th>
                  <th className="py-2 pr-4">Actual</th>
                  <th className="py-2 pr-4">Variance</th>
                  <th className="py-2 pr-4">% Used</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.category} className="border-t border-border">
                    <td className="py-2 pr-4">{r.category}</td>
                    <td className="py-2 pr-4">{fmtMoney(r.budget, sym)}</td>
                    <td className="py-2 pr-4">{fmtMoney(r.actual, sym)}</td>
                    <td
                      className="py-2 pr-4"
                      style={{
                        color: r.variance >= 0 ? "#2ecc71" : "#e74c3c",
                      }}
                    >
                      {r.variance >= 0
                        ? `+${fmtMoney(r.variance, sym)}`
                        : `-${fmtMoney(Math.abs(r.variance), sym)}`}
                    </td>
                    <td className="py-2 pr-4">{r.pct_used.toFixed(1)}%</td>
                    <td className="py-2" style={{ color: STATUS_COLOR[r.status] }}>
                      {r.status}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
