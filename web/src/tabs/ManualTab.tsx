import { useMemo, useState } from "react";
import KpiCard from "../components/KpiCard";
import { ManualInput, ManualTxn, ManualType } from "../lib/api";
import { fmtMoney, getCurrencySymbol } from "../lib/format";
import {
  useCreateManual,
  useDeleteManual,
  useManual,
  useManualMeta,
} from "../hooks/useManual";

function todayISO(): string {
  return new Date().toISOString().slice(0, 10);
}

function emptyForm(type: ManualType, category: string): ManualInput {
  return {
    date: todayISO(),
    description: "",
    amount: 0,
    category,
    transaction_type: type,
    payment_mode: "Cash",
  };
}

export default function ManualTab() {
  const sym = getCurrencySymbol();
  const meta = useManualMeta();
  const q = useManual();
  const createMut = useCreateManual();
  const deleteMut = useDeleteManual();

  const [type, setType] = useState<ManualType>("expense");

  const categories = useMemo(
    () =>
      type === "income"
        ? meta.data?.income_categories ?? []
        : meta.data?.expense_categories ?? [],
    [type, meta.data],
  );
  const paymentModes = meta.data?.payment_modes ?? ["Cash"];

  const [form, setForm] = useState<ManualInput>(emptyForm("expense", ""));

  // When the type toggles, reset the category to the first valid one so the
  // form never submits an income category against an expense (or vice versa).
  function switchType(next: ManualType) {
    setType(next);
    const list =
      next === "income"
        ? meta.data?.income_categories ?? []
        : meta.data?.expense_categories ?? [];
    setForm((f) => ({
      ...f,
      transaction_type: next,
      category: list[0] ?? "",
    }));
  }

  // Seed category once meta arrives.
  if (form.category === "" && categories.length > 0) {
    setForm((f) => ({ ...f, category: categories[0] }));
  }

  const txns = q.data?.transactions ?? [];

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    await createMut.mutateAsync({
      ...form,
      amount: Number(form.amount) || 0,
      description: form.description.trim(),
    });
    setForm(emptyForm(type, categories[0] ?? ""));
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3">
        <KpiCard
          label="Manual income"
          value={fmtMoney(q.data?.total_income ?? 0, sym)}
          tone="success"
        />
        <KpiCard
          label="Manual expense"
          value={fmtMoney(q.data?.total_expense ?? 0, sym)}
          tone="danger"
        />
      </div>

      <section className="panel space-y-3">
        <div className="flex items-center gap-2">
          {(["expense", "income"] as const).map((t) => (
            <button
              key={t}
              onClick={() => switchType(t)}
              className={`text-sm px-3 py-1 rounded-full border transition-colors ${
                type === t
                  ? "bg-accent text-white border-accent"
                  : "bg-transparent text-muted border-border hover:border-accent"
              }`}
            >
              {t === "expense" ? "➖ Expense" : "➕ Income"}
            </button>
          ))}
        </div>

        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="block">
            <div className="text-xs text-muted mb-1">Date</div>
            <input
              type="date"
              required
              value={form.date}
              max={todayISO()}
              onChange={(e) => setForm({ ...form, date: e.target.value })}
              className="w-full"
            />
          </label>
          <label className="block">
            <div className="text-xs text-muted mb-1">Amount *</div>
            <input
              type="number"
              step="0.01"
              min={0.01}
              required
              value={form.amount}
              onChange={(e) =>
                setForm({ ...form, amount: Number(e.target.value) })
              }
              className="w-full"
            />
          </label>
          <label className="block">
            <div className="text-xs text-muted mb-1">Description *</div>
            <input
              required
              value={form.description}
              onChange={(e) =>
                setForm({ ...form, description: e.target.value })
              }
              className="w-full"
              placeholder={type === "income" ? "May salary" : "Lunch"}
            />
          </label>
          <label className="block">
            <div className="text-xs text-muted mb-1">Category</div>
            <select
              value={form.category}
              onChange={(e) => setForm({ ...form, category: e.target.value })}
              className="w-full"
            >
              {categories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <div className="text-xs text-muted mb-1">Payment mode</div>
            <select
              value={form.payment_mode}
              onChange={(e) =>
                setForm({ ...form, payment_mode: e.target.value })
              }
              className="w-full"
            >
              {paymentModes.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>
          <div className="md:col-span-2">
            <button
              type="submit"
              disabled={createMut.isPending || !form.category}
              className="btn-primary"
            >
              {createMut.isPending
                ? "Adding…"
                : `Add ${type === "income" ? "income" : "expense"}`}
            </button>
          </div>
        </form>
        {createMut.isError && (
          <div className="text-danger text-sm">
            {(createMut.error as Error).message}
          </div>
        )}
      </section>

      <section className="panel space-y-3">
        <div className="font-medium">Recent manual entries</div>
        {q.isLoading ? (
          <div className="text-muted">Loading…</div>
        ) : q.error ? (
          <div className="text-danger">
            Failed to load: {(q.error as Error).message}
          </div>
        ) : txns.length === 0 ? (
          <div className="text-muted text-center py-8">
            No manual entries yet. Add cash income or expenses above.
          </div>
        ) : (
          <div className="divide-y divide-border">
            {txns.map((t: ManualTxn) => {
              const isIncome = t.transaction_type === "income";
              return (
                <div
                  key={t.id}
                  className="flex items-center justify-between gap-3 py-3"
                >
                  <div className="min-w-0">
                    <div className="font-medium truncate">{t.description}</div>
                    <div className="text-xs text-muted">
                      {t.date.slice(0, 10)} · {t.category} · {t.payment_mode}
                    </div>
                  </div>
                  <div className="flex items-center gap-3 whitespace-nowrap">
                    <span
                      className="font-bold"
                      style={{ color: isIncome ? "#2ecc71" : "#ff6b6b" }}
                    >
                      {isIncome ? "+" : "−"}
                      {fmtMoney(t.amount, sym)}
                    </span>
                    <button
                      onClick={() => {
                        if (confirm(`Delete "${t.description}"?`))
                          deleteMut.mutate(t.id);
                      }}
                      disabled={deleteMut.isPending && deleteMut.variables === t.id}
                      className="btn-ghost text-xs text-danger"
                    >
                      {deleteMut.isPending && deleteMut.variables === t.id
                        ? "…"
                        : "Delete"}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
