import { useMemo, useState } from "react";
import KpiCard from "../components/KpiCard";
import {
  BILLING_CYCLES,
  SUB_STATUSES,
  Subscription,
  SubscriptionInput,
  SubStatus,
} from "../lib/api";
import { fmtMoney, getCurrencySymbol } from "../lib/format";
import {
  useCreateSubscription,
  useDeleteSubscription,
  useSubscriptions,
  useUpdateSubscription,
} from "../hooks/useSubscriptions";

const STATUS_TINT: Record<SubStatus, string> = {
  active: "#2ecc71",
  paused: "#f39c12",
  cancelled: "#8b949e",
};

const EMPTY_FORM: SubscriptionInput = {
  name: "",
  merchant: "",
  amount: 0,
  billing_cycle: "monthly",
  next_due_date: "",
  category: "",
  status: "active",
  notes: "",
};

function daysUntil(iso: string | null): number | null {
  if (!iso) return null;
  const due = new Date(iso + "T00:00:00");
  const now = new Date();
  const ms = due.getTime() - now.setHours(0, 0, 0, 0);
  return Math.round(ms / 86_400_000);
}

function SubForm({
  initial,
  onSubmit,
  onCancel,
  busy,
  submitLabel,
}: {
  initial: SubscriptionInput;
  onSubmit: (v: SubscriptionInput) => void;
  onCancel: () => void;
  busy: boolean;
  submitLabel: string;
}) {
  const [v, setV] = useState<SubscriptionInput>(initial);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit({
          ...v,
          amount: Number(v.amount) || 0,
          merchant: v.merchant || null,
          next_due_date: v.next_due_date || null,
          category: v.category || null,
          notes: v.notes || null,
        });
      }}
      className="mt-3 space-y-3"
    >
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <label className="block">
          <div className="text-xs text-muted mb-1">Name *</div>
          <input
            required
            value={v.name}
            onChange={(e) => setV({ ...v, name: e.target.value })}
            className="w-full"
            placeholder="Netflix"
          />
        </label>
        <label className="block">
          <div className="text-xs text-muted mb-1">Merchant</div>
          <input
            value={v.merchant ?? ""}
            onChange={(e) => setV({ ...v, merchant: e.target.value })}
            className="w-full"
            placeholder="NETFLIX.COM"
          />
        </label>
        <label className="block">
          <div className="text-xs text-muted mb-1">Amount *</div>
          <input
            type="number"
            step="0.01"
            min={0}
            required
            value={v.amount}
            onChange={(e) => setV({ ...v, amount: Number(e.target.value) })}
            className="w-full"
          />
        </label>
        <label className="block">
          <div className="text-xs text-muted mb-1">Billing cycle</div>
          <select
            value={v.billing_cycle}
            onChange={(e) =>
              setV({ ...v, billing_cycle: e.target.value as any })
            }
            className="w-full"
          >
            {BILLING_CYCLES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <div className="text-xs text-muted mb-1">Next due date</div>
          <input
            type="date"
            value={v.next_due_date ?? ""}
            onChange={(e) => setV({ ...v, next_due_date: e.target.value })}
            className="w-full"
          />
        </label>
        <label className="block">
          <div className="text-xs text-muted mb-1">Category</div>
          <input
            value={v.category ?? ""}
            onChange={(e) => setV({ ...v, category: e.target.value })}
            className="w-full"
            placeholder="Entertainment"
          />
        </label>
        <label className="block">
          <div className="text-xs text-muted mb-1">Status</div>
          <select
            value={v.status}
            onChange={(e) => setV({ ...v, status: e.target.value as any })}
            className="w-full"
          >
            {SUB_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="block md:col-span-2">
          <div className="text-xs text-muted mb-1">Notes</div>
          <input
            value={v.notes ?? ""}
            onChange={(e) => setV({ ...v, notes: e.target.value })}
            className="w-full"
          />
        </label>
      </div>
      <div className="flex gap-2">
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

function SubCard({
  sub,
  sym,
  onEdit,
  onDelete,
  isDeleting,
}: {
  sub: Subscription;
  sym: string;
  onEdit: () => void;
  onDelete: () => void;
  isDeleting: boolean;
}) {
  const tint = STATUS_TINT[sub.status];
  const dUntil = daysUntil(sub.next_due_date);
  const dueLabel =
    dUntil === null
      ? "No due date"
      : dUntil < 0
      ? `${Math.abs(dUntil)}d overdue`
      : dUntil === 0
      ? "Due today"
      : `Due in ${dUntil}d`;
  const dueTone =
    dUntil === null
      ? "text-muted"
      : dUntil < 0
      ? "text-danger"
      : dUntil <= 7
      ? "text-[#f39c12]"
      : "text-muted";
  return (
    <div
      className="rounded-xl p-4"
      style={{
        background: "rgba(255,255,255,0.03)",
        border: "1px solid rgba(255,255,255,0.05)",
        borderLeft: `3px solid ${tint}`,
      }}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="font-semibold truncate">{sub.name}</div>
          <div className="text-xs text-muted truncate">
            {sub.merchant || "—"} · {sub.category || "Uncategorized"}
          </div>
        </div>
        <div className="text-right whitespace-nowrap">
          <div className="font-extrabold">{fmtMoney(sub.amount, sym)}</div>
          <div className="text-xs text-muted">{sub.billing_cycle}</div>
        </div>
      </div>
      <div className="mt-3 flex items-center gap-2 text-xs">
        <span
          className="px-2 py-0.5 rounded-full font-semibold"
          style={{
            background: `${tint}22`,
            color: tint,
            border: `1px solid ${tint}55`,
          }}
        >
          {sub.status.toUpperCase()}
        </span>
        <span className={dueTone}>{dueLabel}</span>
        <span className="text-muted ml-auto">
          ≈ {fmtMoney(sub.monthly_cost, sym)}/mo
        </span>
      </div>
      {sub.notes && (
        <div className="text-xs text-muted mt-2 line-clamp-2">{sub.notes}</div>
      )}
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

export default function SubscriptionsTab() {
  const sym = getCurrencySymbol();
  const [filter, setFilter] = useState<SubStatus | "all">("active");
  const [adding, setAdding] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);

  const q = useSubscriptions(filter === "all" ? undefined : filter);
  const createMut = useCreateSubscription();
  const updateMut = useUpdateSubscription();
  const deleteMut = useDeleteSubscription();

  const subs = q.data?.subscriptions ?? [];
  const totals = useMemo(() => {
    const annual = (q.data?.total_monthly_cost ?? 0) * 12;
    return {
      activeCount: q.data?.active_count ?? 0,
      monthly: q.data?.total_monthly_cost ?? 0,
      annual,
    };
  }, [q.data]);

  if (q.error) {
    return (
      <div className="panel text-danger">
        Failed to load subscriptions: {(q.error as Error).message}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-3">
        <KpiCard label="Active subscriptions" value={String(totals.activeCount)} />
        <KpiCard label="Monthly cost" value={fmtMoney(totals.monthly, sym)} />
        <KpiCard label="Annual cost" value={fmtMoney(totals.annual, sym)} />
      </div>

      <section className="panel space-y-3">
        <div className="flex flex-wrap gap-2 items-center">
          <span className="text-muted text-sm mr-1">Filter:</span>
          {(["all", ...SUB_STATUSES] as const).map((s) => (
            <button
              key={s}
              onClick={() => setFilter(s)}
              className={`text-xs px-3 py-1 rounded-full border transition-colors ${
                filter === s
                  ? "bg-accent text-white border-accent"
                  : "bg-transparent text-muted border-border hover:border-accent"
              }`}
            >
              {s}
            </button>
          ))}
          <button
            onClick={() => {
              setAdding((v) => !v);
              setEditingId(null);
            }}
            className="btn-primary text-sm ml-auto"
          >
            {adding ? "✕ Cancel" : "+ Add subscription"}
          </button>
        </div>

        {adding && (
          <SubForm
            initial={EMPTY_FORM}
            busy={createMut.isPending}
            submitLabel="Create"
            onCancel={() => setAdding(false)}
            onSubmit={async (v) => {
              await createMut.mutateAsync(v);
              setAdding(false);
            }}
          />
        )}
        {createMut.isError && (
          <div className="text-danger text-sm">
            {(createMut.error as Error).message}
          </div>
        )}
      </section>

      {q.isLoading ? (
        <div className="panel text-muted">Loading…</div>
      ) : subs.length === 0 ? (
        <div className="panel text-muted text-center py-12">
          No {filter === "all" ? "" : filter + " "}subscriptions yet.
          {filter !== "all" && (
            <button
              onClick={() => setFilter("all")}
              className="ml-2 underline text-text"
            >
              Show all
            </button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {subs.map((s) =>
            editingId === s.id ? (
              <section key={s.id} className="panel md:col-span-2">
                <div className="font-medium">Editing: {s.name}</div>
                <SubForm
                  initial={{
                    name: s.name,
                    merchant: s.merchant,
                    amount: s.amount,
                    billing_cycle: s.billing_cycle,
                    next_due_date: s.next_due_date,
                    category: s.category,
                    status: s.status,
                    notes: s.notes,
                  }}
                  busy={updateMut.isPending}
                  submitLabel="Save"
                  onCancel={() => setEditingId(null)}
                  onSubmit={async (patch) => {
                    await updateMut.mutateAsync({ id: s.id, patch });
                    setEditingId(null);
                  }}
                />
              </section>
            ) : (
              <SubCard
                key={s.id}
                sub={s}
                sym={sym}
                onEdit={() => {
                  setEditingId(s.id);
                  setAdding(false);
                }}
                onDelete={() => {
                  if (confirm(`Delete "${s.name}"?`)) {
                    deleteMut.mutate(s.id);
                  }
                }}
                isDeleting={deleteMut.isPending && deleteMut.variables === s.id}
              />
            ),
          )}
        </div>
      )}
    </div>
  );
}
