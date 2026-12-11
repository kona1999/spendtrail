import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bell, Download, ScrollText, Trash2, Loader2 } from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { AuditEvent, deleteMyAccount, downloadMyData, fetchAccountSettings, fetchAuditLog, updateAccountSettings } from "../lib/api";
import PrivacyPolicy from "../content/PrivacyPolicy";

const EVENT_LABELS: Record<string, string> = {
  LOGIN: "Signed in",
  DATA_EXPORT: "Downloaded your data",
  AI_QUERY: "Asked AI",
  CONNECTION_LINKED: "Linked a connection",
  CONNECTION_UNLINKED: "Unlinked a connection",
  STATEMENT_UPLOADED: "Uploaded a statement",
  STATEMENT_DELETED: "Deleted a statement",
};

function eventDetail(e: AuditEvent): string {
  const m = e.metadata ?? {};
  if (e.event_type === "AI_QUERY" && m.total_tokens != null) return `${m.total_tokens} tokens`;
  if (e.event_type === "STATEMENT_UPLOADED" && m.bank) {
    return [m.bank, m.statement_month].filter(Boolean).join(" · ");
  }
  if ((e.event_type === "CONNECTION_LINKED" || e.event_type === "CONNECTION_UNLINKED") && m.provider) {
    return String(m.provider);
  }
  if (e.event_type === "LOGIN" && m.ip) return String(m.ip);
  return "";
}

function AuditLogPanel() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["audit-log"],
    queryFn: () => fetchAuditLog(50, 0),
  });

  return (
    <div className="panel space-y-3">
      <div className="flex items-center gap-2">
        <ScrollText className="w-5 h-5 text-accent" aria-hidden />
        <h3 className="font-semibold">Account activity</h3>
      </div>
      <p className="text-sm text-muted">
        An append-only record of sensitive actions on your account — sign-ins,
        data exports, AI queries, connections, and statement changes.
      </p>
      {isLoading ? (
        <div className="text-sm text-muted">Loading…</div>
      ) : error ? (
        <div className="text-sm text-danger">Couldn’t load activity.</div>
      ) : !data || data.events.length === 0 ? (
        <div className="text-sm text-muted">No activity recorded yet.</div>
      ) : (
        <ul className="divide-y divide-border text-sm">
          {data.events.map((e) => (
            <li key={e.id} className="flex items-center justify-between gap-3 py-2">
              <div className="min-w-0">
                <span className="text-text">{EVENT_LABELS[e.event_type] ?? e.event_type}</span>
                {eventDetail(e) && <span className="text-muted"> — {eventDetail(e)}</span>}
              </div>
              <time className="shrink-0 text-xs text-muted" dateTime={e.created_at}>
                {new Date(e.created_at).toLocaleString()}
              </time>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ExportData() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onDownload() {
    setBusy(true);
    setError(null);
    try {
      await downloadMyData();
    } catch (err: any) {
      setError(
        err?.response?.data?.error?.message ??
          "Export failed. Please try again later.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel space-y-3">
      <div className="flex items-center gap-2">
        <Download className="w-5 h-5 text-accent" aria-hidden />
        <h3 className="font-semibold">Download my data</h3>
      </div>
      <p className="text-sm text-muted">
        Export everything SpendTrail holds about you — transactions, accounts,
        debts, goals, subscriptions, connections (no credentials), tax tags and
        AI usage — as a ZIP of JSON files. Limited to one export per day.
      </p>
      {error && <div className="text-sm text-danger">{error}</div>}
      <button
        onClick={onDownload}
        disabled={busy}
        className="btn-ghost text-sm inline-flex items-center gap-1.5"
      >
        {busy ? <Loader2 className="w-4 h-4 animate-spin" aria-hidden /> : <Download className="w-4 h-4" aria-hidden />}
        {busy ? "Preparing…" : "Download my data"}
      </button>
    </div>
  );
}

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
      window.location.href = `${import.meta.env.BASE_URL}`;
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

function DigestToggle() {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["account-settings"],
    queryFn: fetchAccountSettings,
  });
  const m = useMutation({
    mutationFn: (enabled: boolean) => updateAccountSettings({ digest_enabled: enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["account-settings"] }),
  });

  const enabled = data?.digest_enabled ?? true;

  return (
    <div className="panel space-y-3">
      <div className="flex items-center gap-2">
        <Bell className="w-5 h-5 text-accent" aria-hidden />
        <h3 className="font-semibold">Weekly AI digest</h3>
      </div>
      <p className="text-sm text-muted">
        Every Monday, SpendTrail sends a short AI-generated email summarising your
        spending from the past week — top categories, trends, and actionable tips.
        Pro plan only.
      </p>
      <div className="flex items-center gap-3">
        <button
          role="switch"
          aria-checked={enabled}
          disabled={isLoading || m.isPending}
          onClick={() => m.mutate(!enabled)}
          className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus:outline-none focus:ring-2 focus:ring-accent ${
            enabled ? "bg-accent" : "bg-border"
          } disabled:opacity-50`}
        >
          <span
            className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow ring-0 transition-transform ${
              enabled ? "translate-x-5" : "translate-x-0"
            }`}
          />
        </button>
        <span className="text-sm">
          {isLoading ? "Loading…" : enabled ? "Enabled — you'll receive weekly digests" : "Disabled — no digest emails"}
        </span>
      </div>
      {m.isError && (
        <p className="text-xs text-danger">Failed to save preference. Try again.</p>
      )}
    </div>
  );
}

export default function PrivacyDataTab() {
  return (
    <div className="space-y-8 max-w-2xl">
      <DigestToggle />
      <ExportData />
      <AuditLogPanel />
      <DangerZone />
      <PrivacyPolicy />
    </div>
  );
}
