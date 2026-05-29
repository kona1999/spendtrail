import { useState } from "react";
import KpiCard from "../KpiCard";
import { Account, ACCOUNT_TYPES, AccountInput, AccountType } from "../../lib/api";
import { fmtMoney, getCurrencySymbol } from "../../lib/format";
import {
  useAccounts,
  useCreateAccount,
  useDeleteAccount,
  useUpdateAccount,
} from "../../hooks/useHome";

const TYPE_LABEL: Record<AccountType, string> = {
  checking: "Checking",
  savings: "Savings",
  credit_card: "Credit Card",
  investment: "Investment",
  other: "Other",
};

const EMPTY: AccountInput = {
  bank: "",
  account_type: "checking",
  last4: "",
  nickname: "",
  current_balance: 0,
};

function AccountForm({
  initial,
  onSubmit,
  onCancel,
  busy,
  submitLabel,
}: {
  initial: AccountInput;
  onSubmit: (v: AccountInput) => void;
  onCancel: () => void;
  busy: boolean;
  submitLabel: string;
}) {
  const [v, setV] = useState<AccountInput>(initial);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit({
          ...v,
          current_balance: Number(v.current_balance) || 0,
          last4: v.last4 ? v.last4 : null,
          nickname: v.nickname || null,
        });
      }}
      className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-3"
    >
      <label className="block">
        <div className="text-xs text-muted mb-1">Bank *</div>
        <input
          required
          value={v.bank}
          onChange={(e) => setV({ ...v, bank: e.target.value })}
          className="w-full"
          placeholder="Chase"
        />
      </label>
      <label className="block">
        <div className="text-xs text-muted mb-1">Type</div>
        <select
          value={v.account_type}
          onChange={(e) =>
            setV({ ...v, account_type: e.target.value as AccountType })
          }
          className="w-full"
        >
          {ACCOUNT_TYPES.map((t) => (
            <option key={t} value={t}>
              {TYPE_LABEL[t]}
            </option>
          ))}
        </select>
      </label>
      <label className="block">
        <div className="text-xs text-muted mb-1">Nickname</div>
        <input
          value={v.nickname ?? ""}
          onChange={(e) => setV({ ...v, nickname: e.target.value })}
          className="w-full"
          placeholder="Everyday checking"
        />
      </label>
      <label className="block">
        <div className="text-xs text-muted mb-1">Last 4 digits</div>
        <input
          value={v.last4 ?? ""}
          onChange={(e) =>
            setV({ ...v, last4: e.target.value.replace(/\D/g, "").slice(0, 4) })
          }
          className="w-full"
          placeholder="1234"
          inputMode="numeric"
        />
      </label>
      <label className="block md:col-span-2">
        <div className="text-xs text-muted mb-1">Current balance</div>
        <input
          type="number"
          step="0.01"
          value={v.current_balance}
          onChange={(e) =>
            setV({ ...v, current_balance: Number(e.target.value) })
          }
          className="w-full"
        />
        <div className="text-xs text-muted mt-1">
          For credit cards, enter the balance owed (it counts as a liability).
        </div>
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

function AccountCard({
  acct,
  sym,
  onEdit,
  onDelete,
  isDeleting,
}: {
  acct: Account;
  sym: string;
  onEdit: () => void;
  onDelete: () => void;
  isDeleting: boolean;
}) {
  const isCard = acct.account_type === "credit_card";
  const name = acct.nickname || acct.bank;
  return (
    <div className="card-subtle rounded-xl p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="font-semibold truncate">{name}</div>
          <div className="text-xs text-muted truncate">
            {TYPE_LABEL[acct.account_type]}
            {acct.last4 ? ` · ····${acct.last4}` : ""}
          </div>
        </div>
        <div
          className="font-extrabold whitespace-nowrap"
          style={{ color: isCard ? "#ff6b6b" : undefined }}
        >
          {fmtMoney(acct.current_balance, sym)}
        </div>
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

export default function AccountsPanel() {
  const sym = getCurrencySymbol();
  const q = useAccounts();
  const createMut = useCreateAccount();
  const updateMut = useUpdateAccount();
  const deleteMut = useDeleteAccount();

  const [adding, setAdding] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);

  const accounts = q.data?.accounts ?? [];

  if (q.error)
    return (
      <div className="panel text-danger">
        Failed to load accounts: {(q.error as Error).message}
      </div>
    );

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">🏦 Accounts</h2>
        <button
          onClick={() => {
            setAdding((a) => !a);
            setEditingId(null);
          }}
          className="btn-primary text-sm"
        >
          {adding ? "✕ Cancel" : "+ Add account"}
        </button>
      </div>

      <KpiCard
        label="Total net worth (cash & balances)"
        value={fmtMoney(q.data?.total_net_worth ?? 0, sym)}
      />

      {adding && (
        <section className="panel">
          <AccountForm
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
      ) : accounts.length === 0 ? (
        <div className="panel text-muted text-center py-8">
          No accounts yet. Add one to track balances and net worth.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {accounts.map((a) =>
            editingId === a.id ? (
              <section key={a.id} className="panel md:col-span-2">
                <div className="font-medium">Editing: {a.nickname || a.bank}</div>
                <AccountForm
                  initial={{
                    bank: a.bank,
                    account_type: a.account_type,
                    last4: a.last4,
                    nickname: a.nickname,
                    current_balance: a.current_balance,
                  }}
                  busy={updateMut.isPending}
                  submitLabel="Save"
                  onCancel={() => setEditingId(null)}
                  onSubmit={async (patch) => {
                    await updateMut.mutateAsync({ id: a.id, patch });
                    setEditingId(null);
                  }}
                />
              </section>
            ) : (
              <AccountCard
                key={a.id}
                acct={a}
                sym={sym}
                onEdit={() => {
                  setEditingId(a.id);
                  setAdding(false);
                }}
                onDelete={() => {
                  if (confirm(`Delete "${a.nickname || a.bank}"?`))
                    deleteMut.mutate(a.id);
                }}
                isDeleting={deleteMut.isPending && deleteMut.variables === a.id}
              />
            ),
          )}
        </div>
      )}
    </section>
  );
}
