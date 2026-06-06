import { useMemo, useRef, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import type { User } from "@supabase/supabase-js";
import {
  ChevronLeft, ChevronRight, Upload, Receipt, Bot, Trophy,
  TrendingUp, TrendingDown, ArrowUpRight, ArrowDownRight,
  AlertTriangle, Wallet, ArrowRight, PencilLine, BarChart3,
  Target, Landmark, Waves, Scale, Repeat, HeartPulse, ShieldCheck,
  FileText, CalendarDays,
} from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { useGold } from "../hooks/useGold";
import { fetchHealthScore } from "../lib/api";
import { fmtMoney, getCurrencySymbol } from "../lib/format";
import { CATEGORY_PALETTE, colorForCategory } from "../lib/palette";

type Row = Record<string, unknown>;

// ── animated counter ──────────────────────────────────────────────

function useCountUp(target: number, duration = 700): number {
  const [display, setDisplay] = useState(0);
  const rafRef = useRef<number>(0);
  useEffect(() => {
    cancelAnimationFrame(rafRef.current);
    const start = performance.now();
    function tick(now: number) {
      const t = Math.min((now - start) / duration, 1);
      const ease = 1 - Math.pow(1 - t, 3);
      setDisplay(target * ease);
      if (t < 1) rafRef.current = requestAnimationFrame(tick);
      else setDisplay(target);
    }
    rafRef.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafRef.current);
  }, [target, duration]);
  return display;
}

// ── sparkline ────────────────────────────────────────────────────

function MiniSparkline({ nets }: { nets: number[] }) {
  if (nets.length < 2) return null;
  const min = Math.min(...nets);
  const max = Math.max(...nets);
  const range = max - min || 1;
  const W = 150, H = 48, PAD = 6;
  const pts = nets.map((v, i) => ({
    x: (i / (nets.length - 1)) * W,
    y: PAD + (H - PAD * 2) - ((v - min) / range) * (H - PAD * 2),
  }));
  const d = pts.reduce((acc, pt, i) => {
    if (i === 0) return `M${pt.x},${pt.y}`;
    const prev = pts[i - 1];
    const cx = (prev.x + pt.x) / 2;
    return `${acc} C${cx},${prev.y} ${cx},${pt.y} ${pt.x},${pt.y}`;
  }, "");
  const fillD = `${d} L${pts[pts.length - 1].x},${H} L0,${H} Z`;
  const isUp = nets[nets.length - 1] >= nets[0];
  const color = isUp ? "rgb(var(--color-success))" : "rgb(var(--color-danger))";
  const last = pts[pts.length - 1];
  return (
    <svg width={W} height={H} className="overflow-visible">
      <defs>
        <linearGradient id="spark-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.25" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={fillD} fill="url(#spark-fill)" />
      <path d={d} fill="none" stroke={color} strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={last.x} cy={last.y} r="3" fill={color} />
      <circle cx={last.x} cy={last.y} r="6" fill={color} opacity="0.2" />
    </svg>
  );
}

// ── stat pill ─────────────────────────────────────────────────────

function StatPill({ curr, prev, goodWhenUp }: { curr: number; prev?: number; goodWhenUp: boolean }) {
  if (prev === undefined || prev === 0) return null;
  const change = ((curr - prev) / Math.abs(prev)) * 100;
  if (!isFinite(change)) return null;
  const up = change >= 0;
  const good = up === goodWhenUp;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={`stat-pill ${good ? "stat-pill-good" : "stat-pill-bad"}`} title="vs. previous month">
      <Icon className="w-3 h-3" aria-hidden />
      {Math.abs(change).toFixed(0)}%
    </span>
  );
}

// ── health ring ───────────────────────────────────────────────────

function HealthRing({ score, grade }: { score: number; grade: string }) {
  const R = 52;
  const circ = 2 * Math.PI * R;
  const offset = circ * (1 - score / 100);
  const color = score >= 75 ? "#2ecc71" : score >= 60 ? "#f39c12" : score >= 45 ? "#e67e22" : "#e74c3c";
  return (
    <div className="flex flex-col items-center justify-center gap-1">
      <svg width="128" height="128" viewBox="0 0 128 128" className="-rotate-90">
        <circle cx="64" cy="64" r={R} fill="none" stroke="rgba(255,255,255,0.06)" strokeWidth="10" />
        <circle cx="64" cy="64" r={R} fill="none" stroke={color} strokeWidth="10"
          strokeLinecap="round" strokeDasharray={circ} strokeDashoffset={offset}
          style={{ transition: "stroke-dashoffset 1.2s cubic-bezier(.4,0,.2,1)" }} />
      </svg>
      <div className="absolute flex flex-col items-center">
        <span className="text-3xl font-black tnum" style={{ color }}>{Math.round(score)}</span>
        <span className="text-xs text-muted font-semibold">{grade}</span>
      </div>
    </div>
  );
}

// ── quick actions ─────────────────────────────────────────────────

const ALL_QUICK = [
  { to: "/dashboard/upload",       Icon: Upload,        label: "Upload",       desc: "Import statement"         },
  { to: "/dashboard/transactions", Icon: Receipt,       label: "Transactions", desc: "Browse all"               },
  { to: "/dashboard/manual",       Icon: PencilLine,    label: "Manual Entry", desc: "Add income or expense"    },
  { to: "/dashboard/overview",     Icon: BarChart3,     label: "Overview",     desc: "Spending charts"          },
  { to: "/dashboard/budget",       Icon: Target,        label: "Budget",       desc: "Budget vs actual"         },
  { to: "/dashboard/goals",        Icon: Trophy,        label: "Goals",        desc: "Track savings"            },
  { to: "/dashboard/ai",           Icon: Bot,           label: "Ask AI",       desc: "Chat Claude"              },
  { to: "/dashboard/income",       Icon: TrendingUp,    label: "Income",       desc: "Income vs expenses"       },
  { to: "/dashboard/cashflow",     Icon: Waves,         label: "Cash Flow",    desc: "Where your money flows"   },
  { to: "/dashboard/503020",       Icon: Scale,         label: "50/30/20",     desc: "Needs, wants, savings"    },
  { to: "/dashboard/subs",         Icon: Repeat,        label: "Subscriptions",desc: "Recurring bills"          },
  { to: "/dashboard/health",       Icon: HeartPulse,    label: "Health Score", desc: "Financial health"         },
  { to: "/dashboard/money",        Icon: Landmark,      label: "Accounts",     desc: "Balances & net worth"     },
  { to: "/dashboard/tax",          Icon: FileText,      label: "Tax Report",   desc: "Tax summary"              },
  { to: "/dashboard/privacy-data", Icon: ShieldCheck,   label: "Privacy",      desc: "Privacy & delete account" },
];

const DEFAULTS = [
  "/dashboard/upload",
  "/dashboard/transactions",
  "/dashboard/ai",
  "/dashboard/goals",
];

const USAGE_KEY = "spendtrail_feature_usage";

function recordUsage(route: string) {
  try {
    const data: Record<string, number> = JSON.parse(localStorage.getItem(USAGE_KEY) ?? "{}");
    data[route] = (data[route] ?? 0) + 1;
    localStorage.setItem(USAGE_KEY, JSON.stringify(data));
  } catch { /* ignore storage errors */ }
}

function topQuick() {
  try {
    const data: Record<string, number> = JSON.parse(localStorage.getItem(USAGE_KEY) ?? "{}");
    const hasData = Object.keys(data).length > 0;
    if (!hasData) return ALL_QUICK.filter((q) => DEFAULTS.includes(q.to));
    return [...ALL_QUICK]
      .sort((a, b) => (data[b.to] ?? 0) - (data[a.to] ?? 0))
      .slice(0, 4);
  } catch {
    return ALL_QUICK.filter((q) => DEFAULTS.includes(q.to));
  }
}

// ── category bar ──────────────────────────────────────────────────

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
        <div className="h-full rounded-full transition-all duration-700"
          style={{ width: `${pct}%`, background: color, boxShadow: `0 0 6px ${color}55` }} />
      </div>
    </div>
  );
}

// ── helpers ───────────────────────────────────────────────────────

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

// ── main component ─────────────────────────────────────────────────

export default function DashboardHome() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const sym = getCurrencySymbol();

  const totals    = useGold("monthly_totals");
  const income    = useGold("income_summary");
  const catTotals = useGold("category_totals");
  const allTx     = useGold("all_transactions");
  const health    = useQuery({ queryKey: ["health_score", 3], queryFn: () => fetchHealthScore(3) });

  const [selMonth, setSelMonth] = useState<string | null>(null);

  const { map, months } = useMemo(() => {
    const tRows = (totals.data?.rows ?? []) as Row[];
    const iRows = (income.data?.rows ?? []) as Row[];
    const map = new Map<string, { income: number; expense: number }>();
    const ensure = (ym: string) => {
      let v = map.get(ym);
      if (!v) map.set(ym, (v = { income: 0, expense: 0 }));
      return v;
    };
    for (const r of tRows) {
      const ym = String(r.year_month ?? "");
      if (ym) ensure(ym).expense += Number(r.debit ?? 0);
    }
    for (const r of iRows) {
      const ym = String(r.year_month ?? "");
      if (ym) ensure(ym).income += Number(r.total_income ?? 0);
    }
    return { map, months: [...map.keys()].sort() };
  }, [totals.data, income.data]);

  const activeMonth = selMonth && months.includes(selMonth) ? selMonth : months[months.length - 1];
  const idx       = activeMonth ? months.indexOf(activeMonth) : -1;
  const curr      = activeMonth ? map.get(activeMonth) : undefined;
  const prev      = idx > 0 ? map.get(months[idx - 1]) : undefined;
  const net       = curr ? curr.income - curr.expense : 0;
  const deficit   = net < 0;
  const savingsRate = curr && curr.income > 0 ? (net / curr.income) * 100 : null;

  // sparkline: last 6 months of net values
  const sparklineNets = useMemo(() => {
    const slice = months.slice(-6);
    return slice.map((m) => {
      const d = map.get(m);
      return d ? d.income - d.expense : 0;
    });
  }, [months, map]);

  // animated counters
  const animatedNet     = useCountUp(net,              700);
  const animatedIncome  = useCountUp(curr?.income  ?? 0, 700);
  const animatedExpense = useCountUp(curr?.expense ?? 0, 700);

  const recentTx = useMemo(() => {
    const rows = (allTx.data?.rows ?? []) as Row[];
    return [...rows]
      .sort((a, b) => String(b.date ?? "").localeCompare(String(a.date ?? "")))
      .slice(0, 8);
  }, [allTx.data]);

  const topCats = useMemo(() => {
    const rows = (catTotals.data?.rows ?? []) as Row[];
    return [...rows]
      .map((r) => ({ label: String(r.category ?? ""), amount: Number(r.total_spent ?? 0) }))
      .filter((r) => r.amount > 0)
      .sort((a, b) => b.amount - a.amount)
      .slice(0, 5);
  }, [catTotals.data]);
  const catMax = topCats[0]?.amount ?? 1;

  const loading = totals.isLoading || income.isLoading;
  const noData  = !loading && months.length === 0;

  // Computed once per mount from fresh localStorage — updates on next visit after usage
  const [quickChips] = useState(() => topQuick());

  return (
    <div className="min-h-full bg-bg">
      <div className="px-6 py-6 space-y-6 max-w-7xl mx-auto">

        {/* ── Greeting row ── */}
        <div className="animate-fade-up flex items-center justify-between gap-4">
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-widest text-muted">{todayLabel()}</div>
            <h1 className="mt-1 text-2xl font-bold">Welcome back, {greetingName(user)}</h1>
          </div>

          {months.length > 0 && (
            <div className="flex items-center gap-1 bg-panel border border-border rounded-lg px-2 py-1.5 shadow-sm shadow-slate-900/5">
              <button onClick={() => idx > 0 && setSelMonth(months[idx - 1])}
                disabled={idx <= 0}
                className="p-1 rounded disabled:opacity-30 hover:bg-border transition-colors"
                aria-label="Previous month">
                <ChevronLeft className="w-4 h-4" aria-hidden />
              </button>
              <span className="inline-flex w-40 items-center justify-center gap-2 text-sm font-semibold tabular-nums">
                <CalendarDays className="h-4 w-4 text-muted" aria-hidden />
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

        {/* ── KPI strip ── */}
        {!noData && (
          <div className="animate-fade-up delay-75 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
            <div className="panel">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-semibold uppercase tracking-widest text-muted">Net</span>
                {deficit ? <AlertTriangle className="w-4 h-4 text-danger" aria-hidden /> : <Wallet className="w-4 h-4 text-success" aria-hidden />}
              </div>
              <div className={`mt-3 text-2xl font-black tnum ${deficit ? "text-danger" : "text-success"}`}>
                {deficit ? "-" : "+"}{fmtMoney(Math.abs(animatedNet), sym)}
              </div>
              <div className="mt-2 flex items-center gap-2 text-xs text-muted">
                <span>{deficit ? "Deficit" : "Surplus"}</span>
                <StatPill curr={net} prev={prev ? prev.income - prev.expense : undefined} goodWhenUp />
              </div>
            </div>
            <div className="panel">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-semibold uppercase tracking-widest text-muted">Income</span>
                <TrendingUp className="w-4 h-4 text-success" aria-hidden />
              </div>
              <div className="mt-3 text-2xl font-black tnum text-text">{fmtMoney(animatedIncome, sym)}</div>
              <div className="mt-2"><StatPill curr={curr?.income ?? 0} prev={prev?.income} goodWhenUp /></div>
            </div>
            <div className="panel">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-semibold uppercase tracking-widest text-muted">Expenses</span>
                <TrendingDown className="w-4 h-4 text-muted" aria-hidden />
              </div>
              <div className="mt-3 text-2xl font-black tnum text-text">{fmtMoney(animatedExpense, sym)}</div>
              <div className="mt-2"><StatPill curr={curr?.expense ?? 0} prev={prev?.expense} goodWhenUp={false} /></div>
            </div>
            <div className="panel">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-semibold uppercase tracking-widest text-muted">Saved</span>
                <Target className="w-4 h-4 text-accent" aria-hidden />
              </div>
              <div className={`mt-3 text-2xl font-black tnum ${Number(savingsRate ?? 0) >= 0 ? "text-success" : "text-danger"}`}>
                {savingsRate === null ? "—" : `${savingsRate.toFixed(1)}%`}
              </div>
              <div className="mt-2 text-xs text-muted">of income this month</div>
            </div>
          </div>
        )}

        {/* ── Quick actions chip strip (top 4 by usage, defaults first visit) ── */}
        <div className="animate-fade-up delay-150">
          <p className="text-[10px] font-semibold text-muted uppercase tracking-widest mb-2.5">Quick access</p>
          <div className="flex gap-2">
            {quickChips.map(({ to, Icon, label, desc }) => (
              <button key={to} title={desc}
                onClick={() => { recordUsage(to); navigate(to); }}
                className="action-chip group">
                <Icon className="w-3.5 h-3.5 text-accent group-hover:scale-110 transition-transform shrink-0" aria-hidden />
                <span>{label}</span>
              </button>
            ))}
          </div>
        </div>

        {/* ── Dashboard grid ── */}
        {!noData && (
          <div className="animate-fade-up delay-225 grid grid-cols-1 xl:grid-cols-12 gap-4">
            <div className="panel xl:col-span-8">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-widest text-muted">Money snapshot</div>
                  <h2 className="mt-1 text-lg font-semibold">{activeMonth ? monthLabel(activeMonth) : "Current month"}</h2>
                </div>
                <MiniSparkline nets={sparklineNets} />
              </div>

              <div className="mt-5 grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="rounded-lg border border-border bg-bg p-4">
                  <div className="text-xs text-muted">Opening signal</div>
                  <div className="mt-2 text-sm font-semibold">{deficit ? "Spending is ahead of income" : "Income is ahead of spend"}</div>
                </div>
                <div className="rounded-lg border border-border bg-bg p-4">
                  <div className="text-xs text-muted">Monthly cash flow</div>
                  <div className={`mt-2 text-sm font-semibold ${deficit ? "text-danger" : "text-success"}`}>
                    {deficit ? "Tight" : "Healthy"}
                  </div>
                </div>
                <div className="rounded-lg border border-border bg-bg p-4">
                  <div className="text-xs text-muted">Data window</div>
                  <div className="mt-2 text-sm font-semibold">{months.length} months tracked</div>
                </div>
              </div>

              {!loading && curr && curr.income === 0 && (
                <button onClick={() => navigate("/dashboard/manual")}
                  className="mt-4 flex items-center gap-2 text-xs text-muted hover:text-accent transition-colors">
                  <Wallet className="w-3.5 h-3.5" aria-hidden />
                  No income recorded — add salary or other income
                  <ArrowRight className="w-3 h-3" aria-hidden />
                </button>
              )}
            </div>

            <div className="panel xl:col-span-4">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-widest text-muted">Financial health</div>
                  <h2 className="mt-1 text-lg font-semibold">Scorecard</h2>
                </div>
                {health.data && (
                  <button onClick={() => navigate("/dashboard/health")}
                    className="text-xs text-muted hover:text-accent transition-colors">
                    Details →
                  </button>
                )}
              </div>
              <div className="mt-4 flex items-center justify-center">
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
              </div>
            </div>
          </div>
        )}

        {/* ── Lower grid: recent tx + top categories ── */}
        <div className="animate-fade-up delay-300 grid grid-cols-1 lg:grid-cols-5 gap-4 pb-6">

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
                  const amount   = Number(tx.amount ?? 0);
                  const isCredit = String(tx.type ?? "").toLowerCase() === "credit";
                  const catLabel = String(tx.category ?? "");
                  const color    = colorForCategory(catLabel, topCats.findIndex((c) => c.label === catLabel) >= 0
                    ? topCats.findIndex((c) => c.label === catLabel)
                    : i);
                  return (
                    <div key={i}
                      className="relative flex items-center gap-3 px-4 py-2.5 hover:bg-accent/5 transition-colors group cursor-default">
                      {/* Left color bar on hover */}
                      <div className="absolute left-0 top-0 bottom-0 w-0.5 rounded-r opacity-0 group-hover:opacity-100 transition-opacity"
                        style={{ background: color }} />
                      <div className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0 text-xs font-bold uppercase"
                        style={{ background: color + "22", color }}>
                        {catLabel[0] ?? "?"}
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium truncate">{String(tx.description ?? tx.merchant ?? "—")}</p>
                        <p className="text-xs text-muted">{catLabel} · {String(tx.date ?? "")}</p>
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
