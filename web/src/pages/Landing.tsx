import { useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  TrendingUp, Upload, Bot, BarChart3, Shield, Zap,
  ChevronRight, CheckCircle2, ArrowRight,
} from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import Brand from "../components/Brand";
import Plot from "../components/Plot";
import AuthModal from "../components/AuthModal";
import { createCheckoutSession, fetchPlans, PlanCatalogEntry, PriceType } from "../lib/api";

// ── Demo chart ────────────────────────────────────────────────────────────────

const SANKEY: any = {
  type: "sankey",
  arrangement: "snap",
  node: {
    pad: 14, thickness: 12,
    line: { color: "rgba(0,0,0,0)", width: 0 },
    label: ["Salary","Freelance","Other","Income",
            "Housing","Food","Transport","Shopping","Entertainment","Savings"],
    color: ["#d4a853","#c49843","#b48833","#d4a853",
            "#5d9fe8","#e85d5d","#e8c05d","#c45de8","#5dd8e8","#5de896"],
    customdata: ["$5,200","$1,800","$600","$7,600",
                 "$1,850","$820","$490","$600","$310","$1,200"],
    hovertemplate: "%{label}: %{customdata}<extra></extra>",
  },
  link: {
    source: [0,1,2, 3,3,3,3,3,3],
    target: [3,3,3, 4,5,6,7,8,9],
    value:  [5200,1800,600, 1850,820,490,600,310,1200],
    color: [
      "rgba(212,168,83,0.22)","rgba(212,168,83,0.16)","rgba(212,168,83,0.10)",
      "rgba(93,159,232,0.28)","rgba(232,93,93,0.28)","rgba(232,192,93,0.28)",
      "rgba(196,93,232,0.25)","rgba(93,216,232,0.25)","rgba(93,232,150,0.32)",
    ],
  },
};

const SANKEY_LAYOUT: any = {
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor:  "rgba(0,0,0,0)",
  margin: { l: 2, r: 2, t: 8, b: 8 },
  height: 340,
  font: { family: "Inter, system-ui, sans-serif", size: 11, color: "#8da4c0" },
};

// ── Content ───────────────────────────────────────────────────────────────────

const FEATURES = [
  {
    icon: Upload,
    color: "text-blue-400",
    bg: "bg-blue-400/10",
    title: "Upload, don't connect",
    desc: "Upload your bank PDF statements. Your login credentials never leave your device — no open banking, no OAuth.",
  },
  {
    icon: BarChart3,
    color: "text-emerald-400",
    bg: "bg-emerald-400/10",
    title: "16 interactive charts",
    desc: "Donut, stacked bar, Sankey, trend lines — every angle of your spending across 9 analysis tabs.",
  },
  {
    icon: Bot,
    color: "text-violet-400",
    bg: "bg-violet-400/10",
    title: "Ask AI anything",
    desc: "Claude-powered analyst with full RAG context over your transactions. Ask 'why did I overspend in March?' and get a real answer.",
  },
  {
    icon: Shield,
    color: "text-amber-400",
    bg: "bg-amber-400/10",
    title: "Privacy by design",
    desc: "All PII masked at parse time. Account numbers reduced to last 4 digits. You own your data and can delete it any time.",
  },
  {
    icon: TrendingUp,
    color: "text-cyan-400",
    bg: "bg-cyan-400/10",
    title: "Forecasting & net worth",
    desc: "Month-end spend forecasting, debt + EMI tracking, savings goals, and a live net-worth snapshot.",
  },
  {
    icon: Zap,
    color: "text-rose-400",
    bg: "bg-rose-400/10",
    title: "10 banks supported",
    desc: "Auto-detected: Amex, Chase, BofA (checking + credit), HDFC, ICICI, SBI, Discover, Citi, Zolve — no config needed.",
  },
];

const STEPS = [
  {
    n: "01",
    title: "Upload a statement",
    desc: "Drag and drop a PDF bank statement. SpendTrail auto-detects the bank and parser.",
  },
  {
    n: "02",
    title: "Instant analysis",
    desc: "Transactions are parsed, categorised, and aggregated in seconds. PII masked automatically.",
  },
  {
    n: "03",
    title: "Understand your money",
    desc: "Explore 16 charts, set budgets, track goals, and ask the AI analyst anything about your finances.",
  },
];

const STATS = [
  { value: "16", label: "Interactive charts" },
  { value: "10", label: "Banks supported" },
  { value: "0",  label: "Bank connections" },
  { value: "∞",  label: "Statements you can track" },
];

// ── Pricing card ──────────────────────────────────────────────────────────────

function PricingCard({
  plan,
  billing,
  onUpgrade,
  onSignup,
  loading,
}: {
  plan: PlanCatalogEntry;
  billing: PriceType;
  onUpgrade: () => void;
  onSignup: () => void;
  loading: boolean;
}) {
  const isPro = plan.id === "pro";
  const price = billing === "yearly" ? plan.price_yearly : plan.price_monthly;
  const perMonth = billing === "yearly" && isPro ? (plan.price_yearly / 12).toFixed(2) : null;

  return (
    <div
      className={`rounded-2xl border p-6 flex flex-col relative ${
        isPro
          ? "border-accent/60 bg-accent/5 shadow-lg shadow-accent/10"
          : "border-border bg-panel"
      }`}
    >
      {isPro && (
        <div className="absolute -top-3 left-1/2 -translate-x-1/2">
          <span className="text-xs font-semibold text-white bg-accent px-3 py-1 rounded-full shadow">
            Most popular
          </span>
        </div>
      )}

      <div className="mb-5">
        <h3 className="text-lg font-bold mb-0.5">{plan.name}</h3>
        <p className="text-muted text-sm">{plan.tagline}</p>
      </div>

      <div className="mb-5">
        {isPro ? (
          <>
            <span className="text-4xl font-extrabold">${price}</span>
            <span className="text-muted text-sm ml-1">{billing === "yearly" ? "/yr" : "/mo"}</span>
            {perMonth && (
              <p className="text-muted text-xs mt-0.5">${perMonth}/mo billed annually</p>
            )}
          </>
        ) : (
          <>
            <span className="text-4xl font-extrabold">$0</span>
            <span className="text-muted text-sm ml-1">forever</span>
          </>
        )}
      </div>

      <ul className="space-y-2.5 text-sm flex-1 mb-6">
        {plan.features.map((f) => (
          <li key={f} className="flex items-start gap-2.5">
            <CheckCircle2 className="w-4 h-4 text-accent mt-0.5 shrink-0" />
            <span className={isPro ? "text-text" : "text-muted"}>{f}</span>
          </li>
        ))}
      </ul>

      {isPro ? (
        <button
          onClick={onUpgrade}
          disabled={loading}
          className="btn-primary w-full disabled:opacity-60"
        >
          {loading ? "Redirecting…" : "Get Pro"}
        </button>
      ) : (
        <button onClick={onSignup} className="btn-ghost w-full text-center">
          Get started free
        </button>
      )}
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function Landing() {
  const { user, loading: authLoading } = useAuth();
  const [billing, setBilling] = useState<PriceType>("monthly");
  const [checkoutLoading, setCheckoutLoading] = useState(false);
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState<"signin" | "signup">("signin");
  const { data: plans } = useQuery<PlanCatalogEntry[]>({
    queryKey: ["plans"],
    queryFn: fetchPlans,
  });

  function openAuth(mode: "signin" | "signup" = "signin") {
    setAuthMode(mode);
    setAuthOpen(true);
  }

  // Logged-in users go straight to dashboard.
  if (!authLoading && user) return <Navigate to="/dashboard" replace />;

  async function handleUpgrade() {
    setCheckoutLoading(true);
    try {
      const url = await createCheckoutSession(billing);
      window.location.href = url;
    } catch {
      setCheckoutLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-bg text-text">

      {/* ── Navbar ────────────────────────────────────────────────────── */}
      <header className="sticky top-0 z-40 border-b border-border bg-bg/80 backdrop-blur-sm">
        <nav className="mx-auto max-w-6xl px-6 py-3.5 flex items-center justify-between">
          <Brand />
          <div className="hidden sm:flex items-center gap-6 text-sm text-muted">
            <a href="#features" className="hover:text-text transition-colors">Features</a>
            <a href="#how-it-works" className="hover:text-text transition-colors">How it works</a>
            <a href="#pricing" className="hover:text-text transition-colors">Pricing</a>
          </div>
          <div className="flex items-center gap-3">
            <button onClick={() => openAuth("signin")} className="btn-ghost text-sm">Sign in</button>
            <button onClick={() => openAuth("signup")} className="btn-primary text-sm">
              Get started free
            </button>
          </div>
        </nav>
      </header>

      {/* ── Hero ──────────────────────────────────────────────────────── */}
      <section className="mx-auto max-w-6xl px-6 pt-20 pb-16 grid lg:grid-cols-2 gap-12 items-center">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-medium text-accent bg-accent/10 px-3 py-1 rounded-full mb-6">
            <Zap className="w-3.5 h-3.5" />
            No bank connection required
          </div>
          <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight leading-tight mb-5">
            Track every dollar.{" "}
            <span className="bg-gradient-to-r from-blue-400 to-emerald-400 bg-clip-text text-transparent">
              Understand your money.
            </span>
          </h1>
          <p className="text-lg text-muted mb-8 leading-relaxed">
            Upload a PDF bank statement and get instant, AI-powered analysis of your spending —
            without sharing your login credentials with anyone.
          </p>
          <div className="flex flex-wrap gap-3">
            <button onClick={() => openAuth("signup")} className="btn-primary inline-flex items-center gap-2 text-base px-6 py-3">
              Start for free
              <ArrowRight className="w-4 h-4" />
            </button>
            <a href="#how-it-works" className="btn-ghost inline-flex items-center gap-2 text-base px-6 py-3">
              See how it works
            </a>
          </div>
          <p className="text-xs text-muted mt-4">Free forever · No credit card required</p>
        </div>

        {/* Demo chart */}
        <div className="relative rounded-2xl border border-border bg-panel overflow-hidden shadow-xl">
          <div className="px-4 pt-4 pb-1 flex items-center justify-between border-b border-border">
            <span className="text-sm font-medium">Cash Flow — This Month</span>
            <div className="flex gap-1.5">
              {["bg-red-400","bg-amber-400","bg-emerald-400"].map((c) => (
                <span key={c} className={`w-2.5 h-2.5 rounded-full ${c}`} />
              ))}
            </div>
          </div>
          <div className="px-2 py-2">
            <Plot
              data={[SANKEY]}
              layout={SANKEY_LAYOUT}
              config={{ displayModeBar: false, responsive: true }}
              style={{ width: "100%" }}
            />
          </div>
          {/* Overlay stat row */}
          <div className="grid grid-cols-4 divide-x divide-border border-t border-border text-center">
            {[
              { label: "Income",  value: "$7,600", color: "text-amber-400" },
              { label: "Spent",   value: "$6,070", color: "text-text" },
              { label: "Saved",   value: "$1,200", color: "text-emerald-400" },
              { label: "Rate",    value: "15.8%",  color: "text-emerald-400" },
            ].map((s) => (
              <div key={s.label} className="py-3">
                <div className={`text-sm font-bold ${s.color}`}>{s.value}</div>
                <div className="text-xs text-muted">{s.label}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── Stats strip ──────────────────────────────────────────────── */}
      <section className="border-y border-border bg-panel/50">
        <div className="mx-auto max-w-6xl px-6 py-8 grid grid-cols-2 sm:grid-cols-4 gap-6 text-center">
          {STATS.map((s) => (
            <div key={s.label}>
              <div className="text-3xl font-extrabold text-accent mb-0.5">{s.value}</div>
              <div className="text-sm text-muted">{s.label}</div>
            </div>
          ))}
        </div>
      </section>

      {/* ── Features ─────────────────────────────────────────────────── */}
      <section id="features" className="mx-auto max-w-6xl px-6 py-20">
        <div className="text-center mb-12">
          <h2 className="text-3xl font-extrabold tracking-tight mb-3">
            Everything your finances need
          </h2>
          <p className="text-muted max-w-xl mx-auto">
            From raw PDFs to actionable insights in seconds. No spreadsheets, no manual entry,
            no shared passwords.
          </p>
        </div>

        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {FEATURES.map(({ icon: Icon, color, bg, title, desc }) => (
            <div key={title} className="rounded-xl border border-border bg-panel p-5">
              <div className={`inline-flex p-2.5 rounded-lg ${bg} mb-4`}>
                <Icon className={`w-5 h-5 ${color}`} />
              </div>
              <h3 className="font-semibold mb-1.5">{title}</h3>
              <p className="text-sm text-muted leading-relaxed">{desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* ── How it works ─────────────────────────────────────────────── */}
      <section id="how-it-works" className="border-t border-border bg-panel/50">
        <div className="mx-auto max-w-4xl px-6 py-20">
          <div className="text-center mb-12">
            <h2 className="text-3xl font-extrabold tracking-tight mb-3">
              Up and running in 60 seconds
            </h2>
            <p className="text-muted">No setup, no integrations, no waiting.</p>
          </div>

          <div className="relative">
            {/* Connector line */}
            <div className="hidden sm:block absolute top-7 left-[calc(16.67%+20px)] right-[calc(16.67%+20px)] h-px bg-border" />

            <div className="grid sm:grid-cols-3 gap-8">
              {STEPS.map((step) => (
                <div key={step.n} className="text-center relative">
                  <div className="inline-flex w-14 h-14 rounded-full bg-accent text-white font-extrabold text-lg items-center justify-center mb-4 shadow-lg shadow-accent/20 relative z-10">
                    {step.n}
                  </div>
                  <h3 className="font-semibold mb-2">{step.title}</h3>
                  <p className="text-sm text-muted leading-relaxed">{step.desc}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="text-center mt-12">
            <button onClick={() => openAuth("signup")} className="btn-primary inline-flex items-center gap-2 text-base px-8 py-3">
              Upload your first statement
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </section>

      {/* ── Pricing ──────────────────────────────────────────────────── */}
      <section id="pricing" className="mx-auto max-w-5xl px-6 py-20">
        <div className="text-center mb-10">
          <h2 className="text-3xl font-extrabold tracking-tight mb-3">
            Simple, honest pricing
          </h2>
          <p className="text-muted mb-6">Start free. Upgrade when you outgrow it.</p>

          {/* Billing toggle */}
          <div className="inline-flex items-center gap-2 bg-panel border border-border rounded-full p-1">
            {(["monthly", "yearly"] as PriceType[]).map((b) => (
              <button
                key={b}
                onClick={() => setBilling(b)}
                className={`px-4 py-1.5 rounded-full text-sm font-medium transition-colors ${
                  billing === b ? "bg-accent text-white shadow" : "text-muted hover:text-text"
                }`}
              >
                {b === "yearly" ? (
                  <>
                    Yearly
                    <span className="ml-1.5 text-xs bg-green-500/20 text-green-400 px-1.5 py-0.5 rounded-full">
                      Save 20%
                    </span>
                  </>
                ) : "Monthly"}
              </button>
            ))}
          </div>
        </div>

        <div className="grid sm:grid-cols-2 gap-6 max-w-2xl mx-auto">
          {plans?.map((p) => (
            <PricingCard
              key={p.id}
              plan={p}
              billing={billing}
              onUpgrade={handleUpgrade}
              onSignup={() => openAuth("signup")}
              loading={checkoutLoading}
            />
          ))}
        </div>

        <p className="text-center text-muted text-xs mt-6">
          Payments processed by Stripe. Cancel any time.
        </p>
      </section>

      {/* ── CTA banner ───────────────────────────────────────────────── */}
      <section className="border-t border-border bg-accent/5">
        <div className="mx-auto max-w-3xl px-6 py-16 text-center">
          <h2 className="text-3xl font-extrabold tracking-tight mb-4">
            Start tracking your money today
          </h2>
          <p className="text-muted mb-8">
            Free forever. No credit card. Upload your first statement in seconds.
          </p>
          <button onClick={() => openAuth("signup")} className="btn-primary inline-flex items-center gap-2 text-base px-8 py-3">
            Create a free account
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </section>

      {/* ── Footer ───────────────────────────────────────────────────── */}
      <footer className="border-t border-border">
        <div className="mx-auto max-w-6xl px-6 py-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-sm text-muted">
          <Brand size="md" />
          <div className="flex items-center gap-6">
            <a href="#features" className="hover:text-text transition-colors">Features</a>
            <Link to="/pricing" className="hover:text-text transition-colors">Pricing</Link>
            <Link to="/privacy" className="hover:text-text transition-colors">Privacy</Link>
            <button onClick={() => openAuth("signin")} className="hover:text-text transition-colors">Sign in</button>
          </div>
          <p className="text-xs">
            © {new Date().getFullYear()} SpendTrail. No bank connections required.
          </p>
        </div>
      </footer>

      {/* ── Auth modal — opens inline, no page navigation ── */}
      <AuthModal
        open={authOpen}
        onClose={() => setAuthOpen(false)}
        defaultMode={authMode}
      />

    </div>
  );
}
