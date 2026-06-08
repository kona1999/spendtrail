import { useMemo, useState } from "react";
import type { User } from "@supabase/supabase-js";
import {
  Upload,
  PencilLine,
  BarChart3,
  Target,
  Receipt,
  Landmark,
  ArrowRightLeft,
  Waves,
  Scale,
  Repeat,
  HeartPulse,
  Trophy,
  Bot,
  ShieldCheck,
  ChevronLeft,
  ChevronRight,
  ArrowUpRight,
  ArrowDownRight,
  ArrowRight,
  AlertTriangle,
  TrendingUp,
  TrendingDown,
  Wallet,
  BellRing,
  type LucideIcon,
} from "lucide-react";
import { useGold } from "../../hooks/useGold";
import { fmtMoney, getCurrencySymbol } from "../../lib/format";

type Row = Record<string, any>;
type Panel = { key: string; Icon: LucideIcon; title: string; desc: string };

// Core feature panels. `key` matches the section keys Dashboard switches on.
const CORE_PANELS: Panel[] = [
  { key: "upload", Icon: Upload, title: "Upload Statement", desc: "Import a bank statement PDF" },
  { key: "manual", Icon: PencilLine, title: "Manual Entry", desc: "Add an income or expense by hand" },
  { key: "overview", Icon: BarChart3, title: "Overview", desc: "Spending charts & top merchants" },
  { key: "budget", Icon: Target, title: "Budget", desc: "Budget vs actual by category" },
  { key: "tx", Icon: Receipt, title: "Transactions", desc: "Browse & search every transaction" },
  { key: "ai", Icon: Bot, title: "Ask AI", desc: "Chat with Claude about your spending" },
];

// Reports & insights — the remaining sections.
const MORE_PANELS: Panel[] = [
  { key: "actions", Icon: BellRing, title: "Action Items", desc: "Credit card due dates & payments" },
  { key: "money", Icon: Landmark, title: "Accounts & Net Worth", desc: "Balances, debts, alerts & exports" },
  { key: "income", Icon: ArrowRightLeft, title: "Income vs Expenses", desc: "Earnings against spending over time" },
  { key: "cashflow", Icon: Waves, title: "Cash Flow", desc: "Where your money flows each month" },
  { key: "503020", Icon: Scale, title: "50/30/20", desc: "Needs, wants & savings split" },
  { key: "subs", Icon: Repeat, title: "Subscriptions", desc: "Recurring bills & subscriptions" },
  { key: "health", Icon: HeartPulse, title: "Financial Health", desc: "Your overall health score" },
  { key: "goals", Icon: Trophy, title: "Goals", desc: "Savings & spending goals" },
  { key: "privacy", Icon: ShieldCheck, title: "Privacy & Data", desc: "Privacy policy & delete your account" },
];

/** First name from OAuth metadata, falling back to the email local part. */
function greetingName(user: User | null): string {
  const meta = (user?.user_metadata ?? {}) as Record<string, any>;
  const full = String(meta.full_name || meta.name || "").trim();
  if (full) return full.split(/\s+/)[0];
  const local = (user?.email ?? "").split("@")[0];
  const part = local.split(/[._\-+0-9]/).filter(Boolean)[0] || local;
  return part ? part.charAt(0).toUpperCase() + part.slice(1) : "there";
}

/** "2026-05" → "May 2026" */
function monthLabel(ym: string): string {
  const [y, m] = ym.split("-").map(Number);
  if (!y || !m) return ym;
  const name = new Date(y, m - 1, 1).toLocaleString("en-US", { month: "long" });
  return `${name} ${y}`;
}

function PanelGrid({ panels, onNavigate }: { panels: Panel[]; onNavigate: (key: string) => void }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
      {panels.map((p) => (
        <button
          key={p.key}
          onClick={() => onNavigate(p.key)}
          aria-label={p.title}
          className="panel text-left transition-all duration-150 outline-none hover:-translate-y-0.5 hover:border-accent hover:shadow-lg hover:shadow-accent/10 focus-visible:ring-2 focus-visible:ring-accent group"
        >
          <p.Icon className="w-6 h-6 text-accent" strokeWidth={2} aria-hidden />
          <div className="font-semibold mt-3 group-hover:text-accent transition-colors">
            {p.title}
          </div>
          <div className="text-xs text-muted mt-1">{p.desc}</div>
        </button>
      ))}
    </div>
  );
}

/** % change vs the previous month, colored by whether the move is good. */
function TrendBadge({ curr, prev, goodWhenUp }: { curr: number; prev?: number; goodWhenUp: boolean }) {
  if (prev === undefined || prev === 0) return null;
  const change = ((curr - prev) / Math.abs(prev)) * 100;
  if (!isFinite(change)) return null;
  const up = change >= 0;
  const good = up === goodWhenUp;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span
      className={`inline-flex items-center gap-0.5 text-xs font-medium ${good ? "text-success" : "text-danger"}`}
      title="vs. previous month"
    >
      <Icon className="w-3.5 h-3.5" aria-hidden />
      {Math.abs(change).toFixed(0)}%
    </span>
  );
}

export default function HomeLauncher({
  user,
  onNavigate,
}: {
  user: User | null;
  onNavigate: (key: string) => void;
}) {
  const sym = getCurrencySymbol();
  const totals = useGold("monthly_totals");
  const income = useGold("income_summary");
  const [selMonth, setSelMonth] = useState<string | null>(null);

  // Per-month income/expense across all available months.
  const { map, months } = useMemo(() => {
    const totalRows = (totals.data?.rows ?? []) as Row[];
    const incomeRows = (income.data?.rows ?? []) as Row[];
    const map = new Map<string, { income: number; expense: number }>();
    const ensure = (ym: string) => {
      let v = map.get(ym);
      if (!v) map.set(ym, (v = { income: 0, expense: 0 }));
      return v;
    };
    for (const r of totalRows) {
      const ym = String(r.year_month ?? "");
      if (ym) ensure(ym).expense += Number(r.debit ?? 0);
    }
    for (const r of incomeRows) {
      const ym = String(r.year_month ?? "");
      if (ym) ensure(ym).income += Number(r.total_income ?? 0);
    }
    return { map, months: [...map.keys()].sort() };
  }, [totals.data, income.data]);

  const name = greetingName(user);
  const loading = totals.isLoading || income.isLoading;
  const failed = totals.isError || income.isError;

  // Default to the latest month; stepper overrides via selMonth.
  const activeMonth = selMonth && months.includes(selMonth) ? selMonth : months[months.length - 1];
  const idx = activeMonth ? months.indexOf(activeMonth) : -1;
  const curr = activeMonth ? map.get(activeMonth) : undefined;
  const prev = idx > 0 ? map.get(months[idx - 1]) : undefined;
  const net = curr ? curr.income - curr.expense : 0;
  const prevNet = prev ? prev.income - prev.expense : undefined;
  const deficit = net < 0;

  return (
    <div className="space-y-8 max-w-5xl mx-auto">
      {/* Greeting */}
      <div>
        <h1 className="text-3xl font-bold">Welcome back, {name} 👋</h1>
        <p className="text-muted mt-1">Here's where your money stands.</p>
      </div>

      {/* Current month summary */}
      <section className="space-y-3">
        {loading ? (
          <div className="text-muted text-sm">Loading summary…</div>
        ) : failed ? (
          <div className="text-muted text-sm">Summary unavailable right now.</div>
        ) : !activeMonth ? (
          <button
            onClick={() => onNavigate("upload")}
            className="panel w-full text-left flex items-center gap-3 transition-all hover:-translate-y-0.5 hover:border-accent hover:shadow-lg hover:shadow-accent/10"
          >
            <Upload className="w-5 h-5 text-accent" aria-hidden />
            <span className="text-sm">No transactions yet — upload a statement to get started.</span>
            <ArrowRight className="w-4 h-4 ml-auto text-muted" aria-hidden />
          </button>
        ) : (
          <>
            {/* Month stepper */}
            <div className="flex items-center gap-2">
              <button
                onClick={() => setSelMonth(months[idx - 1])}
                disabled={idx <= 0}
                aria-label="Previous month"
                className="btn-ghost p-1.5 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <ChevronLeft className="w-4 h-4" aria-hidden />
              </button>
              <span className="text-sm font-medium tabular-nums min-w-[7.5rem] text-center">
                {monthLabel(activeMonth)}
              </span>
              <button
                onClick={() => setSelMonth(months[idx + 1])}
                disabled={idx >= months.length - 1}
                aria-label="Next month"
                className="btn-ghost p-1.5 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <ChevronRight className="w-4 h-4" aria-hidden />
              </button>
            </div>

            {/* Hero: Net balance */}
            <div className="panel">
              <div className="flex items-center justify-between">
                <span className="text-sm text-muted">Net balance</span>
                {deficit && <AlertTriangle className="w-5 h-5 text-danger" aria-hidden />}
              </div>
              <div
                className="text-4xl sm:text-5xl font-bold tnum mt-2"
                style={{ color: deficit ? "rgb(var(--color-danger))" : "#e6a817" }}
              >
                {deficit ? "−" : ""}
                {fmtMoney(Math.abs(net), sym)}
              </div>
              <div className="text-sm text-muted mt-2 flex items-center gap-2">
                {deficit ? "Deficit this month" : "Surplus this month"}
                <TrendBadge curr={net} prev={prevNet} goodWhenUp />
              </div>
            </div>

            {/* Income + Expenses */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="panel">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-muted">Income</span>
                  <TrendingUp className="w-4 h-4 text-success" aria-hidden />
                </div>
                <div className="text-2xl font-bold tnum mt-1" style={{ color: "#e6a817" }}>
                  {fmtMoney(curr!.income, sym)}
                </div>
                <div className="mt-1 h-4">
                  <TrendBadge curr={curr!.income} prev={prev?.income} goodWhenUp />
                </div>
              </div>
              <div className="panel">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-muted">Expenses</span>
                  <TrendingDown className="w-4 h-4 text-muted" aria-hidden />
                </div>
                <div className="text-2xl font-bold tnum mt-1">{fmtMoney(curr!.expense, sym)}</div>
                <div className="mt-1 h-4">
                  <TrendBadge curr={curr!.expense} prev={prev?.expense} goodWhenUp={false} />
                </div>
              </div>
            </div>

            {/* Zero-income nudge */}
            {curr!.income === 0 && (
              <button
                onClick={() => onNavigate("manual")}
                className="panel w-full text-left flex items-center gap-3 transition-all hover:-translate-y-0.5 hover:border-accent hover:shadow-lg hover:shadow-accent/10"
              >
                <Wallet className="w-5 h-5 text-accent shrink-0" aria-hidden />
                <span className="text-sm">
                  No income recorded for {monthLabel(activeMonth)}. Add your salary or other income.
                </span>
                <ArrowRight className="w-4 h-4 ml-auto text-muted shrink-0" aria-hidden />
              </button>
            )}
          </>
        )}
      </section>

      {/* Panel buttons */}
      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-muted uppercase tracking-wide">
          What would you like to do?
        </h2>
        <PanelGrid panels={CORE_PANELS} onNavigate={onNavigate} />
      </section>

      {/* Reports & insights */}
      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-muted uppercase tracking-wide">
          Reports &amp; insights
        </h2>
        <PanelGrid panels={MORE_PANELS} onNavigate={onNavigate} />
      </section>
    </div>
  );
}
