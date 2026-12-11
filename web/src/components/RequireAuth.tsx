import { Navigate } from "react-router-dom";
import { ReactNode, useEffect } from "react";
import { useAuth } from "../contexts/AuthContext";
import { DEMO } from "../demo/mode";

export default function RequireAuth({ children }: { children: ReactNode }) {
  const { session, loading, signInDemo } = useAuth();
  // Demo: a deep link straight into the dashboard just enters as the sample user.
  useEffect(() => {
    if (DEMO && !session) signInDemo();
  }, [session, signInDemo]);

  if (loading || (DEMO && !session)) {
    return <div className="p-8 text-muted">Loading…</div>;
  }
  if (!session) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}
