import { useState } from "react";
import { fmtMoney, getCurrencySymbol } from "../../lib/format";
import { useAlerts } from "../../hooks/useHome";

const TINT = { over: "#ff6b6b", near: "#f39c12" } as const;

export default function AlertsStrip() {
  const sym = getCurrencySymbol();
  const q = useAlerts();
  const [dismissed, setDismissed] = useState<Set<string>>(new Set());

  if (q.isLoading || q.error) return null;
  const alerts = (q.data?.alerts ?? []).filter((a) => !dismissed.has(a.category));
  if (alerts.length === 0) return null;

  return (
    <div className="flex flex-wrap gap-2">
      {alerts.map((a) => {
        const tint = TINT[a.severity];
        return (
          <div
            key={a.category}
            className="flex items-center gap-2 text-xs rounded-full pl-3 pr-1 py-1"
            style={{
              background: `${tint}22`,
              color: tint,
              border: `1px solid ${tint}55`,
            }}
          >
            <span className="font-semibold">
              {a.severity === "over" ? "⚠️" : "🔔"} {a.category}
            </span>
            <span className="opacity-90">
              {Math.round(a.pct_used)}% · {fmtMoney(a.actual, sym)}/
              {fmtMoney(a.budget, sym)}
            </span>
            <button
              onClick={() =>
                setDismissed((d) => new Set(d).add(a.category))
              }
              className="px-1.5 leading-none opacity-70 hover:opacity-100"
              title="Dismiss"
            >
              ✕
            </button>
          </div>
        );
      })}
    </div>
  );
}
