import { useEffect, useMemo, useState } from "react";
import { useGold } from "../hooks/useGold";
import { useAuth } from "../contexts/AuthContext";
import { useIsMobile } from "../hooks/useIsMobile";
import MobileDashboard from "../mobile/MobileDashboard";
import MonthSelector from "../components/MonthSelector";
import ThemeToggle from "../components/ThemeToggle";
import CurrencySelect from "../components/CurrencySelect";
import PlanBadge from "../components/PlanBadge";
import { getCurrencySymbol, setCurrencySymbol } from "../lib/format";
import OverviewTab from "../tabs/OverviewTab";
import IncomeExpenseTab from "../tabs/IncomeExpenseTab";
import BudgetTab from "../tabs/BudgetTab";
import FiftyThirtyTwentyTab from "../tabs/FiftyThirtyTwentyTab";
import CashFlowTab from "../tabs/CashFlowTab";
import SubscriptionsTab from "../tabs/SubscriptionsTab";
import TransactionsTab from "../tabs/TransactionsTab";
import HealthTab from "../tabs/HealthTab";
import GoalsTab from "../tabs/GoalsTab";
import UploadTab from "../tabs/UploadTab";
import HomeLauncher from "../components/home/HomeLauncher";
import HomeTab from "../tabs/HomeTab";
import ManualTab from "../tabs/ManualTab";
import AskAITab from "../tabs/AskAITab";
import PrivacyDataTab from "../tabs/PrivacyDataTab";
import ActionItemsTab from "../tabs/ActionItemsTab";
import Brand from "../components/Brand";
import {
  ArrowLeft,
  Upload,
  PencilLine,
  Landmark,
  BarChart3,
  ArrowRightLeft,
  Target,
  Scale,
  Waves,
  Repeat,
  Receipt,
  HeartPulse,
  Trophy,
  Bot,
  ShieldCheck,
  BellRing,
  type LucideIcon,
} from "lucide-react";

// Icon + label per section, shown in the "← Back to Home" header. Icons mirror
// the home launcher cards for consistency.
const SECTION_META: Record<string, { Icon: LucideIcon; label: string }> = {
  upload: { Icon: Upload, label: "Upload Statement" },
  manual: { Icon: PencilLine, label: "Manual Entry" },
  money: { Icon: Landmark, label: "Accounts & Net Worth" },
  overview: { Icon: BarChart3, label: "Overview" },
  income: { Icon: ArrowRightLeft, label: "Income vs Expenses" },
  budget: { Icon: Target, label: "Budget" },
  "503020": { Icon: Scale, label: "50/30/20" },
  cashflow: { Icon: Waves, label: "Cash Flow" },
  subs: { Icon: Repeat, label: "Subscriptions" },
  tx: { Icon: Receipt, label: "Transactions" },
  health: { Icon: HeartPulse, label: "Financial Health" },
  goals: { Icon: Trophy, label: "Goals" },
  ai: { Icon: Bot, label: "Ask AI" },
  privacy: { Icon: ShieldCheck, label: "Privacy & Data" },
  actions: { Icon: BellRing, label: "Action Items" },
};

// Sections whose data is filtered by the month selector.
const MONTH_AWARE = new Set(["overview", "income", "budget", "503020", "cashflow"]);

export default function Dashboard() {
  const isMobile = useIsMobile();
  if (isMobile) return <MobileDashboard />;

  const { user, signOut } = useAuth();
  const [active, setActive] = useState("home");
  const [selectedMonths, setSelectedMonths] = useState<string[]>([]);
  const [checkoutSuccess, setCheckoutSuccess] = useState(() => {
    const p = new URLSearchParams(window.location.search);
    return p.get("checkout") === "success";
  });

  useEffect(() => {
    if (checkoutSuccess) {
      // Remove the query param without a reload so refresh doesn't re-show the banner.
      const url = new URL(window.location.href);
      url.searchParams.delete("checkout");
      window.history.replaceState({}, "", url.toString());
    }
  }, [checkoutSuccess]);
  // Lifting the currency symbol into Dashboard state means changing it
  // re-renders the whole tab tree, so every fmtMoney() call (which reads the
  // freshly-persisted localStorage value) picks up the new symbol.
  const [currency, setCurrency] = useState(getCurrencySymbol());

  // Pull all months from monthly_totals (cheapest view) for the selector.
  const totals = useGold("monthly_totals");
  const availableMonths = useMemo(() => {
    const rows = (totals.data?.rows ?? []) as Array<{ year_month?: string }>;
    return [...new Set(rows.map((r) => String(r.year_month ?? "")).filter(Boolean))].sort();
  }, [totals.data]);

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-border px-6 py-3 flex items-center justify-between bg-panel/50 backdrop-blur">
        <div className="flex items-center gap-3">
          <button
            onClick={() => setActive("home")}
            aria-label="SpendTrail — go to home"
            className="rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <Brand />
          </button>
        </div>
        <div className="flex items-center gap-2 sm:gap-3 text-sm">
          <span className="text-muted hidden md:inline">{user?.email}</span>
          <PlanBadge />
          <CurrencySelect
            value={currency}
            onChange={(s) => {
              setCurrencySymbol(s);
              setCurrency(s);
            }}
          />
          <ThemeToggle />
          <button onClick={signOut} className="btn-ghost text-xs">
            Sign out
          </button>
        </div>
      </header>

      {checkoutSuccess && (
        <div className="bg-green-500/10 border-b border-green-500/20 px-6 py-2.5 flex items-center justify-between text-sm">
          <span className="text-green-400 font-medium">
            You're now on Pro — enjoy unlimited uploads, full AI, and exports!
          </span>
          <button
            onClick={() => setCheckoutSuccess(false)}
            className="text-muted hover:text-text ml-4 text-xs"
          >
            Dismiss
          </button>
        </div>
      )}

      <main className="flex-1 p-4 sm:p-6 space-y-4">
        {active !== "home" && (() => {
          const meta = SECTION_META[active];
          const SectionIcon = meta?.Icon;
          return (
            <div className="flex items-center gap-3">
              <button
                onClick={() => setActive("home")}
                className="btn-ghost text-sm inline-flex items-center gap-1.5"
              >
                <ArrowLeft className="w-4 h-4" aria-hidden />
                Back to Home
              </button>
              <h2 className="text-lg font-semibold inline-flex items-center gap-2">
                {SectionIcon && <SectionIcon className="w-5 h-5 text-accent" aria-hidden />}
                {meta?.label}
              </h2>
            </div>
          );
        })()}

        {active !== "home" && MONTH_AWARE.has(active) && (
          <MonthSelector
            available={availableMonths}
            selected={selectedMonths}
            onChange={setSelectedMonths}
          />
        )}

        {active === "home" && <HomeLauncher user={user} onNavigate={setActive} />}
        {active === "money" && <HomeTab availableMonths={availableMonths} />}
        {active === "upload" && <UploadTab />}
        {active === "manual" && <ManualTab />}
        {active === "overview" && <OverviewTab months={selectedMonths} />}
        {active === "income" && <IncomeExpenseTab months={selectedMonths} />}
        {active === "budget" && (
          <BudgetTab months={selectedMonths} availableMonths={availableMonths} />
        )}
        {active === "503020" && <FiftyThirtyTwentyTab months={selectedMonths} />}
        {active === "cashflow" && <CashFlowTab months={selectedMonths} />}
        {active === "subs" && <SubscriptionsTab />}
        {active === "tx" && <TransactionsTab />}
        {active === "health" && <HealthTab />}
        {active === "goals" && <GoalsTab />}
        {active === "ai" && <AskAITab />}
        {active === "privacy" && <PrivacyDataTab />}
        {active === "actions" && <ActionItemsTab />}
      </main>
    </div>
  );
}
