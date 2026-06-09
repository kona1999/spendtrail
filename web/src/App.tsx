import { Navigate, Route, Routes } from "react-router-dom";
import Login from "./pages/Login";
import Privacy from "./pages/Privacy";
import Pricing from "./pages/Pricing";
import Landing from "./pages/Landing";
import DashboardLayout, { useMonthFilter } from "./pages/DashboardLayout";
import DashboardHome from "./pages/DashboardHome";
import RequireAuth from "./components/RequireAuth";

// Tab components
import UploadTab from "./tabs/UploadTab";
import ManualTab from "./tabs/ManualTab";
import OverviewTab from "./tabs/OverviewTab";
import BudgetTab from "./tabs/BudgetTab";
import GoalsTab from "./tabs/GoalsTab";
import AskAITab from "./tabs/AskAITab";
import IncomeExpenseTab from "./tabs/IncomeExpenseTab";
import FiftyThirtyTwentyTab from "./tabs/FiftyThirtyTwentyTab";
import CashFlowTab from "./tabs/CashFlowTab";
import SubscriptionsTab from "./tabs/SubscriptionsTab";
import HealthTab from "./tabs/HealthTab";
import HomeTab from "./tabs/HomeTab";
import TransactionsTab from "./tabs/TransactionsTab";
import PrivacyDataTab from "./tabs/PrivacyDataTab";
import TaxTab from "./tabs/TaxTab";
import ConnectionsTab from "./tabs/ConnectionsTab";
import ActionItemsTab from "./tabs/ActionItemsTab";

// Thin wrappers that pull month filter from layout context and add padding
function PageWrap({ children }: { children: React.ReactNode }) {
  return <div className="px-6 py-6">{children}</div>;
}

function MonthPage({ children }: { children: (months: string[]) => React.ReactNode }) {
  const { selectedMonths, availableMonths } = useMonthFilter();
  return <PageWrap>{children(selectedMonths)}</PageWrap>;
}

function AccountsPage() {
  const { availableMonths } = useMonthFilter();
  return <PageWrap><HomeTab availableMonths={availableMonths} /></PageWrap>;
}

function BudgetPage() {
  const { selectedMonths, availableMonths } = useMonthFilter();
  return <PageWrap><BudgetTab months={selectedMonths} availableMonths={availableMonths} /></PageWrap>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/"        element={<Landing />} />
      <Route path="/login"   element={<Navigate to="/" replace />} />
      <Route path="/privacy" element={<Privacy />} />
      <Route path="/pricing" element={<Pricing />} />

      <Route
        element={
          <RequireAuth>
            <DashboardLayout />
          </RequireAuth>
        }
      >
        <Route path="/dashboard"              element={<DashboardHome />} />
        <Route path="/dashboard/upload"       element={<PageWrap><UploadTab /></PageWrap>} />
        <Route path="/dashboard/manual"       element={<PageWrap><ManualTab /></PageWrap>} />
        <Route path="/dashboard/transactions" element={<PageWrap><TransactionsTab /></PageWrap>} />
        <Route path="/dashboard/overview"     element={<MonthPage>{(m) => <OverviewTab months={m} />}</MonthPage>} />
        <Route path="/dashboard/budget"       element={<BudgetPage />} />
        <Route path="/dashboard/goals"        element={<PageWrap><GoalsTab /></PageWrap>} />
        <Route path="/dashboard/ai"           element={<PageWrap><AskAITab /></PageWrap>} />
        <Route path="/dashboard/income"       element={<MonthPage>{(m) => <IncomeExpenseTab months={m} />}</MonthPage>} />
        <Route path="/dashboard/503020"       element={<MonthPage>{(m) => <FiftyThirtyTwentyTab months={m} />}</MonthPage>} />
        <Route path="/dashboard/cashflow"     element={<MonthPage>{(m) => <CashFlowTab months={m} />}</MonthPage>} />
        <Route path="/dashboard/subs"         element={<PageWrap><SubscriptionsTab /></PageWrap>} />
        <Route path="/dashboard/health"       element={<PageWrap><HealthTab /></PageWrap>} />
        <Route path="/dashboard/money"        element={<AccountsPage />} />
        <Route path="/dashboard/privacy-data" element={<PageWrap><PrivacyDataTab /></PageWrap>} />
        <Route path="/dashboard/tax"          element={<PageWrap><TaxTab /></PageWrap>} />
        <Route path="/dashboard/connections"  element={<PageWrap><ConnectionsTab /></PageWrap>} />
        <Route path="/dashboard/actions"      element={<PageWrap><ActionItemsTab /></PageWrap>} />

        {/* Catch-all inside dashboard */}
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Route>
    </Routes>
  );
}
