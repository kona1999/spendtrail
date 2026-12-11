/**
 * Demo-mode API: an axios adapter that answers every SpendTrail endpoint from
 * the synthetic dataset in ./fixtures.json, so the dashboard runs as a static
 * site with no backend. Only loaded when built with VITE_DEMO=1.
 *
 * - Gold views, budgets, 50/30/20, alerts and goal progress are derived from the
 *   transactions at request time (mirroring the backend logic), so month filters
 *   and in-browser edits behave like the real app.
 * - Writes mutate in-memory state only; a refresh resets the demo.
 * - Features that need a server (PDF ingest, Plaid, Stripe, Ask AI, exports,
 *   account deletion) return a friendly "disabled in demo" error.
 */
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from "axios";
import raw from "./fixtures.json";

type Row = Record<string, any>;

// ── Date shifting: make the newest sample month "this month" ─────────────────
const now = new Date();
const [anchorY, anchorM] = (raw.anchor_month as string).split("-").map(Number);
const SHIFT = (now.getFullYear() - anchorY) * 12 + (now.getMonth() + 1 - anchorM);

function shiftYm(y: number, m: number): [number, number] {
  const t = y * 12 + (m - 1) + SHIFT;
  return [Math.floor(t / 12), (t % 12) + 1];
}
const pad = (n: number) => String(n).padStart(2, "0");
const dim = (y: number, m: number) => new Date(y, m, 0).getDate();
const DATE_RE = /^(\d{4})-(\d{2})(?:-(\d{2}))?(.*)$/;

function shiftStr(s: string): string {
  const mt = DATE_RE.exec(s);
  if (!mt || (mt[4] && !mt[4].startsWith("T"))) return s;
  const [y, m] = shiftYm(+mt[1], +mt[2]);
  if (mt[3] === undefined) return `${y}-${pad(m)}`;
  return `${y}-${pad(m)}-${pad(Math.min(+mt[3], dim(y, m)))}${mt[4]}`;
}

function shiftDeep<T>(v: T): T {
  if (SHIFT === 0) return structuredClone(v);
  if (typeof v === "string") return shiftStr(v) as T;
  if (Array.isArray(v)) return v.map(shiftDeep) as T;
  if (v && typeof v === "object") {
    const out: Row = {};
    for (const [k, val] of Object.entries(v)) out[k] = shiftDeep(val);
    return out as T;
  }
  return v;
}

const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
  "August", "September", "October", "November", "December"];

const F = shiftDeep(raw) as any;
// Re-derive calendar fields that aren't ISO strings.
for (const t of F.transactions as Row[]) {
  const [y, m] = t.date.split("-").map(Number);
  t.year = y;
  t.month = m;
  t.month_name = MONTH_NAMES[m - 1];
}

const ANCHOR_YM: string = F.anchor_month;
const ANCHOR_DAY: number = raw.anchor_day;

// ── Mutable in-memory state ──────────────────────────────────────────────────
const S = {
  transactions: F.transactions as Row[],
  manual: F.manual as Row[],
  budgets: { ...F.budgets } as Record<string, number>,
  rollover: {} as Record<string, { rollover_enabled: boolean; rollover_amount: number }>,
  accounts: F.accounts as Row[],
  debts: F.debts as Row[],
  goals: F.goals as Row[],
  subscriptions: F.subscriptions as Row[],
  uploads: F.uploads as Row[],
  connections: F.connections as Row[],
  notifications: F.notifications as Row[],
  taxTags: { ...F.tax_tags } as Record<string, string>,
  splits: {} as Record<string, Row[]>,
  digest: true,
  aiConsent: false,
};

const uuid = () => crypto.randomUUID();
const nowIso = () => new Date().toISOString();
const r2 = (n: number) => Math.round(n * 100) / 100;
const sum = (rows: Row[], k: string) => rows.reduce((a, r) => a + (Number(r[k]) || 0), 0);

// Manual entries join the transaction stream the same way the backend stores them.
function manualAsTxns(): Row[] {
  return S.manual.map((m) => {
    const [y, mo] = m.date.split("-").map(Number);
    const income = m.transaction_type === "income";
    return {
      id: m.id, date: m.date, description: m.description, amount: m.amount,
      transaction_type: income ? "credit" : "debit", source: "manual",
      year: y, month: mo, month_name: MONTH_NAMES[mo - 1], week: 0,
      year_month: `${y}-${pad(mo)}`, category: income ? "Income" : m.category,
      sub_category: income ? m.category : "", category_type: income ? "income" : "expense",
      is_split: false,
    };
  });
}

function allTxns(): Row[] {
  const out: Row[] = [];
  for (const t of [...S.transactions, ...manualAsTxns()]) {
    const sp = S.splits[t.id];
    if (sp?.length) {
      sp.forEach((s) => out.push({ ...t, amount: s.amount, category: s.category,
        sub_category: s.sub_category, is_split: true }));
    } else out.push(t);
  }
  return out.sort((a, b) => (a.date < b.date ? 1 : -1));
}

function groupSum(rows: Row[], keys: string[], val: string, as: string): Row[] {
  const m = new Map<string, Row>();
  for (const r of rows) {
    const k = keys.map((x) => r[x]).join("\u0000");
    const e = m.get(k) ?? Object.fromEntries([...keys.map((x) => [x, r[x]]), [as, 0]]);
    e[as] += Number(r[val]) || 0;
    m.set(k, e);
  }
  return [...m.values()].map((e) => ({ ...e, [as]: r2(e[as]) }));
}

const expenses = (rows = allTxns()) => rows.filter((r) => r.category_type === "expense");

const GOLD: Record<string, () => Row[]> = {
  all_transactions: () => allTxns(),
  monthly_summary: () =>
    groupSum(expenses(), ["year_month", "category", "sub_category"], "amount", "total_spend")
      .sort((a, b) => a.year_month.localeCompare(b.year_month) || a.category.localeCompare(b.category)),
  cashflow_summary: () =>
    groupSum(expenses().filter((r) => r.source !== "splitwise"),
      ["year_month", "category", "sub_category"], "amount", "total_spend"),
  splitwise_summary: () =>
    groupSum(expenses().filter((r) => r.source === "splitwise"),
      ["year_month", "category", "sub_category"], "amount", "total_spend"),
  category_totals: () =>
    groupSum(expenses(), ["category"], "amount", "total_spend")
      .sort((a, b) => b.total_spend - a.total_spend),
  top_merchants: () => {
    const m = new Map<string, Row>();
    for (const r of expenses()) {
      const e = m.get(r.description) ?? { description: r.description, total_spend: 0, transaction_count: 0 };
      e.total_spend += r.amount;
      e.transaction_count += 1;
      m.set(r.description, e);
    }
    return [...m.values()].map((e) => ({ ...e, total_spend: r2(e.total_spend) }))
      .sort((a, b) => b.total_spend - a.total_spend).slice(0, 20);
  },
  monthly_totals: () => {
    const m = new Map<string, Row>();
    for (const r of allTxns()) {
      const e = m.get(r.year_month) ?? { year_month: r.year_month, debit: 0, credit: 0, income: 0 };
      if (r.transaction_type === "debit") e.debit += r.amount;
      if (r.transaction_type === "credit") e.credit += r.amount;
      if (r.category_type === "income") e.income += r.amount;
      m.set(r.year_month, e);
    }
    return [...m.values()]
      .map((e) => ({ year_month: e.year_month, debit: r2(e.debit), credit: r2(e.credit), income: r2(e.income) }))
      .sort((a, b) => a.year_month.localeCompare(b.year_month));
  },
  income_summary: () =>
    groupSum(allTxns().filter((r) => r.category_type === "income"),
      ["year_month", "category"], "amount", "total_income"),
};

const inMonths = (rows: Row[], months: string[]) =>
  months.length ? rows.filter((r) => months.includes(r.year_month)) : rows;

// Legacy category names (manual entry, Plaid, Splitwise) fold into the canonical
// taxonomy for budgets / goals / 50-30-20 (mirrors pipeline/category_taxonomy.py).
const ALIASES = F.category_aliases as Record<string, string>;
const canonical = (c: string) => ALIASES[c] ?? c;

// ── Budgets (mirrors pipeline/budget_manager.compute_budget_vs_actual) ───────
function budgetActuals(months: string[]): Row[] {
  const ms = inMonths(GOLD.monthly_summary(), months);
  const n = Math.max(months.length, 1);
  return (F.budget_categories as string[]).map((cat) => {
    const rd = S.rollover[cat] ?? { rollover_enabled: false, rollover_amount: 0 };
    const eff = (S.budgets[cat] ?? 0) * n + (rd.rollover_enabled ? rd.rollover_amount : 0);
    const actual = r2(sum(ms.filter((r) => canonical(r.category) === cat), "total_spend"));
    const pct = eff > 0 ? (actual / eff) * 100 : 0;
    const status = eff <= 0 ? "No Budget" : pct > 100 ? "Over Budget" : pct >= 80 ? "Near Limit" : "On Track";
    return { category: cat, budget: r2(eff), actual, variance: r2(eff - actual),
      pct_used: r2(pct), status, ...rd };
  });
}

// ── 50/30/20 (mirrors pipeline/analytics.classify_503020) ────────────────────
function fiftyThirtyTwenty(months: string[]) {
  const ms = inMonths(GOLD.monthly_summary(), months);
  const income = sum(inMonths(GOLD.income_summary(), months), "total_income");
  const map = F.bucket_map as Record<string, string>;
  const b: Record<string, number> = { Needs: 0, Wants: 0 };
  for (const r of ms) {
    if (r.category === "Refund/Credit") continue;
    const k = map[canonical(r.category)] ?? "Wants";
    if (k in b) b[k] += r.total_spend;
  }
  const total = b.Needs + b.Wants;
  b.Savings = income > 0 ? Math.max(0, income - total) : 0;
  const base = income > 0 ? income : total > 0 ? total : 1;
  const round1 = (x: number) => Math.round(x * 10) / 10;
  return {
    by_bucket: { Needs: r2(b.Needs), Wants: r2(b.Wants), Savings: r2(b.Savings) },
    pct: { Needs: round1((b.Needs / base) * 100), Wants: round1((b.Wants / base) * 100),
      Savings: round1((b.Savings / base) * 100) },
    rule_target: F.bucket_targets, category_map: map,
    total_spend: r2(total), has_income: income > 0,
  };
}

// ── Goals (mirrors dashboard/goals_manager progress helpers) ─────────────────
function addMonths(iso: string, n: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const t = new Date(y, m - 1 + n, Math.min(d, 28));
  return `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`;
}

function goalProgress(g: Row): Row {
  if (g.goal_type === "debt_payoff") {
    const d = S.debts.find((x) => x.id === g.linked_debt_id);
    if (!d) return { ...g, actual: 0, remaining: 0, pct_used: 0, status: "In Progress", end_date: g.start_date };
    const rate = d.interest_rate_pct / 100 / 12;
    let bal = d.current_balance, n = 0;
    const sched: Row[] = [];
    const today = new Date().toISOString().slice(0, 10);
    while (bal > 0 && d.emi_amount > 0 && n < 600) {
      bal = Math.max(0, bal - Math.max(0, d.emi_amount - bal * rate));
      n++;
      if (sched.length < 60) sched.push({ month: addMonths(today, n).slice(0, 7), balance: r2(bal) });
    }
    const orig = d.principal_amount || d.current_balance;
    const actual = Math.max(0, orig - d.current_balance);
    const pct = orig > 0 ? (actual / orig) * 100 : 0;
    return { ...g, name: g.name ?? d.name, amount: orig, actual: r2(actual), remaining: r2(d.current_balance),
      pct_used: r2(pct), status: d.current_balance <= 0 ? "Goal Met" : pct >= 80 ? "Near Goal" : "In Progress",
      end_date: addMonths(today, n), months_remaining: n, payoff_date: addMonths(today, n),
      projected_schedule: sched };
  }
  const end = addMonths(g.start_date, g.timeframe_months);
  if (g.goal_type === "savings_target") {
    const actual = g.saved ?? 0;
    const pct = g.amount > 0 ? (actual / g.amount) * 100 : 0;
    return { ...g, end_date: end, actual, remaining: r2(g.amount - actual), pct_used: r2(pct),
      status: pct >= 100 ? "Goal Met" : pct >= 80 ? "Near Goal" : "In Progress" };
  }
  const actual = r2(sum(expenses().filter((t) => canonical(t.category) === canonical(g.category)
    && t.date >= g.start_date && t.date < end), "amount"));
  const pct = g.amount > 0 ? (actual / g.amount) * 100 : 0;
  return { ...g, end_date: end, actual, remaining: r2(g.amount - actual), pct_used: r2(pct),
    status: pct > 100 ? "Over Budget" : pct >= 80 ? "Near Limit" : "On Track" };
}

function goalsResponse() {
  const all = S.goals.map(goalProgress);
  const spend = all.filter((g) => g.goal_type === "spending_limit");
  const sav = all.filter((g) => g.goal_type === "savings_target");
  const debt = all.filter((g) => g.goal_type === "debt_payoff");
  return {
    spending_limits: spend, savings_targets: sav, debt_payoffs: debt,
    summary: { total: all.length, on_track: spend.filter((g) => g.status === "On Track").length,
      at_risk: spend.filter((g) => ["Near Limit", "Over Budget"].includes(g.status)).length,
      savings_targets: sav.length, debt_payoffs: debt.length },
  };
}

// ── Home surfaces ────────────────────────────────────────────────────────────
function alerts(month?: string) {
  const ym = month ?? ANCHOR_YM;
  const list = budgetActuals([ym])
    .filter((r) => r.budget > 0 && r.pct_used >= 80)
    .map((r) => {
      const over = r.pct_used > 100;
      return { category: r.category, severity: over ? "over" : "near", budget: r.budget,
        actual: r.actual, pct_used: r.pct_used, overspend: r2(Math.max(0, r.actual - r.budget)),
        year_month: ym, message: over
          ? `${r.category} is over budget by $${(r.actual - r.budget).toFixed(2)}.`
          : `${r.category} is at ${Math.round(r.pct_used)}% of its budget.` };
    });
  const over = list.filter((a) => a.severity === "over").length;
  return { year_month: ym, summary: { over, near: list.length - over, total: list.length }, alerts: list };
}

function netWorth() {
  const assets = S.accounts.filter((a) => a.current_balance >= 0)
    .map((a) => ({ name: a.nickname || a.bank, type: a.account_type, amount: a.current_balance, source: "account" }));
  const liabilities = [
    ...S.accounts.filter((a) => a.current_balance < 0)
      .map((a) => ({ name: a.nickname || a.bank, type: a.account_type, amount: -a.current_balance, source: "account" })),
    ...S.debts.map((d) => ({ name: d.name, type: d.debt_type, amount: d.current_balance, source: "debt" })),
  ];
  const at = sum(assets, "amount"), lt = sum(liabilities, "amount");
  return { net_worth: r2(at - lt), assets_total: r2(at), liabilities_total: r2(lt),
    assets, liabilities, has_data: true };
}

function accountList() {
  return { accounts: S.accounts, total_net_worth: r2(sum(S.accounts, "current_balance")) };
}
function debtList() {
  return { debts: S.debts, total_outstanding: r2(sum(S.debts, "current_balance")),
    total_monthly_emi: r2(sum(S.debts, "emi_amount")) };
}
const MONTHLY_FACTOR: Record<string, number> = { weekly: 52 / 12, monthly: 1, quarterly: 1 / 3, yearly: 1 / 12 };
function subList(status?: string) {
  const subs = status ? S.subscriptions.filter((s) => s.status === status) : S.subscriptions;
  const active = S.subscriptions.filter((s) => s.status === "active");
  return { subscriptions: subs, total_monthly_cost: r2(sum(active, "monthly_cost")), active_count: active.length };
}
function manualList() {
  const inc = S.manual.filter((m) => m.transaction_type === "income");
  const exp = S.manual.filter((m) => m.transaction_type === "expense");
  return { transactions: [...S.manual].sort((a, b) => (a.date < b.date ? 1 : -1)),
    total_income: r2(sum(inc, "amount")), total_expense: r2(sum(exp, "amount")) };
}

// ── Tax ──────────────────────────────────────────────────────────────────────
const taxLabel = (id: string) =>
  (F.tax_categories as Row[]).find((c) => c.id === id)?.label ?? id;
function taxTxns(year?: number) {
  return expenses(S.transactions.filter((t) => !year || t.year === year)).map((t) => ({
    id: t.id, date: t.date, description: t.description, amount: t.amount,
    category: t.category, tax_category: S.taxTags[t.id] ?? null,
  }));
}
function taxReport(year: number) {
  const tagged = taxTxns(year).filter((t) => t.tax_category);
  const by = groupSum(tagged.map((t) => ({ ...t, count: 1 })), ["tax_category"], "amount", "total");
  return { year, grand_total: r2(sum(tagged, "amount")), breakdown: by.map((b) => ({
    ...b, label: taxLabel(b.tax_category),
    count: tagged.filter((t) => t.tax_category === b.tax_category).length })) };
}

// ── Ask AI: canned, data-grounded reply ──────────────────────────────────────
function aiReply(message: string): string {
  const cur = budgetActuals([ANCHOR_YM]);
  const top = GOLD.monthly_summary().filter((r) => r.year_month === ANCHOR_YM);
  const byCat = groupSum(top, ["category"], "total_spend", "t").sort((a, b) => b.t - a.t).slice(0, 3);
  const over = cur.filter((c) => c.status === "Over Budget").map((c) => c.category);
  return [
    `👋 This is the static demo, so the AI analyst isn't connected. In the full app, your question ("${message.slice(0, 80)}") goes to Claude with RAG over your own transactions (pgvector), behind a consent gate and a monthly token cap.`,
    "",
    `Here's a quick look at this month's sample data instead:`,
    ...byCat.map((c) => `• ${c.category}: $${c.t.toFixed(2)}`),
    over.length ? `• Over budget: ${over.join(", ")}` : "• Every budgeted category is on track.",
  ].join("\n");
}
const AI_USAGE = { requests: 3, input_tokens: 4210, output_tokens: 980, total_tokens: 5190,
  cost_usd: 0.03, token_cap: 200000, cap_enabled: true, remaining: 194810, over_cap: false, plan: "pro" };

// ── Router ───────────────────────────────────────────────────────────────────
class DemoError extends Error {
  constructor(public status: number, message: string, public code = "demo_disabled") { super(message); }
}
const disabled = (what: string) => () => {
  throw new DemoError(403, `${what} isn't available in the static demo — it needs the live backend. See the README for how it works.`);
};

type Ctx = { params: URLSearchParams; body: any; m: RegExpMatchArray };
type Handler = (c: Ctx) => any;
const routes: [string, RegExp, Handler][] = [];
const on = (method: string, path: string, h: Handler) =>
  routes.push([method, new RegExp("^" + path.replace(/:\w+/g, "([^/]+)") + "/?$"), h]);

const months = (p: URLSearchParams) => p.getAll("months");
const byId = (arr: Row[], id: string) => {
  const i = arr.findIndex((x) => x.id === id);
  if (i < 0) throw new DemoError(404, "Not found", "not_found");
  return i;
};

// Gold + analytics
on("get", "/gold/:view", ({ m, params }) => {
  const f = GOLD[m[1]];
  if (!f) throw new DemoError(404, `Unknown view '${m[1]}'`, "unknown_view");
  const rows = inMonths(f(), months(params));
  return { view: m[1], rows, count: rows.length };
});
on("get", "/analytics/503020", ({ params }) => fiftyThirtyTwenty(months(params)));
on("get", "/analytics/health_score", ({ params }) => {
  const n = Number(params.get("n_months") ?? 3);
  return F.health[String(n)] ?? F.health["3"];
});
on("get", "/analytics/net_worth", netWorth);
on("get", "/forecast", () => F.forecast);
on("get", "/alerts", ({ params }) => alerts(params.get("month") ?? undefined));
on("get", "/card-accounts", () => F.card_accounts);

// Budget
on("get", "/budget", () => ({ budgets: S.budgets }));
on("put", "/budget", ({ body }) => { S.budgets = { ...S.budgets, ...body.budgets }; return { budgets: S.budgets }; });
on("get", "/budget/actuals", ({ params }) => budgetActuals(months(params)));
on("get", "/budget/rollover", () => ({
  rollover: Object.fromEntries((F.budget_categories as string[]).map((c) =>
    [c, S.rollover[c] ?? { rollover_enabled: false, rollover_amount: 0 }])) }));
on("patch", "/budget/rollover/:cat", ({ m, body }) => {
  const c = decodeURIComponent(m[1]);
  S.rollover[c] = { rollover_enabled: !!body.enabled, rollover_amount: S.rollover[c]?.rollover_amount ?? 0 };
  return { ok: true };
});
on("post", "/budget/rollover/apply", () => {
  const [y, mo] = ANCHOR_YM.split("-").map(Number);
  const prev = mo === 1 ? `${y - 1}-12` : `${y}-${pad(mo - 1)}`;
  for (const r of budgetActuals([prev])) {
    if (S.rollover[r.category]?.rollover_enabled) S.rollover[r.category].rollover_amount = Math.max(0, r.variance);
  }
  return { ok: true };
});

// Goals
on("get", "/goals", goalsResponse);
on("get", "/goals/meta", () => ({ categories: F.budget_categories,
  spending_timeframes: F.goal_timeframes, savings_timeframes: F.goal_timeframes }));
const today = () => new Date().toISOString().slice(0, 10);
on("post", "/goals/spending", ({ body }) => {
  const g = { id: uuid(), goal_type: "spending_limit", name: null, category: body.category, amount: +body.amount,
    timeframe_label: body.timeframe_label, timeframe_months: F.goal_timeframes[body.timeframe_label] ?? 1,
    start_date: today(), created_at: nowIso() };
  S.goals.push(g);
  return goalProgress(g);
});
on("post", "/goals/savings", ({ body }) => {
  const g = { id: uuid(), goal_type: "savings_target", name: body.name, category: "Savings", amount: +body.amount,
    timeframe_label: body.timeframe_label, timeframe_months: F.goal_timeframes[body.timeframe_label] ?? 1,
    start_date: today(), created_at: nowIso(), saved: 0 };
  S.goals.push(g);
  return goalProgress(g);
});
on("post", "/goals/debt-payoff", ({ body }) => {
  const d = S.debts[byId(S.debts, body.linked_debt_id)];
  const g = { id: uuid(), goal_type: "debt_payoff", name: d.name, category: "Debt", amount: d.current_balance,
    timeframe_label: "Payoff", timeframe_months: 1, start_date: today(), created_at: nowIso(),
    linked_debt_id: d.id };
  S.goals.push(g);
  return goalProgress(g);
});
on("delete", "/goals/:id", ({ m }) => { S.goals.splice(byId(S.goals, m[1]), 1); });

// Accounts / debts (generic CRUD)
function crud(path: string, arr: () => Row[], list: () => any, defaults: (b: any) => Row) {
  on("get", path, list);
  on("post", path, ({ body }) => { const r = { id: uuid(), created_at: nowIso(), ...defaults(body), ...body }; arr().push(r); return r; });
  on("patch", `${path}/:id`, ({ m, body }) => { const a = arr(); const i = byId(a, m[1]); a[i] = { ...a[i], ...body }; return a[i]; });
  on("delete", `${path}/:id`, ({ m }) => { const a = arr(); a.splice(byId(a, m[1]), 1); });
}
crud("/accounts", () => S.accounts, accountList, () => ({ balance_updated_at: nowIso(), nickname: "", last4: null }));
crud("/debts", () => S.debts, debtList, (b) => ({ balance_updated_at: nowIso(), lender: "", notes: "",
  principal_amount: b.current_balance ?? 0, current_balance: 0, interest_rate_pct: 0, emi_amount: 0,
  emi_due_day: null, start_date: null, tenure_months: null }));

// Subscriptions
on("get", "/subscriptions", ({ params }) => subList(params.get("status") ?? undefined));
on("post", "/subscriptions", ({ body }) => {
  const s = { id: uuid(), merchant: "", category: "Subscriptions", notes: "", next_due_date: null, ...body,
    monthly_cost: r2(body.amount * (MONTHLY_FACTOR[body.billing_cycle] ?? 1)),
    created_at: nowIso(), updated_at: nowIso() };
  S.subscriptions.push(s);
  return s;
});
on("patch", "/subscriptions/:id", ({ m, body }) => {
  const i = byId(S.subscriptions, m[1]);
  const s = { ...S.subscriptions[i], ...body, updated_at: nowIso() };
  s.monthly_cost = r2(s.amount * (MONTHLY_FACTOR[s.billing_cycle] ?? 1));
  return (S.subscriptions[i] = s);
});
on("delete", "/subscriptions/:id", ({ m }) => { S.subscriptions.splice(byId(S.subscriptions, m[1]), 1); });

// Manual
on("get", "/manual/meta", () => F.manual_meta);
on("get", "/manual", manualList);
on("post", "/manual", ({ body }) => { const r = { id: uuid(), created_at: nowIso(), ...body, amount: +body.amount }; S.manual.push(r); return r; });
on("delete", "/manual/:id", ({ m }) => { S.manual.splice(byId(S.manual, m[1]), 1); });

// Transactions: splits + category edits
on("get", "/transactions/:id/splits", ({ m }) => ({ transaction_id: m[1], splits: S.splits[m[1]] ?? [] }));
on("put", "/transactions/:id/splits", ({ m, body }) => {
  S.splits[m[1]] = (body as Row[]).map((s) => ({ id: uuid(), transaction_id: m[1], sub_category: "", note: "",
    created_at: nowIso(), ...s }));
  return { transaction_id: m[1], splits: S.splits[m[1]] };
});
on("patch", "/transactions/:id/category", ({ m, body }) => {
  const t = S.transactions.find((x) => x.id === m[1]);
  if (!t) throw new DemoError(404, "Not found", "not_found");
  const changed = t.category !== body.category;
  t.category = body.category;
  t.sub_category = body.sub_category ?? "";
  return { ok: true, changed, category: t.category, sub_category: t.sub_category };
});
on("post", "/transactions/categorize/suggest", ({ body }) => {
  const d = String(body.description ?? "").toUpperCase();
  const hit = S.transactions.find((t) => d && t.description.toUpperCase().includes(d.split(" ")[0]));
  return { category: hit?.category ?? "Misc", sub_category: hit?.sub_category ?? "Other",
    category_type: hit?.category_type ?? "expense", confidence: hit ? 0.82 : 0.3, source: hit ? "ml" : "rules" };
});

// Uploads (ingest itself needs the backend)
on("get", "/ingest/uploads", () => S.uploads);
on("delete", "/ingest/uploads/:id", ({ m }) => { S.uploads.splice(byId(S.uploads, m[1]), 1); });
on("post", "/ingest", disabled("PDF statement parsing"));

// Connections
on("get", "/connections", () => ({ connections: S.connections, providers: F.providers }));
on("get", "/connections/consent", () => F.consent);
on("post", "/connections", disabled("Linking a new data source"));
on("patch", "/connections/:id", ({ m, body }) => {
  const i = byId(S.connections, m[1]);
  return (S.connections[i] = { ...S.connections[i], ...body, updated_at: nowIso() });
});
on("delete", "/connections/:id", ({ m }) => { S.connections.splice(byId(S.connections, m[1]), 1); });
on("post", "/connections/:id/sync", ({ m }) => {
  const c = S.connections[byId(S.connections, m[1])];
  c.last_synced_at = nowIso();
  return { connection_id: c.id, inserted: 0, status: "ok" };
});
on("post", "/connections/sync", () => {
  S.connections.forEach((c) => (c.last_synced_at = nowIso()));
  return { results: S.connections.map((c) => ({ connection_id: c.id, inserted: 0 })), ok: S.connections.length, failed: 0 };
});
on("post", "/plaid/link_token", disabled("Plaid bank linking"));
on("post", "/plaid/exchange_token", disabled("Plaid bank linking"));
on("post", "/salt_edge/link", disabled("Salt Edge bank linking"));
on("post", "/india_aa/consent", disabled("India Account Aggregator linking"));

// Tax
on("get", "/tax/categories", () => ({ categories: F.tax_categories }));
on("get", "/tax/transactions", ({ params }) => ({ transactions: taxTxns(Number(params.get("year")) || undefined) }));
on("get", "/tax/report", ({ params }) => taxReport(Number(params.get("year")) || new Date().getFullYear()));
on("get", "/tax/suggestions", ({ params }) => {
  const y = Number(params.get("year")) || undefined;
  const sug = taxTxns(y).filter((t) => !t.tax_category && /CVS|WALGREENS|DENTAL|DONATION|COURSERA/.test(t.description))
    .map((t) => ({ ...t, suggested_category: /CVS|WALGREENS|DENTAL/.test(t.description) ? "medical" : "charity", confidence: 0.74 }));
  return { suggestions: sug, total: sug.length };
});
on("patch", "/tax/transactions/:id", ({ m, body }) => {
  if (body.tax_deductible && body.tax_category) S.taxTags[m[1]] = body.tax_category;
  else delete S.taxTags[m[1]];
  return { ok: true };
});

// Notifications / account / plan
on("get", "/notifications", ({ params }) => {
  const unreadOnly = params.get("unread_only") === "true";
  const items = unreadOnly ? S.notifications.filter((n) => !n.read_at) : S.notifications;
  return { items, unread: S.notifications.filter((n) => !n.read_at).length };
});
on("post", "/notifications/read", ({ body }) => {
  S.notifications.forEach((n) => { if (body.all || body.ids?.includes(n.id)) n.read_at = n.read_at ?? nowIso(); });
  return { ok: true };
});
on("get", "/account/settings", () => ({ digest_enabled: S.digest }));
on("patch", "/account/settings", ({ body }) => { if ("digest_enabled" in body) S.digest = !!body.digest_enabled; return { digest_enabled: S.digest }; });
on("get", "/account/audit-log", ({ params }) => {
  const limit = Number(params.get("limit") ?? 50), offset = Number(params.get("offset") ?? 0);
  return { events: F.audit.slice(offset, offset + limit), total: F.audit.length, limit, offset };
});
on("post", "/account/audit/login", () => ({ ok: true }));
on("get", "/account/export", disabled("Data export"));
on("delete", "/account", disabled("Account deletion"));
on("get", "/plan", () => ({ plan: "pro",
  limits: { uploads_per_month: -1, ai_monthly_tokens: 200000, exports: true, connectors: true, ai: true, unlimited_uploads: true },
  usage: { uploads_this_month: 1, ai_tokens_this_month: AI_USAGE.total_tokens } }));
on("get", "/plans", () => ({ plans: F.plans }));
on("post", "/billing/checkout", disabled("Checkout"));
on("post", "/billing/portal", disabled("The billing portal"));
on("get", "/exports/transactions.xlsx", disabled("Excel export"));
on("get", "/exports/summary.pdf", disabled("PDF export"));
on("get", "/tax/report/export", disabled("Tax report export"));

// Ask AI
on("get", "/ai/consent-status", () => ({ consented: S.aiConsent }));
on("post", "/ai/consent", () => { S.aiConsent = true; });
on("get", "/ai/usage", () => AI_USAGE);
on("post", "/ai/chat", ({ body }) => ({ reply: aiReply(String(body?.message ?? "")), usage: AI_USAGE }));

// ── Adapter ──────────────────────────────────────────────────────────────────
export const demoAdapter: AxiosAdapter = async (config: InternalAxiosRequestConfig) => {
  const method = (config.method ?? "get").toLowerCase();
  const url = new URL((config.url ?? "").replace(/^\/?/, "/"), "http://demo.local");
  const params = new URLSearchParams(url.search);
  const p = config.params;
  if (p instanceof URLSearchParams) p.forEach((v, k) => params.append(k, v));
  else if (p) Object.entries(p).forEach(([k, v]) =>
    (Array.isArray(v) ? v : [v]).forEach((x) => x !== undefined && params.append(k, String(x))));

  let body: any = config.data;
  if (typeof body === "string") { try { body = JSON.parse(body); } catch { /* keep raw */ } }

  await new Promise((r) => setTimeout(r, 120)); // feel like a network call

  const reply = (status: number, data: any): AxiosResponse => {
    const res = { data, status, statusText: String(status), headers: {}, config, request: {} } as AxiosResponse;
    const validate = config.validateStatus ?? ((s: number) => s >= 200 && s < 300);
    if (!validate(status)) {
      const err: any = new Error(data?.error?.message ?? `Request failed with status ${status}`);
      err.isAxiosError = true;
      err.response = res;
      err.config = config;
      throw err;
    }
    return res;
  };

  for (const [m, re, h] of routes) {
    if (m !== method) continue;
    const match = url.pathname.match(re);
    if (!match) continue;
    try {
      const data = h({ params, body: body ?? {}, m: match });
      return reply(data === undefined ? 204 : 200, data ?? null);
    } catch (e) {
      if (e instanceof DemoError) {
        return reply(e.status, { error: { code: e.code, message: e.message }, detail: e.message });
      }
      throw e;
    }
  }
  console.warn(`[demo] no handler for ${method.toUpperCase()} ${url.pathname}`);
  return reply(404, { error: { code: "not_found", message: "Not available in demo" }, detail: "Not available in demo" });
};

export const DEMO_ANCHOR = { month: ANCHOR_YM, day: ANCHOR_DAY };
