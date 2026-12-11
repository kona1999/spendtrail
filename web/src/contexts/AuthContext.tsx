import { createContext, useContext, useEffect, useState, ReactNode } from "react";
import type { Session, User } from "@supabase/supabase-js";
import { supabase } from "../lib/supabase";
import { recordLoginEvent } from "../lib/api";
import { DEMO, DEMO_USER_EMAIL } from "../demo/mode";

// Audit a LOGIN at most once per browser tab session (P011). SIGNED_IN fires on
// fresh sign-in AND on session restore / token refresh — the guard keeps the
// audit log to one entry per session rather than one per page load.
function auditLoginOnce() {
  const KEY = "spendtrail.loginAudited";
  if (sessionStorage.getItem(KEY)) return;
  sessionStorage.setItem(KEY, "1");
  recordLoginEvent().catch(() => {
    // Best-effort — never block the app on an audit write.
    sessionStorage.removeItem(KEY);
  });
}

type AuthState = {
  user: User | null;
  session: Session | null;
  loading: boolean;
  signOut: () => Promise<void>;
  /** Demo build only: enter the dashboard as the sample user. */
  signInDemo: () => void;
};

const AuthCtx = createContext<AuthState>({
  user: null,
  session: null,
  loading: true,
  signOut: async () => {},
  signInDemo: () => {},
});

// ── Static demo: a fake session for a sample user, no auth backend ──────────
const DEMO_KEY = "spendtrail.demoSession";
const demoSession = {
  access_token: "demo",
  token_type: "bearer",
  user: {
    id: "00000000-0000-4000-8000-00000000demo",
    email: DEMO_USER_EMAIL,
    user_metadata: { full_name: "Alex Rivera" },
    app_metadata: {},
    aud: "authenticated",
    created_at: "2025-01-01T00:00:00Z",
  },
} as unknown as Session;

function readDemoFlag(): boolean {
  try { return sessionStorage.getItem(DEMO_KEY) === "1"; } catch { return false; }
}

function DemoAuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(readDemoFlag() ? demoSession : null);
  const signInDemo = () => {
    try { sessionStorage.setItem(DEMO_KEY, "1"); } catch { /* private mode */ }
    setSession(demoSession);
  };
  const signOut = async () => {
    try { sessionStorage.removeItem(DEMO_KEY); } catch { /* private mode */ }
    setSession(null);
  };
  return (
    <AuthCtx.Provider value={{ user: session?.user ?? null, session, loading: false, signOut, signInDemo }}>
      {children}
    </AuthCtx.Provider>
  );
}

export function AuthProvider({ children }: { children: ReactNode }) {
  if (DEMO) return <DemoAuthProvider>{children}</DemoAuthProvider>;
  return <SupabaseAuthProvider>{children}</SupabaseAuthProvider>;
}

function SupabaseAuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setLoading(false);
      if (data.session) auditLoginOnce();
    });
    const { data: sub } = supabase.auth.onAuthStateChange((evt, s) => {
      setSession(s);
      if (evt === "SIGNED_IN" && s) auditLoginOnce();
      if (evt === "SIGNED_OUT") sessionStorage.removeItem("spendtrail.loginAudited");
    });
    return () => sub.subscription.unsubscribe();
  }, []);

  const signOut = async () => {
    await supabase.auth.signOut();
    setSession(null);
  };

  return (
    <AuthCtx.Provider value={{ user: session?.user ?? null, session, loading, signOut, signInDemo: () => {} }}>
      {children}
    </AuthCtx.Provider>
  );
}

export const useAuth = () => useContext(AuthCtx);
