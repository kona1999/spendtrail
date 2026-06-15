import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  Bitcoin,
  Building2,
  CheckCircle2,
  Clock3,
  Eye,
  EyeOff,
  Globe,
  KeyRound,
  Landmark,
  Plus,
  Plug,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Users,
  Wallet,
  X,
  type LucideIcon,
} from "lucide-react";
import { Connection, ConnectionInput, ConsentDisclosure, LOOKBACK_OPTIONS } from "../lib/api";
import { usePlan } from "../hooks/usePlan";
import {
  useConnections,
  useConnectorConsent,
  useCreateConnection,
  useDeleteConnection,
  useSyncAll,
  useSyncConnection,
  useUpdateLookback,
} from "../hooks/useConnections";
import PlaidLink from "../components/PlaidLink";

type FieldDef = {
  key: string;
  label: string;
  placeholder?: string;
  type?: string;
  optional?: boolean;
  hint?: string;
};

type ProviderMeta = { label: string; Icon: LucideIcon; fields: FieldDef[]; region: string; description?: string };

const PROVIDER_META: Record<string, ProviderMeta> = {
  plaid_bank: {
    label: "Bank account (Plaid)",
    Icon: Building2,
    fields: [],
    region: "US/CA",
    description: "US and Canadian banks via Plaid — Chase, BofA, Wells Fargo, TD, and 12,000+ others.",
  },
  crypto_wallet: {
    label: "Crypto wallet",
    Icon: Wallet,
    fields: [{ key: "address", label: "Public wallet address", placeholder: "0x…" }],
    region: "Global",
    description: "Track Ethereum, Polygon, or other EVM wallet balances. No private key required.",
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
    region: "Global",
    description: "Import shared expenses and settle net balances from Splitwise.",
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
    region: "Global",
    description: "Connect a crypto exchange with a read-only API key to import trades and balances.",
  },
  salt_edge: {
    label: "European bank (Salt Edge)",
    Icon: Globe,
    fields: [],
    region: "UK/EU",
    description: "UK and European banks via Salt Edge open banking — 5,000+ institutions across 50+ countries.",
  },
  india_aa: {
    label: "Indian bank (AA)",
    Icon: Landmark,
    fields: [
      { key: "mobile", label: "Mobile number linked to your bank", placeholder: "+91 9876543210" },
      { key: "fip_ids", label: "Banks to connect", placeholder: "HDFC-FIP, ICICI-FIP, SBI-FIP", optional: true,
        hint: "Comma-separated FIP IDs. Leave blank to connect all three major banks." },
    ],
    region: "India",
    description: "HDFC, ICICI, SBI, Axis, Kotak and many more via the RBI Account Aggregator framework.",
  },
};

const REGIONS = ["All", "US/CA", "UK/EU", "India", "Global"] as const;
type Region = typeof REGIONS[number];

const STATUS_META: Record<string, { tint: string; label: string; Icon: LucideIcon }> = {
  active: { tint: "#2ecc71", label: "Active", Icon: CheckCircle2 },
  paused: { tint: "#f39c12", label: "Paused", Icon: Clock3 },
  error: { tint: "#e74c3c", label: "Needs attention", Icon: AlertCircle },
  pending_expiration: { tint: "#f39c12", label: "Session expiring", Icon: Clock3 },
  revoked: { tint: "#8b949e", label: "Revoked", Icon: AlertCircle },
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

function SummaryTile({
  label,
  value,
  tone = "default",
}: {
  label: string;
  value: string | number;
  tone?: "default" | "good" | "bad";
}) {
  const toneClass = tone === "good" ? "text-success" : tone === "bad" ? "text-danger" : "text-text";
  return (
    <div className="rounded-lg border border-border bg-bg px-4 py-3">
      <div className="text-[10px] font-semibold uppercase tracking-widest text-muted">{label}</div>
      <div className={`mt-1 text-2xl font-bold tnum ${toneClass}`}>{value}</div>
    </div>
  );
}

/** ─────────────── Credential input with show/hide toggle (P014) ─────────────── */
function CredentialField({
  field,
  value,
  onChange,
}: {
  field: FieldDef;
  value: string;
  onChange: (v: string) => void;
}) {
  const [reveal, setReveal] = useState(false);
  const isSecret = (field.type ?? "text") === "password";
  // Secret fields render masked by default; the eye toggle flips to plain text.
  const inputType = isSecret && !reveal ? "password" : "text";

  return (
    <label className="block">
      <div className="text-xs text-muted mb-1">
        {field.label}
        {!field.optional && " *"}
      </div>
      <div className="relative">
        <input
          type={inputType}
          required={!field.optional}
          autoComplete="off"
          autoCorrect="off"
          spellCheck={false}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className={`w-full ${isSecret ? "pr-10" : ""}`}
          placeholder={field.placeholder}
        />
        {isSecret && (
          <button
            type="button"
            onClick={() => setReveal((r) => !r)}
            tabIndex={-1}
            aria-label={reveal ? "Hide value" : "Show value"}
            title={reveal ? "Hide" : "Show"}
            className="absolute inset-y-0 right-0 flex items-center px-3 text-muted hover:text-text"
          >
            {reveal ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
          </button>
        )}
      </div>
      {field.hint && <div className="text-xs text-muted mt-1">{field.hint}</div>}
    </label>
  );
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
    <form onSubmit={submit} className="mt-4 space-y-4 rounded-lg border border-border bg-bg p-4">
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
                active ? "bg-accent text-white border-accent" : "border-border bg-panel text-muted hover:border-accent"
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
        <div className="rounded-lg border border-border p-4 text-sm space-y-2 card-subtle">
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
          <CredentialField
            key={f.key}
            field={f}
            value={values[f.key] ?? ""}
            onChange={(v) => setValues({ ...values, [f.key]: v })}
          />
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
          <Plug className="h-4 w-4" aria-hidden />
          {createMut.isPending ? "Linking..." : "Link account"}
        </button>
        <button type="button" onClick={onCancel} className="btn-ghost">
          <X className="h-4 w-4" aria-hidden />
          Cancel
        </button>
      </div>
    </form>
  );
}

/** ─────────────── Per-connection history-depth cap (P009) ─────────────── */
function HistoryDepth({ connection }: { connection: Connection }) {
  const mut = useUpdateLookback();
  return (
    <label className="ml-auto flex items-center gap-2 text-xs text-muted">
      <span className="whitespace-nowrap">History depth</span>
      <select
        value={connection.sync_lookback_days}
        disabled={mut.isPending}
        onChange={(e) => mut.mutate({ id: connection.id, days: Number(e.target.value) })}
        className="text-xs"
        title="How far back to pull transactions on first sync. Lower keeps less data."
      >
        {LOOKBACK_OPTIONS.map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
      {mut.isError && <span className="text-danger">{ApiError(mut.error)}</span>}
    </label>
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

type AddMode = "none" | "plaid" | "other";

export default function ConnectionsTab() {
  const planQ = usePlan();
  const isPro = planQ.data?.plan === "pro";

  const q = useConnections();
  const consentQ = useConnectorConsent();
  const deleteMut = useDeleteConnection();
  const syncMut = useSyncConnection();
  const syncAllMut = useSyncAll();
  const [region, setRegion] = useState<Region>("All");
  // After an OAuth bank bounces the user back, the page reloads fresh — re-open
  // the Plaid panel so PlaidLink can resume the in-flight Link session.
  const [addMode, setAddMode] = useState<AddMode>(
    typeof window !== "undefined" && window.location.search.includes("oauth_state_id=")
      ? "plaid"
      : "none",
  );

  if (planQ.isLoading) return <div className="panel text-muted">Loading…</div>;
  if (!isPro) return <ProGate />;

  const connections = q.data?.connections ?? [];
  const allProviders = (q.data?.providers ?? Object.keys(PROVIDER_META)).filter(
    (p) => p !== "plaid_bank",
  );
  const providers = region === "All"
    ? allProviders
    : allProviders.filter((p) => PROVIDER_META[p]?.region === region);
  const activeCount = connections.filter((c) => c.status === "active").length;
  const errorCount = connections.filter((c) => c.status === "error").length;
  const lastSynced = connections
    .map((c) => c.last_synced_at)
    .filter((v): v is string => Boolean(v))
    .sort()
    .at(-1) ?? null;

  return (
    <div className="space-y-5">
      <section className="panel space-y-4">
        <div className="flex items-start gap-4">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg bg-accent/10 text-accent">
            <Plug className="h-5 w-5" strokeWidth={1.75} aria-hidden />
          </div>
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-widest text-muted">Automation</div>
            <h2 className="mt-1 text-xl font-semibold">Connections</h2>
            <p className="mt-1 text-sm text-muted">Linked providers sync shared expenses and balances into SpendTrail.</p>
          </div>
          <div className="ml-auto flex shrink-0 flex-wrap gap-2">
            {connections.length > 0 && (
              <button
                onClick={() => syncAllMut.mutate()}
                disabled={syncAllMut.isPending}
                className="btn-ghost text-sm"
              >
                <RefreshCw className={`h-4 w-4 ${syncAllMut.isPending ? "animate-spin" : ""}`} aria-hidden />
                {syncAllMut.isPending ? "Syncing..." : "Sync all"}
              </button>
            )}
            <button
              onClick={() => setAddMode(addMode === "plaid" ? "none" : "plaid")}
              className="btn-primary text-sm"
            >
              {addMode === "plaid" ? <X className="h-4 w-4" aria-hidden /> : <Building2 className="h-4 w-4" aria-hidden />}
              {addMode === "plaid" ? "Cancel" : "Connect Bank Account"}
            </button>
            <button
              onClick={() => setAddMode(addMode === "other" ? "none" : "other")}
              className="btn-ghost text-sm"
            >
              {addMode === "other" ? <X className="h-4 w-4" aria-hidden /> : <Plus className="h-4 w-4" aria-hidden />}
              {addMode === "other" ? "Cancel" : "Other"}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <SummaryTile label="Linked" value={connections.length} />
          <SummaryTile label="Active" value={activeCount} tone="good" />
          <SummaryTile label="Attention" value={errorCount} tone={errorCount ? "bad" : "default"} />
        </div>

        {addMode === "plaid" && (
          <PlaidLink onDone={() => setAddMode("none")} onCancel={() => setAddMode("none")} />
        )}

        {addMode === "other" && (
          <div className="space-y-3">
            <div className="flex flex-wrap gap-1.5">
              {REGIONS.map((r) => (
                <button
                  key={r}
                  onClick={() => setRegion(r)}
                  className={`text-xs px-3 py-1 rounded-full border transition-colors ${
                    region === r
                      ? "bg-accent text-white border-accent"
                      : "border-border text-muted hover:text-text"
                  }`}
                >
                  {r}
                </button>
              ))}
            </div>
            <AddForm
              providers={providers}
              disclosures={consentQ.data ?? []}
              onCancel={() => setAddMode("none")}
            />
          </div>
        )}

        {syncAllMut.isSuccess && !syncAllMut.isPending && (
          <div className="rounded-lg border border-border bg-bg px-3 py-2 text-sm text-muted">
            Synced: {syncAllMut.data.ok} ok, {syncAllMut.data.failed} failed.
          </div>
        )}
      </section>

      {q.isLoading ? (
        <div className="panel text-muted">Loading connections…</div>
      ) : q.error ? (
        <div className="panel text-danger">Failed to load connections: {ApiError(q.error)}</div>
      ) : connections.length === 0 ? (
        <div className="panel text-center py-12">
          <Plug className="mx-auto h-8 w-8 text-accent" strokeWidth={1.75} aria-hidden />
          <div className="mt-3 font-semibold">No linked providers</div>
          <div className="mt-1 text-sm text-muted">Add a connection to start syncing external balances and shared spend.</div>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">Linked accounts</h3>
            <div className="text-xs text-muted">Last sync: {relTime(lastSynced)}</div>
          </div>
          {connections.map((c) => {
            const meta = PROVIDER_META[c.provider];
            const Icon = meta?.Icon ?? Plug;
            const status = STATUS_META[c.status] ?? STATUS_META.revoked;
            const StatusIcon = status.Icon;
            const tint = status.tint;
            const syncingThis = syncMut.isPending && syncMut.variables === c.id;
            const deletingThis = deleteMut.isPending && deleteMut.variables === c.id;
            const unlinkError = deleteMut.isError && deleteMut.variables === c.id
              ? ApiError(deleteMut.error)
              : null;
            return (
              <div key={c.id} className="rounded-lg border border-border bg-panel p-4 shadow-sm shadow-slate-900/5">
                <div className="grid grid-cols-[1fr_auto] gap-4">
                  <div className="flex min-w-0 items-start gap-3">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 text-accent">
                      <Icon className="h-5 w-5" strokeWidth={1.75} aria-hidden />
                    </div>
                    <div className="min-w-0 space-y-1">
                      <div className="font-semibold truncate">{c.display_name || meta?.label || c.provider}</div>
                      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                        <span>{meta?.label ?? c.provider}</span>
                        <span className="h-1 w-1 rounded-full bg-muted/50" aria-hidden />
                        <span>Last synced {relTime(c.last_synced_at)}</span>
                        {c.has_credentials && (
                          <>
                            <span className="h-1 w-1 rounded-full bg-muted/50" aria-hidden />
                            <span
                              className="inline-flex items-center gap-1"
                              title="Credentials are stored encrypted and never displayed. Unlink and re-link to change them."
                            >
                              <KeyRound className="h-3 w-3" aria-hidden />
                              ••••••••
                            </span>
                          </>
                        )}
                      </div>
                    </div>
                  </div>
                  <span
                    className="inline-flex h-fit shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold"
                    style={{ background: `${tint}22`, color: tint, border: `1px solid ${tint}55` }}
                  >
                    <StatusIcon className="h-3.5 w-3.5" aria-hidden />
                    {status.label}
                  </span>
                </div>

                {c.last_error && (
                  <div className="mt-3 rounded-lg border border-danger/25 bg-danger/10 px-3 py-2 text-sm text-danger">
                    {c.last_error}
                  </div>
                )}
                {unlinkError && (
                  <div className="mt-3 rounded-lg border border-danger/25 bg-danger/10 px-3 py-2 text-sm text-danger">
                    Unlink failed: {unlinkError}
                  </div>
                )}

                <div className="mt-3 flex gap-2">
                  <button
                    onClick={() => syncMut.mutate(c.id)}
                    disabled={syncingThis}
                    className={c.status === "error" ? "btn-primary text-xs" : "btn-ghost text-xs"}
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${syncingThis ? "animate-spin" : ""}`} aria-hidden />
                    {syncingThis ? "Syncing..." : c.status === "error" ? "Try sync" : "Sync now"}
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
                    <Trash2 className="h-3.5 w-3.5" aria-hidden />
                    {deletingThis ? "Unlinking..." : "Unlink"}
                  </button>
                  {c.provider === "plaid_bank" && <HistoryDepth connection={c} />}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
