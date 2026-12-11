"use client";

// One chat, kept current while Nebula answers (WT-72 step 7), as the agent room follows a debate
// (components/room/stream.ts): the events stream sends one event per stored item and one per
// status change, never a token (CHAT.md C1), and each goes straight into the page. When the reply
// ends the chat is read once more, so the page ends on the stored record. Without a stream (mock
// mode, no EventSource, a proxy that refuses it) the page reads the chat on a timer instead.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, unwrap } from "@/lib/api/client";
import { apiBaseUrl, isMockMode } from "@/lib/api/config";
import { queryKeys } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import type { Conversation } from "./chat";

export type ChatEvent = components["schemas"]["ChatEvent"];

/** How often the page reads a working chat when there is no stream. Mock mode's steps land
 * 800 ms and more apart (mocks/nebula.ts), so each arrives on its own read. */
export const POLL_MS = 700;
/** A stream that stays reconnecting this long has dropped: say so rather than wait forever. */
const STALL_MS = 10_000;

/** A chat with one event applied. An item already here (the stream resends every stored item
 * when it reconnects) is left as it is. */
export function applyChatEvent(c: Conversation, ev: ChatEvent): Conversation {
  if (ev.kind === "item") {
    const it = ev.item;
    if (!it || c.items.some((x) => x.id === it.id)) return c;
    return { ...c, items: [...c.items, it].sort((a, b) => a.seq - b.seq) };
  }
  return ev.status && ev.status !== c.conversation.status ? { ...c, conversation: { ...c.conversation, status: ev.status } } : c;
}

export function useLiveChat(id: string | null) {
  const client = useQueryClient();
  const noStream = () => isMockMode() || typeof EventSource === "undefined";
  const [polling, setPolling] = useState(noStream);
  const [stalled, setStalled] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const q = useQuery({
    queryKey: queryKeys.conversation(id ?? ""),
    queryFn: () => unwrap(api.GET("/api/nebula/conversations/{conversation_id}", { params: { path: { conversation_id: id ?? "" } } })),
    enabled: id !== null,
    staleTime: Infinity,
    retry: false,
    // A read that fails while it works is a dropped connection: stop asking and say so.
    refetchInterval: (query) => (polling && query.state.data?.conversation.status === "working" && query.state.status !== "error" ? POLL_MS : false),
  });
  const working = q.data?.conversation.status === "working";
  useEffect(() => {
    if (!id || !working || polling || stalled) return;
    const key = queryKeys.conversation(id);
    const source = new EventSource(`${apiBaseUrl()}/api/nebula/conversations/${encodeURIComponent(id)}/events`);
    const onEvent = (e: MessageEvent<string>) => {
      let ev: ChatEvent;
      try {
        ev = JSON.parse(e.data) as ChatEvent;
      } catch {
        return;
      }
      client.setQueryData<Conversation>(key, (old) => (old ? applyChatEvent(old, ev) : old));
      // The reply ended: every item before it is stored, so read the chat once and end on the record.
      if (ev.kind === "status" && ev.status === "idle") {
        void client.invalidateQueries({ queryKey: key });
        void client.invalidateQueries({ queryKey: queryKeys.conversations, exact: true });
      }
    };
    source.addEventListener("item", onEvent);
    source.addEventListener("status", onEvent);
    source.onmessage = onEvent;
    let stall: ReturnType<typeof setTimeout> | undefined;
    source.onopen = () => clearTimeout(stall);
    source.onerror = () => {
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
  }, [id, working, polling, stalled, attempt, client]);
  // When a reply ends, the list's order and status follow.
  const wasWorking = useRef(false);
  useEffect(() => {
    if (wasWorking.current && !working) void client.invalidateQueries({ queryKey: queryKeys.conversations, exact: true });
    wasWorking.current = working;
  }, [working, client]);
  const dropped = working && (stalled || (polling && q.isRefetchError));
  const reconnect = () => {
    if (polling && noStream()) {
      void q.refetch();
      return;
    }
    setPolling(false);
    setStalled(false);
    setAttempt((a) => a + 1);
  };
  return { ...q, dropped, reconnect } as const;
}
