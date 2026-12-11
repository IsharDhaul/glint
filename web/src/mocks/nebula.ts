// Mock mode's Nebula (WT-72): saved chats and one scripted reply, in the contract's shapes, until
// WT-71's engine answers /api/nebula/*. Illustrative (principle 13): the figures are copied from a
// real ADBE report (web/mocks/nebula.json says which); Nebula's words are written for the mock.
//
// A reply is a timeline, not a timer: the store keeps when it started and, each time a chat is
// read, adds the items whose moment has passed. So a reply carries on across a reload, and tests
// can move the clock. Chats are kept in localStorage, so a reload still lists them.

import type { components } from "@/lib/api/types";
import { titleFrom } from "@/lib/nebula/chat";
import type { MockResult } from "./user";

type S = components["schemas"];
type Item = S["ConversationItem"];
type Summary = S["ConversationSummary"];
type Reason = S["ChatPlainReason"];
type Effort = S["ChatEffort"];

export type ScriptStep = { call: S["ChatToolCall"]; result: S["ChatToolResult"] };
export type PlainScript = { steps: number; message: string; grounding?: S["GroundingResult"] };
export type NebulaMockFile = {
  options: S["NebulaOptionsResponse"];
  conversations: S["ConversationResponse"][];
  script: { steps: ScriptStep[]; answer: S["ChatAnswer"]; build_id: string; cost_usd: number; plains: Partial<Record<Reason, PlainScript>> };
};

/** The scripted timing (docs/decisions/WT-72.md): a step's call lands `STEP_GAP_MS` after the
 * last step's, its result `RESULT_MS` after its call, and the answer `END_MS` after the last result. */
export const FIRST_MS = 500;
export const STEP_GAP_MS = 1300;
export const RESULT_MS = 800;
export const END_MS = 300;

type Pending = { turnId: string; startedAt: number; model: string; effort: Effort; plain: Reason | null; added: number };
type Stored = { summary: Summary; items: Item[]; deletedAt: string | null; pending: Pending | null };
type State = { v: 1; chats: Stored[] };

export const STORE_KEY = "glint.mock.nebula";

export type NebulaDeps = {
  now?: () => number;
  newId?: () => string;
  storage?: Pick<Storage, "getItem" | "setItem"> | null;
  /** Which plain view a new reply ends in, or null for the answer (`?plain=` in mock mode). */
  plain?: () => Reason | null;
  /** True: the store starts with no chats (`?mock=empty`). */
  empty?: () => boolean;
};

function fail<T>(status: number, error: S["ErrorCode"], message: string, path?: (string | number)[]): MockResult<T> {
  return path ? { status, error, message, path } : { status, error, message };
}
const ok = <T>(body: T, status = 200): MockResult<T> => ({ status, body });

/** One reply's moments, from its start: each step's call and result, then its end. */
export function timeline(steps: number): { at: number; kind: "tool_call" | "tool_result" | "end"; step: number }[] {
  const out: { at: number; kind: "tool_call" | "tool_result" | "end"; step: number }[] = [];
  for (let i = 0; i < steps; i++) {
    const call = FIRST_MS + i * STEP_GAP_MS;
    out.push({ at: call, kind: "tool_call", step: i }, { at: call + RESULT_MS, kind: "tool_result", step: i });
  }
  const last = steps > 0 ? FIRST_MS + (steps - 1) * STEP_GAP_MS + RESULT_MS : FIRST_MS;
  out.push({ at: last + END_MS, kind: "end", step: steps });
  return out;
}

export class MockNebula {
  private state: State | null = null;
  private readonly now: () => number;
  private readonly newId: () => string;
  private readonly storage: Pick<Storage, "getItem" | "setItem"> | null;
  private readonly plain: () => Reason | null;
  private readonly empty: () => boolean;

  constructor(
    private readonly file: NebulaMockFile,
    deps: NebulaDeps = {},
  ) {
    this.now = deps.now ?? (() => Date.now());
    this.newId = deps.newId ?? (() => crypto.randomUUID().replaceAll("-", ""));
    this.storage = deps.storage === undefined ? browserStorage() : deps.storage;
    this.plain = deps.plain ?? (() => null);
    this.empty = deps.empty ?? (() => false);
  }

  private iso(ms = this.now()): string {
    return new Date(ms).toISOString();
  }

  private load(): State {
    if (this.state) return this.state;
    let s: State | null = null;
    try {
      const raw = this.storage?.getItem(STORE_KEY);
      const parsed = raw ? (JSON.parse(raw) as State) : null;
      if (parsed?.v === 1 && Array.isArray(parsed.chats)) s = parsed;
    } catch {
      s = null;
    }
    this.state = s ?? { v: 1, chats: this.empty() ? [] : this.file.conversations.map((c) => ({ summary: c.conversation, items: c.items, deletedAt: null, pending: null })) };
    return this.state;
  }

  private save(): void {
    try {
      this.storage?.setItem(STORE_KEY, JSON.stringify(this.state));
    } catch {
      // A full store: the chats last for this page.
    }
  }

  private find(id: string): Stored | null {
    const c = this.load().chats.find((x) => x.summary.id === id);
    return c && !c.deletedAt ? c : null;
  }

  /** Adds every item of a running reply whose moment has passed. */
  private advance(c: Stored): void {
    const p = c.pending;
    if (!p) return;
    const script = this.file.script;
    const plainScript = p.plain ? script.plains[p.plain] : undefined;
    const steps = script.steps.slice(0, plainScript ? plainScript.steps : script.steps.length);
    const moments = timeline(steps.length);
    const elapsed = this.now() - p.startedAt;
    let changed = false;
    while (p.added < moments.length && moments[p.added]!.at <= elapsed) {
      const m = moments[p.added]!;
      const at = this.iso(p.startedAt + m.at);
      const base = { id: this.newId(), seq: c.items.length + 1, turn_id: p.turnId, created_at: at };
      if (m.kind === "tool_call") c.items.push({ ...base, kind: "tool_call", tool_call: steps[m.step]!.call });
      else if (m.kind === "tool_result") c.items.push({ ...base, kind: "tool_result", tool_result: steps[m.step]!.result });
      else {
        const totals = { model: p.model, effort: p.effort, cost_usd: p.plain === "no_api_key" || p.plain === "monthly_budget" ? 0 : script.cost_usd, build_id: script.build_id };
        if (p.plain && plainScript) c.items.push({ ...base, kind: "plain", plain: { reason: p.plain, message: plainScript.message, grounding: plainScript.grounding ?? null }, ...totals });
        else c.items.push({ ...base, kind: "answer", answer: script.answer, ...totals });
        c.summary = { ...c.summary, status: "idle", updated_at: at };
        c.pending = null;
      }
      p.added += 1;
      changed = true;
    }
    if (changed) this.save();
  }

  private response(c: Stored): S["ConversationResponse"] {
    this.advance(c);
    return { build_id: this.file.script.build_id, conversation: c.summary, items: [...c.items] };
  }

  options(): MockResult<S["NebulaOptionsResponse"]> {
    const p = this.plain();
    return ok({ ...this.file.options, model_available: p !== "no_api_key" && this.file.options.model_available });
  }

  list(): MockResult<S["ConversationListResponse"]> {
    const chats = this.load().chats.filter((c) => !c.deletedAt);
    for (const c of chats) this.advance(c);
    const conversations = chats.map((c) => c.summary).sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    return ok({ build_id: this.file.script.build_id, conversations });
  }

  get(id: string): MockResult<S["ConversationResponse"]> {
    const c = this.find(id);
    return c ? ok(this.response(c)) : fail(404, "UNKNOWN_CONVERSATION", `No chat with id ${id}`);
  }

  private check(body: S["ChatMessageIn"] | null): MockResult<never> | null {
    const text = typeof body?.text === "string" ? body.text.trim() : "";
    if (!text) return fail(422, "INVALID_REQUEST", "text: a message needs words", ["body", "text"]);
    if (text.length > this.file.options.max_message_chars) return fail(422, "INVALID_REQUEST", `text: at most ${this.file.options.max_message_chars} characters`, ["body", "text"]);
    if (body?.model && !this.file.options.models.some((m) => m.id === body.model)) return fail(422, "INVALID_REQUEST", `model: ${body.model} is not one the chat offers`, ["body", "model"]);
    if (body?.effort && !this.file.options.efforts.includes(body.effort)) return fail(422, "INVALID_REQUEST", `effort: ${body.effort} is not one the chat offers`, ["body", "effort"]);
    return null;
  }

  /** A message to a chat: stores it and starts the scripted reply. */
  private ask(c: Stored, body: S["ChatMessageIn"]): void {
    const now = this.now();
    const turnId = this.newId();
    const model = body.model ?? c.summary.model;
    const effort = body.effort ?? c.summary.effort;
    c.items.push({ id: this.newId(), seq: c.items.length + 1, turn_id: turnId, kind: "user", created_at: this.iso(now), user: { text: body.text.trim() } });
    c.summary = { ...c.summary, model, effort, status: "working", updated_at: this.iso(now) };
    c.pending = { turnId, startedAt: now, model, effort, plain: this.plain(), added: 0 };
  }

  start(body: S["ChatMessageIn"] | null): MockResult<S["ConversationResponse"]> {
    const bad = this.check(body);
    if (bad) return bad;
    const at = this.iso();
    const summary: Summary = {
      id: this.newId(),
      title: titleFrom(body!.text),
      model: body!.model ?? this.file.options.default_model,
      effort: body!.effort ?? this.file.options.default_effort,
      status: "idle",
      created_at: at,
      updated_at: at,
    };
    const c: Stored = { summary, items: [], deletedAt: null, pending: null };
    this.ask(c, body!);
    this.load().chats.push(c);
    this.save();
    return ok(this.response(c), 202);
  }

  send(id: string, body: S["ChatMessageIn"] | null): MockResult<S["ConversationResponse"]> {
    const c = this.find(id);
    if (!c) return fail(404, "UNKNOWN_CONVERSATION", `No chat with id ${id}`);
    this.advance(c);
    if (c.pending) return fail(409, "CONVERSATION_BUSY", "Nebula is still answering this chat's last message");
    const bad = this.check(body);
    if (bad) return bad;
    this.ask(c, body!);
    this.save();
    return ok(this.response(c), 202);
  }

  rename(id: string, body: S["ConversationRename"] | null): MockResult<S["ConversationResponse"]> {
    const c = this.find(id);
    if (!c) return fail(404, "UNKNOWN_CONVERSATION", `No chat with id ${id}`);
    const title = typeof body?.title === "string" ? body.title.trim() : "";
    if (!title || title.length > 120) return fail(422, "INVALID_REQUEST", "title: 1 to 120 characters", ["body", "title"]);
    c.summary = { ...c.summary, title };
    this.save();
    return ok(this.response(c));
  }

  /** Hides a chat (CHAT.md C7): it leaves the list and can't be opened; nothing is erased. */
  remove(id: string, confirm: string | null): MockResult<null> {
    if (confirm === null) return fail(422, "INVALID_REQUEST", "confirm is required: the chat's exact title", ["query", "confirm"]);
    const c = this.find(id);
    if (!c) return fail(404, "UNKNOWN_CONVERSATION", `No chat with id ${id}`);
    if (confirm !== c.summary.title) return fail(409, "CONFIRMATION_REQUIRED", `To delete the chat, confirm with its exact title ('${c.summary.title}')`);
    c.deletedAt = this.iso();
    this.save();
    return ok(null, 204);
  }
}

function browserStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

const PLAIN_REASONS: readonly Reason[] = ["no_api_key", "monthly_budget", "run_budget", "unpriced", "refusal", "model_error", "grounding_failed", "tool_rounds", "too_long"];
const PLAIN_KEY = "glint.mock.nebula.plain";

/** `?plain=<reason>` on a page in mock mode: every new reply in this tab ends in that plain view.
 * Kept for the tab (sessionStorage), as `?mock=` is, so moving between chats keeps it. */
export function readPlain(): Reason | null {
  if (typeof window === "undefined") return null;
  try {
    const p = new URLSearchParams(window.location.search).get("plain");
    if (p !== null) {
      if ((PLAIN_REASONS as string[]).includes(p)) sessionStorage.setItem(PLAIN_KEY, p);
      else sessionStorage.removeItem(PLAIN_KEY);
    }
    const stored = sessionStorage.getItem(PLAIN_KEY);
    return stored && (PLAIN_REASONS as string[]).includes(stored) ? (stored as Reason) : null;
  } catch {
    return null;
  }
}
