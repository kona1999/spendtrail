import { useMemo, useState } from "react";
import { useGold } from "../hooks/useGold";
import { fmtMoney, getCurrencySymbol } from "../lib/format";

type Row = {
  date: string;
  description: string;
  amount: number;
  transaction_type: string;
  source: string;
  category: string;
  sub_category: string;
  category_type: string;
  year_month: string;
};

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
  const header = [
    "date",
    "description",
    "amount",
    "category",
    "sub_category",
    "transaction_type",
    "source",
  ];
  const escape = (v: unknown) => {
    const s = String(v ?? "");
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [header.join(",")];
  for (const r of rows) {
    lines.push(
      [
        r.date,
        r.description,
        r.amount,
        r.category,
        r.sub_category,
        r.transaction_type,
        r.source,
      ]
        .map(escape)
        .join(","),
    );
  }
  return lines.join("\n");
}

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
    const out = rows.filter((r) => {
      const d = String(r.date);
      if (lo && d < lo) return false;
      if (hi && d > hi) return false;
      if (category !== "All" && r.category !== category) return false;
      if (type !== "All" && r.transaction_type !== type) return false;
      if (s && !String(r.description).toLowerCase().includes(s)) return false;
      return true;
    });
    return out.sort((a, b) => String(b.date).localeCompare(String(a.date)));
  }, [rows, search, from, to, category, type, dateBounds]);

  if (q.error) {
    return (
      <div className="panel text-danger">
        Failed to load transactions: {(q.error as Error).message}
      </div>
    );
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
      <section className="panel space-y-3">
        <div>
          <h3 className="font-semibold">🔍 Transaction Search</h3>
          <p className="text-xs text-muted mt-1">
            🔒 Sensitive details are masked — only last 4 digits shown.
          </p>
        </div>

        <input
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setShown(PAGE_SIZE);
          }}
          placeholder="Merchant name, keyword…"
          className="w-full"
        />

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <label className="block">
            <div className="text-xs text-muted mb-1">From</div>
            <input
              type="date"
              min={dateBounds.min}
              max={dateBounds.max}
              value={from}
              onChange={(e) => {
                setFrom(e.target.value);
                setShown(PAGE_SIZE);
              }}
              className="w-full"
            />
          </label>
          <label className="block">
            <div className="text-xs text-muted mb-1">To</div>
            <input
              type="date"
              min={dateBounds.min}
              max={dateBounds.max}
              value={to}
              onChange={(e) => {
                setTo(e.target.value);
                setShown(PAGE_SIZE);
              }}
              className="w-full"
            />
          </label>
          <label className="block">
            <div className="text-xs text-muted mb-1">Category</div>
            <select
              value={category}
              onChange={(e) => {
                setCategory(e.target.value);
                setShown(PAGE_SIZE);
              }}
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
            <div className="text-xs text-muted mb-1">Type</div>
            <select
              value={type}
              onChange={(e) => {
                setType(e.target.value);
                setShown(PAGE_SIZE);
              }}
              className="w-full"
            >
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
            {filtered.length !== rows.length && (
              <span className="text-muted"> (filtered from {rows.length})</span>
            )}
          </span>
          <button onClick={onExport} className="btn-ghost text-xs">
            ⬇ Export CSV
          </button>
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
              <th className="py-2">Source</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((r, i) => (
              <tr
                key={`${r.date}-${r.description}-${r.amount}-${i}`}
                className="border-t border-border hover:bg-bg/30"
              >
                <td className="py-2 pr-4 whitespace-nowrap">{formatDate(r.date)}</td>
                <td className="py-2 pr-4 max-w-md truncate" title={r.description}>
                  {r.description}
                </td>
                <td
                  className="py-2 pr-4 text-right tabular-nums"
                  style={{
                    color:
                      r.transaction_type === "credit" ? "#2ecc71" : "#e6edf3",
                  }}
                >
                  {fmtMoney(r.amount, sym)}
                </td>
                <td className="py-2 pr-4">{r.category}</td>
                <td className="py-2 pr-4 text-muted">{r.sub_category}</td>
                <td className="py-2 pr-4">
                  <span
                    className="text-xs px-2 py-0.5 rounded"
                    style={{
                      background:
                        r.transaction_type === "credit"
                          ? "rgba(46,204,113,0.15)"
                          : "rgba(124,106,255,0.15)",
                      color:
                        r.transaction_type === "credit" ? "#2ecc71" : "#9b8aff",
                    }}
                  >
                    {r.transaction_type}
                  </span>
                </td>
                <td className="py-2 text-muted text-xs">{r.source}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {filtered.length === 0 && (
          <div className="text-muted text-sm py-8 text-center">
            No transactions match the filters.
          </div>
        )}
        {hasMore && (
          <div className="flex justify-center pt-4">
            <button
              className="btn-ghost text-sm"
              onClick={() => setShown((n) => n + PAGE_SIZE)}
            >
              Load {Math.min(PAGE_SIZE, filtered.length - shown)} more
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
