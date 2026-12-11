import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import nebulaJson from "../../../mocks/nebula.json";
import type { NebulaMockFile } from "@/mocks/nebula";
import { applyChatEvent, type ChatEvent, followStream, STALL_MS, type StreamSource } from "./live";

const file = nebulaJson as unknown as NebulaMockFile;
const chat = file.conversations[0]!;

/** An EventSource the test drives: open, drop, close, and send events by name. */
class FakeSource implements StreamSource {
  readyState = 0;
  closed = false;
  onopen: ((e: Event) => void) | null = null;
  onerror: ((e: Event) => void) | null = null;
  onmessage: ((e: MessageEvent<string>) => void) | null = null;
  private named = new Map<string, (e: MessageEvent<string>) => void>();
  addEventListener(type: string, fn: (e: MessageEvent<string>) => void) {
    this.named.set(type, fn);
  }
  close() {
    this.closed = true;
    this.readyState = 2;
  }
  open() {
    this.readyState = 1;
    this.onopen?.(new Event("open"));
  }
  drop() {
    this.readyState = 0; // the browser reconnects by itself
    this.onerror?.(new Event("error"));
  }
  refuse() {
    this.readyState = 2; // the server said no: the browser gives up
    this.onerror?.(new Event("error"));
  }
  send(type: "item" | "status", ev: ChatEvent) {
    this.named.get(type)?.({ data: JSON.stringify(ev) } as MessageEvent<string>);
  }
}

function follow() {
  const source = new FakeSource();
  const events: ChatEvent[] = [];
  const h = { onEvent: (ev: ChatEvent) => void events.push(ev), onClosed: vi.fn(), onStalled: vi.fn() };
  const stop = followStream(source, h);
  return { source, events, h, stop };
}

describe("followStream", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("passes each event on, by name", () => {
    const { source, events } = follow();
    source.open();
    source.send("item", { kind: "item", conversation_id: "c", item: chat.items[1]!, status: null });
    source.send("status", { kind: "status", conversation_id: "c", item: null, status: "idle" });
    expect(events.map((e) => e.kind)).toEqual(["item", "status"]);
  });

  it("falls back to reading on a timer when the server closes the stream", () => {
    const { source, h } = follow();
    source.refuse();
    expect(h.onClosed).toHaveBeenCalledOnce();
    expect(h.onStalled).not.toHaveBeenCalled();
  });

  it("says the connection dropped after STALL_MS of reconnecting, and closes the stream", () => {
    const { source, h } = follow();
    source.open();
    source.drop();
    vi.advanceTimersByTime(STALL_MS - 1);
    expect(h.onStalled).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(h.onStalled).toHaveBeenCalledOnce();
    expect(source.closed).toBe(true);
  });

  it("arms the stall again after a drop that recovered", () => {
    const { source, h } = follow();
    source.open();
    source.drop();
    vi.advanceTimersByTime(STALL_MS / 2);
    source.open(); // back
    vi.advanceTimersByTime(STALL_MS * 2);
    expect(h.onStalled).not.toHaveBeenCalled();
    source.drop(); // and gone again
    vi.advanceTimersByTime(STALL_MS);
    expect(h.onStalled).toHaveBeenCalledOnce();
  });

  it("an open stream that is quiet has not dropped: a model can think between steps", () => {
    const { source, h } = follow();
    source.open();
    vi.advanceTimersByTime(STALL_MS * 6);
    expect(h.onStalled).not.toHaveBeenCalled();
  });

  it("stops cleanly: the stream closes and no stall fires later", () => {
    const { source, h, stop } = follow();
    source.drop();
    stop();
    vi.advanceTimersByTime(STALL_MS * 2);
    expect(source.closed).toBe(true);
    expect(h.onStalled).not.toHaveBeenCalled();
  });
});

describe("applyChatEvent", () => {
  const head = { ...chat, items: chat.items.slice(0, 2), conversation: { ...chat.conversation, status: "working" as const } };

  it("adds an item once, in order, and follows the status", () => {
    const next = applyChatEvent(head, { kind: "item", conversation_id: chat.conversation.id, item: chat.items[2]!, status: null });
    expect(next.items.map((i) => i.seq)).toEqual([1, 2, 3]);
    expect(applyChatEvent(next, { kind: "item", conversation_id: chat.conversation.id, item: chat.items[2]!, status: null })).toBe(next);
    expect(next.conversation.status).toBe("working");
    expect(applyChatEvent(next, { kind: "status", conversation_id: chat.conversation.id, item: null, status: "idle" }).conversation.status).toBe("idle");
  });

  it("an answer or a plain view ends the reply even when no status event follows it", () => {
    const all = { ...head, items: chat.items.slice(0, -1) };
    const end = chat.items.at(-1)!;
    expect(end.kind).toBe("answer");
    const next = applyChatEvent(all, { kind: "item", conversation_id: chat.conversation.id, item: end, status: null });
    expect(next.conversation.status).toBe("idle");
  });
});
