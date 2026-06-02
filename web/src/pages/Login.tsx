import { FormEvent, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { supabase } from "../lib/supabase";
import { useAuth } from "../contexts/AuthContext";
import Brand from "../components/Brand";

type Mode = "signin" | "signup" | "reset";

export default function Login() {
  const { session, loading } = useAuth();
  const [mode, setMode] = useState<Mode>("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "err" | "ok"; text: string } | null>(null);

  if (loading) return <div className="p-8 text-muted">Loading…</div>;
  if (session) return <Navigate to="/" replace />;

  const onGoogle = async () => {
    if (mode === "signup" && !consent) {
      setMsg({ kind: "err", text: "Please accept the Privacy Policy to create an account." });
      return;
    }
    setBusy(true);
    setMsg(null);
    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: `${window.location.origin}/` },
    });
    if (error) setMsg({ kind: "err", text: error.message });
    setBusy(false);
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (mode === "signup" && !consent) {
      setMsg({ kind: "err", text: "Please accept the Privacy Policy to create an account." });
      return;
    }
    setBusy(true);
    setMsg(null);
    try {
      if (mode === "signin") {
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        if (error) throw error;
      } else if (mode === "signup") {
        const { error } = await supabase.auth.signUp({
          email,
          password,
          options: { emailRedirectTo: `${window.location.origin}/` },
        });
        if (error) throw error;
        setMsg({ kind: "ok", text: "Check your email to confirm your account." });
      } else {
        const { error } = await supabase.auth.resetPasswordForEmail(email, {
          redirectTo: `${window.location.origin}/`,
        });
        if (error) throw error;
        setMsg({ kind: "ok", text: "If that email exists, a reset link is on its way." });
      }
    } catch (err: any) {
      setMsg({ kind: "err", text: err?.message ?? "Something went wrong." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-4">
      <div className="w-full max-w-sm panel space-y-5">
        <div className="text-center">
          <Brand size="lg" className="justify-center" />
          <div className="h-1" />
          <div className="text-muted text-sm mt-1">
            {mode === "signin" && "Sign in to your dashboard"}
            {mode === "signup" && "Create your account"}
            {mode === "reset" && "Reset your password"}
          </div>
        </div>

        <button
          type="button"
          onClick={onGoogle}
          disabled={busy}
          className="btn-ghost w-full"
        >
          Continue with Google
        </button>

        <div className="flex items-center gap-3 text-muted text-xs">
          <div className="flex-1 h-px bg-border" />
          <span>or</span>
          <div className="flex-1 h-px bg-border" />
        </div>

        <form onSubmit={onSubmit} className="space-y-3">
          <input
            type="email"
            required
            placeholder="you@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full"
          />
          {mode !== "reset" && (
            <input
              type="password"
              required
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full"
            />
          )}
          {mode === "signup" && (
            <label className="flex items-start gap-2 text-xs text-muted">
              <input
                type="checkbox"
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
                className="mt-0.5 accent-accent"
              />
              <span>
                I agree to the{" "}
                <Link to="/privacy" target="_blank" className="text-accent hover:underline">
                  Privacy Policy
                </Link>{" "}
                and consent to SpendTrail processing my financial data.
              </span>
            </label>
          )}
          <button type="submit" disabled={busy} className="btn-primary w-full">
            {busy
              ? "Working…"
              : mode === "signin"
              ? "Sign in"
              : mode === "signup"
              ? "Create account"
              : "Send reset link"}
          </button>
        </form>

        {msg && (
          <div
            className={`text-sm ${
              msg.kind === "err" ? "text-danger" : "text-success"
            }`}
          >
            {msg.text}
          </div>
        )}

        <div className="text-xs text-muted flex justify-between">
          {mode === "signin" ? (
            <>
              <button onClick={() => setMode("signup")} className="hover:text-text">
                New here? Sign up
              </button>
              <button onClick={() => setMode("reset")} className="hover:text-text">
                Forgot password?
              </button>
            </>
          ) : (
            <button onClick={() => setMode("signin")} className="hover:text-text">
              ← Back to sign in
            </button>
          )}
        </div>

        <div className="text-center">
          <Link to="/privacy" className="text-xs text-muted hover:text-text">
            Privacy Policy
          </Link>
        </div>
      </div>
    </div>
  );
}
