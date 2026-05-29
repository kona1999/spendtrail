import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Account,
  AccountInput,
  AccountList,
  AlertsResponse,
  createAccount,
  createDebt,
  Debt,
  DebtInput,
  DebtList,
  deleteAccount,
  deleteDebt,
  fetchAccounts,
  fetchAlerts,
  fetchDebts,
  fetchForecast,
  fetchNetWorth,
  Forecast,
  NetWorth,
  updateAccount,
  updateDebt,
} from "../lib/api";

// Accounts and debts both feed the net-worth snapshot, so mutations on
// either must refresh net_worth too.
function invalidateBalances(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["accounts"] });
  qc.invalidateQueries({ queryKey: ["debts"] });
  qc.invalidateQueries({ queryKey: ["net_worth"] });
}

// ── Accounts ──────────────────────────────────────────────────────────
export function useAccounts() {
  return useQuery<AccountList>({ queryKey: ["accounts"], queryFn: fetchAccounts });
}

export function useCreateAccount() {
  const qc = useQueryClient();
  return useMutation<Account, Error, AccountInput>({
    mutationFn: createAccount,
    onSuccess: () => invalidateBalances(qc),
  });
}

export function useUpdateAccount() {
  const qc = useQueryClient();
  return useMutation<Account, Error, { id: string; patch: Partial<AccountInput> }>({
    mutationFn: ({ id, patch }) => updateAccount(id, patch),
    onSuccess: () => invalidateBalances(qc),
  });
}

export function useDeleteAccount() {
  const qc = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: deleteAccount,
    onSuccess: () => invalidateBalances(qc),
  });
}

// ── Debts ─────────────────────────────────────────────────────────────
export function useDebts() {
  return useQuery<DebtList>({ queryKey: ["debts"], queryFn: fetchDebts });
}

export function useCreateDebt() {
  const qc = useQueryClient();
  return useMutation<Debt, Error, DebtInput>({
    mutationFn: createDebt,
    onSuccess: () => invalidateBalances(qc),
  });
}

export function useUpdateDebt() {
  const qc = useQueryClient();
  return useMutation<Debt, Error, { id: string; patch: Partial<DebtInput> }>({
    mutationFn: ({ id, patch }) => updateDebt(id, patch),
    onSuccess: () => invalidateBalances(qc),
  });
}

export function useDeleteDebt() {
  const qc = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: deleteDebt,
    onSuccess: () => invalidateBalances(qc),
  });
}

// ── Read-only home surfaces ───────────────────────────────────────────
export function useAlerts(month?: string) {
  return useQuery<AlertsResponse>({
    queryKey: ["alerts", month ?? "current"],
    queryFn: () => fetchAlerts(month),
  });
}

export function useForecast(month?: string) {
  return useQuery<Forecast>({
    queryKey: ["forecast", month ?? "current"],
    queryFn: () => fetchForecast(month),
  });
}

export function useNetWorth() {
  return useQuery<NetWorth>({ queryKey: ["net_worth"], queryFn: fetchNetWorth });
}
