import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createSubscription,
  deleteSubscription,
  fetchSubscriptions,
  Subscription,
  SubscriptionInput,
  SubscriptionList,
  SubStatus,
  updateSubscription,
} from "../lib/api";

export function useSubscriptions(status?: SubStatus) {
  return useQuery<SubscriptionList>({
    queryKey: ["subscriptions", status ?? "all"],
    queryFn: () => fetchSubscriptions(status),
  });
}

export function useCreateSubscription() {
  const qc = useQueryClient();
  return useMutation<Subscription, Error, SubscriptionInput>({
    mutationFn: createSubscription,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["subscriptions"] }),
  });
}

export function useUpdateSubscription() {
  const qc = useQueryClient();
  return useMutation<Subscription, Error, { id: string; patch: Partial<SubscriptionInput> }>({
    mutationFn: ({ id, patch }) => updateSubscription(id, patch),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["subscriptions"] }),
  });
}

export function useDeleteSubscription() {
  const qc = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: deleteSubscription,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["subscriptions"] }),
  });
}
