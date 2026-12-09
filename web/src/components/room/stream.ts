"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, unwrap } from "@/lib/api/client";
import { apiBaseUrl, isMockMode } from "@/lib/api/config";
import { queryKeys } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import type { Debate } from "@/lib/room";

type S = components["schemas"];
export type RoomEvent = S["RoomEvent"];
type DebateResponse = S["DebateResponse"];
type Usage = S["UsageResponse"];

const EVENT_KINDS = ["turn", "check", "decision", "status"] as const;
const POLL_MS = 2000;
/** A stream that stays reconnecting this long has dropped: say so rather than wait forever. */
const STALL_MS = 10_000;

/**
 * A debate with one server-sent event applied (D21). The stream sends every stored item again
 * when it reconnects, so an item already here is left as it is: a turn by its order, a check by
 * its stage (each stage is checked at most once).
 */
export function applyEvent(d: Debate, ev: RoomEvent): Debate {
  switch (ev.kind) {
    case "turn": {
      const t = ev.turn;
      if (!t || d.turns.some((x) => x.order === t.order)) return d;
      return { ...d, turns: [...d.turns, t].sort((a, b) => a.order - b.order) };
    }
    case "check": {
      const c = ev.check;
      if (!c || d.checks.some((x) => x.stage === c.stage)) return d;
      return { ...d, checks: [...d.checks, c] };
    }
    case "decision":
      return ev.decision && !d.decision ? { ...d, decision: ev.decision } : d;
    case "status":
      return ev.status && ev.status !== d.status ? { ...d, status: ev.status } : d;
  }
}

/**
 * One debate, kept current while it runs (WT-54, in place of WT-48's polling). The event stream
 * says when a turn, a check or the decision is stored, and each event goes straight into the
 * page; when the debate stops running it is read once more, so the page ends on the stored
 * record. If the stream can't be opened (mock mode has none, the browser has no EventSource, or
 * a proxy refuses it) the page asks again every two seconds instead. A debate that isn't running
 * is read once.
 */
export function useLiveDebate(id: string) {
  const client = useQueryClient();
  // Mock mode has no event stream, and a browser without EventSource can't follow one.
  const noStream = () => isMockMode() || typeof EventSource === "undefined";
  const [polling, setPolling] = useState(noStream);
  // The stream stalled while reconnecting; `attempt` reopens it on "Reconnect".
  const [stalled, setStalled] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const q = useQuery({
    queryKey: queryKeys.debate(id),
    queryFn: () =>
      unwrap(
        api.GET("/api/room/debates/{debate_id}", {
          params: { path: { debate_id: id } },
        }),
      ),
    staleTime: Infinity,
    // A read that fails while it runs is a dropped connection: stop asking and say so (WT-60).
    refetchInterval: (query) =>
      polling &&
      query.state.data?.debate.status === "running" &&
      query.state.status !== "error"
        ? POLL_MS
        : false,
  });
  const running = q.data?.debate.status === "running";
  useEffect(() => {
    if (!running || polling || stalled) return;
    const key = queryKeys.debate(id);
    const source = new EventSource(
      `${apiBaseUrl()}/api/room/debates/${encodeURIComponent(id)}/events`,
    );
    const onEvent = (e: MessageEvent<string>) => {
      let ev: RoomEvent;
      try {
        ev = JSON.parse(e.data) as RoomEvent;
      } catch {
        return;
      }
      client.setQueryData<DebateResponse>(key, (old) =>
        old ? { ...old, debate: applyEvent(old.debate, ev) } : old,
      );
      // The debate has moved on (awaiting you, decided, stopped): every row before that status
      // is stored, so read it once and end on the stored record. Not while it runs: a read in
      // flight could land after a newer event and undo it, and the stream never sends it again.
      if (ev.kind === "status" && ev.status && ev.status !== "running")
        void client.invalidateQueries({ queryKey: key });
    };
    for (const kind of EVENT_KINDS) source.addEventListener(kind, onEvent);
    let stall: ReturnType<typeof setTimeout> | undefined;
    source.onopen = () => clearTimeout(stall);
    source.onerror = () => {
      // CLOSED: it never opened, or the server refused it, so ask on a timer instead.
      // CONNECTING: the browser reconnects by itself, and the new stream sends every stored item
      // again (applyEvent leaves the ones already here alone), so nothing is read meanwhile. If it
      // is still reconnecting after STALL_MS, the connection has dropped: close it and say so.
      if (source.readyState === EventSource.CLOSED) setPolling(true);
      else if (stall === undefined)
        stall = setTimeout(() => {
          source.close();
          setStalled(true);
        }, STALL_MS);
    };
    return () => {
      clearTimeout(stall);
      source.close();
    };
  }, [running, polling, stalled, attempt, id, client]);
  // Dropped: the debate was running and the stream stalled, or the last timed read failed. The
  // page keeps what it has (whole turns only, never half of one) and offers to reconnect.
  const dropped = running && (stalled || (polling && q.isRefetchError));
  const reconnect = () => {
    if (polling && noStream()) {
      void q.refetch();
      return;
    }
    // The stream again: on connecting it sends every stored item, so nothing is read beside it
    // (a read landing after a newer event would undo it).
    setPolling(false);
    setStalled(false);
    setAttempt((a) => a + 1);
  };
  return {
    ...q,
    live: running ? (polling ? "polling" : "stream") : null,
    dropped,
    reconnect,
  } as const;
}

/**
 * Why a debate can't be started from the page right now, or null. Starting one calls a model, so
 * it needs a key and budget left; mock mode replays one recorded debate and runs none.
 */
export function startBlocked(
  usage: Pick<Usage, "model_available" | "spent_usd" | "monthly_budget_usd">,
  mock: boolean = isMockMode(),
): string | null {
  if (mock)
    return "Mock mode replays one recorded debate and can't run a new one. Start the API and set a model key to debate a company.";
  if (!usage.model_available)
    return "No model key is set, so no agent can be called. Set ANTHROPIC_API_KEY and restart the API.";
  if (usage.spent_usd >= usage.monthly_budget_usd)
    return "This month's model budget is spent, so no agent can be called until next month.";
  return null;
}

/**
 * Open a debate on a company (POST /api/room/proposals). The engine runs it in the background and
 * answers at once with the debate as it starts; the page then follows its event stream.
 */
export function useStartDebate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: S["ProposalRequest"]) =>
      unwrap(api.POST("/api/room/proposals", { body })),
    onSuccess: (res) => {
      client.setQueryData(queryKeys.debate(res.debate.id), res);
      void client.invalidateQueries({ queryKey: queryKeys.debates });
      void client.invalidateQueries({ queryKey: queryKeys.usage });
    },
  });
}
