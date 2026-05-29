import axios from "axios";
import { supabase } from "./supabase";

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? "/api",
});

api.interceptors.request.use(async (config) => {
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
};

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
};

export async function fetchHealthScore(nMonths = 3): Promise<HealthScore> {
  const { data } = await api.get<HealthScore>("/analytics/health_score", {
    params: { n_months: nMonths },
  });
  return data;
}

export type GoalProgress = {
  id: string;
  goal_type: "spending_limit" | "savings_target";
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
};

export type GoalsResponse = {
  spending_limits: GoalProgress[];
  savings_targets: GoalProgress[];
  summary: { total: number; on_track: number; at_risk: number; savings_targets: number };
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

export async function deleteGoal(id: string): Promise<void> {
  await api.delete(`/goals/${id}`);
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
