"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, unwrap } from "@/lib/api/client";
import type { Choice } from "@/lib/valuation";
import { requestFor } from "@/lib/valuation";

// Valuation reads for the research report (WT-53). Build-scoped answers change once a day at most.
const STATIC = { staleTime: Infinity } as const;

/** The DCF's defaults and the ranges the sliders are limited to (config/valuation.yaml, via the API). */
export function useDcfConfig() {
  return useQuery({ queryKey: ["valuation", "config"], queryFn: () => unwrap(api.GET("/api/valuation/config")), ...STATIC });
}

/** The default case: the DCF on the configured defaults, with its inputs and sources, or n/m with the reason. A read; nothing is stored. */
export function useDefaultDcf(ticker: string) {
  return useQuery({ queryKey: ["valuation", "dcf", ticker, "default"], queryFn: () => unwrap(api.GET("/api/valuation/{ticker}/dcf", { params: { path: { ticker } } })), ...STATIC });
}

/**
 * The DCF on a person's own assumptions. Asking is deliberate (the server stores each answer, with
 * who chose the assumptions), so `choice` is null until the sliders have settled on something that
 * isn't the defaults, and an answer already seen is reused rather than asked again.
 */
export function useChosenDcf(ticker: string, choice: Choice | null) {
  return useQuery({
    queryKey: ["valuation", "dcf", ticker, choice],
    queryFn: () => unwrap(api.POST("/api/valuation/{ticker}/dcf", { params: { path: { ticker } }, body: requestFor(choice as Choice) })),
    enabled: choice !== null,
    placeholderData: keepPreviousData,
    retry: false, // a refusal (422) is an answer, not a blip
    ...STATIC,
  });
}

/** Peers (same sector and industry group, similar size), each multiple's median and the company's percentile. */
export function useComps(ticker: string) {
  return useQuery({ queryKey: ["valuation", "comps", ticker], queryFn: () => unwrap(api.GET("/api/valuation/{ticker}/comps", { params: { path: { ticker } } })), ...STATIC });
}
