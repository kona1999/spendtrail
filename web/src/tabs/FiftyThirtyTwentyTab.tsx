import { useQuery } from "@tanstack/react-query";
import Plot from "../components/Plot";
import { fetch503020, FiftyThirtyTwenty } from "../lib/api";
import { fmtMoney, getCurrencySymbol } from "../lib/format";

const BUCKET_COLOR = {
  Needs: "#f39c12",
  Wants: "#00d4ff",
  Savings: "#2ecc71",
} as const;

const BUCKET_ICON = { Needs: "🏠", Wants: "🎉", Savings: "💰" } as const;
type Bucket = keyof typeof BUCKET_COLOR;
const BUCKETS: Bucket[] = ["Needs", "Wants", "Savings"];

const baseLayout = {
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  font: { color: "#e6edf3", family: "ui-sans-serif, system-ui, sans-serif" },
  margin: { t: 20, b: 20, l: 0, r: 0 },
};

function BucketCard({
  bucket,
  data,
  sym,
}: {
  bucket: Bucket;
  data: FiftyThirtyTwenty;
  sym: string;
}) {
  const color = BUCKET_COLOR[bucket];
  const icon = BUCKET_ICON[bucket];
  const actualPct = data.pct[bucket];
  const targetPct = data.rule_target[bucket];
  const actualAmt = data.by_bucket[bucket];

  let valueStr: string;
  let deltaStr: string;
  let deltaColor: string;

  if (bucket === "Savings" && !data.has_income) {
    valueStr = "N/A";
    deltaStr = "Add income via Manual Entry to calculate";
    deltaColor = "#8b949e";
  } else {
    const delta = actualPct - targetPct;
    deltaStr =
      delta > 0
        ? `▲ ${Math.abs(delta).toFixed(1)}% over target`
        : delta < 0
        ? `▼ ${Math.abs(delta).toFixed(1)}% under target`
        : "● On target";
    if (bucket === "Savings") {
      deltaColor = delta >= 0 ? "#2ecc71" : "#e74c3c";
    } else {
      deltaColor =
        delta > 5 ? "#e74c3c" : delta > 0 ? "#f39c12" : "#2ecc71";
    }
    valueStr = `${actualPct.toFixed(1)}%  (${fmtMoney(actualAmt, sym)})`;
  }

  return (
    <div
      className="rounded-xl p-4 mb-3"
      style={{
        background: "rgba(255,255,255,0.03)",
        border: `1px solid ${color}33`,
        borderLeft: `3px solid ${color}`,
      }}
    >
      <div className="flex justify-between items-center">
        <span className="font-bold">
          {icon} {bucket}
        </span>
        <span className="text-xs text-muted">Target: {targetPct.toFixed(0)}%</span>
      </div>
      <div className="text-xl font-extrabold mt-1" style={{ color }}>
        {valueStr}
      </div>
      <div className="text-xs mt-1" style={{ color: deltaColor }}>
        {deltaStr}
      </div>
    </div>
  );
}

export default function FiftyThirtyTwentyTab({ months }: { months: string[] }) {
  const sym = getCurrencySymbol();
  const m = months.length ? months : undefined;
  const q = useQuery<FiftyThirtyTwenty>({
    queryKey: ["503020", months],
    queryFn: () => fetch503020(m),
  });

  if (q.error) {
    return (
      <div className="panel text-danger">
        Failed to load 50/30/20: {(q.error as Error).message}
      </div>
    );
  }

  if (q.isLoading || !q.data) {
    return <div className="panel text-muted">Loading…</div>;
  }

  const data = q.data;
  const labels = BUCKETS.map((b) => `${BUCKET_ICON[b]} ${b}`);
  const values = BUCKETS.map((b) => data.pct[b]);
  const colors = BUCKETS.map((b) => BUCKET_COLOR[b]);

  const categoryGroups: Record<Bucket, string[]> = {
    Needs: [],
    Wants: [],
    Savings: [],
  };
  for (const [cat, bucket] of Object.entries(data.category_map)) {
    if (bucket in categoryGroups) {
      categoryGroups[bucket as Bucket].push(cat);
    }
  }

  return (
    <div className="space-y-4">
      <section className="panel">
        <h3 className="font-semibold">📐 50 / 30 / 20 Rule Analysis</h3>
        <p className="text-xs text-muted mt-1">
          Needs 50% · Wants 30% · Savings 20% — how do you compare?
        </p>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="panel">
          <Plot
            data={[
              {
                type: "pie",
                labels,
                values,
                hole: 0.48,
                marker: { colors, line: { color: "rgba(0,0,0,0)", width: 0 } },
                textinfo: "label+percent",
                hovertemplate: "<b>%{label}</b><br>%{value:.1f}%<extra></extra>",
              } as any,
            ]}
            layout={{ ...baseLayout, height: 320, showlegend: false } as any}
            useResizeHandler
            style={{ width: "100%", height: 320 }}
            config={{ displayModeBar: false }}
          />
        </section>

        <section className="panel">
          {BUCKETS.map((b) => (
            <BucketCard key={b} bucket={b} data={data} sym={sym} />
          ))}
        </section>
      </div>

      <details className="panel">
        <summary className="cursor-pointer font-medium">
          📂 Category Assignments
        </summary>
        <p className="text-xs text-muted mt-2 mb-3">
          How your categories map to the 50/30/20 buckets.
        </p>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <div className="font-semibold mb-1">🏠 Needs</div>
            {categoryGroups.Needs.length === 0 ? (
              <div className="text-xs text-muted">—</div>
            ) : (
              categoryGroups.Needs.map((c) => (
                <div key={c} className="text-xs text-muted">
                  • {c}
                </div>
              ))
            )}
          </div>
          <div>
            <div className="font-semibold mb-1">🎉 Wants</div>
            {categoryGroups.Wants.length === 0 ? (
              <div className="text-xs text-muted">—</div>
            ) : (
              categoryGroups.Wants.map((c) => (
                <div key={c} className="text-xs text-muted">
                  • {c}
                </div>
              ))
            )}
          </div>
          <div>
            <div className="font-semibold mb-1">💰 Savings</div>
            <div className="text-xs text-muted">Income minus all spending</div>
          </div>
        </div>
      </details>
    </div>
  );
}
