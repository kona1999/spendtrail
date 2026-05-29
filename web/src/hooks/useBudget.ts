import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  fetchBudgets,
  fetchBudgetActuals,
  saveBudgets,
  BudgetMap,
  BudgetActualRow,
} from "../lib/api";

export function useBudgets() {
  return useQuery<BudgetMap>({
    queryKey: ["budget"],
    queryFn: fetchBudgets,
  });
}

export function useBudgetActuals(months: string[]) {
  return useQuery<BudgetActualRow[]>({
    queryKey: ["budget-actuals", months],
    queryFn: () => fetchBudgetActuals(months),
    enabled: months.length > 0,
  });
}

export function useSaveBudgets() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: saveBudgets,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["budget"] });
      qc.invalidateQueries({ queryKey: ["budget-actuals"] });
    },
  });
}
