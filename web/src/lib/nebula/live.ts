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

/** How often the page reads a working chat when there is no stream. Mock mode's items land 300 ms
 * and more apart (mocks/nebula.ts), so two can arrive on one read; each still shows in order. */
export const POLL_MS = 700;
/** A stream that stays reconnecting this long has dropped: say so rather than wait forever. A
 * stream that is open but quiet has not: a model can think for a while between steps. */
export const STALL_MS = 10_000;

const ENDS = new Set(["answer", "plain"]);

/** A chat with one event applied. An item already here (the stream resends every stored item
 * when it reconnects) is left as it is. An answer or a plain view ends the reply, so the chat is
 * idle from then on whether or not a status event follows it. */
export function applyChatEvent(c: Conversation, ev: ChatEvent): Conversation {
  if (ev.kind === "item") {
    const it = ev.item;
    if (!it || c.items.some((x) => x.id === it.id)) return c;
    const items = [...c.items, it].sort((a, b) => a.seq - b.seq);
    const ended = ENDS.has(items.at(-1)!.kind);
    return { ...c, items, conversation: ended && c.conversation.status !== "idle" ? { ...c.conversation, status: "idle" } : c.conversation };
  }
  return ev.status && ev.status !== c.conversation.status ? { ...c, conversation: { ...c.conversation, status: ev.status } } : c;
}

/** What the stream needs of an EventSource (a fake one in tests). */
export type StreamSource = {
  readonly readyState: number;
  onopen: ((e: Event) => void) | null;
  onerror: ((e: Event) => void) | null;
  onmessage: ((e: MessageEvent<string>) => void) | null;
  addEventListener(type: "item" | "status", fn: (e: MessageEvent<string>) => void): void;
  close(): void;
};
const CLOSED = 2; // EventSource.CLOSED

/**
 * Follows one chat's stream: each event to `onEvent`; a stream the server closed to `onClosed`
 * (the page reads on a timer instead); a stream still reconnecting after `STALL_MS` is closed and
 * goes to `onStalled`. Every drop that recovers disarms the stall, so the next drop arms it again.
 * Returns the stop function.
 */
export function followStream(source: StreamSource, h: { onEvent(ev: ChatEvent): void; onClosed(): void; onStalled(): void }, timers: { set: typeof setTimeout; clear: typeof clearTimeout } = { set: setTimeout, clear: clearTimeout }): () => void {
  let stall: ReturnType<typeof setTimeout> | undefined;
  const disarm = () => {
    if (stall !== undefined) timers.clear(stall);
    stall = undefined;
  };
  const onEvent = (e: MessageEvent<string>) => {
    disarm();
    let ev: ChatEvent;
    try {
      ev = JSON.parse(e.data) as ChatEvent;
    } catch {
      return;
    }
    h.onEvent(ev);
  };
  source.addEventListener("item", onEvent);
  source.addEventListener("status", onEvent);
  source.onmessage = onEvent;
  source.onopen = disarm;
  source.onerror = () => {
    if (source.readyState === CLOSED) {
      disarm();
      h.onClosed();
    } else if (stall === undefined)
      stall = timers.set(() => {
        stall = undefined;
        source.close();
        h.onStalled();
      }, STALL_MS);
  };
  return () => {
    disarm();
    source.close();
  };
}

export function useLiveChat(id: string | null) {
  const client = useQueryClient();
  const noStream = isMockMode() || typeof EventSource === "undefined";
  // Kept per chat: a stream that failed for one chat says nothing about the next one opened.
  const [pollFor, setPollFor] = useState<string | null>(null);
  const [stallFor, setStallFor] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const polling = noStream || (id !== null && pollFor === id);
  const stalled = id !== null && stallFor === id;
  const q = useQuery({
    queryKey: queryKeys.conversation(id ?? ""),
    queryFn: () => unwrap(api.GET("/api/nebula/conversations/{conversation_id}", { params: { path: { conversation_id: id ?? "" } } })),
    enabled: id !== null,
    // Read again on every open: a chat cached while it worked may have finished since.
    staleTime: 0,
    refetchOnWindowFocus: false,
    retry: false,
    // A read that fails while it works is a dropped connection: stop asking and say so.
    refetchInterval: (query) => (polling && query.state.data?.conversation.status === "working" && query.state.status !== "error" ? POLL_MS : false),
  });
  const working = q.data?.conversation.status === "working";
  useEffect(() => {
    if (!id || !working || polling || stalled) return;
    const key = queryKeys.conversation(id);
    const source = new EventSource(`${apiBaseUrl()}/api/nebula/conversations/${encodeURIComponent(id)}/events`);
    return followStream(source, {
      onEvent: (ev) => {
        client.setQueryData<Conversation>(key, (old) => (old ? applyChatEvent(old, ev) : old));
        // The reply ended: every item before it is stored, so read the chat once and end on the record.
        const ended = (ev.kind === "status" && ev.status === "idle") || (ev.kind === "item" && !!ev.item && ENDS.has(ev.item.kind));
        if (ended) {
          void client.invalidateQueries({ queryKey: key });
          void client.invalidateQueries({ queryKey: queryKeys.conversations, exact: true });
        }
      },
      onClosed: () => setPollFor(id),
      onStalled: () => setStallFor(id),
    });
  }, [id, working, polling, stalled, attempt, client]);
  // When a reply ends, the list's order and status follow.
  const wasWorking = useRef(false);
  useEffect(() => {
    if (wasWorking.current && !working) void client.invalidateQueries({ queryKey: queryKeys.conversations, exact: true });
    wasWorking.current = working;
  }, [working, client]);
  const dropped = working && (stalled || (polling && q.isRefetchError));
  const reconnect = () => {
    if (noStream) {
      void q.refetch();
      return;
    }
    setPollFor(null);
    setStallFor(null);
    setAttempt((a) => a + 1);
  };
  return { ...q, dropped, reconnect } as const;
}
