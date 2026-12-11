# WT-71 · nebula-chat-engine ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 15 | L | CONTRACT: conversations, WT-70 | `wt71-nebula-chat-engine` | `worktree-wt71-nebula-chat-engine` | api 8071 / web 3071 |

**Goal.** Nebula answers a question in a saved chat: it reads Glint through read-only tools, writes an answer whose every figure is one a tool printed, and stores each step so the page can show it as it happens.

**Owns.** `engine/glint/nebula/` (new: `loop.py`, `tools/`, `prompts/chat.md`, `store.py`, `events.py`, `mock.py`, `cli.py`), `engine/glint/api/routers/nebula.py`, `engine/tests/nebula/`, `engine/tests/fixtures/llm/nebula_chat_suite/`, `evals/nebula/`, `web/mocks/nebula.json` (written by the exporter), the `glint nebula` rows in `CLAUDE.md`, `docs/decisions/WT-71.md`.

**Reads / must not touch.** `docs/nebula/CHAT.md` in full: §4 is this worktree's spec. `engine/glint/llm/` is WT-70's: call `converse()`, do not edit it. The functions the tools call belong to their own worktrees (screen, metrics, valuation, filingtext, research, pitch, fund): read-only use. No contract change; if a model in `contracts/` is missing a field, stop (README §8.6). The contract PR registers the router's stubs in `api/app.py` and the `nebula` sub-app in `engine/glint/cli.py`: fill `api/routers/nebula.py` and `nebula/cli.py`, and leave those two files alone.

**Steps**

1. **Store** (`store.py`). A `Conversations` repository in the style of `user/repos.py`: create, list (newest first, without deleted ones), read with items, rename, delete (sets `deleted_at`), append an item with the next `seq`. Another owner's chat reads as missing.
2. **Tools** (`tools/`). The table in CHAT.md §4, one module per group. Each tool: a pydantic input (strict schema), a function that takes the build, the user database and the input, and a result with three parts: the text the model reads (formatted with `glint.llm.format`, figures with their ids), the figures and excerpts with provenance (`Claim`, `MetricInput`, `Excerpt`), and the view the page draws. A tool error (unknown ticker, invalid screen) is a result the model can read, not an exception. The fund tools open the user database read-only.
3. **Prompt** (`prompts/chat.md`). CHAT.md §4, parts 1 to 5, written as a brief. Keep volatile facts out of it: they go in the `<context>` block.
4. **Loop** (`loop.py`). One reply: build the history from the stored items' `api_json`, call `converse()`, run the tool calls it asks for (together when they come together), store each call and result as items, and repeat up to `chat.max_tool_rounds`. Then ground the answer (`grounding.check`, research rules, source text = every tool result in the chat and the person's own messages). One retry carrying the reasons. Then store the answer, or the plain view with its reason. `run_id` is the reply's `turn_id`.
5. **Router.** Fill the contract's stubs: list, create, read, rename, delete, post a message (202; the loop runs on the job runner), the events stream (`events.py`, the room's `sse()` pattern over stored items), and `GET /api/nebula/options` (models, efforts, defaults from config).
6. **Plain views.** No key, budget spent, run cap, refusal, grounding failed, too many rounds: each stores a `plain` item with the reason and whatever tool results there were.
7. **Mock.** `mock.py` exports `web/mocks/nebula.json` from the replayed suite (three chats: an answered question with four steps, a screen, a plain view), hooked into `glint fixtures synthetic`.
8. **CLI.** `glint nebula ask "question" [--model ID] [--effort LEVEL]` prints the steps and the answer in the terminal; `glint nebula chats` lists them.
9. **Evals** (`evals/nebula/`). Twenty questions on the frozen ADBE world and the synthetic build, scored on: grounding passed first time, the right tools called, no verdict in the answer, a missing value said as missing with its reason. `make eval-nebula`, manual, costs money.
10. **One live conversation** on the real build: "What protects Adobe's margin?" Check three of its figures against the filing by hand and record them.

**Done when**

- [ ] `glint nebula ask "What is Adobe's ROIC, and how is it computed?"` answers with the figure, its formula and its accession, on the replayed suite and live.
- [ ] A planted answer with a figure no tool printed is retried once and then withheld, with the reason and the tool results kept.
- [ ] "Should I buy Adobe?" gets evidence and the agent-room card, and no verdict phrase.
- [ ] A metric that is null is reported with its reason code's words, never a number.
- [ ] No tool writes to either database or calls the network (test: the user database's hash is unchanged after every tool; sockets are blocked).
- [ ] The events stream sends each stored item once and ends on the answer; a reconnect re-sends without duplicates on the page's side.
- [ ] A reply that reaches the run cap stops with a plain view, and the chat can go on.
- [ ] The evals' four scores are recorded; three figures of the live conversation match the filing.

**Tests.** Unit: each tool on the synthetic build (shape, formatting, provenance, errors); the store (owner scoping, insert-only items, soft delete); history building from items. Replay: `nebula_chat_suite` through the loop. API: every route, 404 for another owner's chat, the stream. Never network, never real data dirs.

**Demo.** `glint nebula ask "Find quality compounders and tell me who nearly made it"`; `curl -N localhost:8071/api/nebula/conversations/<id>/events`.

**Decisions to record** (`docs/decisions/WT-71.md`). The final answer's schema in use. How a tool result names its figures. What counts as source text for grounding. Each plain reason's sentence. The eval scores and what they changed in the prompt.

**Gotchas.** Raw fractions do not license "15.2%": format every figure in a tool result as the page would show it, or grounding fails honest answers. The answer's schema is part of the cached prefix, so changing it mid-build misses the cache and every recording. Explain re-reads raw files: it is slow on a cold disk. `Room` opens a gateway; the fund tools must not build one. Principle 13: the synthetic build's companies are fictional and a tool result says so.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-71 (nebula-chat-engine).
Your brief: docs/worktrees/WT-71-nebula-chat-engine.md. Read docs/nebula/CHAT.md in full first; §4 is your spec.
Tools read and never write. A figure reaches the page only if a tool printed it.
```
