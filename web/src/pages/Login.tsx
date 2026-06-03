import { FormEvent, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { supabase } from "../lib/supabase";
import { useAuth } from "../contexts/AuthContext";
import Brand from "../components/Brand";
import Plot from "../components/Plot";

type Mode = "signin" | "signup" | "reset";

// ── Demo Sankey trace ────────────────────────────────────────────── //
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

const CSS = `
  @keyframes gold-ticker { from{transform:translateX(0)} to{transform:translateX(-50%)} }
  @keyframes gold-pulse  { 0%,100%{opacity:1} 50%{opacity:0.3} }
  @media (max-width: 767px) {
    .login-grid  { grid-template-columns: 1fr !important; overflow-x: hidden; }
    .login-right { display: none !important; }
    .login-left  { padding: 28px 20px 32px !important; border-right: none !important;
                   width: 100% !important; box-sizing: border-box !important; overflow-x: hidden; }
    .login-left * { max-width: 100%; box-sizing: border-box; }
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
`;

export default function Login() {
  const { session, loading } = useAuth();
  const [mode, setMode]         = useState<Mode>("signin");
  const [email, setEmail]       = useState("");
  const [password, setPassword] = useState("");
  const [consent, setConsent]   = useState(false);
  const [busy, setBusy]         = useState(false);
  const [msg, setMsg]           = useState<{kind:"err"|"ok"; text:string}|null>(null);

  if (loading) return <div className="p-8 text-muted">Loading…</div>;
  if (session) return <Navigate to="/" replace />;

  const switchTo = (m: Mode) => { setMode(m); setMsg(null); setEmail(""); setPassword(""); setConsent(false); };

  const onGoogle = async () => {
    if (mode === "signup" && !consent) { setMsg({kind:"err",text:"Please accept the Privacy Policy."}); return; }
    setBusy(true); setMsg(null);
    const {error} = await supabase.auth.signInWithOAuth({
      provider:"google", options:{redirectTo:`${window.location.origin}/`},
    });
    if (error) setMsg({kind:"err",text:error.message});
    setBusy(false);
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (mode === "signup" && !consent) { setMsg({kind:"err",text:"Please accept the Privacy Policy."}); return; }
    setBusy(true); setMsg(null);
    try {
      if (mode === "signin") {
        const {error} = await supabase.auth.signInWithPassword({email, password});
        if (error) throw error;
      } else if (mode === "signup") {
        const {error} = await supabase.auth.signUp({
          email, password, options:{emailRedirectTo:`${window.location.origin}/`},
        });
        if (error) throw error;
        setMsg({kind:"ok", text:"Check your email to confirm your account."});
      } else {
        const {error} = await supabase.auth.resetPasswordForEmail(email, {
          redirectTo:`${window.location.origin}/`,
        });
        if (error) throw error;
        setMsg({kind:"ok", text:"If that email exists, a reset link is on its way."});
      }
    } catch(err:any) {
      setMsg({kind:"err", text:err?.message ?? "Something went wrong."});
    } finally { setBusy(false); }
  };

  const cardTitle = mode==="signin" ? "Sign in to your dashboard"
                  : mode==="signup" ? "Create your account"
                  : "Reset your password";
  const btnLabel  = busy            ? "Working…"
                  : mode==="signin" ? "Sign In →"
                  : mode==="signup" ? "Create account →"
                  : "Send reset link →";

  return (
    <div style={{background:"#0a0a0a", color:"#f0ead6", fontFamily:"Inter, system-ui, sans-serif"}}>
      <style>{CSS}</style>

      {/* ══════════════ HERO: two-column grid ══════════════ */}
      <div className="login-grid" style={{
        display:"grid", gridTemplateColumns:"52% 48%",
        minHeight:"100vh",
      }}>

        {/* ── LEFT: editorial + login ── */}
        <div className="login-left" style={{
          padding:"36px 48px 40px",
          display:"flex", flexDirection:"column",
          borderRight:"1px solid rgba(212,168,83,0.08)",
          background:"#0a0a0a",
        }}>

          {/* Nav */}
          <div style={{marginBottom:40}}>
            <Brand size="lg" />
          </div>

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
            <span style={{fontSize:"0.62rem", letterSpacing:"0.18em", textTransform:"uppercase", color:"#d4a853", fontWeight:700}}>
              Personal Finance Intelligence
            </span>
          </div>

          {/* Headline */}
          <div style={{marginBottom:14}}>
            <div style={{fontSize:"clamp(1.7rem,2.6vw,2.6rem)", fontWeight:300, color:"rgba(255,255,255,0.45)", lineHeight:1.1, letterSpacing:"-1px"}}>
              Finally know where<br/>your money
            </div>
            <div style={{fontSize:"clamp(1.7rem,2.6vw,2.6rem)", fontWeight:900, color:"#d4a853", lineHeight:1.1, letterSpacing:"-2px", fontStyle:"italic"}}>
              actually goes.
            </div>
          </div>

          {/* Description */}
          <p style={{fontSize:"0.86rem", color:"rgba(255,255,255,0.33)", lineHeight:1.75, maxWidth:380, marginBottom:24}}>
            Upload any bank statement. SpendTrail handles categorisation,
            budgets, goals, and a full financial health picture — privately,
            with no bank connection required.
          </p>

          {/* ── Login card ── */}
          <div style={{
            background:"rgba(212,168,83,0.04)", border:"1px solid rgba(212,168,83,0.13)",
            borderRadius:16, padding:24, marginBottom:24,
          }}>
            <div style={{fontSize:"0.88rem", fontWeight:600, color:"#f0ead6", marginBottom:18}}>
              {cardTitle}
            </div>

            {/* Google OAuth */}
            {mode !== "reset" && (
              <button type="button" onClick={onGoogle} disabled={busy}
                style={{
                  width:"100%", padding:"10px", borderRadius:8, marginBottom:4,
                  background:"transparent", border:"1px solid rgba(255,255,255,0.1)",
                  color:"rgba(240,234,214,0.55)", fontSize:"0.84rem",
                  cursor:busy?"not-allowed":"pointer",
                  display:"flex", alignItems:"center", justifyContent:"center", gap:8,
                  fontFamily:"inherit", transition:"all 0.18s",
                }}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" style={{flexShrink:0}}>
                  <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"/>
                  <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
                  <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z"/>
                  <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
                </svg>
                Continue with Google
              </button>
            )}

            {mode !== "reset" && (
              <div style={{display:"flex", alignItems:"center", gap:10, margin:"12px 0"}}>
                <div style={{flex:1, height:1, background:"rgba(255,255,255,0.07)"}}/>
                <span style={{fontSize:"0.7rem", color:"rgba(255,255,255,0.2)"}}>or</span>
                <div style={{flex:1, height:1, background:"rgba(255,255,255,0.07)"}}/>
              </div>
            )}

            <form onSubmit={onSubmit} style={{display:"flex", flexDirection:"column", gap:10}}>
              <input
                className="login-input" type="email" required
                placeholder="you@example.com"
                value={email} onChange={e => setEmail(e.target.value)}
              />
              {mode !== "reset" && (
                <input
                  className="login-input" type="password" required
                  placeholder="••••••••"
                  value={password} onChange={e => setPassword(e.target.value)}
                />
              )}
              {mode === "signup" && (
                <label style={{display:"flex", alignItems:"flex-start", gap:8, fontSize:"0.72rem", color:"rgba(240,234,214,0.4)", cursor:"pointer"}}>
                  <input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}
                    style={{marginTop:2, accentColor:"#d4a853", flexShrink:0}}/>
                  <span>
                    I agree to the{" "}
                    <Link to="/privacy" target="_blank" style={{color:"#d4a853"}}>Privacy Policy</Link>
                    {" "}and consent to SpendTrail processing my financial data.
                  </span>
                </label>
              )}
              <button type="submit" disabled={busy} style={{
                width:"100%", padding:"11px", borderRadius:8, border:"none",
                background: busy ? "rgba(212,168,83,0.35)" : "linear-gradient(135deg,#d4a853 0%,#a07830 100%)",
                color:"#0a0a0a", fontWeight:700, fontSize:"0.88rem",
                cursor:busy?"not-allowed":"pointer",
                boxShadow: busy ? "none" : "0 4px 18px rgba(212,168,83,0.28)",
                fontFamily:"inherit", transition:"all 0.18s",
              }}>
                {btnLabel}
              </button>
            </form>

            {msg && (
              <div style={{marginTop:10, fontSize:"0.82rem", color:msg.kind==="err"?"#ff8080":"#5de896"}}>
                {msg.text}
              </div>
            )}

            <div style={{display:"flex", justifyContent:"space-between", marginTop:16}}>
              {mode === "signin" ? (
                <>
                  <button className="link-btn" onClick={()=>switchTo("signup")}>New here? Sign up →</button>
                  <button className="link-btn" onClick={()=>switchTo("reset")}>Forgot password?</button>
                </>
              ) : (
                <button className="link-btn" onClick={()=>switchTo("signin")}>← Back to sign in</button>
              )}
            </div>

            <div style={{textAlign:"center", marginTop:14}}>
              <Link to="/privacy" style={{fontSize:"0.7rem", color:"rgba(255,255,255,0.12)", textDecoration:"none"}}>
                Privacy Policy
              </Link>
            </div>
          </div>

          {/* Ticker tape */}
          <div style={{overflow:"hidden", paddingTop:16, borderTop:"1px solid rgba(212,168,83,0.08)", marginTop:"auto"}}>
            <div style={{display:"flex", gap:28, whiteSpace:"nowrap", animation:"gold-ticker 26s linear infinite"}}>
              {[...TICKER,...TICKER].map((item,i)=>(
                <span key={i} style={{fontSize:"0.67rem", color:"rgba(212,168,83,0.3)", letterSpacing:"0.08em"}}>
                  <span style={{color:"rgba(212,168,83,0.18)"}}>✦</span> {item}
                </span>
              ))}
            </div>
          </div>
        </div>

        {/* ── RIGHT: Sankey + stats ── */}
        <div className="login-right" style={{
          padding:"36px 32px 40px", background:"#0c0a06",
          display:"flex", flexDirection:"column",
        }}>
          {/* Top ambient glow */}
          <div style={{
            position:"absolute", top:0, right:0, width:320, height:320, borderRadius:"50%",
            background:"radial-gradient(circle, rgba(212,168,83,0.06) 0%, transparent 70%)",
            pointerEvents:"none", zIndex:0,
          }}/>

          <div style={{fontSize:"0.6rem", letterSpacing:"0.2em", textTransform:"uppercase", color:"rgba(212,168,83,0.4)", marginBottom:16, position:"relative"}}>
            Your cash flow — visualized
          </div>

          {/* Sankey — explicit height required for react-plotly to render */}
          <div style={{height:CHART_H, position:"relative"}}>
            <Plot
              data={[SANKEY_TRACE]}
              layout={SANKEY_LAYOUT}
              useResizeHandler
              style={{width:"100%", height:CHART_H}}
              config={{displayModeBar:false}}
            />
          </div>

          {/* Stats strip */}
          <div style={{
            display:"flex", gap:20, flexWrap:"wrap", alignItems:"flex-end",
            paddingTop:16, marginTop:16,
            borderTop:"1px solid rgba(212,168,83,0.1)",
          }}>
            {STATS.map(s=>(
              <div key={s.label} style={s.ml ? {marginLeft:"auto"} : {}}>
                <div style={{fontSize:"0.57rem", color:"rgba(212,168,83,0.38)", letterSpacing:"0.12em", textTransform:"uppercase", marginBottom:3}}>
                  {s.label}
                </div>
                <div style={{fontSize:"1.05rem", fontWeight:700, color:s.color}}>
                  {s.value}
                </div>
              </div>
            ))}
          </div>

          {/* Spacer + feature teaser text */}
          <div style={{marginTop:"auto", paddingTop:32}}>
            <div style={{fontSize:"0.7rem", color:"rgba(212,168,83,0.25)", lineHeight:1.7}}>
              Salary → Housing · Food · Transport · Savings<br/>
              Upload your statements and see your real flow.
            </div>
          </div>
        </div>
      </div>

      {/* ══════════════ FEATURE CARDS ══════════════ */}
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
              borderRadius:14, padding:"20px 16px",
              transition:"all 0.2s",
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
