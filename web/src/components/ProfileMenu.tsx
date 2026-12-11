import { useEffect, useRef, useState } from "react";
import { LogOut, ChevronDown, Zap, CreditCard } from "lucide-react";
import type { User } from "@supabase/supabase-js";
import { useAuth } from "../contexts/AuthContext";
import { usePlan } from "../hooks/usePlan";
import { createPortalSession } from "../lib/api";
import ThemeToggle from "./ThemeToggle";
import CurrencySelect from "./CurrencySelect";
import { getCurrencySymbol, setCurrencySymbol } from "../lib/format";

function initials(user: User | null): string {
  const meta = (user?.user_metadata ?? {}) as Record<string, unknown>;
  const full = String(meta.full_name || meta.name || "").trim();
  if (full) {
    const parts = full.split(/\s+/);
    return (parts[0][0] + (parts[1]?.[0] ?? "")).toUpperCase();
  }
  return (user?.email?.[0] ?? "?").toUpperCase();
}

function firstName(user: User | null): string {
  const meta = (user?.user_metadata ?? {}) as Record<string, unknown>;
  const full = String(meta.full_name || meta.name || "").trim();
  if (full) return full.split(/\s+/)[0];
  return (user?.email ?? "").split("@")[0];
}

export default function ProfileMenu() {
  const { user, signOut } = useAuth();
  const { data: plan } = usePlan();
  const [open, setOpen] = useState(false);
  const [currency, setCurrency] = useState(getCurrencySymbol());
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  const tier = plan?.plan ?? "free";
  const isPro = tier === "pro";

  return (
    <div ref={ref} className="relative">
      {/* Avatar trigger */}
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-2 rounded-xl px-2 py-1.5 hover:bg-panel transition-colors"
        aria-label="Profile menu"
      >
        <div className="w-8 h-8 rounded-full bg-accent/20 flex items-center justify-center text-accent font-bold text-sm select-none">
          {initials(user)}
        </div>
        <span className="text-sm font-medium hidden sm:block">{firstName(user)}</span>
        <ChevronDown className={`w-3.5 h-3.5 text-muted transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>

      {/* Dropdown */}
      {open && (
        <div className="absolute right-0 top-full mt-2 w-72 bg-panel border border-border rounded-2xl shadow-xl shadow-black/30 z-50 animate-fade-in overflow-hidden">
          {/* Account info */}
          <div className="px-4 py-3 border-b border-border">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-full bg-accent/20 flex items-center justify-center text-accent font-bold shrink-0">
                {initials(user)}
              </div>
              <div className="min-w-0">
                <p className="text-sm font-semibold truncate">{firstName(user)}</p>
                <p className="text-xs text-muted truncate">{user?.email}</p>
              </div>
            </div>

            {/* Plan badge */}
            <div className="mt-3 flex items-center justify-between">
              <span className={`inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full ${
                isPro
                  ? "bg-amber-500/15 text-amber-400"
                  : "bg-border text-muted"
              }`}>
                {isPro && <Zap className="w-3 h-3" aria-hidden />}
                {isPro ? "Pro" : "Free"}
              </span>
              {!isPro && (
                <a
                  href={`${import.meta.env.BASE_URL}pricing`}
                  className="text-xs text-accent font-medium hover:underline"
                  onClick={() => setOpen(false)}
                >
                  Upgrade →
                </a>
              )}
            </div>
          </div>

          {/* Settings */}
          <div className="px-4 py-3 space-y-3 border-b border-border">
            <div className="flex items-center justify-between">
              <span className="text-sm text-muted">Currency</span>
              <CurrencySelect
                value={currency}
                onChange={(s) => { setCurrencySymbol(s); setCurrency(s); }}
              />
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm text-muted">Theme</span>
              <ThemeToggle />
            </div>
          </div>

          {/* Billing / subscription */}
          <div className="px-4 py-2 border-b border-border">
            {isPro ? (
              <button
                onClick={async () => {
                  setOpen(false);
                  try {
                    const url = await createPortalSession();
                    window.location.href = url;
                  } catch {
                    // portal unavailable — send to pricing page as fallback
                    window.location.href = `${import.meta.env.BASE_URL}pricing`;
                  }
                }}
                className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-sm text-text hover:bg-border/50 transition-colors"
              >
                <CreditCard className="w-4 h-4 text-muted" aria-hidden />
                Manage subscription
              </button>
            ) : (
              <a
                href={`${import.meta.env.BASE_URL}pricing`}
                onClick={() => setOpen(false)}
                className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-sm text-accent hover:bg-accent/10 transition-colors"
              >
                <Zap className="w-4 h-4" aria-hidden />
                Upgrade to Pro
              </a>
            )}
          </div>

          {/* Sign out */}
          <div className="px-4 py-2">
            <button
              onClick={() => { setOpen(false); void signOut(); }}
              className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-sm text-danger hover:bg-danger/10 transition-colors"
            >
              <LogOut className="w-4 h-4" aria-hidden />
              Sign out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
