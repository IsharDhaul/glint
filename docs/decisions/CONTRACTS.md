# Contract changes

Every change to a contract (Screen DSL, API models, enums, DB DDL, stage interface) gets one dated line here,
made in its own `contract-<desc>` worktree and PR (see `docs/worktrees/README.md` §8.6).

- 2026-10-28: WT-00 — initial contracts: `DB_SCHEMA_VERSION = 1`, `dsl_version = 1`.
- 2026-10-29: `has_facts` (requested by WT-01) — `companies.has_facts` and `metrics_snapshot.has_facts` (BOOLEAN NOT NULL), `CompanyHeader.has_facts`, `Universe.include_no_facts=false` (§2.3: CIKs with no XBRL facts are excluded by default, toggleable). `DB_SCHEMA_VERSION` 1 → 2; rebuild synthetic with `make synthetic`.
