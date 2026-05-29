import AlertsStrip from "../components/home/AlertsStrip";
import ForecastStrip from "../components/home/ForecastStrip";
import NetWorthPanel from "../components/home/NetWorthPanel";
import AccountsPanel from "../components/home/AccountsPanel";
import DebtsPanel from "../components/home/DebtsPanel";
import ExportsPanel from "../components/home/ExportsPanel";

export default function HomeTab({
  availableMonths,
}: {
  availableMonths: string[];
}) {
  return (
    <div className="space-y-6">
      <AlertsStrip />
      <ForecastStrip />
      <NetWorthPanel />
      <AccountsPanel />
      <DebtsPanel />
      <ExportsPanel availableMonths={availableMonths} />
    </div>
  );
}
