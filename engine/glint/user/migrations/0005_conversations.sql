-- USER_SCHEMA_VERSION 5 (CONTRACT PR for Nebula's chat, WT-70 to WT-73; docs/nebula/CHAT.md).
-- A chat with Nebula, saved. `conversations` is the chat: its title (the first message, cut to
-- length), the model and effort the next reply uses (the last ones picked), and whether a reply
-- is in progress. Deleting a chat sets deleted_at: it is hidden, never erased (principle 9).
CREATE TABLE conversations (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    title TEXT NOT NULL,
    model TEXT NOT NULL,                         -- a model id from chat.models in config/llm.yaml
    effort TEXT NOT NULL,                        -- ChatEffort
    status TEXT NOT NULL,                        -- ChatStatus
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT                              -- NULL: listed
);
CREATE INDEX conversations_owner ON conversations (owner_id, updated_at);

-- One row per step, in order: what the person asked, each tool call and what the tool printed,
-- then the grounded answer or the plain view that ends the reply. payload_json is what the page
-- shows (contracts/nebula.py). api_json is the message as the model API had it (its role and
-- content blocks), replayed unchanged as the chat's history; NULL for a plain view, which the
-- model never saw. model, effort, cost_usd and build_id are set on the row that ends a reply:
-- the reply's own totals.
CREATE TABLE conversation_items (                -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    seq INTEGER NOT NULL,                        -- 1, 2, 3… within the chat
    turn_id TEXT NOT NULL,                       -- one reply: a question and everything up to its end
    kind TEXT NOT NULL,                          -- ChatItemKind
    payload_json TEXT NOT NULL,
    api_json TEXT,
    llm_call_id TEXT REFERENCES llm_calls(id),   -- the model call that produced this row, if one did
    build_id TEXT,
    model TEXT,
    effort TEXT,                                 -- ChatEffort
    cost_usd REAL,
    created_at TEXT NOT NULL,
    UNIQUE (conversation_id, seq)
);
CREATE INDEX conversation_items_turn ON conversation_items (owner_id, turn_id);

CREATE TRIGGER conversation_items_no_update BEFORE UPDATE ON conversation_items
BEGIN SELECT RAISE(ABORT, 'conversation_items is insert-only'); END;
CREATE TRIGGER conversation_items_no_delete BEFORE DELETE ON conversation_items
BEGIN SELECT RAISE(ABORT, 'conversation_items is insert-only'); END;
