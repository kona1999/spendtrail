import { CSSProperties, FormEvent, useRef, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { Turnstile, type TurnstileInstance } from "@marsidev/react-turnstile";
import { supabase } from "../lib/supabase";
import { useAuth } from "../contexts/AuthContext";
import Brand from "../components/Brand";
import Plot from "../components/Plot";

type Mode = "signin" | "signup" | "reset";
type SigninStep = "email" | "password" | "notfound";

// ── Demo Sankey trace ─────────────────────────────────────────────── //
const SANKEY_TRACE: any = {
  type: "sankey",
  arrangement: "snap",
  node: {
    pad: 14, thickness: 12,
    line: { color: "rgba(0,0,0,0)", width: 0 },
    label: ["Salary","Freelance","Other","Income",
            "Housing","Food","Transport","Shopping","Entertainment","Savings"],
    color: ["#d4a853","#c49843","#b48833","#d4a853",
            "#5d9fe8","#e85d5d","#e8c05d","#c45de8","#5dd8e8","#5de896"],
    customdata: ["$5,200","$1,800","$600","$7,600",
                 "$1,850","$820","$490","$600","$310","$1,200"],
    hovertemplate: "%{label}: %{customdata}<extra></extra>",
  },
  link: {
    source: [0,1,2, 3,3,3,3,3,3],
    target: [3,3,3, 4,5,6,7,8,9],
    value:  [5200,1800,600, 1850,820,490,600,310,1200],
    color: [
      "rgba(212,168,83,0.22)","rgba(212,168,83,0.16)","rgba(212,168,83,0.10)",
      "rgba(93,159,232,0.28)","rgba(232,93,93,0.28)","rgba(232,192,93,0.28)",
      "rgba(196,93,232,0.25)","rgba(93,216,232,0.25)","rgba(93,232,150,0.32)",
    ],
  },
};

const CHART_H = 400;
const SANKEY_LAYOUT: any = {
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor:  "rgba(0,0,0,0)",
  margin: { l: 2, r: 2, t: 8, b: 8 },
  height: CHART_H,
  font: { family: "Inter, system-ui, sans-serif", size: 11, color: "#c8b890" },
};

const STATS = [
  { label: "Total Income", value: "$7,600", color: "#d4a853" },
  { label: "Total Spent",  value: "$6,070", color: "rgba(240,234,214,0.65)" },
  { label: "Net Saved",    value: "$1,200", color: "#5de896" },
  { label: "Savings Rate", value: "15.8%",  color: "#5de896", ml: true },
];

const TICKER = [
  "Automatic categorisation","50/30/20 budgeting","Cash flow Sankey",
  "Financial health score","Savings goals","Subscription detection",
  "10 banks supported","No bank connection needed",
];

const FEATURES = [
  { icon:"📊", title:"16 interactive charts",
    desc:"Donut, stacked bar, Sankey, heat map — every angle of your spending." },
  { icon:"🏦", title:"10 banks supported",
    desc:"Amex, Chase, BofA, HDFC, ICICI, SBI, Discover, Citi, Zolve and more." },
  { icon:"🎯", title:"50/30/20 budgeting",
    desc:"Automatic needs vs wants vs savings classification from your real data." },
  { icon:"🔒", title:"Zero bank connection",
    desc:"Upload PDF statements. Your credentials never leave your device." },
];

const TURNSTILE_KEY = import.meta.env.VITE_TURNSTILE_SITE_KEY ?? "";

// ── CSS ──────────────────────────────────────────────────────────── //
const CSS = `
  @keyframes gold-ticker { from{transform:translateX(0)} to{transform:translateX(-50%)} }
  @keyframes gold-pulse  { 0%,100%{opacity:1} 50%{opacity:0.3} }
  @media (max-width: 767px) {
    .login-grid  { grid-template-columns: 1fr !important; overflow-x: hidden; }
    .login-right { display: none !important; }
    .login-left  { padding: 28px 20px 32px !important; border-right: none !important;
                   width: 100% !important; box-sizing: border-box !important; overflow-x: hidden; }
    .login-left * { max-width: 100%; box-sizing: border-box; }
    .name-row    { grid-template-columns: 1fr !important; }
  }
  .login-input {
    width:100%; padding:10px 14px; border-radius:8px; box-sizing:border-box;
    background:rgba(255,255,255,0.06); border:1px solid rgba(212,168,83,0.2);
    color:#f0ead6; font-size:0.85rem; outline:none; font-family:inherit;
    transition:border-color 0.15s;
  }
  .login-input:focus { border-color:#d4a853; }
  .login-input::placeholder { color:rgba(240,234,214,0.3); }
  .link-btn {
    background:none; border:none; cursor:pointer; padding:0; font-family:inherit;
    font-size:0.74rem; color:rgba(212,168,83,0.55); transition:color 0.15s;
  }
  .link-btn:hover { color:#d4a853; }
  .feature-card:hover {
    background:rgba(212,168,83,0.05) !important;
    border-color:rgba(212,168,83,0.18) !important;
  }
  .google-btn:hover:not(:disabled) {
    border-color:rgba(255,255,255,0.22) !important;
    color:rgba(240,234,214,0.8) !important;
  }
`;

// ── Small helpers ─────────────────────────────────────────────────── //
const lbl: CSSProperties = {
  fontSize: "0.71rem",
  color: "rgba(240,234,214,0.38)",
  letterSpacing: "0.04em",
  marginBottom: 3,
};

function FieldLabel({ children }: { children: React.ReactNode }) {
  return <div style={lbl}>{children}</div>;
}

function SubmitBtn({ busy, label, loadingLabel }: { busy: boolean; label: string; loadingLabel: string }) {
  return (
    <button type="submit" disabled={busy} style={{
      width:"100%", padding:"11px", borderRadius:8, border:"none",
      background: busy ? "rgba(212,168,83,0.35)" : "linear-gradient(135deg,#d4a853 0%,#a07830 100%)",
      color:"#0a0a0a", fontWeight:700, fontSize:"0.88rem",
      cursor: busy ? "not-allowed" : "pointer",
      boxShadow: busy ? "none" : "0 4px 18px rgba(212,168,83,0.28)",
      fontFamily:"inherit", transition:"all 0.18s",
    }}>
      {busy ? loadingLabel : label}
    </button>
  );
}

function GoogleBtn({ onClick, busy }: { onClick: () => void; busy: boolean }) {
  return (
    <button type="button" className="google-btn" onClick={onClick} disabled={busy} style={{
      width:"100%", padding:"10px", borderRadius:8,
      background:"transparent", border:"1px solid rgba(255,255,255,0.1)",
      color:"rgba(240,234,214,0.55)", fontSize:"0.84rem",
      cursor: busy ? "not-allowed" : "pointer",
      display:"flex", alignItems:"center", justifyContent:"center", gap:8,
      fontFamily:"inherit", transition:"all 0.18s",
    }}>
      <svg width="16" height="16" viewBox="0 0 24 24" style={{flexShrink:0}}>
        <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"/>
        <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
        <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z"/>
        <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
      </svg>
      Continue with Google
    </button>
  );
}

function OrDivider() {
  return (
    <div style={{display:"flex", alignItems:"center", gap:10, margin:"10px 0"}}>
      <div style={{flex:1, height:1, background:"rgba(255,255,255,0.07)"}}/>
      <span style={{fontSize:"0.7rem", color:"rgba(255,255,255,0.2)"}}>or</span>
      <div style={{flex:1, height:1, background:"rgba(255,255,255,0.07)"}}/>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────── //
export default function Login() {
  const { session, loading } = useAuth();

  // Mode + signin step
  const [mode, setMode]           = useState<Mode>("signin");
  const [signinStep, setSigninStep] = useState<SigninStep>("email");
  const [checkedFirstName, setCheckedFirstName] = useState("");

  // Shared
  const [email, setEmail]         = useState("");
  const [busy, setBusy]           = useState(false);
  const [msg, setMsg]             = useState<{kind:"err"|"ok"; text:string}|null>(null);

  // Sign-in
  const [password, setPassword]   = useState("");

  // Sign-up
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName]   = useState("");
  const [mobile, setMobile]       = useState("");
  const [spwd, setSpwd]           = useState("");
  const [cpwd, setCpwd]           = useState("");
  const [consent, setConsent]     = useState(false);
  const [captchaToken, setCaptchaToken] = useState<string|null>(null);
  const turnstileRef = useRef<TurnstileInstance>(null);

  if (loading) return <div style={{padding:32, color:"rgba(240,234,214,0.4)"}}>Loading…</div>;
  if (session) return <Navigate to="/" replace />;

  // ── Reset all state and switch mode ─────────────────────── //
  const switchTo = (m: Mode, prefillEmail?: string) => {
    setMode(m);
    setSigninStep("email");
    setCheckedFirstName("");
    setMsg(null);
    setPassword(""); setFirstName(""); setLastName("");
    setMobile(""); setSpwd(""); setCpwd("");
    setConsent(false); setCaptchaToken(null);
    if (prefillEmail !== undefined) setEmail(prefillEmail);
    else setEmail("");
    turnstileRef.current?.reset();
  };

  // ── Google OAuth ─────────────────────────────────────────── //
  const onGoogle = async () => {
    if (mode === "signup" && !consent) {
      setMsg({kind:"err", text:"Please accept the Privacy Policy first."}); return;
    }
    setBusy(true); setMsg(null);
    const {error} = await supabase.auth.signInWithOAuth({
      provider:"google", options:{redirectTo:`${window.location.origin}/`},
    });
    if (error) setMsg({kind:"err", text:error.message});
    setBusy(false);
  };

  // ── Step 1: check if email exists ────────────────────────── //
  const onCheckEmail = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      const base = import.meta.env.VITE_API_URL ?? "/api";
      const res  = await fetch(`${base}/account/check-email?email=${encodeURIComponent(email)}`);
      const data = await res.json();

      if (data.exists === true) {
        setCheckedFirstName(data.first_name ?? "");
        setSigninStep("password");
      } else if (data.exists === false) {
        setSigninStep("notfound");
      } else {
        // Admin key not configured — fall through to password anyway
        setCheckedFirstName("");
        setSigninStep("password");
      }
    } catch {
      setMsg({kind:"err", text:"Could not reach the server. Please try again."});
    } finally {
      setBusy(false);
    }
  };

  // ── Step 2: sign in ──────────────────────────────────────── //
  const onSignIn = async (e: FormEvent) => {
    e.preventDefault();
    if (TURNSTILE_KEY && !captchaToken) { setMsg({kind:"err", text:"Please complete the CAPTCHA."}); return; }
    setBusy(true); setMsg(null);
    try {
      const opts: any = {};
      if (TURNSTILE_KEY && captchaToken) opts.captchaToken = captchaToken;
      const {error} = await supabase.auth.signInWithPassword({email, password, options: opts});
      if (error) throw error;
    } catch(err:any) {
      setMsg({kind:"err", text:err?.message ?? "Invalid credentials."});
      turnstileRef.current?.reset(); setCaptchaToken(null);
    } finally {
      setBusy(false);
    }
  };

  // ── Sign up ──────────────────────────────────────────────── //
  const onSignUp = async (e: FormEvent) => {
    e.preventDefault();
    if (spwd !== cpwd) { setMsg({kind:"err", text:"Passwords don't match."}); return; }
    if (spwd.length < 8) { setMsg({kind:"err", text:"Password must be at least 8 characters."}); return; }
    if (!consent) { setMsg({kind:"err", text:"Please accept the Privacy Policy."}); return; }
    if (TURNSTILE_KEY && !captchaToken) { setMsg({kind:"err", text:"Please complete the CAPTCHA."}); return; }
    setBusy(true); setMsg(null);
    try {
      const opts: any = {
        data: {first_name: firstName, last_name: lastName, phone: mobile},
        emailRedirectTo: `${window.location.origin}/`,
      };
      if (TURNSTILE_KEY && captchaToken) opts.captchaToken = captchaToken;
      const {error} = await supabase.auth.signUp({email, password: spwd, options: opts});
      if (error) throw error;
      setMsg({kind:"ok", text:"Account created! Check your inbox to confirm your email, then sign in."});
    } catch(err:any) {
      setMsg({kind:"err", text:err?.message ?? "Sign-up failed."});
      turnstileRef.current?.reset(); setCaptchaToken(null);
    } finally {
      setBusy(false);
    }
  };

  // ── Password reset ───────────────────────────────────────── //
  const onReset = async (e: FormEvent) => {
    e.preventDefault();
    if (TURNSTILE_KEY && !captchaToken) { setMsg({kind:"err", text:"Please complete the CAPTCHA."}); return; }
    setBusy(true); setMsg(null);
    try {
      const opts: any = { redirectTo:`${window.location.origin}/` };
      if (TURNSTILE_KEY && captchaToken) opts.captchaToken = captchaToken;
      const {error} = await supabase.auth.resetPasswordForEmail(email, opts);
      if (error) throw error;
      setMsg({kind:"ok", text:"If that email is registered, a reset link is on its way."});
    } catch(err:any) {
      setMsg({kind:"err", text:err?.message ?? "Something went wrong."});
      turnstileRef.current?.reset(); setCaptchaToken(null);
    } finally {
      setBusy(false);
    }
  };

  // ── Auth card content ────────────────────────────────────── //
  const renderCard = () => {

    // RESET
    if (mode === "reset") return (
      <form onSubmit={onReset} style={{display:"flex", flexDirection:"column", gap:10}}>
        <FieldLabel>Email address</FieldLabel>
        <input className="login-input" type="email" required placeholder="you@example.com"
          value={email} onChange={e=>setEmail(e.target.value)}/>
        {TURNSTILE_KEY && (
          <>
            <Turnstile ref={turnstileRef} siteKey={TURNSTILE_KEY}
              onSuccess={(token:string)=>setCaptchaToken(token)}
              onExpire={()=>setCaptchaToken(null)}
              options={{theme:"dark", size:"normal"}}/>
            {!captchaToken && (
              <div style={{fontSize:"0.72rem", color:"rgba(212,168,83,0.5)",
                display:"flex", alignItems:"center", gap:6, marginTop:-4}}>
                <span style={{animation:"gold-pulse 1.5s infinite", display:"inline-block",
                  width:6, height:6, borderRadius:"50%", background:"#d4a853", flexShrink:0}}/>
                Security check in progress…
              </div>
            )}
          </>
        )}
        <button type="submit" disabled={busy || (!!TURNSTILE_KEY && !captchaToken)} style={{
          width:"100%", padding:"11px", borderRadius:8, border:"none",
          background: (busy || (!!TURNSTILE_KEY && !captchaToken))
            ? "rgba(212,168,83,0.35)"
            : "linear-gradient(135deg,#d4a853 0%,#a07830 100%)",
          color:"#0a0a0a", fontWeight:700, fontSize:"0.88rem",
          cursor: (busy || (!!TURNSTILE_KEY && !captchaToken)) ? "not-allowed" : "pointer",
          boxShadow: (busy || (!!TURNSTILE_KEY && !captchaToken)) ? "none" : "0 4px 18px rgba(212,168,83,0.28)",
          fontFamily:"inherit", transition:"all 0.18s",
        }}>
          {busy ? "Sending…" : !captchaToken && TURNSTILE_KEY ? "Verifying…" : "Send reset link →"}
        </button>
        <button type="button" className="link-btn" onClick={()=>switchTo("signin")}
          style={{alignSelf:"flex-start", marginTop:4}}>← Back to sign in</button>
      </form>
    );

    // SIGNUP
    if (mode === "signup") return (
      <form onSubmit={onSignUp} style={{display:"flex", flexDirection:"column", gap:10}}>
        {/* Name row */}
        <div className="name-row" style={{display:"grid", gridTemplateColumns:"1fr 1fr", gap:10}}>
          <div>
            <FieldLabel>First name</FieldLabel>
            <input className="login-input" type="text" required placeholder="Jane"
              value={firstName} onChange={e=>setFirstName(e.target.value)}/>
          </div>
          <div>
            <FieldLabel>Last name</FieldLabel>
            <input className="login-input" type="text" required placeholder="Smith"
              value={lastName} onChange={e=>setLastName(e.target.value)}/>
          </div>
        </div>

        <FieldLabel>Email address</FieldLabel>
        <input className="login-input" type="email" required placeholder="you@example.com"
          value={email} onChange={e=>setEmail(e.target.value)}/>

        <FieldLabel>Mobile number</FieldLabel>
        <input className="login-input" type="tel" required placeholder="+1 555 000 0000"
          value={mobile} onChange={e=>setMobile(e.target.value)}/>

        <FieldLabel>
          Password{" "}
          <span style={{color:"rgba(240,234,214,0.22)", fontStyle:"italic"}}>min 8 characters</span>
        </FieldLabel>
        <input className="login-input" type="password" required placeholder="••••••••"
          value={spwd} onChange={e=>setSpwd(e.target.value)}/>

        <FieldLabel>Confirm password</FieldLabel>
        <input className="login-input" type="password" required placeholder="••••••••"
          value={cpwd} onChange={e=>setCpwd(e.target.value)}/>
        {cpwd && spwd !== cpwd && (
          <div style={{fontSize:"0.72rem", color:"#ff8080", marginTop:-4}}>Passwords don't match</div>
        )}

        {/* CAPTCHA */}
        {TURNSTILE_KEY && (
          <div style={{marginTop:4}}>
            <Turnstile
              ref={turnstileRef}
              siteKey={TURNSTILE_KEY}
              onSuccess={(token: string)=>setCaptchaToken(token)}
              onExpire={()=>setCaptchaToken(null)}
              options={{theme:"dark", size:"normal"}}
            />
          </div>
        )}

        {/* Consent */}
        <label style={{display:"flex", alignItems:"flex-start", gap:8,
          fontSize:"0.72rem", color:"rgba(240,234,214,0.4)", cursor:"pointer"}}>
          <input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}
            style={{marginTop:2, accentColor:"#d4a853", flexShrink:0}}/>
          <span>
            I agree to the{" "}
            <Link to="/privacy" target="_blank" style={{color:"#d4a853"}}>Privacy Policy</Link>
            {" "}and consent to SpendTrail processing my financial data.
          </span>
        </label>

        <SubmitBtn busy={busy} label="Create account →" loadingLabel="Creating…"/>

        <div style={{display:"flex", justifyContent:"center", marginTop:4}}>
          <button type="button" className="link-btn" onClick={()=>switchTo("signin")}>
            Already have an account? Sign in →
          </button>
        </div>
      </form>
    );

    // SIGNIN – step: email input
    if (signinStep === "email") return (
      <>
        <GoogleBtn onClick={onGoogle} busy={busy}/>
        <OrDivider/>
        <form onSubmit={onCheckEmail} style={{display:"flex", flexDirection:"column", gap:10}}>
          <FieldLabel>Email address</FieldLabel>
          <input className="login-input" type="email" required placeholder="you@example.com"
            value={email} onChange={e=>setEmail(e.target.value)}/>
          <SubmitBtn busy={busy} label="Continue →" loadingLabel="Checking…"/>
        </form>
        <div style={{display:"flex", justifyContent:"center", marginTop:14}}>
          <button className="link-btn" onClick={()=>switchTo("signup")}>
            New here? Create a free account →
          </button>
        </div>
      </>
    );

    // SIGNIN – step: password (email found, or admin key not set)
    if (signinStep === "password") return (
      <>
        {/* Welcome-back banner */}
        <div style={{
          display:"flex", alignItems:"center", gap:10, marginBottom:14,
          background:"rgba(93,232,150,0.06)", border:"1px solid rgba(93,232,150,0.15)",
          borderRadius:8, padding:"10px 14px",
        }}>
          <span style={{color:"#5de896", fontSize:"1.1rem", flexShrink:0}}>✓</span>
          <span style={{fontSize:"0.82rem", color:"rgba(240,234,214,0.7)"}}>
            {checkedFirstName
              ? <>Welcome back, <strong style={{color:"#f0ead6"}}>{checkedFirstName}</strong>! Enter your password to continue.</>
              : "Account found — enter your password to continue."
            }
          </span>
        </div>

        <GoogleBtn onClick={onGoogle} busy={busy}/>
        <OrDivider/>

        <form onSubmit={onSignIn} style={{display:"flex", flexDirection:"column", gap:10}}>
          {/* Read-only email pill */}
          <div style={{
            padding:"9px 14px", borderRadius:8, fontSize:"0.83rem",
            background:"rgba(255,255,255,0.03)", border:"1px solid rgba(212,168,83,0.1)",
            color:"rgba(240,234,214,0.45)", display:"flex", justifyContent:"space-between",
            alignItems:"center",
          }}>
            <span>{email}</span>
            <button type="button" className="link-btn" style={{fontSize:"0.68rem"}}
              onClick={()=>{ setSigninStep("email"); setMsg(null); setPassword(""); }}>
              change
            </button>
          </div>

          <FieldLabel>Password</FieldLabel>
          <input className="login-input" type="password" required placeholder="••••••••" autoFocus
            value={password} onChange={e=>setPassword(e.target.value)}/>

          {TURNSTILE_KEY && (
            <>
              <Turnstile ref={turnstileRef} siteKey={TURNSTILE_KEY}
                onSuccess={(token:string)=>setCaptchaToken(token)}
                onExpire={()=>setCaptchaToken(null)}
                options={{theme:"dark", size:"normal"}}/>
              {!captchaToken && (
                <div style={{fontSize:"0.72rem", color:"rgba(212,168,83,0.5)",
                  display:"flex", alignItems:"center", gap:6, marginTop:-4}}>
                  <span style={{animation:"gold-pulse 1.5s infinite", display:"inline-block",
                    width:6, height:6, borderRadius:"50%", background:"#d4a853", flexShrink:0}}/>
                  Security check in progress — button unlocks automatically…
                </div>
              )}
            </>
          )}

          <button type="submit" disabled={busy || (!!TURNSTILE_KEY && !captchaToken)} style={{
            width:"100%", padding:"11px", borderRadius:8, border:"none",
            background: (busy || (!!TURNSTILE_KEY && !captchaToken))
              ? "rgba(212,168,83,0.35)"
              : "linear-gradient(135deg,#d4a853 0%,#a07830 100%)",
            color:"#0a0a0a", fontWeight:700, fontSize:"0.88rem",
            cursor: (busy || (!!TURNSTILE_KEY && !captchaToken)) ? "not-allowed" : "pointer",
            boxShadow: (busy || (!!TURNSTILE_KEY && !captchaToken)) ? "none" : "0 4px 18px rgba(212,168,83,0.28)",
            fontFamily:"inherit", transition:"all 0.18s",
          }}>
            {busy ? "Signing in…" : !captchaToken && TURNSTILE_KEY ? "Verifying…" : "Sign In →"}
          </button>
        </form>

        <div style={{display:"flex", justifyContent:"space-between", marginTop:12}}>
          <button className="link-btn"
            onClick={()=>{ setSigninStep("email"); setMsg(null); setPassword(""); }}>← Back</button>
          <button className="link-btn" onClick={()=>switchTo("reset", email)}>Forgot password?</button>
        </div>
      </>
    );

    // SIGNIN – step: not found
    return (
      <div style={{display:"flex", flexDirection:"column", gap:14}}>
        {/* Not-found banner */}
        <div style={{
          background:"rgba(212,168,83,0.06)", border:"1px solid rgba(212,168,83,0.2)",
          borderRadius:10, padding:"16px 18px",
        }}>
          <div style={{fontSize:"0.86rem", fontWeight:700, color:"#d4a853", marginBottom:6}}>
            No account found
          </div>
          <div style={{fontSize:"0.78rem", color:"rgba(240,234,214,0.45)", lineHeight:1.7}}>
            We couldn't find an account for{" "}
            <span style={{color:"rgba(240,234,214,0.78)"}}>{email}</span>.
            <br/>Would you like to create one?
          </div>
        </div>

        <button type="button" onClick={()=>switchTo("signup", email)} style={{
          width:"100%", padding:"11px", borderRadius:8, border:"none",
          background:"linear-gradient(135deg,#d4a853 0%,#a07830 100%)",
          color:"#0a0a0a", fontWeight:700, fontSize:"0.88rem", cursor:"pointer",
          boxShadow:"0 4px 18px rgba(212,168,83,0.28)", fontFamily:"inherit",
        }}>
          Create account with this email →
        </button>

        <div style={{textAlign:"center"}}>
          <button className="link-btn"
            onClick={()=>{ setSigninStep("email"); setMsg(null); }}>
            ← Try a different email
          </button>
        </div>
      </div>
    );
  };

  const cardTitle =
    mode === "reset"   ? "Reset your password" :
    mode === "signup"  ? "Create your account" :
    signinStep === "email"    ? "Sign in to your dashboard" :
    signinStep === "password" ? "Enter your password" :
                                "No account found";

  // ── Render ───────────────────────────────────────────────── //
  return (
    <div style={{background:"#0a0a0a", color:"#f0ead6", fontFamily:"Inter, system-ui, sans-serif"}}>
      <style>{CSS}</style>

      {/* ══ HERO: two-column grid ══ */}
      <div className="login-grid" style={{display:"grid", gridTemplateColumns:"52% 48%", minHeight:"100vh"}}>

        {/* ── LEFT: form column ── */}
        <div className="login-left" style={{
          padding:"36px 48px 40px", display:"flex", flexDirection:"column",
          borderRight:"1px solid rgba(212,168,83,0.08)", background:"#0a0a0a",
        }}>

          {/* Nav */}
          <div style={{marginBottom:40}}><Brand size="lg"/></div>

          {/* Eyebrow pill */}
          <div style={{
            display:"inline-flex", alignItems:"center", gap:8, alignSelf:"flex-start",
            background:"rgba(212,168,83,0.08)", border:"1px solid rgba(212,168,83,0.2)",
            borderRadius:20, padding:"5px 14px", marginBottom:20,
          }}>
            <span style={{
              width:6, height:6, borderRadius:"50%", flexShrink:0,
              background:"#d4a853", boxShadow:"0 0 8px #d4a853",
              display:"inline-block", animation:"gold-pulse 2.2s infinite",
            }}/>
            <span style={{fontSize:"0.62rem", letterSpacing:"0.18em", textTransform:"uppercase",
              color:"#d4a853", fontWeight:700}}>
              Personal Finance Intelligence
            </span>
          </div>

          {/* Headline */}
          <div style={{marginBottom:14}}>
            <div style={{fontSize:"clamp(1.7rem,2.6vw,2.6rem)", fontWeight:300,
              color:"rgba(255,255,255,0.45)", lineHeight:1.1, letterSpacing:"-1px"}}>
              Finally know where<br/>your money
            </div>
            <div style={{fontSize:"clamp(1.7rem,2.6vw,2.6rem)", fontWeight:900,
              color:"#d4a853", lineHeight:1.1, letterSpacing:"-2px", fontStyle:"italic"}}>
              actually goes.
            </div>
          </div>

          {/* Subtext */}
          <p style={{fontSize:"0.86rem", color:"rgba(255,255,255,0.33)", lineHeight:1.75,
            maxWidth:380, marginBottom:24}}>
            Upload any bank statement. SpendTrail handles categorisation,
            budgets, goals, and a full financial health picture — privately,
            with no bank connection required.
          </p>

          {/* ── Auth card ── */}
          <div style={{
            background:"rgba(212,168,83,0.04)", border:"1px solid rgba(212,168,83,0.13)",
            borderRadius:16, padding:24, marginBottom:24,
          }}>
            <div style={{fontSize:"0.88rem", fontWeight:600, color:"#f0ead6", marginBottom:18}}>
              {cardTitle}
            </div>

            {renderCard()}

            {msg && (
              <div style={{marginTop:12, fontSize:"0.82rem", lineHeight:1.5,
                color:msg.kind==="err"?"#ff8080":"#5de896",
                background: msg.kind==="err" ? "rgba(255,128,128,0.06)" : "rgba(93,232,150,0.06)",
                border: `1px solid ${msg.kind==="err" ? "rgba(255,128,128,0.15)" : "rgba(93,232,150,0.15)"}`,
                borderRadius:8, padding:"10px 12px",
              }}>
                {msg.text}
              </div>
            )}

            <div style={{textAlign:"center", marginTop:16}}>
              <Link to="/privacy" style={{fontSize:"0.68rem",
                color:"rgba(255,255,255,0.1)", textDecoration:"none"}}>
                Privacy Policy
              </Link>
            </div>
          </div>

          {/* Ticker tape */}
          <div style={{overflow:"hidden", paddingTop:16,
            borderTop:"1px solid rgba(212,168,83,0.08)", marginTop:"auto"}}>
            <div style={{display:"flex", gap:28, whiteSpace:"nowrap",
              animation:"gold-ticker 26s linear infinite"}}>
              {[...TICKER,...TICKER].map((item,i)=>(
                <span key={i} style={{fontSize:"0.67rem",
                  color:"rgba(212,168,83,0.3)", letterSpacing:"0.08em"}}>
                  <span style={{color:"rgba(212,168,83,0.18)"}}>✦</span> {item}
                </span>
              ))}
            </div>
          </div>
        </div>

        {/* ── RIGHT: Sankey chart ── */}
        <div className="login-right" style={{
          padding:"36px 32px 40px", background:"#0c0a06",
          display:"flex", flexDirection:"column",
        }}>
          <div style={{
            position:"absolute", top:0, right:0, width:320, height:320, borderRadius:"50%",
            background:"radial-gradient(circle, rgba(212,168,83,0.06) 0%, transparent 70%)",
            pointerEvents:"none", zIndex:0,
          }}/>
          <div style={{fontSize:"0.6rem", letterSpacing:"0.2em", textTransform:"uppercase",
            color:"rgba(212,168,83,0.4)", marginBottom:16, position:"relative"}}>
            Your cash flow — visualized
          </div>
          <div style={{height:CHART_H, position:"relative"}}>
            <Plot
              data={[SANKEY_TRACE]} layout={SANKEY_LAYOUT}
              useResizeHandler style={{width:"100%", height:CHART_H}}
              config={{displayModeBar:false}}
            />
          </div>
          <div style={{
            display:"flex", gap:20, flexWrap:"wrap", alignItems:"flex-end",
            paddingTop:16, marginTop:16,
            borderTop:"1px solid rgba(212,168,83,0.1)",
          }}>
            {STATS.map(s=>(
              <div key={s.label} style={s.ml ? {marginLeft:"auto"} : {}}>
                <div style={{fontSize:"0.57rem", color:"rgba(212,168,83,0.38)",
                  letterSpacing:"0.12em", textTransform:"uppercase", marginBottom:3}}>
                  {s.label}
                </div>
                <div style={{fontSize:"1.05rem", fontWeight:700, color:s.color}}>
                  {s.value}
                </div>
              </div>
            ))}
          </div>
          <div style={{marginTop:"auto", paddingTop:32}}>
            <div style={{fontSize:"0.7rem", color:"rgba(212,168,83,0.25)", lineHeight:1.7}}>
              Salary → Housing · Food · Transport · Savings<br/>
              Upload your statements and see your real flow.
            </div>
          </div>
        </div>
      </div>

      {/* ══ FEATURE CARDS ══ */}
      <div style={{background:"#0a0a0a", padding:"0 48px 52px"}}>
        <div style={{
          height:1,
          background:"linear-gradient(90deg,transparent,rgba(212,168,83,0.14),transparent)",
          marginBottom:32,
        }}/>
        <div style={{display:"grid", gridTemplateColumns:"repeat(4,1fr)", gap:16}}>
          {FEATURES.map(f=>(
            <div key={f.title} className="feature-card" style={{
              background:"rgba(212,168,83,0.025)",
              border:"1px solid rgba(212,168,83,0.08)",
              borderRadius:14, padding:"20px 16px", transition:"all 0.2s",
            }}>
              <div style={{fontSize:"1.25rem", marginBottom:10}}>{f.icon}</div>
              <div style={{fontSize:"0.81rem", fontWeight:600, color:"#f0ead6", marginBottom:6}}>{f.title}</div>
              <div style={{fontSize:"0.71rem", color:"rgba(255,255,255,0.28)", lineHeight:1.6}}>{f.desc}</div>
            </div>
          ))}
        </div>
        <p style={{fontSize:"0.71rem", color:"rgba(255,255,255,0.1)", marginTop:22, letterSpacing:"0.04em"}}>
          All data processed locally on your machine. Nothing is shared.
        </p>
      </div>
    </div>
  );
}
