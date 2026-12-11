import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Scissors, X } from "lucide-react";
import { useGold } from "../hooks/useGold";
import { fmtMoney, getCurrencySymbol } from "../lib/format";
import { fetchSplits, replaceSplits, SplitInput, patchCategory } from "../lib/api";

// Canonical expense categories — keep in sync with config/categories.yaml
// (pipeline/category_taxonomy.py reads the same list on the backend).
const EXPENSE_CATEGORIES = [
  "Housing & Bills", "Food", "Transport", "Shopping", "Health", "Subscriptions",
  "Entertainment", "Education", "Travel", "Family / Kids", "Pets",
  "Charity & Gifts", "Fees & Taxes", "Misc",
];

const ALL_CATEGORIES = [...EXPENSE_CATEGORIES, "Income", "Financial Movement"];

type Row = {
  id: string;
  date: string;
  description: string;
  amount: number;
  transaction_type: string;
  source: string;
  category: string;
  sub_category: string;
  category_type: string;
  year_month: string;
  is_split: boolean;
};

const SPLIT_CATEGORIES = EXPENSE_CATEGORIES;

const PAGE_SIZE = 100;

function formatDate(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso + "T00:00:00");
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function toCsv(rows: Row[]): string {
  const header = ["date", "description", "amount", "category", "sub_category", "transaction_type", "source"];
  const escape = (v: unknown) => {
    const s = String(v ?? "");
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [header.join(",")];
  for (const r of rows) {
    lines.push([r.date, r.description, r.amount, r.category, r.sub_category, r.transaction_type, r.source].map(escape).join(","));
  }
  return lines.join("\n");
}

// ── Split editor modal ────────────────────────────────────────────────────── //

type SplitLine = { amount: string; category: string; sub_category: string; note: string };

function SplitEditor({
  transactionId,
  description,
  parentAmount,
  sym,
  onClose,
}: {
  transactionId: string;
  description: string;
  parentAmount: number;
  sym: string;
  onClose: () => void;
}) {
  const qc = useQueryClient();

  const existing = useQuery({
    queryKey: ["splits", transactionId],
    queryFn: () => fetchSplits(transactionId),
  });

  const [lines, setLines] = useState<SplitLine[]>(() => {
    const ex = existing.data?.splits ?? [];
    if (ex.length > 0) {
      return ex.map((s) => ({
        amount: String(s.amount),
        category: s.category,
        sub_category: s.sub_category,
        note: s.note,
      }));
    }
    // Default: two even lines
    const half = (parentAmount / 2).toFixed(2);
    return [
      { amount: half, category: "Misc", sub_category: "", note: "" },
      { amount: half, category: "Misc", sub_category: "", note: "" },
    ];
  });

  const save = useMutation({
    mutationFn: (splits: SplitInput[]) => replaceSplits(transactionId, splits),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["gold", "all_transactions"] });
      onClose();
    },
  });

  const clear = useMutation({
    mutationFn: () => replaceSplits(transactionId, []),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["gold", "all_transactions"] });
      onClose();
    },
  });

  const total = lines.reduce((s, l) => s + (parseFloat(l.amount) || 0), 0);
  const diff = Math.abs(total - parentAmount);
  const valid = diff <= 0.01 && lines.every((l) => parseFloat(l.amount) > 0);

  function update(i: number, field: keyof SplitLine, value: string) {
    setLines((prev) => prev.map((l, idx) => idx === i ? { ...l, [field]: value } : l));
  }

  function addLine() {
    setLines((prev) => [...prev, { amount: "", category: "Misc", sub_category: "", note: "" }]);
  }

  function removeLine(i: number) {
    setLines((prev) => prev.filter((_, idx) => idx !== i));
  }

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    save.mutate(
      lines.map((l) => ({
        amount: parseFloat(l.amount),
        category: l.category,
        sub_category: l.sub_category,
        note: l.note,
      }))
    );
  }

  const hasSplits = (existing.data?.splits ?? []).length > 0;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={onClose}>
      <div
        className="bg-panel rounded-2xl shadow-2xl w-full max-w-xl border border-border"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-border">
          <div>
            <h3 className="font-semibold flex items-center gap-2">
              <Scissors className="w-4 h-4 text-accent" />
              Split transaction
            </h3>
            <p className="text-xs text-muted mt-0.5 truncate max-w-sm" title={description}>
              {description} · {fmtMoney(parentAmount, sym)}
            </p>
          </div>
          <button onClick={onClose} className="btn-ghost p-1.5 rounded-full" aria-label="Close">
            <X className="w-4 h-4" />
          </button>
        </div>

        {existing.isLoading ? (
          <div className="p-8 text-center text-muted text-sm">Loading…</div>
        ) : (
          <form onSubmit={onSubmit}>
            <div className="p-5 space-y-3 max-h-[60vh] overflow-y-auto">
              {/* Column headers */}
              <div className="grid grid-cols-[1fr_1fr_1fr_auto] gap-2 text-xs text-muted uppercase tracking-wide mb-1">
                <span>Amount</span><span>Category</span><span>Note</span><span />
              </div>

              {lines.map((l, i) => (
                <div key={i} className="grid grid-cols-[1fr_1fr_1fr_auto] gap-2 items-center">
                  <input
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={l.amount}
                    onChange={(e) => update(i, "amount", e.target.value)}
                    placeholder="0.00"
                    className="w-full text-right"
                  />
                  <select
                    value={l.category}
                    onChange={(e) => update(i, "category", e.target.value)}
                    className="w-full"
                  >
                    {SPLIT_CATEGORIES.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                  <input
                    value={l.note}
                    onChange={(e) => update(i, "note", e.target.value)}
                    placeholder="Optional note"
                    className="w-full text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => removeLine(i)}
                    disabled={lines.length <= 2}
                    className="btn-ghost p-1 text-danger disabled:opacity-30"
                    aria-label="Remove line"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}

              <button
                type="button"
                onClick={addLine}
                className="btn-ghost text-xs text-accent mt-1"
              >
                + Add line
              </button>

              {/* Running total */}
              <div
                className={`flex justify-between text-sm pt-2 border-t border-border ${
                  valid ? "text-success" : "text-danger"
                }`}
              >
                <span>Total allocated</span>
                <span>
                  {fmtMoney(total, sym)}{" "}
                  {diff > 0.01 && (
                    <span className="text-xs">
                      ({diff > 0 ? "+" : ""}{fmtMoney(Math.abs(total - parentAmount), sym)} vs {fmtMoney(parentAmount, sym)})
                    </span>
                  )}
                </span>
              </div>
            </div>

            {/* Footer */}
            <div className="flex items-center justify-between px-5 py-4 border-t border-border gap-3">
              <div className="flex gap-2">
                {hasSplits && (
                  <button
                    type="button"
                    onClick={() => clear.mutate()}
                    disabled={clear.isPending}
                    className="btn-ghost text-sm text-muted"
                  >
                    {clear.isPending ? "Removing…" : "Remove splits"}
                  </button>
                )}
              </div>
              <div className="flex gap-2">
                <button type="button" onClick={onClose} className="btn-ghost text-sm">Cancel</button>
                <button
                  type="submit"
                  disabled={!valid || save.isPending}
                  className="btn-primary text-sm disabled:opacity-40"
                >
                  {save.isPending ? "Saving…" : "Save splits"}
                </button>
              </div>
            </div>

            {save.error && (
              <p className="text-xs text-danger px-5 pb-3">
                {(save.error as any)?.response?.data?.error?.message ?? "Save failed. Try again."}
              </p>
            )}
          </form>
        )}
      </div>
    </div>
  );
}

// ── Inline category cell ──────────────────────────────────────────────────── //

function CategoryCell({ row }: { row: Row }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const mutation = useMutation({
    mutationFn: (cat: string) => patchCategory(row.id, cat),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["gold", "all_transactions"] });
      setEditing(false);
    },
  });

  if (!row.id || row.is_split) {
    return <span>{row.category}</span>;
  }

  if (editing) {
    return (
      <select
        autoFocus
        defaultValue={row.category}
        disabled={mutation.isPending}
        className="text-xs border border-border rounded px-1 py-0.5 bg-bg"
        onBlur={() => setEditing(false)}
        onChange={(e) => {
          if (e.target.value !== row.category) mutation.mutate(e.target.value);
          else setEditing(false);
        }}
      >
        {ALL_CATEGORIES.map((c) => (
          <option key={c} value={c}>{c}</option>
        ))}
      </select>
    );
  }

  return (
    <button
      onClick={() => setEditing(true)}
      className="text-left hover:text-accent hover:underline cursor-pointer"
      title="Click to recategorise"
    >
      {row.category}
    </button>
  );
}

// ── Main tab ──────────────────────────────────────────────────────────────── //

export default function TransactionsTab() {
  const sym = getCurrencySymbol();
  const q = useGold("all_transactions");
  const rows = (q.data?.rows ?? []) as unknown as Row[];

  const [search, setSearch] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [category, setCategory] = useState("All");
  const [type, setType] = useState("All");
  const [shown, setShown] = useState(PAGE_SIZE);
  const [splitting, setSplitting] = useState<Row | null>(null);

  const dateBounds = useMemo(() => {
    if (rows.length === 0) return { min: "", max: "" };
    const dates = rows.map((r) => String(r.date)).sort();
    return { min: dates[0], max: dates[dates.length - 1] };
  }, [rows]);

  const categories = useMemo(() => {
    const set = new Set<string>();
    for (const r of rows) if (r.category) set.add(String(r.category));
    return ["All", ...[...set].sort()];
  }, [rows]);

  const filtered = useMemo(() => {
    const s = search.trim().toLowerCase();
    const lo = from || dateBounds.min || "";
    const hi = to || dateBounds.max || "";
    return rows
      .filter((r) => {
        const d = String(r.date);
        if (lo && d < lo) return false;
        if (hi && d > hi) return false;
        if (category !== "All" && r.category !== category) return false;
        if (type !== "All" && r.transaction_type !== type) return false;
        if (s && !String(r.description).toLowerCase().includes(s)) return false;
        return true;
      })
      .sort((a, b) => String(b.date).localeCompare(String(a.date)));
  }, [rows, search, from, to, category, type, dateBounds]);

  if (q.error) {
    return <div className="panel text-danger">Failed to load transactions: {(q.error as Error).message}</div>;
  }
  if (q.isLoading) return <div className="panel text-muted">Loading…</div>;
  if (rows.length === 0) {
    return (
      <div className="panel text-muted text-center py-12">
        No transactions loaded yet. Upload a statement from the home screen.
      </div>
    );
  }

  const onExport = () => {
    const blob = new Blob([toCsv(filtered)], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "spendtrail_transactions.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  const visible = filtered.slice(0, shown);
  const hasMore = filtered.length > shown;

  return (
    <div className="space-y-4">
      {splitting && (
        <SplitEditor
          transactionId={splitting.id}
          description={splitting.description}
          parentAmount={splitting.amount}
          sym={sym}
          onClose={() => setSplitting(null)}
        />
      )}

      <section className="panel space-y-3">
        <div>
          <h3 className="font-semibold">🔍 Transaction Search</h3>
          <p className="text-xs text-muted mt-1">
            🔒 Sensitive details are masked — only last 4 digits shown.
          </p>
        </div>

        <input
          value={search}
          onChange={(e) => { setSearch(e.target.value); setShown(PAGE_SIZE); }}
          placeholder="Merchant name, keyword…"
          className="w-full"
        />

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <label className="block">
            <div className="text-xs text-muted mb-1">From</div>
            <input type="date" min={dateBounds.min} max={dateBounds.max} value={from}
              onChange={(e) => { setFrom(e.target.value); setShown(PAGE_SIZE); }} className="w-full" />
          </label>
          <label className="block">
            <div className="text-xs text-muted mb-1">To</div>
            <input type="date" min={dateBounds.min} max={dateBounds.max} value={to}
              onChange={(e) => { setTo(e.target.value); setShown(PAGE_SIZE); }} className="w-full" />
          </label>
          <label className="block">
            <div className="text-xs text-muted mb-1">Category</div>
            <select value={category} onChange={(e) => { setCategory(e.target.value); setShown(PAGE_SIZE); }} className="w-full">
              {categories.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
          <label className="block">
            <div className="text-xs text-muted mb-1">Type</div>
            <select value={type} onChange={(e) => { setType(e.target.value); setShown(PAGE_SIZE); }} className="w-full">
              <option>All</option>
              <option value="debit">debit</option>
              <option value="credit">credit</option>
            </select>
          </label>
        </div>

        <div className="flex items-center justify-between text-sm">
          <span className="text-muted">
            Showing <span className="text-text font-semibold">{visible.length}</span>{" "}
            of {filtered.length} transactions
            {filtered.length !== rows.length && <span className="text-muted"> (filtered from {rows.length})</span>}
          </span>
          <button onClick={onExport} className="btn-ghost text-xs">⬇ Export CSV</button>
        </div>
      </section>

      <section className="panel overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-muted text-left text-xs uppercase tracking-wider">
            <tr>
              <th className="py-2 pr-4">Date</th>
              <th className="py-2 pr-4">Description</th>
              <th className="py-2 pr-4 text-right">Amount</th>
              <th className="py-2 pr-4">Category</th>
              <th className="py-2 pr-4">Sub-category</th>
              <th className="py-2 pr-4">Type</th>
              <th className="py-2 pr-4">Source</th>
              <th className="py-2" title="Split transaction across categories">✂</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((r, i) => (
              <tr
                key={`${r.id}-${r.category}-${i}`}
                className={`border-t border-border hover:bg-bg/30 ${r.is_split ? "opacity-80" : ""}`}
              >
                <td className="py-2 pr-4 whitespace-nowrap">{formatDate(r.date)}</td>
                <td className="py-2 pr-4 max-w-md truncate" title={r.description}>
                  {r.is_split && <span className="text-accent mr-1 text-xs" title="Split">✂</span>}
                  {r.description}
                </td>
                <td
                  className="py-2 pr-4 text-right tabular-nums"
                  style={{ color: r.transaction_type === "credit" ? "#2ecc71" : undefined }}
                >
                  {fmtMoney(r.amount, sym)}
                </td>
                <td className="py-2 pr-4"><CategoryCell row={r} /></td>
                <td className="py-2 pr-4 text-muted">{r.sub_category}</td>
                <td className="py-2 pr-4">
                  <span
                    className="text-xs px-2 py-0.5 rounded"
                    style={{
                      background: r.transaction_type === "credit" ? "rgba(46,204,113,0.15)" : "rgba(124,106,255,0.15)",
                      color: r.transaction_type === "credit" ? "#2ecc71" : "#9b8aff",
                    }}
                  >
                    {r.transaction_type}
                  </span>
                </td>
                <td className="py-2 pr-4 text-muted text-xs">{r.source}</td>
                <td className="py-2">
                  {r.transaction_type === "debit" && r.id && (
                    <button
                      onClick={() => setSplitting(r)}
                      className="btn-ghost p-1 text-muted hover:text-accent"
                      title="Split this transaction"
                      aria-label="Split transaction"
                    >
                      <Scissors className="w-3.5 h-3.5" />
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {filtered.length === 0 && (
          <div className="text-muted text-sm py-8 text-center">No transactions match the filters.</div>
        )}
        {hasMore && (
          <div className="flex justify-center pt-4">
            <button className="btn-ghost text-sm" onClick={() => setShown((n) => n + PAGE_SIZE)}>
              Load {Math.min(PAGE_SIZE, filtered.length - shown)} more
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
