import { useMemo, useState } from "react";
import type { User } from "@supabase/supabase-js";
import {
  Upload,
  Receipt,
  Bot,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  TrendingUp,
  TrendingDown,
  AlertTriangle,
  ArrowUpRight,
  ArrowDownRight,
  Target,
  Wallet,
} from "lucide-react";
import { useGold } from "../hooks/useGold";
import { fmtMoney, getCurrencySymbol } from "../lib/format";

type Row = Record<string, unknown>;

function greetingName(user: User | null): string {
  const meta = (user?.user_metadata ?? {}) as Record<string, unknown>;
  const full = String(meta.full_name || meta.name || "").trim();
  if (full) return full.split(/\s+/)[0];
  const local = (user?.email ?? "").split("@")[0];
  const part = local.split(/[._\-+0-9]/).filter(Boolean)[0] || local;
  return part ? part.charAt(0).toUpperCase() + part.slice(1) : "there";
}

function monthLabel(ym: string): string {
  const [y, m] = ym.split("-").map(Number);
  if (!y || !m) return ym;
  const name = new Date(y, m - 1, 1).toLocaleString("en-US", { month: "long" });
  return `${name} ${y}`;
}

function TrendBadge({
  curr,
  prev,
  goodWhenUp,
}: {
  curr: number;
  prev?: number;
  goodWhenUp: boolean;
}) {
  if (prev === undefined || prev === 0) return null;
  const change = ((curr - prev) / Math.abs(prev)) * 100;
  if (!isFinite(change)) return null;
  const up = change >= 0;
  const good = up === goodWhenUp;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span
      className={`inline-flex items-center gap-0.5 text-xs font-medium ${
        good ? "text-success" : "text-danger"
      }`}
    >
      <Icon className="w-3 h-3" aria-hidden />
      {Math.abs(change).toFixed(0)}%
    </span>
  );
}

const QUICK_ACTIONS = [
  { key: "upload", Icon: Upload, label: "Upload Statement", desc: "Import a bank statement PDF" },
  { key: "tx",     Icon: Receipt, label: "Transactions",    desc: "Browse all transactions"      },
  { key: "ai",     Icon: Bot,     label: "Ask AI",          desc: "Chat about your spending"     },
];

export default function MobileHome({
  user,
  onNavigate,
}: {
  user: User | null;
  onNavigate: (section: string) => void;
}) {
  const sym = getCurrencySymbol();
  const totals = useGold("monthly_totals");
  const income = useGold("income_summary");
  const [selMonth, setSelMonth] = useState<string | null>(null);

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
  const activeMonth =
    selMonth && months.includes(selMonth) ? selMonth : months[months.length - 1];
  const idx = activeMonth ? months.indexOf(activeMonth) : -1;
  const curr = activeMonth ? map.get(activeMonth) : undefined;
  const prev = idx > 0 ? map.get(months[idx - 1]) : undefined;
  const net = curr ? curr.income - curr.expense : 0;
  const prevNet = prev ? prev.income - prev.expense : undefined;
  const deficit = net < 0;
  const savingsRate = curr && curr.income > 0 ? (net / curr.income) * 100 : null;

  return (
    <div className="space-y-4 pb-4">
      <div>
        <div className="text-[10px] font-semibold uppercase tracking-widest text-muted">Dashboard</div>
        <h1 className="mt-1 text-2xl font-bold">Hi, {name}</h1>
      </div>

      {loading ? (
        <div className="panel text-muted text-sm">Loading…</div>
      ) : !activeMonth ? (
        <button
          onClick={() => onNavigate("upload")}
          className="panel w-full text-left flex items-center gap-3 transition-all active:scale-[0.99] hover:border-accent"
        >
          <Upload className="w-5 h-5 text-accent shrink-0" aria-hidden />
          <span className="text-sm">No data yet — tap to upload your first statement.</span>
          <ArrowRight className="w-4 h-4 ml-auto text-muted shrink-0" aria-hidden />
        </button>
      ) : (
        <>
          {/* Month stepper */}
          <div className="flex items-center justify-between px-1">
            <button
              onClick={() => idx > 0 && setSelMonth(months[idx - 1])}
              disabled={idx <= 0}
              aria-label="Previous month"
              className="p-2 rounded-lg disabled:opacity-30"
            >
              <ChevronLeft className="w-5 h-5" aria-hidden />
            </button>
            <span className="text-sm font-semibold">{monthLabel(activeMonth)}</span>
            <button
              onClick={() => idx < months.length - 1 && setSelMonth(months[idx + 1])}
              disabled={idx >= months.length - 1}
              aria-label="Next month"
              className="p-2 rounded-lg disabled:opacity-30"
            >
              <ChevronRight className="w-5 h-5" aria-hidden />
            </button>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="panel col-span-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-semibold uppercase tracking-widest text-muted">Net</span>
                {deficit ? <AlertTriangle className="w-4 h-4 text-danger" aria-hidden /> : <Wallet className="w-4 h-4 text-success" aria-hidden />}
              </div>
              <div className={`mt-2 text-3xl font-black tnum ${deficit ? "text-danger" : "text-success"}`}>
                {deficit ? "-" : "+"}{fmtMoney(Math.abs(net), sym)}
              </div>
              <div className="mt-1 flex items-center gap-2 text-sm text-muted">
                <span>{deficit ? "Deficit" : "Surplus"}</span>
                <TrendBadge curr={net} prev={prevNet} goodWhenUp />
              </div>
            </div>
            <div className="panel">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-semibold uppercase tracking-widest text-muted">Income</span>
                <TrendingUp className="w-4 h-4 text-success" aria-hidden />
              </div>
              <div className="mt-2 text-xl font-bold tnum">{fmtMoney(curr!.income, sym)}</div>
              <div className="mt-1"><TrendBadge curr={curr!.income} prev={prev?.income} goodWhenUp /></div>
            </div>
            <div className="panel">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-semibold uppercase tracking-widest text-muted">Expenses</span>
                <TrendingDown className="w-4 h-4 text-muted" aria-hidden />
              </div>
              <div className="mt-2 text-xl font-bold tnum">{fmtMoney(curr!.expense, sym)}</div>
              <div className="mt-1"><TrendBadge curr={curr!.expense} prev={prev?.expense} goodWhenUp={false} /></div>
            </div>
            <div className="panel col-span-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-semibold uppercase tracking-widest text-muted">Saved</span>
                <Target className="w-4 h-4 text-accent" aria-hidden />
              </div>
              <div className={`mt-2 text-xl font-bold tnum ${Number(savingsRate ?? 0) >= 0 ? "text-success" : "text-danger"}`}>
                {savingsRate === null ? "No income recorded" : `${savingsRate.toFixed(1)}% of income`}
              </div>
              <div className="mt-1 text-xs text-muted">{monthLabel(activeMonth)}</div>
            </div>
          </div>
        </>
      )}

      {/* Quick actions */}
      <div className="space-y-2">
        <h2 className="text-xs font-semibold text-muted uppercase tracking-wide px-1">
          Quick actions
        </h2>
        {QUICK_ACTIONS.map(({ key, Icon, label, desc }) => (
          <button
            key={key}
            onClick={() => onNavigate(key)}
            className="panel w-full text-left flex items-center gap-3 active:scale-[0.99] transition-all hover:border-accent"
          >
            <div className="w-9 h-9 rounded-lg bg-accent/10 flex items-center justify-center shrink-0">
              <Icon className="w-4 h-4 text-accent" aria-hidden />
            </div>
            <div className="min-w-0">
              <div className="font-medium text-sm">{label}</div>
              <div className="text-xs text-muted">{desc}</div>
            </div>
            <ArrowRight className="w-4 h-4 ml-auto text-muted shrink-0" aria-hidden />
          </button>
        ))}
      </div>
    </div>
  );
}
