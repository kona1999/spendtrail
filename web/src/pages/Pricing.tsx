import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { createCheckoutSession, fetchPlans, PlanCatalogEntry, PriceType } from "../lib/api";
import { usePlan } from "../hooks/usePlan";

export default function Pricing() {
  const { data: plans, isLoading } = useQuery<PlanCatalogEntry[]>({
    queryKey: ["plans"],
    queryFn: fetchPlans,
  });
  const { data: currentPlan } = usePlan();
  const [billing, setBilling] = useState<PriceType>("monthly");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleUpgrade() {
    setLoading(true);
    setError(null);
    try {
      const url = await createCheckoutSession(billing);
      window.location.href = url;
    } catch {
      setError("Could not start checkout. Please try again.");
      setLoading(false);
    }
  }

  const isAlreadyPro = currentPlan?.plan === "pro";

  return (
    <div className="min-h-screen bg-bg text-text">
      <header className="border-b border-border px-6 py-3 flex items-center justify-between">
        <Link to="/" className="font-semibold text-accent">SpendTrail</Link>
        <Link to="/" className="btn-ghost text-sm">Back to app</Link>
      </header>

      <main className="mx-auto max-w-3xl p-6">
        <h1 className="text-2xl font-bold mb-1">Simple, honest pricing</h1>
        <p className="text-muted mb-6">Start free. Upgrade when you outgrow it.</p>

        {/* Billing toggle */}
        <div className="flex items-center gap-3 mb-8">
          <button
            onClick={() => setBilling("monthly")}
            className={`px-4 py-1.5 rounded-full text-sm font-medium transition-colors ${
              billing === "monthly" ? "bg-accent text-white" : "btn-ghost"
            }`}
          >
            Monthly
          </button>
          <button
            onClick={() => setBilling("yearly")}
            className={`px-4 py-1.5 rounded-full text-sm font-medium transition-colors ${
              billing === "yearly" ? "bg-accent text-white" : "btn-ghost"
            }`}
          >
            Yearly
            <span className="ml-1.5 text-xs bg-green-500/20 text-green-400 px-1.5 py-0.5 rounded-full">
              Save 20%
            </span>
          </button>
        </div>

        {isLoading && <p className="text-muted">Loading plans…</p>}

        <div className="grid gap-4 sm:grid-cols-2">
          {plans?.map((p) => {
            const isPro = p.id === "pro";
            const price = billing === "yearly" ? p.price_yearly : p.price_monthly;
            const perMonth = billing === "yearly" && isPro
              ? (p.price_yearly / 12).toFixed(2)
              : null;

            return (
              <div
                key={p.id}
                className={`rounded-xl border p-5 flex flex-col ${
                  isPro ? "border-accent/60 bg-accent/5" : "border-border card-subtle"
                }`}
              >
                {isPro && (
                  <span className="self-start text-xs font-semibold text-accent bg-accent/10 px-2 py-0.5 rounded-full mb-2">
                    Pro
                  </span>
                )}
                <h2 className="text-lg font-semibold">{p.name}</h2>
                <p className="text-muted text-sm mb-3">{p.tagline}</p>

                <div className="mb-4">
                  {isPro ? (
                    <>
                      <span className="text-3xl font-bold">${price}</span>
                      <span className="text-muted text-sm">
                        {billing === "yearly" ? "/yr" : "/mo"}
                      </span>
                      {perMonth && (
                        <span className="text-muted text-xs block">
                          ${perMonth}/mo billed annually
                        </span>
                      )}
                    </>
                  ) : (
                    <>
                      <span className="text-3xl font-bold">$0</span>
                      <span className="text-muted text-sm"> forever</span>
                    </>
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

                {isPro && (
                  <button
                    onClick={handleUpgrade}
                    disabled={loading || isAlreadyPro}
                    className="btn-primary mt-5 w-full disabled:opacity-60 disabled:cursor-not-allowed"
                  >
                    {isAlreadyPro
                      ? "You're on Pro"
                      : loading
                      ? "Redirecting…"
                      : "Upgrade to Pro"}
                  </button>
                )}
              </div>
            );
          })}
        </div>

        {error && (
          <p className="mt-4 text-sm text-red-400">{error}</p>
        )}

        <p className="text-muted text-xs mt-6">
          Payments are processed securely by Stripe. Cancel any time from your account settings.
        </p>
      </main>
    </div>
  );
}
