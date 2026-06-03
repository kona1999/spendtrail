import { useQuery } from "@tanstack/react-query";
import { fetchPlan, PlanInfo } from "../lib/api";

/** Current user's plan + limits + this-month usage (T037). */
export function usePlan() {
  return useQuery<PlanInfo>({
    queryKey: ["plan"],
    queryFn: fetchPlan,
    staleTime: 60_000,
  });
}
