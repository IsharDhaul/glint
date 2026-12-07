"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, unwrap } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";

type Job = components["schemas"]["Job"];
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const POLL_MS = 1000;
/** Ten minutes: a report is eight model calls; past this, say so and let the person reload. */
const GIVE_UP_AFTER = 600;

/**
 * Ask for the written report: one POST that starts a job (a model run), then the job is followed
 * until it finishes. Nothing here runs on its own: `start()` is called by a person pressing a
 * button after the cost was shown. When the job ends, the report and the spend meter are read again.
 */
export function useGenerateReport(ticker: string) {
  const client = useQueryClient();
  const [job, setJob] = useState<Job | null>(null);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const run = useMutation({
    mutationFn: async () => {
      setJob(null);
      const started = await unwrap(api.POST("/api/research/{ticker}", { params: { path: { ticker } }, body: { no_llm: false } }));
      let current = started.job;
      setJob(current);
      for (let i = 0; i < GIVE_UP_AFTER && alive.current && (current.status === "queued" || current.status === "running"); i++) {
        await sleep(POLL_MS);
        current = (await unwrap(api.GET("/api/jobs/{job_id}", { params: { path: { job_id: current.id } } }))).job;
        if (alive.current) setJob(current);
      }
      if (current.status === "failed") throw new Error(current.error ?? "The report wasn't written.");
      if (current.status !== "done") throw new Error("The report is taking longer than expected. Reload in a moment.");
      return current;
    },
    // Whatever happened, the meter may have moved; a finished job also made a report.
    onSettled: () => {
      void client.invalidateQueries({ queryKey: queryKeys.usage });
      void client.invalidateQueries({ queryKey: queryKeys.research(ticker) });
    },
  });
  return { start: () => run.mutate(), job, isRunning: run.isPending, isDone: run.isSuccess, error: run.error, reset: run.reset };
}
