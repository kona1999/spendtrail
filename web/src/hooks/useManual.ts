import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createManual,
  deleteManual,
  fetchManual,
  fetchManualMeta,
  ManualInput,
  ManualList,
  ManualMeta,
  ManualTxn,
} from "../lib/api";

// Manual entries are persisted into the same store the pipeline reads, and
// the backend refreshes the Gold views on write — so every gold-derived
// query must be invalidated alongside the manual list.
function invalidateDerived(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["manual"] });
  qc.invalidateQueries({ queryKey: ["gold"] });
  qc.invalidateQueries({ queryKey: ["budget-actuals"] });
  qc.invalidateQueries({ queryKey: ["503020"] });
  qc.invalidateQueries({ queryKey: ["health_score"] });
  qc.invalidateQueries({ queryKey: ["goals"] });
  qc.invalidateQueries({ queryKey: ["forecast"] });
}

export function useManualMeta() {
  return useQuery<ManualMeta>({
    queryKey: ["manual-meta"],
    queryFn: fetchManualMeta,
    staleTime: Infinity, // static lists
  });
}

export function useManual() {
  return useQuery<ManualList>({ queryKey: ["manual"], queryFn: fetchManual });
}

export function useCreateManual() {
  const qc = useQueryClient();
  return useMutation<ManualTxn, Error, ManualInput>({
    mutationFn: createManual,
    onSuccess: () => invalidateDerived(qc),
  });
}

export function useDeleteManual() {
  const qc = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: deleteManual,
    onSuccess: () => invalidateDerived(qc),
  });
}
