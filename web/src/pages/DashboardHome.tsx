import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import type { User } from "@supabase/supabase-js";
import {
  ChevronLeft, ChevronRight, Upload, Receipt, Bot, Trophy,
  TrendingUp, TrendingDown, ArrowUpRight, ArrowDownRight,
  AlertTriangle, Wallet, ArrowRight,
} from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { useGold } from "../hooks/useGold";
import { fetchHealthScore } from "../lib/api";
import { fmtMoney, getCurrencySymbol } from "../lib/format";
import { CATEGORY_PALETTE } from "../lib/palette";

type Row = Record<string, unknown>;

// ── helpers ──────────────────────────────────────────────────────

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
  return new Date(y, m - 1, 1).toLocaleString("en-US", { month: "long", year: "numeric" });
}

function todayLabel(): string {
  return new Date().toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
}

function TrendBadge({ curr, prev, goodWhenUp }: { curr: number; prev?: number; goodWhenUp: boolean }) {
  if (!prev || prev === 0) return null;
  const change = ((curr - prev) / Math.abs(prev)) * 100;
  if (!isFinite(change)) return null;
  const up = change >= 0;
  const good = up === goodWhenUp;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={`inline-flex items-center gap-0.5 text-xs font-semibold ${good ? "text-success" : "text-danger"}`}>
      <Icon className="w-3 h-3" aria-hidden /> {Math.abs(change).toFixed(0)}%
    </span>
  );
}

// ── health score ring ─────────────────────────────────────────────

function HealthRing({ score, grade }: { score: number; grade: string }) {
  const R = 52;
  const circ = 2 * Math.PI * R;
  const offset = circ * (1 - score / 100);
  const color = score >= 75 ? "#2ecc71" : score >= 60 ? "#f39c12" : score >= 45 ? "#e67e22" : "#e74c3c";

  return (
    <div className="flex flex-col items-center justify-center gap-1">
      <svg width="128" height="128" viewBox="0 0 128 128" className="-rotate-90">
        <circle cx="64" cy="64" r={R} fill="none" stroke="rgba(255,255,255,0.06)" strokeWidth="10" />
        <circle
          cx="64" cy="64" r={R} fill="none"
          stroke={color} strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={offset}
          style={{
            transition: "stroke-dashoffset 1.2s cubic-bezier(.4,0,.2,1)",
          }}
        />
      </svg>
      <div className="absolute flex flex-col items-center">
        <span className="text-3xl font-black tnum" style={{ color }}>{Math.round(score)}</span>
        <span className="text-xs text-muted font-semibold">{grade}</span>
      </div>
    </div>
  );
}

// ── quick actions ──────────────────────────────────────────────────

const QUICK = [
  { to: "/dashboard/upload",       Icon: Upload,  label: "Upload",      desc: "Import statement" },
  { to: "/dashboard/transactions", Icon: Receipt, label: "Transactions",desc: "Browse all"       },
  { to: "/dashboard/ai",           Icon: Bot,     label: "Ask AI",      desc: "Chat Claude"      },
  { to: "/dashboard/goals",        Icon: Trophy,  label: "Goals",       desc: "Track savings"    },
];

// ── mini category bar ──────────────────────────────────────────────

function CategoryBar({ label, amount, max, sym, idx }: {
  label: string; amount: number; max: number; sym: string; idx: number;
}) {
  const pct = max > 0 ? (amount / max) * 100 : 0;
  const color = CATEGORY_PALETTE[idx % CATEGORY_PALETTE.length];
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className="text-muted truncate max-w-[120px]">{label}</span>
        <span className="font-semibold tnum">{fmtMoney(amount, sym)}</span>
      </div>
      <div className="h-1.5 rounded-full bg-border overflow-hidden">
        <div
          className="h-full rounded-full transition-all duration-700"
          style={{ width: `${pct}%`, background: color }}
        />
      </div>
    </div>
  );
}

// ── main component ─────────────────────────────────────────────────

export default function DashboardHome() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const sym = getCurrencySymbol();

  const totals  = useGold("monthly_totals");
  const income  = useGold("income_summary");
  const catTotals = useGold("category_totals");
  const allTx  = useGold("all_transactions");
  const health = useQuery({ queryKey: ["health_score", 3], queryFn: () => fetchHealthScore(3) });

  const [selMonth, setSelMonth] = useState<string | null>(null);

  // build month map
  const { map, months } = useMemo(() => {
    const tRows = (totals.data?.rows ?? []) as Row[];
    const iRows = (income.data?.rows ?? []) as Row[];
    const map = new Map<string, { income: number; expense: number }>();
    const ensure = (ym: string) => { let v = map.get(ym); if (!v) map.set(ym, (v = { income: 0, expense: 0 })); return v; };
    for (const r of tRows) { const ym = String(r.year_month ?? ""); if (ym) ensure(ym).expense += Number(r.debit ?? 0); }
    for (const r of iRows) { const ym = String(r.year_month ?? ""); if (ym) ensure(ym).income += Number(r.total_income ?? 0); }
    return { map, months: [...map.keys()].sort() };
  }, [totals.data, income.data]);

  const activeMonth = selMonth && months.includes(selMonth) ? selMonth : months[months.length - 1];
  const idx  = activeMonth ? months.indexOf(activeMonth) : -1;
  const curr = activeMonth ? map.get(activeMonth) : undefined;
  const prev = idx > 0 ? map.get(months[idx - 1]) : undefined;
  const net  = curr ? curr.income - curr.expense : 0;
  const deficit = net < 0;
  const savingsRate = curr && curr.income > 0 ? ((net / curr.income) * 100) : null;

  // recent transactions (last 8)
  const recentTx = useMemo(() => {
    const rows = (allTx.data?.rows ?? []) as Row[];
    return [...rows]
      .sort((a, b) => String(b.date ?? "").localeCompare(String(a.date ?? "")))
      .slice(0, 8);
  }, [allTx.data]);

  // top categories (by total spend, top 5)
  const topCats = useMemo(() => {
    const rows = (catTotals.data?.rows ?? []) as Row[];
    return [...rows]
      .map(r => ({ label: String(r.category ?? ""), amount: Number(r.total_spent ?? 0) }))
      .filter(r => r.amount > 0)
      .sort((a, b) => b.amount - a.amount)
      .slice(0, 5);
  }, [catTotals.data]);
  const catMax = topCats[0]?.amount ?? 1;

  const loading = totals.isLoading || income.isLoading;
  const noData  = !loading && months.length === 0;

  return (
    <div className="relative min-h-full">
      {/* Background gradient orb */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 overflow-hidden"
      >
        <div className="absolute -top-40 -left-40 w-[600px] h-[600px] rounded-full opacity-[0.04]"
          style={{ background: "radial-gradient(circle, #e6a817 0%, transparent 70%)" }} />
        <div className="absolute top-1/2 right-0 w-[400px] h-[400px] rounded-full opacity-[0.03]"
          style={{ background: "radial-gradient(circle, #3b82f6 0%, transparent 70%)" }} />
      </div>

      <div className="relative px-6 py-6 space-y-6 max-w-7xl mx-auto">

        {/* ── Greeting row ── */}
        <div className="animate-fade-up flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold">
              Welcome back, {greetingName(user)} 👋
            </h1>
            <p className="text-sm text-muted mt-0.5">{todayLabel()}</p>
          </div>

          {/* Month stepper */}
          {months.length > 0 && (
            <div className="flex items-center gap-2 bg-panel border border-border rounded-xl px-3 py-2">
              <button onClick={() => idx > 0 && setSelMonth(months[idx - 1])}
                disabled={idx <= 0}
                className="p-1 rounded disabled:opacity-30 hover:bg-border transition-colors"
                aria-label="Previous month">
                <ChevronLeft className="w-4 h-4" aria-hidden />
              </button>
              <span className="text-sm font-semibold w-36 text-center tabular-nums">
                {activeMonth ? monthLabel(activeMonth) : "—"}
              </span>
              <button onClick={() => idx < months.length - 1 && setSelMonth(months[idx + 1])}
                disabled={idx >= months.length - 1}
                className="p-1 rounded disabled:opacity-30 hover:bg-border transition-colors"
                aria-label="Next month">
                <ChevronRight className="w-4 h-4" aria-hidden />
              </button>
            </div>
          )}
        </div>

        {/* ── No data CTA ── */}
        {noData && (
          <button onClick={() => navigate("/dashboard/upload")}
            className="animate-fade-up panel w-full flex items-center gap-4 hover:border-accent hover:-translate-y-0.5 transition-all">
            <div className="w-12 h-12 rounded-xl bg-accent/10 flex items-center justify-center shrink-0">
              <Upload className="w-5 h-5 text-accent" aria-hidden />
            </div>
            <div className="text-left">
              <p className="font-semibold">No data yet</p>
              <p className="text-sm text-muted">Upload your first bank statement to get started.</p>
            </div>
            <ArrowRight className="w-5 h-5 ml-auto text-muted shrink-0" aria-hidden />
          </button>
        )}

        {/* ── Hero row: Net balance + Health score ── */}
        {!noData && (
          <div className="animate-fade-up delay-75 grid grid-cols-1 lg:grid-cols-3 gap-4">

            {/* Net balance — spans 2 cols */}
            <div className="lg:col-span-2 panel relative overflow-hidden">
              {/* Glow behind number */}
              <div aria-hidden className="pointer-events-none absolute -top-8 -left-8 w-48 h-48 rounded-full opacity-[0.08]"
                style={{ background: deficit ? "radial-gradient(circle,#ff6b6b,transparent)" : "radial-gradient(circle,#e6a817,transparent)" }} />

              <div className="relative">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs font-semibold uppercase tracking-widest text-muted">Net Balance</span>
                  {deficit && <AlertTriangle className="w-4 h-4 text-danger" aria-hidden />}
                </div>

                {loading ? (
                  <div className="h-16 flex items-center">
                    <div className="h-4 w-48 bg-border rounded animate-pulse" />
                  </div>
                ) : (
                  <>
                    <div className="text-6xl font-black tnum leading-none mt-2"
                      style={{ color: deficit ? "rgb(var(--color-danger))" : "#e6a817" }}>
                      {deficit ? "−" : ""}{fmtMoney(Math.abs(net), sym)}
                    </div>
                    <div className="flex items-center gap-3 mt-3 text-sm text-muted">
                      <span>{deficit ? "Deficit" : "Surplus"} this month</span>
                      <TrendBadge curr={net} prev={prev ? prev.income - prev.expense : undefined} goodWhenUp />
                      {savingsRate !== null && (
                        <span className={`font-semibold ${savingsRate >= 0 ? "text-success" : "text-danger"}`}>
                          {savingsRate >= 0 ? "+" : ""}{savingsRate.toFixed(1)}% savings rate
                        </span>
                      )}
                    </div>
                  </>
                )}

                {/* Income / Expense pills */}
                {!loading && curr && (
                  <div className="flex gap-3 mt-4">
                    <div className="glass rounded-xl px-4 py-2.5 flex items-center gap-2.5">
                      <TrendingUp className="w-4 h-4 text-success shrink-0" aria-hidden />
                      <div>
                        <p className="text-[10px] text-muted uppercase tracking-wide">Income</p>
                        <p className="text-base font-bold tnum" style={{ color: "#e6a817" }}>
                          {fmtMoney(curr.income, sym)}
                        </p>
                      </div>
                      <TrendBadge curr={curr.income} prev={prev?.income} goodWhenUp />
                    </div>
                    <div className="glass rounded-xl px-4 py-2.5 flex items-center gap-2.5">
                      <TrendingDown className="w-4 h-4 text-muted shrink-0" aria-hidden />
                      <div>
                        <p className="text-[10px] text-muted uppercase tracking-wide">Expenses</p>
                        <p className="text-base font-bold tnum">{fmtMoney(curr.expense, sym)}</p>
                      </div>
                      <TrendBadge curr={curr.expense} prev={prev?.expense} goodWhenUp={false} />
                    </div>
                  </div>
                )}

                {/* Zero-income nudge */}
                {!loading && curr && curr.income === 0 && (
                  <button onClick={() => navigate("/dashboard/manual")}
                    className="mt-3 flex items-center gap-2 text-xs text-muted hover:text-accent transition-colors">
                    <Wallet className="w-3.5 h-3.5" aria-hidden />
                    No income recorded — add salary or other income
                    <ArrowRight className="w-3 h-3" aria-hidden />
                  </button>
                )}
              </div>
            </div>

            {/* Health score */}
            <div className="panel flex flex-col items-center justify-center gap-2 min-h-[180px]">
              <span className="text-xs font-semibold uppercase tracking-widest text-muted mb-1">Financial Health</span>
              {health.isLoading ? (
                <div className="w-32 h-32 rounded-full border-8 border-border animate-pulse" />
              ) : health.data ? (
                <div className="relative flex items-center justify-center">
                  <HealthRing score={health.data.score} grade={health.data.grade} />
                </div>
              ) : (
                <div className="text-center text-sm text-muted px-4">
                  <p>Upload statements to see your health score.</p>
                </div>
              )}
              {health.data && (
                <button onClick={() => navigate("/dashboard/health")}
                  className="text-xs text-muted hover:text-accent transition-colors mt-1">
                  View details →
                </button>
              )}
            </div>
          </div>
        )}

        {/* ── Quick actions ── */}
        <div className="animate-fade-up delay-150 grid grid-cols-2 sm:grid-cols-4 gap-3">
          {QUICK.map(({ to, Icon, label, desc }) => (
            <button key={to} onClick={() => navigate(to)}
              className="panel flex flex-col gap-3 text-left hover:-translate-y-1 hover:border-accent hover:shadow-lg hover:shadow-accent/10 transition-all duration-200 group">
              <div className="w-9 h-9 rounded-lg bg-accent/10 flex items-center justify-center group-hover:bg-accent/20 transition-colors">
                <Icon className="w-4 h-4 text-accent" aria-hidden />
              </div>
              <div>
                <p className="font-semibold text-sm group-hover:text-accent transition-colors">{label}</p>
                <p className="text-xs text-muted">{desc}</p>
              </div>
            </button>
          ))}
        </div>

        {/* ── Lower grid: recent tx + top categories ── */}
        <div className="animate-fade-up delay-225 grid grid-cols-1 lg:grid-cols-5 gap-4 pb-6">

          {/* Recent transactions */}
          <div className="lg:col-span-3 panel space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">Recent Activity</h2>
              <button onClick={() => navigate("/dashboard/transactions")}
                className="text-xs text-muted hover:text-accent transition-colors">
                View all →
              </button>
            </div>

            {allTx.isLoading ? (
              <div className="space-y-3">
                {[...Array(5)].map((_, i) => (
                  <div key={i} className="flex gap-3 items-center">
                    <div className="w-8 h-8 rounded-lg bg-border animate-pulse shrink-0" />
                    <div className="flex-1 space-y-1.5">
                      <div className="h-3 bg-border rounded animate-pulse w-2/3" />
                      <div className="h-2.5 bg-border rounded animate-pulse w-1/3" />
                    </div>
                    <div className="h-3 bg-border rounded animate-pulse w-16" />
                  </div>
                ))}
              </div>
            ) : recentTx.length === 0 ? (
              <p className="text-sm text-muted py-4 text-center">No transactions yet.</p>
            ) : (
              <div className="divide-y divide-border -mx-4">
                {recentTx.map((tx, i) => {
                  const amount  = Number(tx.amount ?? 0);
                  const isCredit = String(tx.type ?? "").toLowerCase() === "credit";
                  return (
                    <div key={i} className="flex items-center gap-3 px-4 py-2.5 hover:bg-panel/50 transition-colors">
                      <div className="w-8 h-8 rounded-lg bg-accent/10 flex items-center justify-center shrink-0 text-xs font-bold text-accent uppercase">
                        {String(tx.category ?? "?")[0]}
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium truncate">{String(tx.description ?? tx.merchant ?? "—")}</p>
                        <p className="text-xs text-muted">{String(tx.category ?? "")} · {String(tx.date ?? "")}</p>
                      </div>
                      <span className={`text-sm font-semibold tnum shrink-0 ${isCredit ? "text-success" : ""}`}>
                        {isCredit ? "+" : "−"}{fmtMoney(Math.abs(amount), sym)}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Top categories */}
          <div className="lg:col-span-2 panel space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">Top Spending</h2>
              <button onClick={() => navigate("/dashboard/overview")}
                className="text-xs text-muted hover:text-accent transition-colors">
                Full breakdown →
              </button>
            </div>

            {catTotals.isLoading ? (
              <div className="space-y-4">
                {[...Array(5)].map((_, i) => (
                  <div key={i} className="space-y-1.5">
                    <div className="h-3 bg-border rounded animate-pulse w-1/2" />
                    <div className="h-1.5 bg-border rounded animate-pulse" />
                  </div>
                ))}
              </div>
            ) : topCats.length === 0 ? (
              <p className="text-sm text-muted py-4 text-center">No spending data yet.</p>
            ) : (
              <div className="space-y-3.5">
                {topCats.map((c, i) => (
                  <CategoryBar key={c.label} label={c.label} amount={c.amount} max={catMax} sym={sym} idx={i} />
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
