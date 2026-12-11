"use client";

// The reads Nebula's panels make (WT-69). The scorecard is its own route; debates are read with
// the same query keys the agent room uses, so a debate opened in the room is already cached here.

import { useQueries, useQuery } from "@tanstack/react-query";
import { api, unwrap } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/hooks";

export const scorecardKey = ["fund", "scorecard"] as const;

/** The fund against SPY and its shadow books, with process figures and notices (WT-63). */
export function useScorecard(enabled = true) {
  return useQuery({ queryKey: scorecardKey, queryFn: () => unwrap(api.GET("/api/fund/scorecard")), enabled, staleTime: Infinity });
}

export const nextReviewsKey = ["fund", "reviews", "next"] as const;

/** When each holding is next reviewed, as the engine judges it at the clock's session (one read for every holding). */
export function useNextReviews(enabled = true) {
  return useQuery({ queryKey: nextReviewsKey, queryFn: () => unwrap(api.GET("/api/fund/reviews/next")), enabled, staleTime: Infinity });
}

const debateQuery =(id: string) => ({
  queryKey: queryKeys.debate(id),
  queryFn: () => unwrap(api.GET("/api/room/debates/{debate_id}", { params: { path: { debate_id: id } } })),
  staleTime: Infinity,
});

/** Several finished debates at once, each cached under the room's own key. */
export function useDebateBodies(ids: readonly string[], enabled = true) {
  return useQueries({ queries: ids.map((id) => ({ ...debateQuery(id), enabled })) });
}
