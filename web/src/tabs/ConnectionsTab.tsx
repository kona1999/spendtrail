import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Wallet, Users, Bitcoin, Plug, RefreshCw, Trash2, ShieldCheck, type LucideIcon } from "lucide-react";
import { ConnectionInput, ConsentDisclosure } from "../lib/api";
import { usePlan } from "../hooks/usePlan";
import {
  useConnections,
  useConnectorConsent,
  useCreateConnection,
  useDeleteConnection,
  useSyncAll,
  useSyncConnection,
} from "../hooks/useConnections";

type FieldDef = {
  key: string;
  label: string;
  placeholder?: string;
  type?: string;
  optional?: boolean;
  hint?: string;
};

const PROVIDER_META: Record<string, { label: string; Icon: LucideIcon; fields: FieldDef[] }> = {
  crypto_wallet: {
    label: "Crypto wallet",
    Icon: Wallet,
    fields: [{ key: "address", label: "Public wallet address", placeholder: "0x…" }],
  },
  splitwise: {
    label: "Splitwise",
    Icon: Users,
    fields: [{
      key: "api_key",
      label: "Splitwise API key",
      type: "password",
      hint: "Use the API key from your Splitwise project detail page, not the consumer key or secret.",
    }],
  },
  crypto_exchange: {
    label: "Crypto exchange",
    Icon: Bitcoin,
    fields: [
      { key: "exchange", label: "Exchange id", placeholder: "coinbase / kraken / binance" },
      { key: "api_key", label: "API key (read-only)", type: "password" },
      { key: "secret", label: "API secret", type: "password" },
      { key: "password", label: "Passphrase (some exchanges only)", type: "password", optional: true },
    ],
  },
};

const STATUS_TINT: Record<string, string> = {
  active: "#2ecc71",
  paused: "#f39c12",
  error: "#e74c3c",
  revoked: "#8b949e",
};

function relTime(iso: string | null): string {
  if (!iso) return "never";
  const d = new Date(iso);
  const mins = Math.round((Date.now() - d.getTime()) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return d.toLocaleDateString();
}

function ApiError(e: unknown): string {
  const r = e as { response?: { data?: { error?: { message?: string } } }; message?: string };
  return r?.response?.data?.error?.message ?? r?.message ?? "Something went wrong.";
}

/** ─────────────── Add-connection form with consent ─────────────── */
function AddForm({
  providers,
  disclosures,
  onCancel,
}: {
  providers: string[];
  disclosures: ConsentDisclosure[];
  onCancel: () => void;
}) {
  const createMut = useCreateConnection();
  const [provider, setProvider] = useState<string>(providers[0] ?? "crypto_wallet");
  const [values, setValues] = useState<Record<string, string>>({});
  const [consent, setConsent] = useState(false);

  const meta = PROVIDER_META[provider];
  const disclosure = useMemo(
    () => disclosures.find((d) => d.provider === provider),
    [disclosures, provider],
  );

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const credentials: Record<string, string> = {};
    for (const f of meta.fields) {
      const v = (values[f.key] ?? "").trim();
      if (v) credentials[f.key] = v;
    }
    const input: ConnectionInput = {
      provider,
      display_name: values.display_name?.trim() || null,
      credentials: Object.keys(credentials).length ? credentials : null,
      consent,
    };
    createMut.mutate(input, { onSuccess: onCancel });
  }

  return (
    <form onSubmit={submit} className="mt-3 space-y-4">
      {/* Provider picker */}
      <div className="flex flex-wrap gap-2">
        {providers.map((p) => {
          const m = PROVIDER_META[p];
          if (!m) return null;
          const active = p === provider;
          return (
            <button
              type="button"
              key={p}
              onClick={() => {
                setProvider(p);
                setValues({});
                setConsent(false);
              }}
              className={`flex items-center gap-2 px-3 py-2 rounded-lg border text-sm transition-colors ${
                active ? "bg-accent text-white border-accent" : "border-border text-muted hover:border-accent"
              }`}
            >
              <m.Icon className="w-4 h-4" strokeWidth={1.75} aria-hidden />
              {m.label}
            </button>
          );
        })}
      </div>

      {/* Consent disclosure */}
      {disclosure && (
        <div className="rounded-xl border border-border p-4 text-sm space-y-2 card-subtle">
          <div className="flex items-center gap-2 font-semibold">
            <ShieldCheck className="w-4 h-4 text-accent" aria-hidden /> Before you connect
          </div>
          <div>
            <div className="text-xs text-muted uppercase tracking-wide mb-0.5">SpendTrail will access</div>
            <ul className="list-disc list-inside text-muted">
              {disclosure.accesses.map((a) => <li key={a}>{a}</li>)}
            </ul>
          </div>
          <div>
            <div className="text-xs text-muted uppercase tracking-wide mb-0.5">And store</div>
            <ul className="list-disc list-inside text-muted">
              {disclosure.stores.map((s) => <li key={s}>{s}</li>)}
            </ul>
          </div>
          <p className="text-muted italic">{disclosure.note}</p>
        </div>
      )}

      {/* Credential fields */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <label className="block md:col-span-2">
          <div className="text-xs text-muted mb-1">Nickname (optional)</div>
          <input
            value={values.display_name ?? ""}
            onChange={(e) => setValues({ ...values, display_name: e.target.value })}
            className="w-full"
            placeholder={`My ${meta.label}`}
          />
        </label>
        {meta.fields.map((f) => (
          <label className="block" key={f.key}>
            <div className="text-xs text-muted mb-1">
              {f.label}
              {!f.optional && " *"}
            </div>
            <input
              type={f.type ?? "text"}
              required={!f.optional}
              autoComplete="off"
              value={values[f.key] ?? ""}
              onChange={(e) => setValues({ ...values, [f.key]: e.target.value })}
              className="w-full"
              placeholder={f.placeholder}
            />
            {f.hint && <div className="text-xs text-muted mt-1">{f.hint}</div>}
          </label>
        ))}
      </div>

      {/* Consent gate */}
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          checked={consent}
          onChange={(e) => setConsent(e.target.checked)}
          className="mt-1"
        />
        <span className="text-muted">
          I understand what data SpendTrail will access and store, and I consent to linking this account.
        </span>
      </label>

      {createMut.isError && <div className="text-danger text-sm">{ApiError(createMut.error)}</div>}

      <div className="flex gap-2">
        <button type="submit" disabled={!consent || createMut.isPending} className="btn-primary">
          {createMut.isPending ? "Linking…" : "Link account"}
        </button>
        <button type="button" onClick={onCancel} className="btn-ghost">
          Cancel
        </button>
      </div>
    </form>
  );
}

/** ─────────────── Pro upsell (Free users) ─────────────── */
function ProGate() {
  return (
    <div className="panel text-center py-12 space-y-3">
      <Plug className="w-8 h-8 mx-auto text-accent" strokeWidth={1.5} aria-hidden />
      <div className="text-lg font-semibold">External connectors are a Pro feature</div>
      <p className="text-muted max-w-md mx-auto">
        Auto-sync Splitwise and your crypto wallets &amp; exchanges straight into your dashboard and net
        worth. Upgrade to Pro to link accounts.
      </p>
      <Link to="/pricing" className="btn-primary inline-block">
        See Pro plans →
      </Link>
    </div>
  );
}

export default function ConnectionsTab() {
  const planQ = usePlan();
  const isPro = planQ.data?.plan === "pro";

  const q = useConnections();
  const consentQ = useConnectorConsent();
  const deleteMut = useDeleteConnection();
  const syncMut = useSyncConnection();
  const syncAllMut = useSyncAll();
  const [adding, setAdding] = useState(false);

  if (planQ.isLoading) return <div className="panel text-muted">Loading…</div>;
  if (!isPro) return <ProGate />;

  const connections = q.data?.connections ?? [];
  const providers = q.data?.providers ?? Object.keys(PROVIDER_META);

  return (
    <div className="space-y-4">
      <section className="panel space-y-3">
        <div className="flex items-center gap-2 flex-wrap">
          <div>
            <h2 className="text-lg font-semibold flex items-center gap-2">
              <Plug className="w-5 h-5 text-accent" strokeWidth={1.75} aria-hidden /> Connections
            </h2>
            <p className="text-muted text-sm">Link Splitwise and crypto accounts to auto-sync them.</p>
          </div>
          <div className="ml-auto flex gap-2">
            {connections.length > 0 && (
              <button
                onClick={() => syncAllMut.mutate()}
                disabled={syncAllMut.isPending}
                className="btn-ghost text-sm"
              >
                <RefreshCw className={`w-4 h-4 mr-1 inline ${syncAllMut.isPending ? "animate-spin" : ""}`} />
                {syncAllMut.isPending ? "Syncing…" : "Sync all"}
              </button>
            )}
            <button onClick={() => setAdding((v) => !v)} className="btn-primary text-sm">
              {adding ? "✕ Cancel" : "+ Add connection"}
            </button>
          </div>
        </div>

        {adding && (
          <AddForm
            providers={providers}
            disclosures={consentQ.data ?? []}
            onCancel={() => setAdding(false)}
          />
        )}

        {syncAllMut.isSuccess && !syncAllMut.isPending && (
          <div className="text-sm text-muted">
            Synced — {syncAllMut.data.ok} ok, {syncAllMut.data.failed} failed.
          </div>
        )}
      </section>

      {q.isLoading ? (
        <div className="panel text-muted">Loading connections…</div>
      ) : q.error ? (
        <div className="panel text-danger">Failed to load connections: {ApiError(q.error)}</div>
      ) : connections.length === 0 ? (
        <div className="panel text-muted text-center py-12">
          No connections yet. Click <span className="text-text">+ Add connection</span> to link your first account.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {connections.map((c) => {
            const meta = PROVIDER_META[c.provider];
            const Icon = meta?.Icon ?? Plug;
            const tint = STATUS_TINT[c.status] ?? "#8b949e";
            const syncingThis = syncMut.isPending && syncMut.variables === c.id;
            const deletingThis = deleteMut.isPending && deleteMut.variables === c.id;
            const unlinkError = deleteMut.isError && deleteMut.variables === c.id
              ? ApiError(deleteMut.error)
              : null;
            return (
              <div key={c.id} className="card-subtle rounded-xl p-4" style={{ borderLeft: `3px solid ${tint}` }}>
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-2 min-w-0">
                    <Icon className="w-5 h-5 shrink-0 text-accent" strokeWidth={1.75} aria-hidden />
                    <div className="min-w-0">
                      <div className="font-semibold truncate">{c.display_name || meta?.label || c.provider}</div>
                      <div className="text-xs text-muted">{meta?.label ?? c.provider}</div>
                    </div>
                  </div>
                  <span
                    className="px-2 py-0.5 rounded-full text-xs font-semibold shrink-0"
                    style={{ background: `${tint}22`, color: tint, border: `1px solid ${tint}55` }}
                  >
                    {c.status.toUpperCase()}
                  </span>
                </div>

                <div className="mt-3 text-xs text-muted">Last synced: {relTime(c.last_synced_at)}</div>
                {c.last_error && (
                  <div className="mt-1 text-xs text-danger line-clamp-2">⚠ {c.last_error}</div>
                )}
                {unlinkError && (
                  <div className="mt-1 text-xs text-danger line-clamp-2">Unlink failed: {unlinkError}</div>
                )}

                <div className="mt-3 flex gap-2">
                  <button
                    onClick={() => syncMut.mutate(c.id)}
                    disabled={syncingThis}
                    className="btn-ghost text-xs"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 mr-1 inline ${syncingThis ? "animate-spin" : ""}`} />
                    {syncingThis ? "Syncing…" : "Sync now"}
                  </button>
                  <button
                    onClick={() => {
                      if (confirm(`Unlink "${c.display_name || meta?.label || c.provider}"? Its imported data will be removed.`)) {
                        deleteMut.reset();
                        deleteMut.mutate(c.id);
                      }
                    }}
                    disabled={deletingThis}
                    className="btn-ghost text-xs text-danger"
                  >
                    <Trash2 className="w-3.5 h-3.5 mr-1 inline" />
                    {deletingThis ? "Unlinking..." : "Unlink"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
