import axios from "axios";
import { supabase } from "./supabase";
import { DEMO } from "../demo/mode";

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? "/api",
});

if (DEMO) {
  // Static demo: answer every request from the bundled sample dataset.
  // Lazy-loaded so the fixtures never ship in a normal build.
  const load = import("../demo/adapter");
  api.defaults.adapter = async (config) => (await load).demoAdapter(config);
}

api.interceptors.request.use(async (config) => {
  if (DEMO) return config;
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  if (token) {
    config.headers.set("Authorization", `Bearer ${token}`);
  }
  return config;
});

export type GoldRow = Record<string, string | number | null>;
export type GoldResponse = { view: string; rows: GoldRow[]; count: number };

export async function fetchGold(
  view: string,
  months?: string[],
): Promise<GoldResponse> {
  const params = new URLSearchParams();
  (months ?? []).forEach((m) => params.append("months", m));
  const { data } = await api.get<GoldResponse>(`/gold/${view}`, { params });
  return data;
}

export type BudgetMap = { budgets: Record<string, number> };

export type BudgetActualRow = {
  category: string;
  budget: number;
  actual: number;
  variance: number;
  pct_used: number;
  status: "On Track" | "Near Limit" | "Over Budget" | "No Budget";
  rollover_enabled: boolean;
  rollover_amount: number;
};

export type RolloverData = Record<
  string,
  { rollover_enabled: boolean; rollover_amount: number }
>;

export async function fetchRollover(): Promise<RolloverData> {
  const { data } = await api.get<{ rollover: RolloverData }>("/budget/rollover");
  return data.rollover;
}

export async function setRollover(
  category: string,
  enabled: boolean,
): Promise<void> {
  await api.patch(`/budget/rollover/${category}`, { enabled });
}

export async function applyRollover(month?: string): Promise<void> {
  await api.post("/budget/rollover/apply", null, { params: month ? { month } : {} });
}

export async function fetchBudgets(): Promise<BudgetMap> {
  const { data } = await api.get<BudgetMap>("/budget");
  return data;
}

export async function saveBudgets(budgets: Record<string, number>): Promise<BudgetMap> {
  const { data } = await api.put<BudgetMap>("/budget", { budgets });
  return data;
}

export async function fetchBudgetActuals(months: string[]): Promise<BudgetActualRow[]> {
  const params = new URLSearchParams();
  months.forEach((m) => params.append("months", m));
  const { data } = await api.get<BudgetActualRow[]>("/budget/actuals", { params });
  return data;
}

export type FiftyThirtyTwenty = {
  by_bucket: { Needs: number; Wants: number; Savings: number };
  pct: { Needs: number; Wants: number; Savings: number };
  rule_target: { Needs: number; Wants: number; Savings: number };
  category_map: Record<string, "Needs" | "Wants" | "Savings">;
  total_spend: number;
  has_income: boolean;
};

export async function fetch503020(months?: string[]): Promise<FiftyThirtyTwenty> {
  const params = new URLSearchParams();
  (months ?? []).forEach((m) => params.append("months", m));
  const { data } = await api.get<FiftyThirtyTwenty>("/analytics/503020", { params });
  return data;
}

export type HealthComponent = { raw: number; weighted: number; weight: number };
export type HealthScore = {
  score: number;
  grade: "A" | "B" | "C" | "D" | "F";
  components: Record<string, HealthComponent>;
  insights: string[];
  emergency_fund_months: number;
  debt_to_income_pct: number;
};

export async function fetchHealthScore(nMonths = 3): Promise<HealthScore> {
  const { data } = await api.get<HealthScore>("/analytics/health_score", {
    params: { n_months: nMonths },
  });
  return data;
}

export type GoalProgress = {
  id: string;
  goal_type: "spending_limit" | "savings_target" | "debt_payoff";
  name: string | null;
  category: string;
  amount: number;
  timeframe_months: number;
  timeframe_label: string;
  start_date: string;
  end_date: string;
  created_at: string;
  actual: number;
  remaining: number;
  pct_used: number;
  status: string;
  linked_debt_id?: string | null;
  months_remaining?: number | null;
  payoff_date?: string | null;
  projected_schedule?: { month: string; balance: number }[] | null;
};

export type GoalsResponse = {
  spending_limits: GoalProgress[];
  savings_targets: GoalProgress[];
  debt_payoffs: GoalProgress[];
  summary: {
    total: number;
    on_track: number;
    at_risk: number;
    savings_targets: number;
    debt_payoffs: number;
  };
};

export type GoalsMeta = {
  categories: string[];
  spending_timeframes: Record<string, number>;
  savings_timeframes: Record<string, number>;
};

export async function fetchGoals(): Promise<GoalsResponse> {
  const { data } = await api.get<GoalsResponse>("/goals");
  return data;
}

export async function fetchGoalsMeta(): Promise<GoalsMeta> {
  const { data } = await api.get<GoalsMeta>("/goals/meta");
  return data;
}

export async function createSpendingGoal(payload: {
  category: string;
  amount: number;
  timeframe_label: string;
}): Promise<GoalProgress> {
  const { data } = await api.post<GoalProgress>("/goals/spending", payload);
  return data;
}

export async function createSavingsGoal(payload: {
  name: string;
  amount: number;
  timeframe_label: string;
}): Promise<GoalProgress> {
  const { data } = await api.post<GoalProgress>("/goals/savings", payload);
  return data;
}

export async function createDebtPayoffGoal(payload: {
  linked_debt_id: string;
}): Promise<GoalProgress> {
  const { data } = await api.post<GoalProgress>("/goals/debt-payoff", payload);
  return data;
}

export async function deleteGoal(id: string): Promise<void> {
  await api.delete(`/goals/${id}`);
}

export type IngestResult = {
  bank: string;
  statement_month: string;
  transactions_count: number;
  gold_views: string[];
  duplicate: { id: string; bank: string; statement_month: string } | null;
};

export type UploadEntry = {
  id: string;
  bank: string;
  statement_month: string;
  transaction_count: number;
  uploaded_at: string;
  use_azure: boolean;
};

export type IngestJobStatus = {
  id: string;
  status: "queued" | "running" | "done" | "error";
  bank: string | null;
  statement_month: string | null;
  transactions_count: number | null;
  duplicate: { id: string; bank: string; statement_month: string } | null;
  error: string | null;
};

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

// POST /ingest returns either 200 (inline pipeline → full IngestResult) or 202
// (async worker → {job_id}). In the async case we poll the job to completion and
// resolve with the same IngestResult shape, so callers don't care which ran.
export async function ingestPdf(
  file: File,
  overwrite = false,
): Promise<IngestResult> {
  const form = new FormData();
  form.append("file", file);
  const resp = await api.post<IngestResult | { job_id: string; status: string }>(
    "/ingest",
    form,
    { params: { overwrite } },
  );

  if (resp.status !== 202) {
    return resp.data as IngestResult;
  }

  const { job_id } = resp.data as { job_id: string };
  const deadline = Date.now() + 10 * 60_000; // 10 min ceiling
  for (;;) {
    const { data: job } = await api.get<IngestJobStatus>(`/ingest/jobs/${job_id}`);
    if (job.status === "done") {
      return {
        bank: job.bank ?? "",
        statement_month: job.statement_month ?? "",
        transactions_count: job.transactions_count ?? 0,
        gold_views: [],
        duplicate: job.duplicate,
      };
    }
    if (job.status === "error") {
      throw new Error(job.error || "Ingestion failed");
    }
    if (Date.now() > deadline) {
      throw new Error("Ingestion is taking longer than expected — check back shortly.");
    }
    await sleep(1500);
  }
}

export async function fetchUploads(): Promise<UploadEntry[]> {
  const { data } = await api.get<UploadEntry[]>("/ingest/uploads");
  return data;
}

export async function deleteUpload(id: string): Promise<void> {
  await api.delete(`/ingest/uploads/${id}`);
}

// ── Accounts ──────────────────────────────────────────────────────────
export const ACCOUNT_TYPES = [
  "checking",
  "savings",
  "credit_card",
  "investment",
  "other",
] as const;
export type AccountType = (typeof ACCOUNT_TYPES)[number];

export type Account = {
  id: string;
  bank: string;
  account_type: AccountType;
  last4: string | null;
  nickname: string;
  current_balance: number;
  balance_updated_at: string;
  created_at: string;
};

export type AccountList = { accounts: Account[]; total_net_worth: number };

export type AccountInput = {
  bank: string;
  account_type: AccountType;
  last4?: string | null;
  nickname?: string | null;
  current_balance: number;
};

export async function fetchAccounts(): Promise<AccountList> {
  const { data } = await api.get<AccountList>("/accounts");
  return data;
}

export async function createAccount(payload: AccountInput): Promise<Account> {
  const { data } = await api.post<Account>("/accounts", payload);
  return data;
}

export async function updateAccount(
  id: string,
  patch: Partial<AccountInput>,
): Promise<Account> {
  const { data } = await api.patch<Account>(`/accounts/${id}`, patch);
  return data;
}

export async function deleteAccount(id: string): Promise<void> {
  await api.delete(`/accounts/${id}`);
}

// ── Debts ─────────────────────────────────────────────────────────────
export const DEBT_TYPES = [
  "home",
  "car",
  "personal",
  "credit_card",
  "student",
  "other",
] as const;
export type DebtType = (typeof DEBT_TYPES)[number];

export type Debt = {
  id: string;
  name: string;
  debt_type: DebtType;
  lender: string;
  principal_amount: number;
  current_balance: number;
  interest_rate_pct: number;
  emi_amount: number;
  emi_due_day: number | null;
  start_date: string | null;
  tenure_months: number | null;
  notes: string;
  balance_updated_at: string;
  created_at: string;
};

export type DebtList = {
  debts: Debt[];
  total_outstanding: number;
  total_monthly_emi: number;
};

export type DebtInput = {
  name: string;
  debt_type: DebtType;
  lender?: string | null;
  principal_amount?: number;
  current_balance?: number;
  interest_rate_pct?: number;
  emi_amount?: number;
  emi_due_day?: number | null;
  notes?: string | null;
};

export async function fetchDebts(): Promise<DebtList> {
  const { data } = await api.get<DebtList>("/debts");
  return data;
}

export async function createDebt(payload: DebtInput): Promise<Debt> {
  const { data } = await api.post<Debt>("/debts", payload);
  return data;
}

export async function updateDebt(
  id: string,
  patch: Partial<DebtInput>,
): Promise<Debt> {
  const { data } = await api.patch<Debt>(`/debts/${id}`, patch);
  return data;
}

export async function deleteDebt(id: string): Promise<void> {
  await api.delete(`/debts/${id}`);
}

// ── Alerts ────────────────────────────────────────────────────────────
export type BudgetAlert = {
  category: string;
  severity: "near" | "over";
  budget: number;
  actual: number;
  pct_used: number;
  overspend: number;
  message: string;
  year_month: string;
};

export type AlertsResponse = {
  year_month: string;
  summary: { over: number; near: number; total: number };
  alerts: BudgetAlert[];
};

export async function fetchAlerts(month?: string): Promise<AlertsResponse> {
  const params: Record<string, string> = {};
  if (month) params.month = month;
  const { data } = await api.get<AlertsResponse>("/alerts", { params });
  return data;
}

// ── Forecast ──────────────────────────────────────────────────────────
export type ForecastStatus = "under" | "pace" | "over" | "no_budget";

export type Forecast = {
  year_month: string;
  day_of_month: number;
  days_in_month: number;
  confidence: "low" | "medium" | "high";
  weighting: Record<string, number>;
  total: {
    mtd: number;
    baseline: number;
    pace: number;
    projected: number;
    budget: number;
    status: ForecastStatus;
    seasonal_adjustment_pct?: number | null;
  };
  categories: Array<{
    category: string;
    mtd: number;
    baseline: number;
    pace: number;
    projected: number;
    budget: number;
    status: ForecastStatus;
    seasonal_adjustment_pct?: number | null;
  }>;
};

export async function fetchForecast(month?: string): Promise<Forecast> {
  const params: Record<string, string> = {};
  if (month) params.month = month;
  const { data } = await api.get<Forecast>("/forecast", { params });
  return data;
}

// ── Net worth ─────────────────────────────────────────────────────────
export type NetWorthEntry = {
  name: string;
  type: string;
  amount: number;
  source: string;
};

export type NetWorth = {
  net_worth: number;
  assets_total: number;
  liabilities_total: number;
  assets: NetWorthEntry[];
  liabilities: NetWorthEntry[];
  has_data: boolean;
};

export async function fetchNetWorth(): Promise<NetWorth> {
  const { data } = await api.get<NetWorth>("/analytics/net_worth");
  return data;
}

// ── Card accounts ─────────────────────────────────────────────────────
export type CardAccount = {
  bank: string;
  nickname: string | null;
  credit_limit: number | null;
  statement_balance: number | null;
  min_payment: number | null;
  payment_due_date: string | null; // "YYYY-MM-DD"
  available_credit: number | null;
  statement_month: string | null;
};

export async function fetchCardAccounts(): Promise<CardAccount[]> {
  const { data } = await api.get<CardAccount[]>("/card-accounts");
  return data;
}

// ── Exports ───────────────────────────────────────────────────────────
// Downloads stream through axios as a blob so the Authorization header is
// attached (a plain <a href> would skip the JWT interceptor).
async function downloadBlob(
  path: string,
  params: Record<string, string | string[]>,
  fallbackName: string,
): Promise<void> {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (Array.isArray(v)) v.forEach((item) => search.append(k, item));
    else search.append(k, v);
  });
  const { data, headers } = await api.get(`${path}?${search.toString()}`, {
    responseType: "blob",
  });
  const disposition = String(headers["content-disposition"] ?? "");
  const match = disposition.match(/filename="?([^"]+)"?/);
  const name = match?.[1] ?? fallbackName;

  const url = URL.createObjectURL(data as Blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function downloadTransactionsXlsx(months?: string[]): Promise<void> {
  await downloadBlob(
    "/exports/transactions.xlsx",
    months?.length ? { months } : {},
    "transactions.xlsx",
  );
}

export async function downloadSummaryPdf(
  months?: string[],
  currency?: string,
): Promise<void> {
  const params: Record<string, string | string[]> = {};
  if (months?.length) params.months = months;
  if (currency) params.currency = currency;
  await downloadBlob("/exports/summary.pdf", params, "summary.pdf");
}

/** GDPR data portability (P010) — full account export as a ZIP of JSON files. */
export async function downloadMyData(): Promise<void> {
  await downloadBlob("/account/export", {}, "spendtrail-export.zip");
}

// ── Audit log (P011) ──────────────────────────────────────────────────────
export type AuditEvent = {
  id: string;
  event_type: string;
  metadata: Record<string, unknown>;
  created_at: string;
};

export type AuditLog = {
  events: AuditEvent[];
  total: number;
  limit: number;
  offset: number;
};

/** Record a LOGIN audit event — called once per browser session after sign-in. */
export async function recordLoginEvent(): Promise<void> {
  await api.post("/account/audit/login");
}

export async function fetchAuditLog(limit = 50, offset = 0): Promise<AuditLog> {
  const { data } = await api.get<AuditLog>("/account/audit-log", {
    params: { limit, offset },
  });
  return data;
}

// ── Manual transactions ───────────────────────────────────────────────
export type ManualType = "income" | "expense";

export type ManualMeta = {
  income_categories: string[];
  expense_categories: string[];
  payment_modes: string[];
};

export type ManualTxn = {
  id: string;
  date: string;
  description: string;
  amount: number;
  category: string;
  transaction_type: ManualType;
  payment_mode: string;
  created_at: string;
};

export type ManualList = {
  transactions: ManualTxn[];
  total_income: number;
  total_expense: number;
};

export type ManualInput = {
  date: string;
  description: string;
  amount: number;
  category: string;
  transaction_type: ManualType;
  payment_mode: string;
};

export async function fetchManualMeta(): Promise<ManualMeta> {
  const { data } = await api.get<ManualMeta>("/manual/meta");
  return data;
}

export async function fetchManual(): Promise<ManualList> {
  const { data } = await api.get<ManualList>("/manual");
  return data;
}

export async function createManual(payload: ManualInput): Promise<ManualTxn> {
  const { data } = await api.post<ManualTxn>("/manual", payload);
  return data;
}

export async function deleteManual(id: string): Promise<void> {
  await api.delete(`/manual/${id}`);
}

export const BILLING_CYCLES = ["weekly", "monthly", "quarterly", "yearly"] as const;
export const SUB_STATUSES = ["active", "paused", "cancelled"] as const;

export type BillingCycle = (typeof BILLING_CYCLES)[number];
export type SubStatus = (typeof SUB_STATUSES)[number];

export type Subscription = {
  id: string;
  name: string;
  merchant: string;
  amount: number;
  billing_cycle: BillingCycle;
  monthly_cost: number;
  next_due_date: string | null;
  category: string;
  status: SubStatus;
  notes: string;
  created_at: string;
  updated_at: string;
};

export type SubscriptionList = {
  subscriptions: Subscription[];
  total_monthly_cost: number;
  active_count: number;
};

export type SubscriptionInput = {
  name: string;
  merchant?: string | null;
  amount: number;
  billing_cycle: BillingCycle;
  next_due_date?: string | null;
  category?: string | null;
  status: SubStatus;
  notes?: string | null;
};

export async function fetchSubscriptions(status?: SubStatus): Promise<SubscriptionList> {
  const params: Record<string, string> = {};
  if (status) params.status = status;
  const { data } = await api.get<SubscriptionList>("/subscriptions", { params });
  return data;
}

export async function createSubscription(payload: SubscriptionInput): Promise<Subscription> {
  const { data } = await api.post<Subscription>("/subscriptions", payload);
  return data;
}

export async function updateSubscription(
  id: string,
  patch: Partial<SubscriptionInput>,
): Promise<Subscription> {
  const { data } = await api.patch<Subscription>(`/subscriptions/${id}`, patch);
  return data;
}

export async function deleteSubscription(id: string): Promise<void> {
  await api.delete(`/subscriptions/${id}`);
}

// ── Account deletion (GDPR / T011) ────────────────────────────────────────
export type DeleteAccountResult = {
  deleted: boolean;
  blobs_deleted: number;
  supabase_deleted: boolean;
  errors: string[];
  message: string;
};

export async function deleteMyAccount(confirmEmail: string): Promise<DeleteAccountResult> {
  const { data } = await api.delete<DeleteAccountResult>("/account", {
    data: { confirm_email: confirmEmail },
  });
  return data;
}

// ── Plan / tiers (T037) ───────────────────────────────────────────────────
export type PlanInfo = {
  plan: string;
  limits: {
    uploads_per_month: number;
    ai_monthly_tokens: number;
    exports: boolean;
    connectors: boolean;
    ai: boolean;
    unlimited_uploads: boolean;
  };
  usage: { uploads_this_month: number; ai_tokens_this_month: number };
};

export type PlanCatalogEntry = {
  id: string;
  name: string;
  price_monthly: number;
  price_yearly: number;
  tagline: string;
  features: string[];
};

export async function fetchPlan(): Promise<PlanInfo> {
  const { data } = await api.get<PlanInfo>("/plan");
  return data;
}

export async function fetchPlans(): Promise<PlanCatalogEntry[]> {
  const { data } = await api.get<{ plans: PlanCatalogEntry[] }>("/plans");
  return data.plans;
}

// ── External connectors (ADR 0002, Sprint 5) ──────────────────────────────

export type ConnectorProvider = "crypto_wallet" | "splitwise" | "crypto_exchange";

export type Connection = {
  id: string;
  provider: string;
  display_name: string;
  status: "active" | "paused" | "error" | "pending_expiration" | "revoked";
  has_credentials: boolean;
  sync_cursor: string | null;
  last_synced_at: string | null;
  last_error: string | null;
  sync_lookback_days: number;
  created_at: string;
  updated_at: string;
};

// History-depth options surfaced in the UI (P009). 0 = "All" (no cap).
export const LOOKBACK_OPTIONS: { value: number; label: string }[] = [
  { value: 90, label: "90 days" },
  { value: 180, label: "6 months" },
  { value: 365, label: "1 year" },
  { value: 0, label: "All" },
];

export type ConnectionList = {
  connections: Connection[];
  providers: string[];
};

export type ConnectionInput = {
  provider: string;
  display_name?: string | null;
  credentials?: Record<string, string> | null;
  consent: boolean;
};

export type ConsentDisclosure = {
  provider: string;
  title: string;
  accesses: string[];
  stores: string[];
  stores_secret: boolean;
  read_only: boolean;
  note: string;
};

export type SyncSummary = {
  results: Array<Record<string, unknown>>;
  ok: number;
  failed: number;
};

export async function fetchConnections(): Promise<ConnectionList> {
  const { data } = await api.get<ConnectionList>("/connections");
  return data;
}

export async function fetchConnectorConsent(): Promise<ConsentDisclosure[]> {
  const { data } = await api.get<ConsentDisclosure[]>("/connections/consent");
  return data;
}

export async function createConnection(input: ConnectionInput): Promise<Connection> {
  const { data } = await api.post<Connection>("/connections", input);
  return data;
}

export async function deleteConnection(id: string): Promise<void> {
  await api.delete(`/connections/${id}`);
}

export async function updateConnectionLookback(
  id: string,
  syncLookbackDays: number,
): Promise<Connection> {
  const { data } = await api.patch<Connection>(`/connections/${id}`, {
    sync_lookback_days: syncLookbackDays,
  });
  return data;
}

export async function syncConnection(id: string): Promise<Record<string, unknown>> {
  const { data } = await api.post<Record<string, unknown>>(`/connections/${id}/sync`);
  return data;
}

export async function syncAllConnections(): Promise<SyncSummary> {
  const { data } = await api.post<SyncSummary>("/connections/sync");
  return data;
}

// ── Plaid (P002/P003) ─────────────────────────────────────────────────────

export type PlaidLinkTokenResponse = {
  link_token: string;
  expiration: string;
};

export type PlaidConnectionOut = {
  id: string;
  provider: string;
  display_name: string;
  status: string;
  has_credentials: boolean;
  sync_cursor: string | null;
  last_synced_at: string | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
};

export async function fetchPlaidLinkToken(): Promise<PlaidLinkTokenResponse> {
  const { data } = await api.post<PlaidLinkTokenResponse>("/plaid/link_token");
  return data;
}

export async function exchangePlaidToken(payload: {
  public_token: string;
  display_name?: string | null;
  consent: boolean;
}): Promise<PlaidConnectionOut> {
  const { data } = await api.post<PlaidConnectionOut>("/plaid/exchange_token", payload);
  return data;
}

// ── Stripe billing (T038) ─────────────────────────────────────────────────

export type PriceType = "monthly" | "yearly";

export async function createCheckoutSession(priceType: PriceType): Promise<string> {
  const { data } = await api.post<{ url: string }>("/billing/checkout", {
    price_type: priceType,
  });
  return data.url;
}

export async function createPortalSession(): Promise<string> {
  const { data } = await api.post<{ url: string }>("/billing/portal");
  return data.url;
}

// ── Tax deductible tagging (T021) ─────────────────────────────────────────

export type TaxCategory = {
  id: string;
  label: string;
};

export type TaxTransaction = {
  id: string;
  date: string;
  description: string;
  amount: number;
  category: string | null;
  tax_category: string | null;
};

export type TaxBreakdownRow = {
  tax_category: string;
  label: string;
  count: number;
  total: number;
};

export type TaxReport = {
  year: number;
  grand_total: number;
  breakdown: TaxBreakdownRow[];
};

export async function fetchTaxCategories(): Promise<TaxCategory[]> {
  const { data } = await api.get<{ categories: TaxCategory[] }>("/tax/categories");
  return data.categories;
}

export async function fetchTaxReport(year: number): Promise<TaxReport> {
  const { data } = await api.get<TaxReport>("/tax/report", { params: { year } });
  return data;
}

export async function fetchTaxTransactions(year?: number): Promise<TaxTransaction[]> {
  const { data } = await api.get<{ transactions: TaxTransaction[] }>("/tax/transactions", {
    params: year ? { year } : {},
  });
  return data.transactions;
}

export async function setTaxTag(
  transactionId: string,
  taxDeductible: boolean,
  taxCategory: string | null,
): Promise<void> {
  await api.patch(`/tax/transactions/${transactionId}`, {
    tax_deductible: taxDeductible,
    tax_category: taxCategory,
  });
}

export function taxReportExportUrl(year: number): string {
  return `/tax/report/export?year=${year}`;
}

export type TaxSuggestion = {
  id: string;
  date: string;
  description: string;
  amount: number;
  category: string | null;
  suggested_category: string | null;
  confidence: number;
};

export async function fetchTaxSuggestions(year?: number): Promise<TaxSuggestion[]> {
  const { data } = await api.get<{ suggestions: TaxSuggestion[]; total: number }>(
    "/tax/suggestions",
    { params: year ? { year } : {} },
  );
  return data.suggestions;
}

// ── Notifications ─────────────────────────────────────────────────────────── //

export type Notification = {
  id: string;
  type: "budget_breach" | "large_transaction" | "low_balance" | "bill_due";
  channel: string;
  payload: Record<string, unknown>;
  dedup_key: string;
  sent_at: string | null;
  read_at: string | null;
  created_at: string;
};

export type NotificationList = {
  items: Notification[];
  unread: number;
};

export async function fetchNotifications(unreadOnly = false): Promise<NotificationList> {
  const res = await api.get<NotificationList>("/notifications", {
    params: { unread_only: unreadOnly, limit: 50 },
  });
  return res.data;
}

export async function markNotificationsRead(ids: string[]): Promise<void> {
  await api.post("/notifications/read", { ids });
}

export async function markAllNotificationsRead(): Promise<void> {
  await api.post("/notifications/read", { ids: [], all: true });
}

// ── Account settings ──────────────────────────────────────────────────────── //

export type AccountSettings = {
  digest_enabled: boolean;
};

export async function fetchAccountSettings(): Promise<AccountSettings> {
  const res = await api.get<AccountSettings>("/account/settings");
  return res.data;
}

export async function updateAccountSettings(settings: Partial<AccountSettings>): Promise<AccountSettings> {
  const res = await api.patch<AccountSettings>("/account/settings", settings);
  return res.data;
}

// ── Transaction splits ────────────────────────────────────────────────────── //

export type Split = {
  id: string;
  transaction_id: string;
  amount: number;
  category: string;
  sub_category: string;
  note: string;
  created_at: string | null;
};

export type SplitList = {
  transaction_id: string;
  splits: Split[];
};

export type SplitInput = {
  amount: number;
  category: string;
  sub_category?: string;
  note?: string;
};

export async function fetchSplits(transactionId: string): Promise<SplitList> {
  const res = await api.get<SplitList>(`/transactions/${transactionId}/splits`);
  return res.data;
}

export async function replaceSplits(transactionId: string, splits: SplitInput[]): Promise<SplitList> {
  const res = await api.put<SplitList>(`/transactions/${transactionId}/splits`, splits);
  return res.data;
}

// ── Category corrections (I012) ───────────────────────────────────────────── //

export type CategoryPatchResult = {
  ok: boolean;
  changed: boolean;
  category?: string;
  sub_category?: string;
};

export async function patchCategory(
  transactionId: string,
  category: string,
  subCategory = "",
): Promise<CategoryPatchResult> {
  const res = await api.patch<CategoryPatchResult>(
    `/transactions/${transactionId}/category`,
    { category, sub_category: subCategory },
  );
  return res.data;
}

export type CategorySuggestion = {
  category: string;
  sub_category: string;
  category_type: string;
  confidence: number;
  source: "ml" | "rules";
};

export async function suggestCategory(
  description: string,
  amount = 0,
): Promise<CategorySuggestion> {
  const res = await api.post<CategorySuggestion>("/transactions/categorize/suggest", {
    description,
    amount,
  });
  return res.data;
}
