import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Connection,
  ConnectionInput,
  ConnectionList,
  ConsentDisclosure,
  createConnection,
  deleteConnection,
  fetchConnections,
  fetchConnectorConsent,
  syncAllConnections,
  syncConnection,
  SyncSummary,
  updateConnectionLookback,
} from "../lib/api";

/** Syncing/linking/unlinking a connector can change net worth → refresh it too. */
function invalidateAfterSync(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["connections"] });
  qc.invalidateQueries({ queryKey: ["net_worth"] });
  qc.invalidateQueries({ queryKey: ["gold"] });
}

export function useConnections() {
  return useQuery<ConnectionList>({
    queryKey: ["connections"],
    queryFn: fetchConnections,
  });
}

export function useConnectorConsent() {
  return useQuery<ConsentDisclosure[]>({
    queryKey: ["connector-consent"],
    queryFn: fetchConnectorConsent,
    staleTime: 5 * 60_000, // disclosures rarely change
  });
}

export function useCreateConnection() {
  const qc = useQueryClient();
  return useMutation<Connection, Error, ConnectionInput>({
    mutationFn: createConnection,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["connections"] }),
  });
}

export function useDeleteConnection() {
  const qc = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: deleteConnection,
    onSuccess: () => invalidateAfterSync(qc),
  });
}

export function useSyncConnection() {
  const qc = useQueryClient();
  return useMutation<Record<string, unknown>, Error, string>({
    mutationFn: syncConnection,
    onSuccess: () => invalidateAfterSync(qc),
  });
}

export function useSyncAll() {
  const qc = useQueryClient();
  return useMutation<SyncSummary, Error, void>({
    mutationFn: syncAllConnections,
    onSuccess: () => invalidateAfterSync(qc),
  });
}

export function useUpdateLookback() {
  const qc = useQueryClient();
  return useMutation<Connection, Error, { id: string; days: number }>({
    mutationFn: ({ id, days }) => updateConnectionLookback(id, days),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["connections"] }),
  });
}
