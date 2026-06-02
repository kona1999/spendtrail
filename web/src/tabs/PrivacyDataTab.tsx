import { useState } from "react";
import { AlertTriangle, Trash2, Loader2 } from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { deleteMyAccount } from "../lib/api";
import PrivacyPolicy from "../content/PrivacyPolicy";

function DangerZone() {
  const { user, signOut } = useAuth();
  const accountEmail = user?.email ?? "";
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const matches = confirm.trim().toLowerCase() === accountEmail.trim().toLowerCase();

  async function onDelete() {
    setBusy(true);
    setError(null);
    try {
      await deleteMyAccount(confirm.trim());
      // Data is gone — sign out and bounce to login.
      await signOut();
      window.location.href = "/login";
    } catch (err: any) {
      setError(err?.response?.data?.error?.message ?? "Deletion failed. Please try again.");
      setBusy(false);
    }
  }

  return (
    <div className="panel border-danger/40 space-y-3">
      <div className="flex items-center gap-2 text-danger">
        <AlertTriangle className="w-5 h-5" aria-hidden />
        <h3 className="font-semibold">Delete account</h3>
      </div>
      <p className="text-sm text-muted">
        Permanently erase your account and <span className="text-text">all</span>{" "}
        associated data — uploaded statements, transactions, budgets, goals,
        subscriptions, and AI history. This cannot be undone.
      </p>

      {!open ? (
        <button onClick={() => setOpen(true)} className="btn-ghost text-danger text-sm inline-flex items-center gap-1.5">
          <Trash2 className="w-4 h-4" aria-hidden />
          Delete my account
        </button>
      ) : (
        <div className="space-y-3 pt-1">
          <label className="block text-sm">
            Type your email <span className="text-text font-medium">{accountEmail}</span> to confirm:
            <input
              type="email"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              placeholder={accountEmail}
              autoComplete="off"
              className="mt-1 w-full bg-panel border border-border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-danger"
            />
          </label>
          {error && <div className="text-sm text-danger">{error}</div>}
          <div className="flex items-center gap-2">
            <button
              onClick={onDelete}
              disabled={!matches || busy}
              className="text-sm rounded-lg px-4 py-2 bg-danger text-white font-medium disabled:opacity-40 disabled:cursor-not-allowed inline-flex items-center gap-1.5"
            >
              {busy ? <Loader2 className="w-4 h-4 animate-spin" aria-hidden /> : <Trash2 className="w-4 h-4" aria-hidden />}
              Permanently delete
            </button>
            <button
              onClick={() => { setOpen(false); setConfirm(""); setError(null); }}
              disabled={busy}
              className="btn-ghost text-sm"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function PrivacyDataTab() {
  return (
    <div className="space-y-8 max-w-2xl">
      <DangerZone />
      <PrivacyPolicy />
    </div>
  );
}
