# Transaction ledger and D2 spending memory

Aster processes its transaction dataset as normal transaction data in retrieval,
reasoning, eval inputs and Memory Explorer. The seed/daily generator remains the
source of the dataset; the application does not connect to or verify purchases
against a financial institution. No special synthetic-data warning or exclusion
is attached to active transaction memory.

## Storage

| SQLite table | Purpose |
| --- | --- |
| `transactions` | Transaction ID, owner, date, merchant, integer minor-unit amount, USD currency, category, generator version and created time |
| `transaction_users` | Enrollment and generation setting per user |
| `transaction_days` | Per-user/day generation idempotency and D2 projection completion |
| `memory_transaction_sources` | Ownership, date range, category and transaction IDs backing each L1 note |
| `memory_l1` / metadata / embeddings | Normal spending notes, source metadata and semantic vectors |
| `memory_l2_entities` / edges / evidence | Person → SpendingPeriod → SpendingCategory with source-note citations |
| `memory_l3_summaries` | Normal `spending` domain, `spending` summary type; category totals and date range in metadata |

The former `synthetic` columns are removed. Shared L1/L2/L3 storage is reused;
there is no separate transaction-only memory database or L3 table. Context
Builder, the authenticated memory-service `transactions` operation and Memory
Explorer all read the canonical tables. The inspector's L3 payload uses `spending`.

## Memory Explorer

Open `/memory?view=transactions`, or select **Transactions** in Memory Explorer.
The view shows a paginated, newest-first ledger (date, merchant, category, amount),
exact integer-minor-unit category totals and spending shares. Search matches the
merchant, category, date or transaction ID. Totals and date range cover all matching
records, not just the visible page; currencies are aggregated separately.

The existing inspection endpoint accepts `layer=transactions` with `q`, `limit`
and `offset`. It is served through the Memory & Knowledge Service. Regular users
can inspect only their own ledger; owner access can select any user. Inspection
is read-only and does not trigger D1/D2, generate transactions or invoke an LLM.

## Daily processing

The initial seed creates ledger rows only. D2_TRANSACTIONS adds two to four
transactions per enrolled user/local day, consolidates a rolling 30-day period,
and writes category L1 notes, L2 relationships and the L3 spending summary.
Categories include dining, entertainment, airline, hotel, groceries, clothing,
real estate, car, electronics, furniture, kitchenware, party expenses and sports.
Amounts and counts are computed exactly in Python. Active/paused foreground work
and disabled memory settings defer background processing. Existing user timezones
and D2 hours apply. Generation and projection are idempotent.

The ontology defines `SpendingPeriod`, `SpendingCategory`, `has_spending` and
`spending_category`; new transactions reuse these types. Transaction totals are
evidence of spending in this dataset, not automatic proof of enduring preferences.

## Migration 6

An atomic SQLite migration renames ledger/enrollment/day tables, removes the
legacy flags, normalizes active L1 text/keys/metadata, updates L2 labels/types and
relationships, and moves the spending domain to `spending`. It publishes a new
ontology version rather than rewriting historical versions. Graph IDs, note IDs,
transaction IDs, citations, monetary totals, withdrawal state and personal
profiles are preserved. Legacy opaque source IDs remain stable for compatibility; Memory Explorer uses
normal spending labels for their citation links.
Changed L1 vectors are invalidated and regenerated from the normalized text;
FTS is refreshed and the ten-minute context cache cleared. Old table names remain
only in historical migration code/tests. Historical chats, eval snapshots,
recorded judge prompts, completed workflow IDs and ontology versions are audit
records and are not rewritten to pretend earlier executions used new wording.

Before live migration, create a consistent SQLite backup, verify a cloned
migration and restart main/memory writers only when foreground execution is idle.
The migration rolls back on conflicts or foreign-key violations. Source-linked
withdrawal keeps forgotten markers so future D2 does not recreate removed notes.

## Commands and tests

```sh
.venv/bin/python -m personal_agent.knowledge.transactions seed --days 30
.venv/bin/python -m personal_agent.knowledge.transactions status
.venv/bin/python -m pytest -q tests/test_transactions.py tests/test_transaction_label_migration.py tests/test_domain_summaries.py
```
