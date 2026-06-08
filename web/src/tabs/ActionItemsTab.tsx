import { useQuery } from "@tanstack/react-query";
import { fetchCardAccounts, type CardAccount } from "../lib/api";
import { fmtMoney } from "../lib/format";
import { AlertTriangle, Clock, CheckCircle2, CreditCard } from "lucide-react";

const BANK_NAMES: Record<string, string> = {
  amex:        "American Express",
  discover:    "Discover",
  capital_one: "Capital One",
  bofa_cc:     "Bank of America CC",
  chase:        "Chase",
  citi:         "Citi",
  zolve:        "Zolve",
  apple_card:   "Apple Card",
  bofa:         "Bank of America",
  hdfc:         "HDFC Bank",
  icici:        "ICICI Bank",
  sbi:          "SBI Card",
};

function daysUntil(dueDateStr: string): number {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const due = new Date(dueDateStr + "T00:00:00");
  return Math.round((due.getTime() - today.getTime()) / 86_400_000);
}

function fmtDate(dateStr: string): string {
  const d = new Date(dateStr + "T00:00:00");
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

type UrgencyLevel = "overdue" | "urgent" | "soon" | "ok" | "paid";

function urgency(card: CardAccount): UrgencyLevel {
  const nothingOwed =
    (card.statement_balance ?? 0) === 0 && (card.min_payment ?? 0) === 0;
  if (nothingOwed) return "paid";
  if (!card.payment_due_date) return "ok";
  const days = daysUntil(card.payment_due_date);
  if (days < 0) return "overdue";
  if (days <= 5) return "urgent";
  if (days <= 14) return "soon";
  return "ok";
}

const URGENCY_STYLES: Record<UrgencyLevel, { pill: string; border: string; label: (d: number) => string }> = {
  overdue: {
    pill:   "bg-red-500/15 text-red-400 border border-red-500/30",
    border: "border-red-500/30",
    label:  (d) => `Overdue by ${Math.abs(d)}d`,
  },
  urgent: {
    pill:   "bg-red-500/15 text-red-400 border border-red-500/30",
    border: "border-red-500/30",
    label:  (d) => d === 0 ? "Due TODAY" : `Due in ${d}d`,
  },
  soon: {
    pill:   "bg-amber-500/15 text-amber-400 border border-amber-500/30",
    border: "border-amber-500/20",
    label:  (d) => `Due in ${d}d`,
  },
  ok: {
    pill:   "bg-emerald-500/15 text-emerald-400 border border-emerald-500/30",
    border: "border-border",
    label:  () => "",
  },
  paid: {
    pill:   "bg-emerald-500/15 text-emerald-400 border border-emerald-500/30",
    border: "border-border",
    label:  () => "Paid ✓",
  },
};

function UtilBar({ balance, limit }: { balance: number; limit: number }) {
  const pct = Math.min((balance / limit) * 100, 100);
  const color = pct < 30 ? "bg-emerald-500" : pct < 70 ? "bg-amber-500" : "bg-red-500";
  return (
    <div className="mt-3 mb-1">
      <div className="h-1.5 rounded-full bg-border overflow-hidden">
        <div className={`h-full rounded-full ${color} transition-all`} style={{ width: `${pct.toFixed(1)}%` }} />
      </div>
      <div className="flex justify-between text-xs text-muted mt-1">
        <span>Utilization: <span className="font-semibold text-text">{pct.toFixed(0)}%</span></span>
        <span>Limit: <span className="font-semibold text-text">{fmtMoney(limit)}</span></span>
      </div>
    </div>
  );
}

function CardRow({ card }: { card: CardAccount }) {
  const name = BANK_NAMES[card.bank] ?? card.bank.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  const level = urgency(card);
  const styles = URGENCY_STYLES[level];
  const days = card.payment_due_date ? daysUntil(card.payment_due_date) : 0;
  const pillLabel =
    level === "paid"
      ? "Paid ✓"
      : level === "ok" && card.payment_due_date
      ? fmtDate(card.payment_due_date)
      : styles.label(days);

  const bal = card.statement_balance;
  const min = card.min_payment;
  const avail = card.available_credit;

  return (
    <div className={`panel border ${styles.border} space-y-3`}>
      {/* Header */}
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-9 h-9 rounded-xl bg-accent/10 flex items-center justify-center shrink-0">
            <CreditCard className="w-4 h-4 text-accent" />
          </div>
          <div className="min-w-0">
            <p className="font-semibold text-sm text-text truncate">{name}</p>
            {card.statement_month && (
              <p className="text-xs text-muted mt-0.5">{card.statement_month} statement</p>
            )}
          </div>
        </div>
        <span className={`shrink-0 text-xs font-bold px-3 py-1.5 rounded-full ${styles.pill}`}>
          {pillLabel}
        </span>
      </div>

      {/* Utilization bar */}
      {bal != null && card.credit_limit && card.credit_limit > 0 && (
        <UtilBar balance={bal} limit={card.credit_limit} />
      )}

      {/* Payment amounts */}
      <div className="grid grid-cols-3 divide-x divide-border border-t border-border pt-3">
        <div className="text-center px-2">
          <p className="text-[10px] uppercase tracking-wider text-muted mb-1">Minimum Due</p>
          <p className="font-bold text-base text-amber-400">
            {min != null ? fmtMoney(min) : "—"}
          </p>
        </div>
        <div className="text-center px-2">
          <p className="text-[10px] uppercase tracking-wider text-muted mb-1">Full Balance</p>
          <p className="font-bold text-base text-text">
            {bal != null ? fmtMoney(bal) : "—"}
          </p>
        </div>
        <div className="text-center px-2">
          <p className="text-[10px] uppercase tracking-wider text-muted mb-1">Available</p>
          <p className="font-bold text-base text-emerald-400">
            {avail != null ? fmtMoney(avail) : "—"}
          </p>
        </div>
      </div>

      {/* Save-interest hint */}
      {bal != null && min != null && bal > 0 && min < bal && (
        <p className="text-xs text-emerald-400 text-center pt-1 border-t border-border">
          Pay {fmtMoney(bal)} in full to avoid interest charges
        </p>
      )}

      {/* Due date detail */}
      {card.payment_due_date && level !== "paid" && (
        <p className="text-xs text-muted text-center">
          Due: <span className="font-medium text-text">{fmtDate(card.payment_due_date)}</span>
        </p>
      )}
    </div>
  );
}

function PaymentSchedule({ cards }: { cards: CardAccount[] }) {
  const withDates = cards
    .filter(
      (c) =>
        c.payment_due_date &&
        ((c.statement_balance ?? 0) > 0 || (c.min_payment ?? 0) > 0),
    )
    .sort((a, b) => (a.payment_due_date! > b.payment_due_date! ? 1 : -1));

  if (withDates.length < 2) return null;

  return (
    <section className="space-y-2">
      <h2 className="text-sm font-semibold text-muted uppercase tracking-wider">Payment Schedule</h2>
      <div className="panel divide-y divide-border p-0 overflow-hidden">
        {withDates.map((c) => {
          const name = BANK_NAMES[c.bank] ?? c.bank.replace(/_/g, " ");
          const days = daysUntil(c.payment_due_date!);
          const level = urgency(c);
          const dotColor =
            level === "overdue" || level === "urgent"
              ? "bg-red-500"
              : level === "soon"
              ? "bg-amber-500"
              : "bg-emerald-500";
          return (
            <div key={c.bank} className="flex items-center gap-3 px-4 py-3 text-sm">
              <span className={`w-2 h-2 rounded-full shrink-0 ${dotColor}`} />
              <span className="flex-1 font-medium text-text">{name}</span>
              <span className="text-muted">{fmtDate(c.payment_due_date!)}</span>
              <span className="text-muted w-16 text-right">
                {days < 0 ? (
                  <span className="text-red-400 font-semibold">Overdue</span>
                ) : days === 0 ? (
                  <span className="text-red-400 font-semibold">Today</span>
                ) : (
                  `${days}d left`
                )}
              </span>
              <span className="text-muted w-20 text-right">{c.min_payment != null ? fmtMoney(c.min_payment) : "—"}</span>
              <span className="font-semibold text-text w-20 text-right">{c.statement_balance != null ? fmtMoney(c.statement_balance) : "—"}</span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

export default function ActionItemsTab() {
  const q = useQuery<CardAccount[]>({
    queryKey: ["card-accounts"],
    queryFn: fetchCardAccounts,
  });

  if (q.isLoading) {
    return (
      <div className="flex items-center justify-center py-20 text-muted text-sm">
        Loading payment data…
      </div>
    );
  }

  if (q.isError) {
    return (
      <div className="flex items-center gap-2 py-20 justify-center text-red-400 text-sm">
        <AlertTriangle className="w-4 h-4" /> Failed to load payment data.
      </div>
    );
  }

  const cards = (q.data ?? []).filter(
    (c) => c.statement_balance != null || c.payment_due_date != null,
  );

  if (cards.length === 0) {
    return (
      <div className="panel text-center py-14 space-y-2">
        <CreditCard className="w-8 h-8 text-muted mx-auto" />
        <p className="font-semibold text-text">No credit card data yet</p>
        <p className="text-sm text-muted max-w-xs mx-auto">
          Upload a credit card statement (Amex, Chase, Discover, Capital One…) to see
          due dates and payment reminders here.
        </p>
      </div>
    );
  }

  const totalMin = cards.reduce((s, c) => s + (c.min_payment ?? 0), 0);
  const totalBal = cards.reduce((s, c) => s + (c.statement_balance ?? 0), 0);

  const unpaid = cards.filter(
    (c) => c.payment_due_date && ((c.statement_balance ?? 0) > 0 || (c.min_payment ?? 0) > 0),
  );
  const nextDue = unpaid.length
    ? unpaid.reduce((a, b) => (a.payment_due_date! < b.payment_due_date! ? a : b))
    : null;
  const nextDaysLeft = nextDue ? daysUntil(nextDue.payment_due_date!) : null;

  // Sort: overdue first, then by days asc, then paid last
  const sorted = [...cards].sort((a, b) => {
    const la = urgency(a);
    const lb = urgency(b);
    const order: UrgencyLevel[] = ["overdue", "urgent", "soon", "ok", "paid"];
    const diff = order.indexOf(la) - order.indexOf(lb);
    if (diff !== 0) return diff;
    if (a.payment_due_date && b.payment_due_date)
      return a.payment_due_date < b.payment_due_date ? -1 : 1;
    return 0;
  });

  const overdueCount = sorted.filter((c) => urgency(c) === "overdue").length;
  const urgentCount  = sorted.filter((c) => urgency(c) === "urgent").length;
  const paidCount    = sorted.filter((c) => urgency(c) === "paid").length;

  return (
    <div className="space-y-6">
      {/* Summary strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="panel text-center">
          <p className="text-xs text-muted uppercase tracking-wider mb-1">Cards</p>
          <p className="text-2xl font-bold text-text">{cards.length}</p>
        </div>
        <div className="panel text-center">
          <p className="text-xs text-muted uppercase tracking-wider mb-1">Next Due</p>
          <p className={`text-2xl font-bold ${
            nextDaysLeft != null && nextDaysLeft <= 5
              ? "text-red-400"
              : nextDaysLeft != null && nextDaysLeft <= 14
              ? "text-amber-400"
              : "text-emerald-400"
          }`}>
            {nextDue
              ? nextDaysLeft === 0
                ? "Today"
                : nextDaysLeft! < 0
                ? `${Math.abs(nextDaysLeft!)}d ago`
                : `${nextDaysLeft}d`
              : "All paid ✓"}
          </p>
          {nextDue?.payment_due_date && (
            <p className="text-xs text-muted mt-0.5">{fmtDate(nextDue.payment_due_date)}</p>
          )}
        </div>
        <div className="panel text-center">
          <p className="text-xs text-muted uppercase tracking-wider mb-1">Min Total</p>
          <p className="text-2xl font-bold text-amber-400">{fmtMoney(totalMin)}</p>
        </div>
        <div className="panel text-center">
          <p className="text-xs text-muted uppercase tracking-wider mb-1">Full Pay Total</p>
          <p className="text-2xl font-bold text-text">{fmtMoney(totalBal)}</p>
        </div>
      </div>

      {/* Alert banners */}
      {overdueCount > 0 && (
        <div className="flex items-center gap-2 px-4 py-3 rounded-xl bg-red-500/10 border border-red-500/25 text-red-400 text-sm font-medium">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          {overdueCount} card{overdueCount > 1 ? "s are" : " is"} overdue — pay immediately to avoid late fees.
        </div>
      )}
      {urgentCount > 0 && overdueCount === 0 && (
        <div className="flex items-center gap-2 px-4 py-3 rounded-xl bg-amber-500/10 border border-amber-500/25 text-amber-400 text-sm font-medium">
          <Clock className="w-4 h-4 shrink-0" />
          {urgentCount} payment{urgentCount > 1 ? "s" : ""} due within 5 days.
        </div>
      )}
      {paidCount === cards.length && (
        <div className="flex items-center gap-2 px-4 py-3 rounded-xl bg-emerald-500/10 border border-emerald-500/25 text-emerald-400 text-sm font-medium">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          All cards paid — great work!
        </div>
      )}

      {/* Per-card panels */}
      <section className="space-y-3">
        {sorted.map((c) => (
          <CardRow key={c.bank} card={c} />
        ))}
      </section>

      {/* Payment calendar */}
      <PaymentSchedule cards={cards} />
    </div>
  );
}
