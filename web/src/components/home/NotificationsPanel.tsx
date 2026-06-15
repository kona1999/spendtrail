import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationsRead,
  Notification,
} from "../../lib/api";

const TYPE_META: Record<
  Notification["type"],
  { icon: string; label: string; color: string }
> = {
  budget_breach:     { icon: "💸", label: "Budget Alert",        color: "#e74c3c" },
  large_transaction: { icon: "🔔", label: "Large Transaction",   color: "#7c6aff" },
  low_balance:       { icon: "⚠️", label: "Low Balance",          color: "#f39c12" },
  bill_due:          { icon: "📅", label: "Bill Due",             color: "#3498db" },
};

function NotificationRow({
  n,
  onRead,
}: {
  n: Notification;
  onRead: (id: string) => void;
}) {
  const meta = TYPE_META[n.type] ?? { icon: "🔔", label: n.type, color: "#888" };
  const unread = !n.read_at;
  const date = new Date(n.created_at).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });

  let summary = "";
  const p = n.payload as Record<string, unknown>;
  if (n.type === "budget_breach")     summary = `${p.category} at ${(p.pct_used as number)?.toFixed(0)}% of budget`;
  if (n.type === "large_transaction") summary = `$${(p.amount as number)?.toLocaleString()} at ${p.merchant}`;
  if (n.type === "low_balance")       summary = `${p.name}: $${(p.balance as number)?.toLocaleString()}`;
  if (n.type === "bill_due")          summary = `${p.name} — $${(p.amount as number)?.toLocaleString()} due ${p.due_date}`;

  return (
    <div
      className={`flex items-start gap-3 px-4 py-3 border-b border-border last:border-0 transition-colors ${
        unread ? "bg-accent/5" : ""
      }`}
    >
      <span className="text-xl leading-none mt-0.5">{meta.icon}</span>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <span
            className="text-xs font-semibold"
            style={{ color: meta.color }}
          >
            {meta.label}
          </span>
          {unread && (
            <span className="w-2 h-2 rounded-full bg-accent inline-block" />
          )}
          <span className="text-xs text-muted ml-auto shrink-0">{date}</span>
        </div>
        <p className="text-sm text-text truncate">{summary}</p>
      </div>
      {unread && (
        <button
          onClick={() => onRead(n.id)}
          className="btn-ghost text-xs text-muted shrink-0"
          title="Mark read"
        >
          ✓
        </button>
      )}
    </div>
  );
}

export default function NotificationsPanel() {
  const qc = useQueryClient();
  const [showAll, setShowAll] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ["notifications", showAll],
    queryFn: () => fetchNotifications(!showAll),
    refetchInterval: 60_000,
  });

  const readOne = useMutation({
    mutationFn: (id: string) => markNotificationsRead([id]),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });

  const readAll = useMutation({
    mutationFn: markAllNotificationsRead,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });

  const unread = data?.unread ?? 0;
  const items = data?.items ?? [];

  return (
    <section className="panel">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <h3 className="font-semibold">🔔 Notifications</h3>
          {unread > 0 && (
            <span className="bg-accent text-white text-xs font-bold px-2 py-0.5 rounded-full">
              {unread}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowAll((v) => !v)}
            className="btn-ghost text-xs"
          >
            {showAll ? "Unread only" : "Show all"}
          </button>
          {unread > 0 && (
            <button
              onClick={() => readAll.mutate()}
              disabled={readAll.isPending}
              className="btn-ghost text-xs text-muted"
            >
              Mark all read
            </button>
          )}
        </div>
      </div>

      {isLoading ? (
        <p className="text-muted text-sm">Loading…</p>
      ) : items.length === 0 ? (
        <p className="text-muted text-sm py-4 text-center">
          {showAll ? "No notifications yet." : "No unread notifications — you're all caught up!"}
        </p>
      ) : (
        <div className="rounded-lg border border-border overflow-hidden">
          {items.map((n) => (
            <NotificationRow key={n.id} n={n} onRead={(id) => readOne.mutate(id)} />
          ))}
        </div>
      )}
    </section>
  );
}
