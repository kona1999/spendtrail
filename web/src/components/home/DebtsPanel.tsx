import { useState } from "react";
import KpiCard from "../KpiCard";
import { Debt, DEBT_TYPES, DebtInput, DebtType } from "../../lib/api";
import { fmtMoney, getCurrencySymbol } from "../../lib/format";
import {
  useCreateDebt,
  useDebts,
  useDeleteDebt,
  useUpdateDebt,
} from "../../hooks/useHome";

const TYPE_LABEL: Record<DebtType, string> = {
  home: "Home loan",
  car: "Car loan",
  personal: "Personal",
  credit_card: "Credit card",
  student: "Student",
  other: "Other",
};

const EMPTY: DebtInput = {
  name: "",
  debt_type: "personal",
  lender: "",
  current_balance: 0,
  interest_rate_pct: 0,
  emi_amount: 0,
  emi_due_day: null,
  notes: "",
};

function DebtForm({
  initial,
  onSubmit,
  onCancel,
  busy,
  submitLabel,
}: {
  initial: DebtInput;
  onSubmit: (v: DebtInput) => void;
  onCancel: () => void;
  busy: boolean;
  submitLabel: string;
}) {
  const [v, setV] = useState<DebtInput>(initial);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit({
          ...v,
          current_balance: Number(v.current_balance) || 0,
          interest_rate_pct: Number(v.interest_rate_pct) || 0,
          emi_amount: Number(v.emi_amount) || 0,
          emi_due_day: v.emi_due_day ? Number(v.emi_due_day) : null,
          lender: v.lender || null,
          notes: v.notes || null,
        });
      }}
      className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-3"
    >
      <label className="block">
        <div className="text-xs text-muted mb-1">Name *</div>
        <input
          required
          value={v.name}
          onChange={(e) => setV({ ...v, name: e.target.value })}
          className="w-full"
          placeholder="Car loan"
        />
      </label>
      <label className="block">
        <div className="text-xs text-muted mb-1">Type</div>
        <select
          value={v.debt_type}
          onChange={(e) => setV({ ...v, debt_type: e.target.value as DebtType })}
          className="w-full"
        >
          {DEBT_TYPES.map((t) => (
            <option key={t} value={t}>
              {TYPE_LABEL[t]}
            </option>
          ))}
        </select>
      </label>
      <label className="block">
        <div className="text-xs text-muted mb-1">Lender</div>
        <input
          value={v.lender ?? ""}
          onChange={(e) => setV({ ...v, lender: e.target.value })}
          className="w-full"
          placeholder="HDFC"
        />
      </label>
      <label className="block">
        <div className="text-xs text-muted mb-1">Outstanding balance</div>
        <input
          type="number"
          step="0.01"
          min={0}
          value={v.current_balance}
          onChange={(e) =>
            setV({ ...v, current_balance: Number(e.target.value) })
          }
          className="w-full"
        />
      </label>
      <label className="block">
        <div className="text-xs text-muted mb-1">Monthly EMI</div>
        <input
          type="number"
          step="0.01"
          min={0}
          value={v.emi_amount}
          onChange={(e) => setV({ ...v, emi_amount: Number(e.target.value) })}
          className="w-full"
        />
      </label>
      <label className="block">
        <div className="text-xs text-muted mb-1">Interest rate (%)</div>
        <input
          type="number"
          step="0.01"
          min={0}
          value={v.interest_rate_pct}
          onChange={(e) =>
            setV({ ...v, interest_rate_pct: Number(e.target.value) })
          }
          className="w-full"
        />
      </label>
      <label className="block">
        <div className="text-xs text-muted mb-1">EMI due day (1–28)</div>
        <input
          type="number"
          min={1}
          max={28}
          value={v.emi_due_day ?? ""}
          onChange={(e) =>
            setV({
              ...v,
              emi_due_day: e.target.value ? Number(e.target.value) : null,
            })
          }
          className="w-full"
        />
      </label>
      <label className="block md:col-span-2">
        <div className="text-xs text-muted mb-1">Notes</div>
        <input
          value={v.notes ?? ""}
          onChange={(e) => setV({ ...v, notes: e.target.value })}
          className="w-full"
        />
      </label>
      <div className="md:col-span-2 flex gap-2">
        <button type="submit" disabled={busy} className="btn-primary">
          {busy ? "Saving…" : submitLabel}
        </button>
        <button type="button" onClick={onCancel} className="btn-ghost">
          Cancel
        </button>
      </div>
    </form>
  );
}

function DebtCard({
  debt,
  sym,
  onEdit,
  onDelete,
  isDeleting,
}: {
  debt: Debt;
  sym: string;
  onEdit: () => void;
  onDelete: () => void;
  isDeleting: boolean;
}) {
  return (
    <div
      className="card-subtle rounded-xl p-4"
      style={{ borderLeft: "3px solid #ff6b6b" }}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="font-semibold truncate">{debt.name}</div>
          <div className="text-xs text-muted truncate">
            {TYPE_LABEL[debt.debt_type]}
            {debt.lender ? ` · ${debt.lender}` : ""}
          </div>
        </div>
        <div className="text-right whitespace-nowrap">
          <div className="font-extrabold" style={{ color: "#ff6b6b" }}>
            {fmtMoney(debt.current_balance, sym)}
          </div>
          <div className="text-xs text-muted">outstanding</div>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
        {debt.emi_amount > 0 && (
          <span>EMI {fmtMoney(debt.emi_amount, sym)}/mo</span>
        )}
        {debt.interest_rate_pct > 0 && <span>{debt.interest_rate_pct}% APR</span>}
        {debt.emi_due_day != null && <span>Due day {debt.emi_due_day}</span>}
      </div>
      <div className="mt-3 flex gap-2">
        <button onClick={onEdit} className="btn-ghost text-xs">
          Edit
        </button>
        <button
          onClick={onDelete}
          disabled={isDeleting}
          className="btn-ghost text-xs text-danger"
        >
          {isDeleting ? "Deleting…" : "Delete"}
        </button>
      </div>
    </div>
  );
}

export default function DebtsPanel() {
  const sym = getCurrencySymbol();
  const q = useDebts();
  const createMut = useCreateDebt();
  const updateMut = useUpdateDebt();
  const deleteMut = useDeleteDebt();

  const [adding, setAdding] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);

  const debts = q.data?.debts ?? [];

  if (q.error)
    return (
      <div className="panel text-danger">
        Failed to load debts: {(q.error as Error).message}
      </div>
    );

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">💳 Debts & EMIs</h2>
        <button
          onClick={() => {
            setAdding((a) => !a);
            setEditingId(null);
          }}
          className="btn-primary text-sm"
        >
          {adding ? "✕ Cancel" : "+ Add debt"}
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <KpiCard
          label="Total outstanding"
          value={fmtMoney(q.data?.total_outstanding ?? 0, sym)}
          tone="danger"
        />
        <KpiCard
          label="Monthly EMI burden"
          value={fmtMoney(q.data?.total_monthly_emi ?? 0, sym)}
        />
      </div>

      {adding && (
        <section className="panel">
          <DebtForm
            initial={EMPTY}
            busy={createMut.isPending}
            submitLabel="Create"
            onCancel={() => setAdding(false)}
            onSubmit={async (v) => {
              await createMut.mutateAsync(v);
              setAdding(false);
            }}
          />
          {createMut.isError && (
            <div className="text-danger text-sm mt-2">
              {(createMut.error as Error).message}
            </div>
          )}
        </section>
      )}

      {q.isLoading ? (
        <div className="panel text-muted">Loading…</div>
      ) : debts.length === 0 ? (
        <div className="panel text-muted text-center py-8">
          No debts tracked. Add loans or EMIs to monitor your obligations.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {debts.map((d) =>
            editingId === d.id ? (
              <section key={d.id} className="panel md:col-span-2">
                <div className="font-medium">Editing: {d.name}</div>
                <DebtForm
                  initial={{
                    name: d.name,
                    debt_type: d.debt_type,
                    lender: d.lender,
                    current_balance: d.current_balance,
                    interest_rate_pct: d.interest_rate_pct,
                    emi_amount: d.emi_amount,
                    emi_due_day: d.emi_due_day,
                    notes: d.notes,
                  }}
                  busy={updateMut.isPending}
                  submitLabel="Save"
                  onCancel={() => setEditingId(null)}
                  onSubmit={async (patch) => {
                    await updateMut.mutateAsync({ id: d.id, patch });
                    setEditingId(null);
                  }}
                />
              </section>
            ) : (
              <DebtCard
                key={d.id}
                debt={d}
                sym={sym}
                onEdit={() => {
                  setEditingId(d.id);
                  setAdding(false);
                }}
                onDelete={() => {
                  if (confirm(`Delete "${d.name}"?`)) deleteMut.mutate(d.id);
                }}
                isDeleting={deleteMut.isPending && deleteMut.variables === d.id}
              />
            ),
          )}
        </div>
      )}
    </section>
  );
}
