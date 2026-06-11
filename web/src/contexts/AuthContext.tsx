import { createContext, useContext, useEffect, useState, ReactNode } from "react";
import type { Session, User } from "@supabase/supabase-js";
import { supabase } from "../lib/supabase";
import { recordLoginEvent } from "../lib/api";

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
};

const AuthCtx = createContext<AuthState>({
  user: null,
  session: null,
  loading: true,
  signOut: async () => {},
});

export function AuthProvider({ children }: { children: ReactNode }) {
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
    <AuthCtx.Provider value={{ user: session?.user ?? null, session, loading, signOut }}>
      {children}
    </AuthCtx.Provider>
  );
}

export const useAuth = () => useContext(AuthCtx);
