import { Link } from "react-router-dom";
import { usePlan } from "../hooks/usePlan";

/**
 * Small header pill showing the user's tier (T037).
 * Pro → static badge. Free → an "Upgrade" link to the pricing page.
 */
export default function PlanBadge() {
  const { data } = usePlan();
  if (!data) return null;

  if (data.plan === "pro") {
    return (
      <span className="rounded-full border border-accent/40 bg-accent/10 px-2 py-0.5 text-xs font-medium text-accent">
        Pro
      </span>
    );
  }

  return (
    <Link
      to="/pricing"
      className="rounded-full border border-border px-2 py-0.5 text-xs font-medium text-muted hover:text-accent hover:border-accent/40"
      title="You're on the Free plan — upgrade for AI, unlimited uploads & exports"
    >
      Free · Upgrade
    </Link>
  );
}
