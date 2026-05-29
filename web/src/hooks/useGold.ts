import { useQuery } from "@tanstack/react-query";
import { fetchGold, GoldResponse } from "../lib/api";

export function useGold(view: string, months?: string[]) {
  return useQuery<GoldResponse>({
    queryKey: ["gold", view, months ?? []],
    queryFn: () => fetchGold(view, months),
  });
}
