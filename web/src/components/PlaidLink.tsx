import { useState, useCallback, useEffect } from "react";
import { usePlaidLink, type PlaidLinkOptions } from "react-plaid-link";
import { useQueryClient } from "@tanstack/react-query";
import { Building2, ShieldCheck, X } from "lucide-react";
import { fetchPlaidLinkToken, exchangePlaidToken } from "../lib/api";

interface Props {
  onDone: () => void;
  onCancel: () => void;
}

type Step = "consent" | "loading_token" | "ready" | "exchanging" | "error";

// The link_token must survive the full-page redirect to the bank's OAuth site
// and back, so we stash it here before opening Plaid and read it on return.
const OAUTH_TOKEN_KEY = "spendtrail.plaid.oauthLinkToken";

// Plaid appends ?oauth_state_id=... when bouncing the user back from an OAuth
// bank. Its presence on load means we're resuming an in-flight Link session.
function isOAuthRedirect(): boolean {
  return typeof window !== "undefined" && window.location.search.includes("oauth_state_id=");
}

// Strip the oauth_state_id query so a refresh doesn't try to resume again.
function clearOAuthQuery() {
  if (typeof window === "undefined") return;
  window.history.replaceState({}, "", window.location.pathname + window.location.hash);
}

export default function PlaidLink({ onDone, onCancel }: Props) {
  const qc = useQueryClient();

  const resuming = isOAuthRedirect();
  const resumeToken = resuming ? localStorage.getItem(OAUTH_TOKEN_KEY) : null;

  const [step, setStep] = useState<Step>(resuming && resumeToken ? "ready" : "consent");
  const [linkToken, setLinkToken] = useState<string | null>(resumeToken);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const finish = useCallback(() => {
    localStorage.removeItem(OAUTH_TOKEN_KEY);
    clearOAuthQuery();
  }, []);

  const onSuccess = useCallback(
    async (public_token: string) => {
      setStep("exchanging");
      try {
        await exchangePlaidToken({ public_token, consent: true });
        qc.invalidateQueries({ queryKey: ["connections"] });
        qc.invalidateQueries({ queryKey: ["net_worth"] });
        qc.invalidateQueries({ queryKey: ["gold"] });
        finish();
        onDone();
      } catch (err) {
        const e = err as { response?: { data?: { error?: { message?: string } } }; message?: string };
        setErrorMsg(e?.response?.data?.error?.message ?? e?.message ?? "Failed to link bank account.");
        setStep("error");
      }
    },
    [qc, onDone, finish],
  );

  const config: PlaidLinkOptions = {
    token: linkToken ?? "",
    onSuccess,
    onExit: () => {
      if (step !== "exchanging") setStep("ready");
      // If the user backed out of an OAuth resume, drop the stale state.
      if (resuming) finish();
    },
  };
  // Only set on the OAuth return leg — Plaid uses it to resume the session.
  if (resuming) config.receivedRedirectUri = window.location.href;

  const { open, ready } = usePlaidLink(config);

  // Auto-open immediately when resuming an OAuth flow (no consent click needed —
  // the user already consented before being sent to the bank).
  useEffect(() => {
    if (resuming && resumeToken && ready) open();
  }, [resuming, resumeToken, ready, open]);

  // Resuming but the stashed token is gone (storage cleared / different tab) —
  // can't continue; reset to a fresh consent flow.
  useEffect(() => {
    if (resuming && !resumeToken) {
      clearOAuthQuery();
      setStep("consent");
    }
  }, [resuming, resumeToken]);

  async function fetchTokenAndOpen() {
    setStep("loading_token");
    setErrorMsg(null);
    try {
      const { link_token } = await fetchPlaidLinkToken();
      // Persist BEFORE opening so an OAuth redirect can resume with this token.
      localStorage.setItem(OAUTH_TOKEN_KEY, link_token);
      setLinkToken(link_token);
      setStep("ready");
    } catch (err) {
      const e = err as { response?: { data?: { error?: { message?: string } } }; message?: string };
      setErrorMsg(e?.response?.data?.error?.message ?? e?.message ?? "Failed to start Plaid Link.");
      setStep("error");
    }
  }

  // Auto-open once the token is ready and the Plaid SDK is initialized.
  const handleOpenPlaid = useCallback(() => {
    if (ready && linkToken) open();
  }, [ready, linkToken, open]);

  return (
    <div className="mt-4 rounded-lg border border-border bg-bg p-4 space-y-4">
      {/* Header */}
      <div className="flex items-center gap-2">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent/10 text-accent">
          <Building2 className="h-5 w-5" strokeWidth={1.75} aria-hidden />
        </div>
        <div>
          <div className="font-semibold">Connect Bank Account</div>
          <div className="text-xs text-muted">Powered by Plaid — your bank login stays with Plaid</div>
        </div>
        <button type="button" onClick={() => { finish(); onCancel(); }} className="ml-auto btn-ghost text-xs">
          <X className="h-4 w-4" aria-hidden />
          Cancel
        </button>
      </div>

      {/* Consent disclosure — always visible */}
      <div className="rounded-lg border border-border p-4 text-sm space-y-2 card-subtle">
        <div className="flex items-center gap-2 font-semibold">
          <ShieldCheck className="w-4 h-4 text-accent" aria-hidden /> Before you connect
        </div>
        <div>
          <div className="text-xs text-muted uppercase tracking-wide mb-1">SpendTrail will access</div>
          <ul className="list-disc list-inside text-muted space-y-0.5">
            <li>Transaction history</li>
            <li>Account balances</li>
          </ul>
        </div>
        <div>
          <div className="text-xs text-muted uppercase tracking-wide mb-1">And store</div>
          <ul className="list-disc list-inside text-muted space-y-0.5">
            <li>Encrypted Plaid access token</li>
            <li>Transactions and balances</li>
          </ul>
        </div>
        <p className="text-muted italic text-xs">
          SpendTrail connects via Plaid — you log in to your bank in Plaid&apos;s interface, never on
          SpendTrail. SpendTrail requests read-only access and cannot initiate payments.
        </p>
      </div>

      {/* Error */}
      {step === "error" && errorMsg && (
        <div className="rounded-lg border border-danger/25 bg-danger/10 px-3 py-2 text-sm text-danger">
          {errorMsg}
        </div>
      )}

      {/* CTA */}
      {step === "consent" && (
        <button type="button" className="btn-primary" onClick={fetchTokenAndOpen}>
          <Building2 className="h-4 w-4" aria-hidden />
          I understand — Connect my bank
        </button>
      )}

      {step === "loading_token" && (
        <button type="button" className="btn-primary" disabled>
          Starting Plaid…
        </button>
      )}

      {step === "ready" && (
        <button type="button" className="btn-primary" onClick={handleOpenPlaid} disabled={!ready}>
          <Building2 className="h-4 w-4" aria-hidden />
          {ready ? (resuming ? "Resuming…" : "Open Plaid") : "Loading…"}
        </button>
      )}

      {step === "exchanging" && (
        <button type="button" className="btn-primary" disabled>
          Linking account…
        </button>
      )}

      {step === "error" && (
        <div className="flex gap-2">
          <button type="button" className="btn-primary" onClick={fetchTokenAndOpen}>
            Try again
          </button>
          <button type="button" className="btn-ghost" onClick={() => { finish(); onCancel(); }}>
            Cancel
          </button>
        </div>
      )}
    </div>
  );
}
