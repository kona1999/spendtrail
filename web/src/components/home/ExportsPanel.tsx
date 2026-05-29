import { useState } from "react";
import { downloadSummaryPdf, downloadTransactionsXlsx } from "../../lib/api";
import { getCurrencySymbol } from "../../lib/format";

export default function ExportsPanel({
  availableMonths,
}: {
  availableMonths: string[];
}) {
  const [scope, setScope] = useState<"all" | "selected">("all");
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState<null | "xlsx" | "pdf">(null);
  const [error, setError] = useState<string | null>(null);

  const months = scope === "selected" ? picked : undefined;

  function toggle(m: string) {
    setPicked((p) => (p.includes(m) ? p.filter((x) => x !== m) : [...p, m]));
  }

  async function run(kind: "xlsx" | "pdf") {
    setError(null);
    setBusy(kind);
    try {
      if (kind === "xlsx") await downloadTransactionsXlsx(months);
      else await downloadSummaryPdf(months, getCurrencySymbol());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  const disabled = scope === "selected" && picked.length === 0;

  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">📥 Exports</h2>
      <div className="panel space-y-3">
        <div className="flex flex-wrap gap-2 items-center">
          <span className="text-muted text-sm mr-1">Period:</span>
          {(["all", "selected"] as const).map((s) => (
            <button
              key={s}
              onClick={() => setScope(s)}
              className={`text-xs px-3 py-1 rounded-full border transition-colors ${
                scope === s
                  ? "bg-accent text-white border-accent"
                  : "bg-transparent text-muted border-border hover:border-accent"
              }`}
            >
              {s === "all" ? "All time" : "Pick months"}
            </button>
          ))}
        </div>

        {scope === "selected" && (
          <div className="flex flex-wrap gap-2">
            {availableMonths.length === 0 ? (
              <span className="text-muted text-xs">No months available yet.</span>
            ) : (
              availableMonths.map((m) => (
                <button
                  key={m}
                  onClick={() => toggle(m)}
                  className={`text-xs px-2 py-1 rounded-lg border transition-colors ${
                    picked.includes(m)
                      ? "bg-accent text-white border-accent"
                      : "bg-transparent text-muted border-border hover:border-accent"
                  }`}
                >
                  {m}
                </button>
              ))
            )}
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => run("xlsx")}
            disabled={!!busy || disabled}
            className="btn-primary text-sm"
          >
            {busy === "xlsx" ? "Building…" : "⬇ Excel (.xlsx)"}
          </button>
          <button
            onClick={() => run("pdf")}
            disabled={!!busy || disabled}
            className="btn-ghost text-sm"
          >
            {busy === "pdf" ? "Building…" : "⬇ Summary PDF"}
          </button>
        </div>

        {error && <div className="text-danger text-sm">Export failed: {error}</div>}
        <div className="text-xs text-muted">
          Excel includes transactions, monthly summary, category totals, and
          budget vs actual. PDF is a one-page summary report.
        </div>
      </div>
    </section>
  );
}
