import { useMemo, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { useGold } from "../hooks/useGold";

import BottomTabBar, { type MobileTab } from "./BottomTabBar";
import MobileHome from "./MobileHome";
import MobileMore from "./MobileMore";
import UploadTab from "../tabs/UploadTab";
import OverviewTab from "../tabs/OverviewTab";
import GoalsTab from "../tabs/GoalsTab";
import TransactionsTab from "../tabs/TransactionsTab";
import BudgetTab from "../tabs/BudgetTab";
import FiftyThirtyTwentyTab from "../tabs/FiftyThirtyTwentyTab";
import IncomeExpenseTab from "../tabs/IncomeExpenseTab";
import CashFlowTab from "../tabs/CashFlowTab";
import SubscriptionsTab from "../tabs/SubscriptionsTab";
import HealthTab from "../tabs/HealthTab";
import HomeTab from "../tabs/HomeTab";
import ManualTab from "../tabs/ManualTab";
import AskAITab from "../tabs/AskAITab";
import PrivacyDataTab from "../tabs/PrivacyDataTab";
import ConnectionsTab from "../tabs/ConnectionsTab";
import ActionItemsTab from "../tabs/ActionItemsTab";
import MonthSelector from "../components/MonthSelector";
import Brand from "../components/Brand";

const SECTION_LABELS: Record<string, string> = {
  tx:       "Transactions",
  budget:   "Budget",
  "503020": "50/30/20",
  income:   "Income vs Expenses",
  cashflow: "Cash Flow",
  subs:     "Subscriptions",
  health:   "Financial Health",
  money:    "Accounts & Net Worth",
  manual:   "Manual Entry",
  connections: "Connections",
  actions:  "Action Items",
  ai:       "Ask AI",
  privacy:  "Privacy & Data",
};

const MONTH_AWARE = new Set(["income", "budget", "503020", "cashflow"]);

export default function MobileDashboard() {
  const { user, signOut } = useAuth();
  const [activeTab, setActiveTab] = useState<MobileTab>("home");
  const [activeSection, setActiveSection] = useState<string | null>(null);
  const [selectedMonths, setSelectedMonths] = useState<string[]>([]);


  const totals = useGold("monthly_totals");
  const availableMonths = useMemo(() => {
    const rows = (totals.data?.rows ?? []) as Array<{ year_month?: string }>;
    return [
      ...new Set(rows.map((r) => String(r.year_month ?? "")).filter(Boolean)),
    ].sort();
  }, [totals.data]);

  function navigate(section: string) {
    if (section === "upload") {
      setActiveTab("upload");
      setActiveSection(null);
      return;
    }
    if (section === "goals") {
      setActiveTab("goals");
      setActiveSection(null);
      return;
    }
    setActiveTab("more");
    setActiveSection(section);
  }

  function handleTabChange(tab: MobileTab) {
    setActiveTab(tab);
    setActiveSection(null);
  }

  const showSection = activeTab === "more" && activeSection !== null;
  const showChartsMonthSelector = activeTab === "charts";
  const showSectionMonthSelector = showSection && MONTH_AWARE.has(activeSection!);

  return (
    <div
      className="flex flex-col min-h-screen bg-bg"
      style={{ paddingBottom: "calc(64px + env(safe-area-inset-bottom))" }}
    >
      {/* Sticky header */}
      <header className="sticky top-0 z-40 flex items-center justify-between px-4 py-3 bg-panel/90 backdrop-blur border-b border-border">
        {showSection ? (
          <button
            onClick={() => setActiveSection(null)}
            className="flex items-center gap-1.5 text-sm font-medium text-muted"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden />
            Back
          </button>
        ) : (
          <Brand />
        )}

        {showSection ? (
          <span className="text-sm font-semibold">
            {SECTION_LABELS[activeSection!] ?? activeSection}
          </span>
        ) : (
          <span className="text-xs text-muted truncate max-w-[120px]">
            {user?.email?.split("@")[0]}
          </span>
        )}
      </header>

      {/* Month selector — shown for chart tabs and month-aware sub-sections */}
      {(showChartsMonthSelector || showSectionMonthSelector) && (
        <div className="px-4 pt-3 pb-1">
          <MonthSelector
            available={availableMonths}
            selected={selectedMonths}
            onChange={setSelectedMonths}
          />
        </div>
      )}

      {/* Main content */}
      <main className="flex-1 px-4 pt-4 overflow-y-auto">
        {/* Primary tab screens */}
        {!showSection && activeTab === "home" && (
          <MobileHome user={user} onNavigate={navigate} />
        )}
        {!showSection && activeTab === "upload" && <UploadTab />}
        {!showSection && activeTab === "charts" && (
          <OverviewTab months={selectedMonths} />
        )}
        {!showSection && activeTab === "goals" && <GoalsTab />}
        {!showSection && activeTab === "more" && (
          <MobileMore
            onNavigate={navigate}
            onSignOut={signOut}
          />
        )}

        {/* More → sub-section screens */}
        {showSection && activeSection === "tx"       && <TransactionsTab />}
        {showSection && activeSection === "budget"   && <BudgetTab months={selectedMonths} availableMonths={availableMonths} />}
        {showSection && activeSection === "503020"   && <FiftyThirtyTwentyTab months={selectedMonths} />}
        {showSection && activeSection === "income"   && <IncomeExpenseTab months={selectedMonths} />}
        {showSection && activeSection === "cashflow" && <CashFlowTab months={selectedMonths} />}
        {showSection && activeSection === "subs"     && <SubscriptionsTab />}
        {showSection && activeSection === "health"   && <HealthTab />}
        {showSection && activeSection === "money"    && <HomeTab availableMonths={availableMonths} />}
        {showSection && activeSection === "manual"   && <ManualTab />}
        {showSection && activeSection === "connections" && <ConnectionsTab />}
        {showSection && activeSection === "actions"  && <ActionItemsTab />}
        {showSection && activeSection === "ai"       && <AskAITab />}
        {showSection && activeSection === "privacy"  && <PrivacyDataTab />}
      </main>

      <BottomTabBar active={activeTab} onChange={handleTabChange} />
    </div>
  );
}
