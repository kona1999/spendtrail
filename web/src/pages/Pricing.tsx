import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { fetchPlans, PlanCatalogEntry } from "../lib/api";

/**
 * Pricing page (T037 placeholder). Renders the public tier catalog from GET /plans.
 * The full marketing treatment + Stripe checkout buttons land in T039 / T038.
 */
export default function Pricing() {
  const { data: plans, isLoading } = useQuery<PlanCatalogEntry[]>({
    queryKey: ["plans"],
    queryFn: fetchPlans,
  });

  return (
    <div className="min-h-screen bg-bg text-text">
      <header className="border-b border-border px-6 py-3 flex items-center justify-between">
        <Link to="/" className="font-semibold text-accent">SpendTrail</Link>
        <Link to="/" className="btn-ghost text-sm">Back to app</Link>
      </header>

      <main className="mx-auto max-w-3xl p-6">
        <h1 className="text-2xl font-bold mb-1">Simple, honest pricing</h1>
        <p className="text-muted mb-8">Start free. Upgrade when you outgrow it.</p>

        {isLoading && <p className="text-muted">Loading plans…</p>}

        <div className="grid gap-4 sm:grid-cols-2">
          {plans?.map((p) => (
            <div key={p.id} className="card-subtle rounded-xl border border-border p-5 flex flex-col">
              <h2 className="text-lg font-semibold">{p.name}</h2>
              <p className="text-muted text-sm mb-3">{p.tagline}</p>
              <div className="mb-4">
                <span className="text-3xl font-bold">${p.price_monthly}</span>
                <span className="text-muted text-sm">/mo</span>
                {p.price_yearly > 0 && (
                  <span className="text-muted text-xs block">or ${p.price_yearly}/yr</span>
                )}
              </div>
              <ul className="space-y-1.5 text-sm flex-1">
                {p.features.map((f) => (
                  <li key={f} className="flex gap-2">
                    <span className="text-accent">✓</span>
                    <span>{f}</span>
                  </li>
                ))}
              </ul>
              {p.id === "pro" && (
                <button
                  disabled
                  className="btn-primary mt-5 w-full opacity-60 cursor-not-allowed"
                  title="Checkout coming soon"
                >
                  Upgrade (coming soon)
                </button>
              )}
            </div>
          ))}
        </div>

        <p className="text-muted text-xs mt-6">
          Payments are being set up — checkout will be enabled shortly.
        </p>
      </main>
    </div>
  );
}
