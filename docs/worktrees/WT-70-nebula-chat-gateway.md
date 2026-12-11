# WT-70 · nebula-chat-gateway

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 15 | M | CONTRACT: conversations | `wt70-nebula-chat-gateway` | `worktree-wt70-nebula-chat-gateway` | api 8070 / web 3070 |

**Goal.** The gateway can hold a conversation: the caller's messages, tools, an effort and a model from the allowed list, with every round priced, capped, metered and replayable. Nothing that calls the gateway today changes.

**Owns.** `engine/glint/llm/` (a new `converse` path in `client.py`, the block-keeping response in `transport.py`, `config.py`), the `max_tokens.nebula_chat` value in `config/llm.yaml`, `engine/tests/llm/`, `engine/tests/fixtures/llm/gateway_converse/`, `docs/decisions/WT-70.md`.

**Reads / must not touch.** `docs/nebula/CHAT.md` §2 and §3. `docs/decisions/WT-21.md` (why the gateway is shaped as it is) and `WT-68.md`. `engine/glint/llm/grounding.py`: its rules do not change. `engine/glint/contracts/`: the `chat` block and the enums are the contract PR's.

**Steps**

1. **Read first.** Anthropic's guidance on the models in `chat.models`: tool use with `tool_choice: auto`, `strict: true`, adaptive thinking, `output_config.effort`, thinking blocks passed back unchanged, and what happens to them when the model changes mid-conversation. Record what you confirmed, with the page, in the decisions file.
2. **Response with blocks.** The transport returns every content block of a chat response (text, `tool_use`, `thinking`), the stop reason and the usage. Recordings store the same. `complete()` keeps using the text-only path it has.
3. **`Gateway.converse()`.** One round: `system`, the caller's `messages`, `tools`, `output_config` (the answer's JSON schema and the effort), a model chosen by id and checked against `chat.models`. It returns the blocks, the stop reason, the cost and the call id. It never loops: the loop is WT-71's.
4. **Caps and metering.** Each round reserves against the monthly cap and the run cap with the caller's `run_id`, exactly as `complete()` does, and writes one `llm_calls` row (`purpose` `nebula_chat`, `ref_kind` `conversation`). `Work.REQUESTED` always. A cap that stops a round returns the plain reason; nothing raises.
5. **Caching.** One breakpoint on the system and tools prefix, one on the last message, so a long chat reads its history from the cache. Verify with `cache_read_input_tokens` in the recorded suite.
6. **Refusals and stops.** `refusal`, `max_tokens` and `pause_turn` each map to a plain reason or a resend, decided and recorded.
7. **Replay.** A `gateway_converse` suite: a two-tool, three-round conversation on fixed tool results, recorded once (`glint llm record`), replayed in tests.

**Done when**

- [ ] A recorded three-round conversation replays in tests with no network.
- [ ] The request `complete()` builds for every existing purpose is byte-identical to today's: every existing recording still hits. (Test: the suites pass unchanged.)
- [ ] A round that would pass the run cap is refused before sending, with `PlainReason.RUN_BUDGET`, mid-conversation.
- [ ] A model id outside `chat.models`, or an effort outside the five levels, is refused before sending.
- [ ] `glint llm usage --by purpose --by model` shows `nebula_chat` rows under the right model.
- [ ] Only `engine/glint/llm/` imports the SDK (`test_llm_gateway_rule.py` still passes).

**Tests.** Unit: request building (tools, effort, history order, cache breakpoints), reservation per round, each stop reason. Replay: the suite. No network, no real data dirs.

**Demo.** `uv run pytest tests/llm -q`; `glint llm record gateway_converse --yes` once (costs money, under $0.50); `glint llm usage --by purpose`.

**Decisions to record** (`docs/decisions/WT-70.md`). What step 1 confirmed. How thinking blocks are stored and replayed. What each stop reason becomes. Whether the answer cache applies to a chat round (expected: no).

**Gotchas.** A forced tool choice is a 400 on Sonnet 5.5 and Opus 5.5. `thinking: disabled` is a 400 on both. Opus 5.5's default effort is medium and Sonnet 5.5's is high, so always send the effort. A recording is keyed by the whole request body: one extra field on an existing purpose misses every recording. `max_tokens` caps thinking and the answer together, and the budget's estimate assumes all of it is used.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-70 (nebula-chat-gateway).
Your brief: docs/worktrees/WT-70-nebula-chat-gateway.md. Read docs/nebula/CHAT.md and docs/decisions/WT-21.md first.
converse() is one round, never a loop. Nothing an existing caller sends may change by a byte.
```
