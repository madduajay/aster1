# Synthetic transaction memory

All generated records and derived memories are explicitly synthetic. They are not actual purchases and must never be interpreted as real preferences, wealth, income, debts or financial behavior. No real financial account is accessed.

## Lifecycle

1. Local administration seeds 30 calendar days for exactly `user01`–`user25`, without creating chat messages, sessions or memory notes:
   ```sh
   .venv/bin/python -m personal_agent.knowledge.transactions seed --days 30
   ```
2. The memory service's existing Temporal minute sweep discovers `D2_TRANSACTIONS` work at/after each user's configured daily D2 hour (default 02:00 in the user's timezone). Initial seeding also waits for this phase; seeding itself does not build memory.
3. A D2 transaction activity adds 2–4 transactions for the local day, unless already generated. It consolidates the latest 30 calendar days, then creates/updates L1, L2 and L3 in one SQLite transaction. The seed includes today's ledger, so its first D2 run projects it without adding duplicates.
4. Existing D1 embeddings and ordinary LLM D2 continue independently. Transaction category classification uses the generator's controlled merchant/category catalog; sums and projections are deterministic Python, **not an LLM classifier or LLM financial inference**. This is an additional D2 activity in the existing MemoryDream/MemorySweep workflow, not a new conversational agent or replacement for existing LLM dreaming.

No catch-up transactions are invented for days when the service was down; the next run adds the current local day's transactions. The initial seed has 30 days. Dreaming-disabled users and users with active/paused runs are deferred. A per-user/day key prevents duplicate generation under activity retries. An unprojected generated day stays eligible if projection fails. Memory refresh invalidates that user's hot context cache immediately.

## Storage

| Table | Purpose |
|---|---|
| `synthetic_transaction_users` | Explicit enrollment and synthetic generation setting |
| `synthetic_transaction_days` | User/date idempotency and projection completion |
| `synthetic_transactions` | Raw synthetic ledger; integer minor-unit USD amounts, date, merchant, category, generator version |
| `memory_transaction_sources` | Exact transaction IDs, date range, category and owner supporting each L1 note |
| `memory_l1` + existing metadata/FTS/embeddings | One current, clearly labeled category aggregate note per user/category |
| `memory_l2_entities`, `memory_l2_edges`, `memory_l2_evidence` | User → synthetic spending period → category, with category totals and source-note evidence |
| `memory_l3_summaries` | Shared L3 table: `domain='synthetic_spending'`, `summary_type='spending'`; text, note/node/edge citations and generic `metadata_json` containing the synthetic flag, exact category totals and date range. Personal profile rows remain separate by domain/type. |

The Context Builder receives the synthetic L3 domain summary alongside an existing personal summary. L1 notes participate in normal lexical/semantic/graph ranking. L2 uses the existing graph engine. A full category summary in L3 supports overall spending comparisons even when only a subset of notes ranks in the top eight. Memory Explorer shows the separate synthetic L3 card, existing L1 notes and graph. The memory service provides owner-scoped `transactions` reads through its authenticated internal operation API, capped at 500 rows.

Migration 4 permits `memory_l1.source_message` to be NULL for properly identified non-chat sources. Only an owned synthetic transaction source permits such a note to survive reconciliation. Existing chat provenance rules remain. The migration rebuilds the table atomically, preserves indexes, views and triggers, and runs a foreign-key check. Back up the live SQLite database and stop main/memory writers before applying it.

Migration 5 moves the 25 existing synthetic L3 summaries into `memory_l3_summaries`, verifies text/citations/totals and removes the redundant `synthetic_spending_summaries` table. It adds the general `metadata_json` column to the shared table. Personal-profile refreshes replace only `summary_type='profile'` rows; domain summaries are invalidated when their supporting notes/graph change. Unrelated personal-profile or user-version changes preserve the spending domain. There are now four transaction-specific tables, with L1/L2/L3 using the established layered tables.

D2 adds `SyntheticSpendingPeriod` and `SpendingCategory` entity types and `has_synthetic_spending` / `spending_category` relationships additively to the versioned ontology. It does not delete existing schema or claim an LLM invented this predefined schema.

## Verification

```sh
.venv/bin/pytest -q tests/test_synthetic_transactions.py
.venv/bin/python -m personal_agent.knowledge.transactions status
```

Tests cover all 25 owners, all 13 categories, exact sums/provenance, repeated seed/daily runs, timezone/disabled scheduling, crash retry, the actual Temporal activity entry point, retrieval/graph isolation, existing chat provenance, views/triggers and foreign keys. No paid model call is needed for the transaction D2 phase. Existing model inference/embedding behavior and cost policies continue unchanged.

## Initial deployment validation (2026-12-08)

- Live SQLite backed up before migration; foreign-key check passed.
- Seeded 2,263 transactions across 25 accounts and 13 categories.
- Existing Temporal D2 transaction activities completed for all 25 accounts, producing 325 L1 notes, 650 L2 edges and 25 separate L3 summaries.
- A copy of the populated live database passed migration preservation checks and 100 deterministic retrieval checks (four queries per user). These are retrieval checks, not 100 full harness/LLM answer evaluations.
- Full repository suite: 1,203 passed, 47 skipped. Additional final transaction/layer/inspector checks after the external-note withdrawal handling: 50 passed.
- Headless Chrome verified L1, graph, synthetic L3 and ontology visibility, with no browser errors and no mobile horizontal overflow.

External category-note withdrawal keeps a forgotten marker so later D2 processing does not reconstruct that category from retained ledger data; unrelated chat sources are never excluded through a NULL message reference. The underlying synthetic ledger remains available for inspection.

## Shared L3 correction (2026-12-08)

Migration 5 was applied to the running instance after a SQLite backup. All 25 spending summaries migrated; the four existing personal domain/profile summary rows, transaction ledger and L1/L2 records were preserved. The duplicate table is absent and foreign keys validate. Regression checks: 173 passed across domain migration, transaction D2, storage, retrieval traces, layered memory, inspector, cache, retention, name-memory and memory API tests. Memory Explorer passed desktop/mobile checks against the restarted main and memory services.

Category totals now reside in `memory_l3_summaries.metadata_json` under `category_totals`, selected by user, `domain='synthetic_spending'` and `summary_type='spending'`. The `synthetic` flag and period dates are in the same metadata object. Daily D2, retrieval and the inspector all use this shared row.
