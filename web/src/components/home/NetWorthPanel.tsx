import { NetWorthEntry } from "../../lib/api";
import { fmtMoney, getCurrencySymbol } from "../../lib/format";
import { useNetWorth } from "../../hooks/useHome";

function BreakdownList({
  title,
  entries,
  total,
  sym,
  tone,
}: {
  title: string;
  entries: NetWorthEntry[];
  total: number;
  sym: string;
  tone: string;
}) {
  return (
    <div className="flex-1 min-w-0">
      <div className="flex items-baseline justify-between mb-2">
        <div className="text-sm font-medium">{title}</div>
        <div className="text-sm font-bold" style={{ color: tone }}>
          {fmtMoney(total, sym)}
        </div>
      </div>
      {entries.length === 0 ? (
        <div className="text-xs text-muted">None recorded</div>
      ) : (
        <div className="space-y-1">
          {entries.map((e, i) => (
            <div
              key={`${e.name}-${i}`}
              className="flex items-center justify-between gap-2 text-sm"
            >
              <span className="truncate text-muted">
                {e.name}{" "}
                <span className="text-xs opacity-70">· {e.type}</span>
              </span>
              <span className="whitespace-nowrap">{fmtMoney(e.amount, sym)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function NetWorthPanel() {
  const sym = getCurrencySymbol();
  const q = useNetWorth();

  if (q.isLoading) return <div className="panel text-muted">Loading net worth…</div>;
  if (q.error)
    return (
      <div className="panel text-danger">
        Failed to load net worth: {(q.error as Error).message}
      </div>
    );

  const nw = q.data!;
  if (!nw.has_data) {
    return (
      <div className="panel text-muted text-center py-8">
        Add accounts or debts below to see your net worth.
      </div>
    );
  }

  const assetTone = "#2ecc71";
  const liabTone = "#ff6b6b";
  const denom = nw.assets_total + nw.liabilities_total;
  const assetPct = denom > 0 ? (nw.assets_total / denom) * 100 : 50;

  return (
    <section className="panel space-y-4">
      <div>
        <div className="text-xs text-muted">Net worth</div>
        <div
          className="text-3xl font-extrabold mt-1"
          style={{ color: nw.net_worth >= 0 ? assetTone : liabTone }}
        >
          {fmtMoney(nw.net_worth, sym)}
        </div>
      </div>

      <div
        className="h-2 w-full rounded-full overflow-hidden flex"
        style={{ background: liabTone }}
        title={`Assets ${fmtMoney(nw.assets_total, sym)} · Liabilities ${fmtMoney(
          nw.liabilities_total,
          sym,
        )}`}
      >
        <div style={{ width: `${assetPct}%`, background: assetTone }} />
      </div>

      <div className="flex flex-col sm:flex-row gap-6">
        <BreakdownList
          title="Assets"
          entries={nw.assets}
          total={nw.assets_total}
          sym={sym}
          tone={assetTone}
        />
        <BreakdownList
          title="Liabilities"
          entries={nw.liabilities}
          total={nw.liabilities_total}
          sym={sym}
          tone={liabTone}
        />
      </div>
    </section>
  );
}
