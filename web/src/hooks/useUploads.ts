import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  deleteUpload,
  fetchUploads,
  ingestPdf,
  IngestResult,
  UploadEntry,
} from "../lib/api";

export function useUploads() {
  return useQuery<UploadEntry[]>({
    queryKey: ["uploads"],
    queryFn: fetchUploads,
  });
}

// Ingesting a statement changes the Gold layer, so every gold-backed view
// (overview, budget actuals, 50/30/20, etc.) must be refetched on success.
function invalidateDerived(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["uploads"] });
  qc.invalidateQueries({ queryKey: ["gold"] });
  qc.invalidateQueries({ queryKey: ["budget-actuals"] });
  qc.invalidateQueries({ queryKey: ["503020"] });
  qc.invalidateQueries({ queryKey: ["health_score"] });
  qc.invalidateQueries({ queryKey: ["goals"] });
}

export function useIngestPdf() {
  const qc = useQueryClient();
  return useMutation<IngestResult, Error, { file: File; overwrite?: boolean }>({
    mutationFn: ({ file, overwrite }) => ingestPdf(file, overwrite),
    onSuccess: () => invalidateDerived(qc),
  });
}

export function useDeleteUpload() {
  const qc = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: deleteUpload,
    onSuccess: () => invalidateDerived(qc),
  });
}
