import { FormEvent, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { X } from "lucide-react";
import { Turnstile, type TurnstileInstance } from "@marsidev/react-turnstile";
import { supabase } from "../lib/supabase";

type Mode = "signin" | "signup" | "reset";

const TURNSTILE_KEY = import.meta.env.VITE_TURNSTILE_SITE_KEY ?? "";

interface Props {
  open: boolean;
  onClose: () => void;
  defaultMode?: Mode;
}

const inputCls =
  "w-full px-3 py-2.5 rounded-lg bg-white/5 border border-[rgba(212,168,83,0.18)] text-white/80 text-sm outline-none focus:border-[rgba(212,168,83,0.55)] placeholder:text-white/20 transition-colors";

const submitStyle = {
  background: "linear-gradient(135deg,#d4a853 0%,#a07830 100%)",
  boxShadow: "0 4px 18px rgba(212,168,83,0.25)",
};

export default function AuthModal({ open, onClose, defaultMode = "signin" }: Props) {
  const [mode, setMode]         = useState<Mode>(defaultMode);
  const [email, setEmail]       = useState("");
  const [password, setPassword] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName]   = useState("");
  const [spwd, setSpwd]         = useState("");
  const [cpwd, setCpwd]         = useState("");
  const [consent, setConsent]   = useState(false);
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [busy, setBusy]         = useState(false);
  const [msg, setMsg]           = useState<{ kind: "err" | "ok"; text: string } | null>(null);
  const turnstileRef = useRef<TurnstileInstance>(null);

  if (!open) return null;

  function switchMode(m: Mode) {
    setMode(m); setMsg(null);
    setPassword(""); setSpwd(""); setCpwd("");
    setFirstName(""); setLastName(""); setConsent(false);
    setCaptchaToken(null);
    turnstileRef.current?.reset();
  }

  async function onGoogle() {
    if (mode === "signup" && !consent) {
      setMsg({ kind: "err", text: "Please accept the Privacy Policy first." }); return;
    }
    setBusy(true); setMsg(null);
    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: `${window.location.origin}/` },
    });
    if (error) setMsg({ kind: "err", text: error.message });
    setBusy(false);
  }

  async function onSignIn(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      const { error } = await supabase.auth.signInWithPassword({ email, password });
      if (error) throw error;
      onClose();
    } catch (err: any) {
      setMsg({ kind: "err", text: err?.message ?? "Invalid credentials." });
    } finally { setBusy(false); }
  }

  async function onSignUp(e: FormEvent) {
    e.preventDefault();
    if (spwd !== cpwd) { setMsg({ kind: "err", text: "Passwords don't match." }); return; }
    if (spwd.length < 8) { setMsg({ kind: "err", text: "Password must be at least 8 characters." }); return; }
    if (!consent) { setMsg({ kind: "err", text: "Please accept the Privacy Policy." }); return; }
    if (TURNSTILE_KEY && !captchaToken) { setMsg({ kind: "err", text: "Please complete the CAPTCHA." }); return; }
    setBusy(true); setMsg(null);
    try {
      if (TURNSTILE_KEY && captchaToken) {
        const base = import.meta.env.VITE_API_URL ?? "/api";
        const vRes = await fetch(`${base}/account/verify-captcha`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token: captchaToken }),
        });
        const vData = await vRes.json();
        if (!vData.success) {
          setMsg({ kind: "err", text: "CAPTCHA verification failed. Please try again." });
          turnstileRef.current?.reset(); setCaptchaToken(null); return;
        }
      }
      const { error } = await supabase.auth.signUp({
        email, password: spwd,
        options: {
          data: { first_name: firstName, last_name: lastName },
          emailRedirectTo: `${window.location.origin}/`,
        },
      });
      if (error) throw error;
      setMsg({ kind: "ok", text: "Account created! Check your inbox to confirm your email, then sign in." });
    } catch (err: any) {
      setMsg({ kind: "err", text: err?.message ?? "Sign-up failed." });
      turnstileRef.current?.reset(); setCaptchaToken(null);
    } finally { setBusy(false); }
  }

  async function onReset(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      const { error } = await supabase.auth.resetPasswordForEmail(email, {
        redirectTo: `${window.location.origin}/`,
      });
      if (error) throw error;
      setMsg({ kind: "ok", text: "If that email is registered, a reset link is on its way." });
    } catch (err: any) {
      setMsg({ kind: "err", text: err?.message ?? "Something went wrong." });
    } finally { setBusy(false); }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/70 backdrop-blur-md" onClick={onClose} />

      {/* Card */}
      <div
        className="relative z-10 w-full max-w-md rounded-2xl overflow-hidden shadow-2xl shadow-black/70 animate-fade-up"
        style={{ background: "#0f0d09", border: "1px solid rgba(212,168,83,0.15)" }}
      >
        {/* Close button */}
        <button
          onClick={onClose}
          className="absolute top-4 right-4 w-8 h-8 rounded-full flex items-center justify-center transition-colors"
          style={{ background: "rgba(255,255,255,0.05)" }}
        >
          <X className="w-4 h-4" style={{ color: "rgba(255,255,255,0.35)" }} />
        </button>

        <div className="p-7">
          {/* Mode tabs */}
          {mode !== "reset" && (
            <div
              className="flex gap-1 rounded-xl p-1 mb-6"
              style={{ background: "rgba(255,255,255,0.05)" }}
            >
              {(["signin", "signup"] as const).map((m) => (
                <button
                  key={m}
                  onClick={() => switchMode(m)}
                  className="flex-1 py-2 rounded-lg text-sm font-semibold transition-all"
                  style={
                    mode === m
                      ? { background: "rgba(212,168,83,0.15)", color: "#d4a853" }
                      : { color: "rgba(255,255,255,0.3)" }
                  }
                >
                  {m === "signin" ? "Sign in" : "Create account"}
                </button>
              ))}
            </div>
          )}

          {mode === "reset" && (
            <div className="mb-5">
              <h2 className="text-base font-bold" style={{ color: "rgba(240,234,214,0.85)" }}>
                Reset your password
              </h2>
              <p className="text-xs mt-0.5" style={{ color: "rgba(255,255,255,0.28)" }}>
                We'll send a reset link to your email.
              </p>
            </div>
          )}

          {/* Google */}
          {mode !== "reset" && (
            <>
              <button
                type="button"
                onClick={onGoogle}
                disabled={busy}
                className="w-full flex items-center justify-center gap-2.5 rounded-lg text-sm transition-all disabled:opacity-50"
                style={{
                  padding: "10px",
                  border: "1px solid rgba(255,255,255,0.1)",
                  background: "transparent",
                  color: "rgba(240,234,214,0.5)",
                }}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" className="shrink-0">
                  <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"/>
                  <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
                  <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z"/>
                  <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
                </svg>
                Continue with Google
              </button>
              <div className="flex items-center gap-3 my-3">
                <div className="flex-1 h-px" style={{ background: "rgba(255,255,255,0.07)" }} />
                <span className="text-xs" style={{ color: "rgba(255,255,255,0.2)" }}>or</span>
                <div className="flex-1 h-px" style={{ background: "rgba(255,255,255,0.07)" }} />
              </div>
            </>
          )}

          {/* ── Sign in ── */}
          {mode === "signin" && (
            <form onSubmit={onSignIn} className="space-y-3">
              <div>
                <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: "rgba(255,255,255,0.28)" }}>
                  Email
                </label>
                <input type="email" required placeholder="you@example.com"
                  value={email} onChange={(e) => setEmail(e.target.value)} className={inputCls} />
              </div>
              <div>
                <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: "rgba(255,255,255,0.28)" }}>
                  Password
                </label>
                <input type="password" required placeholder="••••••••"
                  value={password} onChange={(e) => setPassword(e.target.value)} className={inputCls} />
              </div>
              <button type="submit" disabled={busy}
                className="w-full py-2.5 rounded-lg text-sm font-bold text-[#0a0a0a] disabled:opacity-50 transition-opacity"
                style={submitStyle}>
                {busy ? "Signing in…" : "Sign in →"}
              </button>
              <div className="flex justify-between pt-1">
                <button type="button" onClick={() => switchMode("signup")}
                  className="text-[11px] transition-colors" style={{ color: "rgba(212,168,83,0.45)" }}>
                  Create account →
                </button>
                <button type="button" onClick={() => { setMode("reset"); setMsg(null); }}
                  className="text-[11px] transition-colors" style={{ color: "rgba(212,168,83,0.45)" }}>
                  Forgot password?
                </button>
              </div>
            </form>
          )}

          {/* ── Sign up ── */}
          {mode === "signup" && (
            <form onSubmit={onSignUp} className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: "rgba(255,255,255,0.28)" }}>First name</label>
                  <input type="text" required placeholder="Jane" value={firstName}
                    onChange={(e) => setFirstName(e.target.value)} className={inputCls} />
                </div>
                <div>
                  <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: "rgba(255,255,255,0.28)" }}>Last name</label>
                  <input type="text" required placeholder="Smith" value={lastName}
                    onChange={(e) => setLastName(e.target.value)} className={inputCls} />
                </div>
              </div>
              <div>
                <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: "rgba(255,255,255,0.28)" }}>Email</label>
                <input type="email" required placeholder="you@example.com" value={email}
                  onChange={(e) => setEmail(e.target.value)} className={inputCls} />
              </div>
              <div>
                <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: "rgba(255,255,255,0.28)" }}>Password</label>
                <input type="password" required placeholder="min 8 characters" value={spwd}
                  onChange={(e) => setSpwd(e.target.value)} className={inputCls} />
              </div>
              <div>
                <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: "rgba(255,255,255,0.28)" }}>Confirm password</label>
                <input type="password" required placeholder="••••••••" value={cpwd}
                  onChange={(e) => setCpwd(e.target.value)} className={inputCls} />
                {cpwd && spwd !== cpwd && <p className="text-xs text-red-400 mt-1">Passwords don't match</p>}
              </div>
              {TURNSTILE_KEY && (
                <Turnstile ref={turnstileRef} siteKey={TURNSTILE_KEY}
                  onSuccess={(t: string) => setCaptchaToken(t)}
                  onExpire={() => setCaptchaToken(null)}
                  options={{ theme: "dark", size: "normal" }} />
              )}
              <label className="flex items-start gap-2.5 cursor-pointer">
                <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)}
                  className="mt-1 shrink-0 accent-[#d4a853]" />
                <span className="text-[11px] leading-relaxed" style={{ color: "rgba(255,255,255,0.3)" }}>
                  I agree to the{" "}
                  <Link to="/privacy" target="_blank" style={{ color: "#d4a853" }}>Privacy Policy</Link>
                  {" "}and consent to SpendTrail processing my financial data.
                </span>
              </label>
              <button type="submit" disabled={busy}
                className="w-full py-2.5 rounded-lg text-sm font-bold text-[#0a0a0a] disabled:opacity-50"
                style={submitStyle}>
                {busy ? "Creating…" : "Create account →"}
              </button>
            </form>
          )}

          {/* ── Reset ── */}
          {mode === "reset" && (
            <form onSubmit={onReset} className="space-y-3">
              <div>
                <label className="block text-[11px] uppercase tracking-wide mb-1" style={{ color: "rgba(255,255,255,0.28)" }}>Email</label>
                <input type="email" required placeholder="you@example.com" value={email}
                  onChange={(e) => setEmail(e.target.value)} className={inputCls} />
              </div>
              <button type="submit" disabled={busy}
                className="w-full py-2.5 rounded-lg text-sm font-bold text-[#0a0a0a] disabled:opacity-50"
                style={submitStyle}>
                {busy ? "Sending…" : "Send reset link →"}
              </button>
              <button type="button" onClick={() => switchMode("signin")}
                className="text-[11px] transition-colors" style={{ color: "rgba(212,168,83,0.45)" }}>
                ← Back to sign in
              </button>
            </form>
          )}

          {/* Message */}
          {msg && (
            <div className={`mt-4 p-3 rounded-lg text-sm ${
              msg.kind === "err"
                ? "bg-red-500/10 border border-red-500/20 text-red-400"
                : "bg-green-500/10 border border-green-500/20 text-green-400"
            }`}>
              {msg.text}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
