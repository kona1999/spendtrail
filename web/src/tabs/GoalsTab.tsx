import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import KpiCard from "../components/KpiCard";
import Plot from "../components/Plot";
import {
  createDebtPayoffGoal,
  createSavingsGoal,
  createSpendingGoal,
  deleteGoal,
  fetchDebts,
  fetchGoals,
  fetchGoalsMeta,
  GoalProgress,
  GoalsMeta,
  GoalsResponse,
} from "../lib/api";
import { fmtMoney, getCurrencySymbol } from "../lib/format";
import { CHART_COLORS } from "../lib/palette";
import { useTheme } from "../lib/useTheme";

const STATUS_COLOR: Record<string, string> = {
  "On Track": "#2ecc71",
  "Near Limit": "#f39c12",
  "Over Budget": "#e74c3c",
  "Goal Met": "#2ecc71",
  "Near Goal": "#f39c12",
  "In Progress": "#7c6aff",
};

function GoalCard({
  g,
  sym,
  onDelete,
  isDeleting,
}: {
  g: GoalProgress;
  sym: string;
  onDelete: () => void;
  isDeleting: boolean;
}) {
  const color = STATUS_COLOR[g.status] ?? "#888";
  const pct = Math.min(100, Math.max(0, g.pct_used));
  const remainStr =
    g.remaining < 0
      ? `${fmtMoney(Math.abs(g.remaining), sym)} over limit`
      : `${fmtMoney(g.remaining, sym)} remaining`;
  return (
    <div
      className="card-subtle rounded-xl p-4 mb-3"
      style={{ borderLeft: `3px solid ${color}` }}
    >
      <div className="flex justify-between items-center mb-2">
        <span className="font-bold text-sm">{g.name ?? g.category}</span>
        <span className="text-xs font-semibold" style={{ color }}>
          ● {g.status}
        </span>
      </div>
      <div className="w-full h-2 rounded-full bg-border overflow-hidden mb-2">
        <div
          className="h-full rounded-full"
          style={{ width: `${pct}%`, background: color }}
        />
      </div>
      <div className="flex justify-between text-xs text-muted">
        <span>
          {fmtMoney(g.actual, sym)} of {fmtMoney(g.amount, sym)}
        </span>
        <span>{remainStr}</span>
      </div>
      <div className="text-xs text-muted mt-1">
        {g.timeframe_label} · {g.start_date} → {g.end_date}
      </div>
      <button
        onClick={onDelete}
        disabled={isDeleting}
        className="btn-ghost text-xs text-danger mt-2"
      >
        {isDeleting ? "Deleting…" : "🗑 Delete"}
      </button>
    </div>
  );
}

function SpendingForm({ meta, onClose }: { meta: GoalsMeta; onClose: () => void }) {
  const qc = useQueryClient();
  const [category, setCategory] = useState(meta.categories[0]);
  const [amount, setAmount] = useState(500);
  const [tf, setTf] = useState(Object.keys(meta.spending_timeframes)[0]);
  const m = useMutation({
    mutationFn: () =>
      createSpendingGoal({ category, amount, timeframe_label: tf }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["goals"] });
      onClose();
    },
  });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        m.mutate();
      }}
      className="space-y-3 mt-3"
    >
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <label className="block">
          <div className="text-xs text-muted mb-1">Category</div>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="w-full"
          >
            {meta.categories.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <div className="text-xs text-muted mb-1">Spending limit</div>
          <input
            type="number"
            min={1}
            step={10}
            value={amount}
            onChange={(e) => setAmount(Number(e.target.value))}
            className="w-full"
          />
        </label>
        <label className="block">
          <div className="text-xs text-muted mb-1">Time frame</div>
          <select
            value={tf}
            onChange={(e) => setTf(e.target.value)}
            className="w-full"
          >
            {Object.keys(meta.spending_timeframes).map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex gap-2">
        <button type="submit" disabled={m.isPending} className="btn-primary">
          {m.isPending ? "Creating…" : "Create Goal →"}
        </button>
        <button type="button" onClick={onClose} className="btn-ghost">
          Cancel
        </button>
      </div>
      {m.error && (
        <div className="text-danger text-sm">{(m.error as Error).message}</div>
      )}
    </form>
  );
}

function SavingsForm({ meta, onClose }: { meta: GoalsMeta; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [amount, setAmount] = useState(10000);
  const [tf, setTf] = useState(Object.keys(meta.savings_timeframes)[0]);
  const m = useMutation({
    mutationFn: () => createSavingsGoal({ name, amount, timeframe_label: tf }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["goals"] });
      onClose();
    },
  });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        m.mutate();
      }}
      className="space-y-3 mt-3"
    >
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <label className="block">
          <div className="text-xs text-muted mb-1">Goal name</div>
          <input
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Emergency Fund"
            className="w-full"
          />
        </label>
        <label className="block">
          <div className="text-xs text-muted mb-1">Target amount</div>
          <input
            type="number"
            min={1}
            step={100}
            value={amount}
            onChange={(e) => setAmount(Number(e.target.value))}
            className="w-full"
          />
        </label>
        <label className="block">
          <div className="text-xs text-muted mb-1">Time frame</div>
          <select
            value={tf}
            onChange={(e) => setTf(e.target.value)}
            className="w-full"
          >
            {Object.keys(meta.savings_timeframes).map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex gap-2">
        <button type="submit" disabled={m.isPending} className="btn-primary">
          {m.isPending ? "Creating…" : "Create Savings Target →"}
        </button>
        <button type="button" onClick={onClose} className="btn-ghost">
          Cancel
        </button>
      </div>
      {m.error && (
        <div className="text-danger text-sm">{(m.error as Error).message}</div>
      )}
    </form>
  );
}

function DebtPayoffForm({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const debts = useQuery({ queryKey: ["debts"], queryFn: fetchDebts });
  const [debtId, setDebtId] = useState("");
  const m = useMutation({
    mutationFn: () => createDebtPayoffGoal({ linked_debt_id: debtId }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["goals"] }); onClose(); },
  });
  const debtList = debts.data?.debts ?? [];
  if (!debtId && debtList.length > 0) setDebtId(debtList[0].id);
  return (
    <form onSubmit={(e) => { e.preventDefault(); m.mutate(); }} className="space-y-3 mt-3">
      <label className="block max-w-sm">
        <div className="text-xs text-muted mb-1">Select a debt to track</div>
        <select value={debtId} onChange={(e) => setDebtId(e.target.value)} className="w-full">
          {debtList.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name} — {fmtMoney(d.current_balance, getCurrencySymbol())} remaining
            </option>
          ))}
        </select>
      </label>
      {debtList.length === 0 && (
        <p className="text-xs text-muted">Add a debt in the Home tab first.</p>
      )}
      <div className="flex gap-2">
        <button type="submit" disabled={m.isPending || !debtId} className="btn-primary">
          {m.isPending ? "Creating…" : "Track Payoff →"}
        </button>
        <button type="button" onClick={onClose} className="btn-ghost">Cancel</button>
      </div>
      {m.error && <div className="text-danger text-sm">{(m.error as Error).message}</div>}
    </form>
  );
}

function DebtPayoffCard({
  g, sym, onDelete, isDeleting, chartText,
}: {
  g: GoalProgress; sym: string; onDelete: () => void; isDeleting: boolean; chartText: string;
}) {
  const pct = Math.min(100, Math.max(0, g.pct_used));
  const color = g.status === "Goal Met" ? "#2ecc71" : g.pct_used >= 80 ? "#f39c12" : "#7c6aff";
  const schedule = g.projected_schedule ?? [];
  return (
    <div className="card-subtle rounded-xl p-4 mb-3" style={{ borderLeft: `3px solid ${color}` }}>
      <div className="flex justify-between items-center mb-1">
        <span className="font-bold text-sm">{g.name ?? g.category}</span>
        <span className="text-xs font-semibold" style={{ color }}>● {g.status}</span>
      </div>
      <div className="w-full h-2 rounded-full bg-border overflow-hidden mb-2">
        <div className="h-full rounded-full" style={{ width: `${pct}%`, background: color }} />
      </div>
      <div className="flex justify-between text-xs text-muted mb-1">
        <span>Paid off: {fmtMoney(g.actual, sym)}</span>
        <span>Remaining: {fmtMoney(g.remaining, sym)}</span>
      </div>
      {g.payoff_date && (
        <div className="text-xs text-muted mb-2">
          📅 Projected payoff: <span className="font-semibold text-text">{g.payoff_date}</span>
          {g.months_remaining != null && ` (${g.months_remaining} month${g.months_remaining !== 1 ? "s" : ""})`}
        </div>
      )}
      {schedule.length > 1 && (
        <Plot
          data={[{
            type: "scatter", mode: "lines", fill: "tozeroy",
            x: schedule.map((s) => s.month),
            y: schedule.map((s) => s.balance),
            line: { color, width: 2 },
            fillcolor: color.replace(")", ",0.12)").replace("rgb", "rgba"),
          } as any]}
          layout={{
            paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
            font: { color: chartText, size: 11 },
            height: 120, margin: { t: 4, b: 24, l: 50, r: 8 },
            xaxis: { tickangle: -30 }, yaxis: { title: sym },
          } as any}
          useResizeHandler style={{ width: "100%", height: 120 }}
          config={{ displayModeBar: false }}
        />
      )}
      <button onClick={onDelete} disabled={isDeleting} className="btn-ghost text-xs text-danger mt-1">
        {isDeleting ? "Deleting…" : "🗑 Delete"}
      </button>
    </div>
  );
}

export default function GoalsTab() {
  const sym = getCurrencySymbol();
  const chartText = CHART_COLORS[useTheme()].text;
  const goals = useQuery<GoalsResponse>({
    queryKey: ["goals"],
    queryFn: fetchGoals,
  });
  const meta = useQuery<GoalsMeta>({
    queryKey: ["goals-meta"],
    queryFn: fetchGoalsMeta,
  });
  const qc = useQueryClient();
  const del = useMutation({
    mutationFn: deleteGoal,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["goals"] }),
  });

  const [active, setActive] = useState<"spending" | "savings" | "debt">("spending");
  const [showSpendForm, setShowSpendForm] = useState(false);
  const [showSavingsForm, setShowSavingsForm] = useState(false);
  const [showDebtForm, setShowDebtForm] = useState(false);

  if (goals.error || meta.error) {
    return (
      <div className="panel text-danger">
        Failed to load: {(goals.error || meta.error)?.message}
      </div>
    );
  }

  if (goals.isLoading || meta.isLoading || !goals.data || !meta.data) {
    return <div className="panel text-muted">Loading…</div>;
  }

  const { spending_limits, savings_targets, debt_payoffs, summary } = goals.data;

  return (
    <div className="space-y-4">
      <section className="panel">
        <h3 className="font-semibold">🎯 Goals & Savings Targets</h3>
        <p className="text-xs text-muted mt-1">
          Time-bound spending limits and savings targets. Progress is computed
          over each goal's own date range — independent of the period selector.
        </p>
      </section>

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <KpiCard label="Spending Goals" value={String(summary.total)} />
        <KpiCard
          label="✅ On Track"
          value={String(summary.on_track)}
          tone="success"
        />
        <KpiCard
          label="⚠️ At Risk"
          value={String(summary.at_risk)}
          tone={summary.at_risk > 0 ? "danger" : "default"}
        />
        <KpiCard
          label="💰 Savings Targets"
          value={String(summary.savings_targets)}
        />
        <KpiCard
          label="💳 Debt Payoffs"
          value={String(summary.debt_payoffs ?? 0)}
        />
      </div>

      <div className="border-b border-border flex gap-2">
        {(["spending", "savings", "debt"] as const).map((k) => (
          <button
            key={k}
            onClick={() => setActive(k)}
            className={`px-3 py-2 text-sm border-b-2 -mb-px transition-colors ${
              active === k
                ? "border-accent text-text"
                : "border-transparent text-muted hover:text-text"
            }`}
          >
            {k === "spending" ? "💸 Spending Limits" : k === "savings" ? "💰 Savings Targets" : "💳 Debt Payoff"}
          </button>
        ))}
      </div>

      {active === "spending" && (
        <>
          <section className="panel">
            <button
              className="w-full text-left flex items-center justify-between"
              onClick={() => setShowSpendForm((v) => !v)}
            >
              <span className="font-medium">➕ Add a Spending Goal</span>
              <span className="text-muted text-sm">
                {showSpendForm ? "▾" : "▸"}
              </span>
            </button>
            {showSpendForm && (
              <SpendingForm
                meta={meta.data}
                onClose={() => setShowSpendForm(false)}
              />
            )}
          </section>

          {spending_limits.length === 0 ? (
            <div className="panel text-muted text-center py-10">
              No spending goals yet — create one above to track a category limit.
            </div>
          ) : (
            <>
              <section className="panel">
                <Plot
                  data={[
                    {
                      type: "bar",
                      name: "Goal Limit",
                      x: spending_limits.map((g) => g.amount),
                      y: spending_limits.map((g) => g.category),
                      orientation: "h",
                      marker: {
                        color: "rgba(124,106,255,0.25)",
                        line: { color: "rgba(124,106,255,0.7)", width: 1.5 },
                      },
                    },
                    {
                      type: "bar",
                      name: "Actual Spend",
                      x: spending_limits.map((g) => g.actual),
                      y: spending_limits.map((g) => g.category),
                      orientation: "h",
                      marker: {
                        color: spending_limits.map(
                          (g) => STATUS_COLOR[g.status] ?? "#888",
                        ),
                      },
                      text: spending_limits.map((g) => fmtMoney(g.actual, sym)),
                      textposition: "outside",
                    },
                  ] as any}
                  layout={
                    {
                      barmode: "overlay",
                      paper_bgcolor: "rgba(0,0,0,0)",
                      plot_bgcolor: "rgba(0,0,0,0)",
                      font: { color: chartText },
                      height: Math.max(220, 60 * spending_limits.length),
                      margin: { t: 10, b: 30, l: 100, r: 80 },
                      xaxis: { title: `Amount (${sym})` },
                      legend: { orientation: "h", y: 1.12 },
                    } as any
                  }
                  useResizeHandler
                  style={{
                    width: "100%",
                    height: Math.max(220, 60 * spending_limits.length),
                  }}
                  config={{ displayModeBar: false }}
                />
              </section>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {spending_limits.map((g) => (
                  <GoalCard
                    key={g.id}
                    g={g}
                    sym={sym}
                    onDelete={() => {
                      if (confirm(`Delete the ${g.category} goal?`)) {
                        del.mutate(g.id);
                      }
                    }}
                    isDeleting={del.isPending && del.variables === g.id}
                  />
                ))}
              </div>
            </>
          )}
        </>
      )}

      {active === "savings" && (
        <>
          <section className="panel">
            <button
              className="w-full text-left flex items-center justify-between"
              onClick={() => setShowSavingsForm((v) => !v)}
            >
              <span className="font-medium">➕ Add a Savings Target</span>
              <span className="text-muted text-sm">
                {showSavingsForm ? "▾" : "▸"}
              </span>
            </button>
            {showSavingsForm && (
              <SavingsForm
                meta={meta.data}
                onClose={() => setShowSavingsForm(false)}
              />
            )}
          </section>

          {savings_targets.length === 0 ? (
            <div className="panel text-muted text-center py-10">
              No savings targets yet — set one above to track a savings goal.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {savings_targets.map((g) => (
                <GoalCard
                  key={g.id}
                  g={g}
                  sym={sym}
                  onDelete={() => {
                    if (confirm(`Delete "${g.name}"?`)) {
                      del.mutate(g.id);
                    }
                  }}
                  isDeleting={del.isPending && del.variables === g.id}
                />
              ))}
            </div>
          )}
        </>
      )}

      {active === "debt" && (
        <>
          <section className="panel">
            <button
              className="w-full text-left flex items-center justify-between"
              onClick={() => setShowDebtForm((v) => !v)}
            >
              <span className="font-medium">➕ Track a Debt Payoff</span>
              <span className="text-muted text-sm">
                {showDebtForm ? "▾" : "▸"}
              </span>
            </button>
            {showDebtForm && (
              <DebtPayoffForm onClose={() => setShowDebtForm(false)} />
            )}
          </section>

          {debt_payoffs.length === 0 ? (
            <div className="panel text-muted text-center py-10">
              No debt payoff goals yet — click above to track a debt's paydown schedule.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {debt_payoffs.map((g) => (
                <DebtPayoffCard
                  key={g.id}
                  g={g}
                  sym={sym}
                  chartText={chartText}
                  onDelete={() => {
                    if (confirm(`Delete the "${g.name ?? g.category}" payoff goal?`)) {
                      del.mutate(g.id);
                    }
                  }}
                  isDeleting={del.isPending && del.variables === g.id}
                />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
