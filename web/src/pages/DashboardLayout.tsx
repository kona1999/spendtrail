import { Outlet, useLocation } from "react-router-dom";
import { useIsMobile } from "../hooks/useIsMobile";
import MobileDashboard from "../mobile/MobileDashboard";
import Sidebar from "../components/Sidebar";
import ProfileMenu from "../components/ProfileMenu";
import MonthSelector from "../components/MonthSelector";
import { useGold } from "../hooks/useGold";
import { useMemo, useState } from "react";
import { createContext, useContext } from "react";
import { CalendarDays } from "lucide-react";
import DemoBanner from "../demo/DemoBanner";

// Month filter lifted to layout so every child page can read it
type MonthCtx = { selectedMonths: string[]; availableMonths: string[] };
const MonthContext = createContext<MonthCtx>({ selectedMonths: [], availableMonths: [] });
export function useMonthFilter() { return useContext(MonthContext); }

// Pages that show the month selector bar
const MONTH_AWARE = new Set([
  "/dashboard/overview",
  "/dashboard/income",
  "/dashboard/budget",
  "/dashboard/503020",
  "/dashboard/cashflow",
]);

// Page titles shown in the top bar
const PAGE_TITLES: Record<string, string> = {
  "/dashboard":              "Dashboard",
  "/dashboard/upload":       "Upload Statement",
  "/dashboard/transactions": "Transactions",
  "/dashboard/manual":       "Manual Entry",
  "/dashboard/overview":     "Overview",
  "/dashboard/budget":       "Budget",
  "/dashboard/goals":        "Goals",
  "/dashboard/ai":           "Ask AI",
  "/dashboard/income":       "Income vs Expenses",
  "/dashboard/503020":       "50 / 30 / 20",
  "/dashboard/cashflow":     "Cash Flow",
  "/dashboard/subs":         "Subscriptions",
  "/dashboard/health":       "Health Score",
  "/dashboard/money":        "Accounts & Net Worth",
  "/dashboard/privacy-data": "Privacy & Data",
  "/dashboard/tax":          "Tax Report",
  "/dashboard/connections":  "Connections",
  "/dashboard/actions":      "Action Items",
};

export default function DashboardLayout() {
  const isMobile = useIsMobile();
  if (isMobile) return <><DemoBanner /><MobileDashboard /></>;

  return <DesktopLayout />;
}

function DesktopLayout() {
  const location = useLocation();
  const [selectedMonths, setSelectedMonths] = useState<string[]>([]);

  const totals = useGold("monthly_totals");
  const availableMonths = useMemo(() => {
    const rows = (totals.data?.rows ?? []) as Array<{ year_month?: string }>;
    return [
      ...new Set(rows.map((r) => String(r.year_month ?? "")).filter(Boolean)),
    ].sort();
  }, [totals.data]);

  const title = PAGE_TITLES[location.pathname] ?? "SpendTrail";
  const showMonthBar = MONTH_AWARE.has(location.pathname);
  const isHome = location.pathname === "/dashboard";

  return (
    <MonthContext.Provider value={{ selectedMonths, availableMonths }}>
      <div className="flex h-screen bg-bg overflow-hidden">
        <Sidebar />

        {/* Main area — offset by sidebar width */}
        <div className="flex-1 flex flex-col min-w-0 ml-[248px]">
          <DemoBanner />
          {/* Top bar */}
          <header className="shrink-0 flex items-center justify-between px-6 py-3 border-b border-border bg-panel/85 backdrop-blur sticky top-0 z-20">
            <div className="flex min-w-0 items-center gap-4">
              <div className="min-w-0">
                <div className="text-[10px] font-semibold uppercase tracking-widest text-muted">Workspace</div>
                <h1 className="truncate text-base font-semibold text-text">{isHome ? "Dashboard" : title}</h1>
              </div>
              {showMonthBar && (
                <div className="flex items-center gap-2 rounded-lg border border-border bg-bg px-2 py-1">
                  <CalendarDays className="h-4 w-4 text-muted" aria-hidden />
                  <MonthSelector
                    available={availableMonths}
                    selected={selectedMonths}
                    onChange={setSelectedMonths}
                  />
                </div>
              )}
            </div>
            <ProfileMenu />
          </header>

          {/* Page content */}
          <main className="flex-1 overflow-y-auto">
            <Outlet />
          </main>
        </div>
      </div>
    </MonthContext.Provider>
  );
}
