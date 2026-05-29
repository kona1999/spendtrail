import { useMemo, useState } from "react";
import { useGold } from "../hooks/useGold";
import { useAuth } from "../contexts/AuthContext";
import MonthSelector from "../components/MonthSelector";
import ThemeToggle from "../components/ThemeToggle";
import CurrencySelect from "../components/CurrencySelect";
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
import HomeTab from "../tabs/HomeTab";
import ManualTab from "../tabs/ManualTab";

const TABS = [
  { key: "home", label: "🏠 Home" },
  { key: "upload", label: "📤 Upload" },
  { key: "manual", label: "✍️ Manual" },
  { key: "overview", label: "📊 Overview" },
  { key: "income", label: "💰 Income vs Exp" },
  { key: "budget", label: "🎯 Budget" },
  { key: "503020", label: "⚖️ 50/30/20" },
  { key: "cashflow", label: "🌊 Cash Flow" },
  { key: "subs", label: "🔁 Subscriptions" },
  { key: "tx", label: "🔍 Transactions" },
  { key: "health", label: "❤️ Health" },
  { key: "goals", label: "🎯 Goals" },
];

export default function Dashboard() {
  const { user, signOut } = useAuth();
  const [active, setActive] = useState("home");
  const [selectedMonths, setSelectedMonths] = useState<string[]>([]);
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
          <div className="text-lg font-semibold">💸 SpendTrail</div>
          <span className="text-xs text-muted px-2 py-0.5 border border-border rounded-full">
            React beta
          </span>
        </div>
        <div className="flex items-center gap-2 sm:gap-3 text-sm">
          <span className="text-muted hidden md:inline">{user?.email}</span>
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

      <nav className="border-b border-border px-4 overflow-x-auto">
        <div className="flex gap-1">
          {TABS.map((t) => (
            <button
              key={t.key}
              onClick={() => setActive(t.key)}
              className={`px-3 py-2 text-sm whitespace-nowrap border-b-2 -mb-px transition-colors ${
                active === t.key
                  ? "border-accent text-text"
                  : "border-transparent text-muted hover:text-text"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </nav>

      <main className="flex-1 p-4 sm:p-6 space-y-4">
        {active !== "upload" && active !== "home" && active !== "manual" && (
          <MonthSelector
            available={availableMonths}
            selected={selectedMonths}
            onChange={setSelectedMonths}
          />
        )}

        {active === "home" && <HomeTab availableMonths={availableMonths} />}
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
      </main>
    </div>
  );
}
