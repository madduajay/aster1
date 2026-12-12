# Dining and travel preference histories

The owner operation `scripts/populate_interaction_history.py` adds a distinct dining and travel persona to each existing account, user01 through user25. It preserves existing conversations and identity facts. Dates are anchored explicitly with `--as-of`; rerunning the same batch does not duplicate imported records.

Each account receives 32 dated conversations, 232 messages, 26 enduring preference notes, and 120 historical request, comparison, feedback and reported-booking notes. Across 25 accounts this is 800 conversations, 5,800 messages and 3,650 L1 notes, including 650 enduring preference notes.

## Preference dimensions

Dining: cuisine and spice, neighborhood and atmosphere, usual reservation time and group size, menu/service style, seating, occasions, price style, drinks, desserts, ingredients, transport/access and booking preferences.

Travel: hotel brand, rating and setting; flight cabin, stops and itinerary style; destination interests; room features, amenities, seat choice, airport transport, season, trip duration, activities, daily pacing, party size, room count and booking terms.

Values vary by account. Qualitative price preferences do not establish a numeric budget, and a usual season or trip length does not establish dates for a new trip. Current explicit user instructions override a saved preference.

## Data flow and provenance

1. The operator calls the independent Memory & Knowledge Service with an authenticated, user-bound `interaction_history` operation. Only the harness role can access the import operation.
2. `seed` creates dated conversation messages and their normal L0 records atomically per user. No main-agent run, external reservation or booking tool is executed.
3. `project` validates source annotations against the owned user messages and writes ordinary L1 notes and typed L2 relationships using the existing memory validators and fenced publication transactions. This is deterministic source projection, not a D1 model run. Source reviews prevent a subsequent D1 from extracting the same imported messages again.
4. `embed` sends the imported note texts to the configured OpenAI embedding model. The normal service stores embeddings with their note IDs, model and content hash.
5. An actual D2 profile consolidation reads eligible durable notes, recent cross-chat evidence, relevant L2 relationships and existing profiles. Its LLM synthesis and independent grounding validation produce personal L3 summaries. Exact source wording can retain central explicit preferences when a grouped paraphrase is rejected. Older historical requests remain searchable L1/L2 records even when outside the 90-day observed-pattern window.

Ordinary conversation and memory labels are shown in the dashboard. The internal import ledger retains `origin=authored_history` and `external_actions=0`. Reported historical bookings must not be presented as reservations executed or verified by Aster.

The additional audit tables are `interaction_history_imports`, `interaction_history_sessions` and `interaction_history_sources`. Canonical memory remains in the existing L0–L3 tables. Every note has a user-message citation; source annotations and projected note IDs make the import inspectable and resumable.

## Customer criteria policy

Aster no longer supplies global dining/travel customer defaults for dates, duration, occupancy, room count, cabin, star rating or price range. Provider criteria leave necessary unknown values missing. The gateway binds counts and cabin/rating to explicit relevant conversation evidence or owned preferences. It preserves source-backed pending-task details across short follow-ups. When dates or other necessary details are missing, the harness asks a concise grouped clarification; it does not invent a date window or run a doomed availability check.

Technical limits, monitoring intervals and the number of search results are operational settings, not customer preferences. Previously stored chat responses are historical records; they are not rewritten. Legacy travel-draft assumptions are cleared during rollout.

## Execution and verification

Run from the repository root:

```sh
PYTHONPATH=. .venv/bin/python scripts/populate_interaction_history.py --as-of 2026-12-12
```

The operator pauses scheduled dreaming, waits for active learning to finish, creates a private SQLite backup, imports all users and runs at most two learning jobs concurrently. It restores the prior schedule state afterwards. OpenAI processing requires the owner's approval for the full payload and account scope. The private `.runtime/interaction-history-report.json` records actual per-user import, embedding and D2 results; the CLI fails if any personal profile lacks dining/travel coverage or citations for its core cuisine and hotel preferences.

Regression tests cover all 25 persona definitions, source citations, user isolation, unchanged existing conversations, import idempotence, graph publication, D2 grouping and identity preservation, removal of customer defaults and preservation of explicit follow-up criteria.
