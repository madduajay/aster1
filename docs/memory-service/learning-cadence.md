# Active-chat learning and memory freshness

> Superseded by [Versioned context memory and learning](versioned-context-memory.md).
> The remainder records the previous implementation for historical reference:
> the foreground cache now belongs to the harness, D1 includes inactive users
> with pending events, and D2 retains its independent baseline. Memory Temporal
> scheduling is no longer the live learning driver.

This replaces inactivity-triggered D1 with incremental learning during active chats.
It does not introduce background polling of remote context caches.

## Prompt path and cache

Accepted user messages are durably saved, then the Memory Writer captures the
specific message in canonical L0 before model execution. Capture is idempotent,
checks ownership and applies the existing secret-redaction policy. The durable
outbox remains the recovery path and captures assistant/tool events too.

Every foreground turn continues to assemble the current prompt, visible recent
messages, older session summary, and current task/tool state. These are not frozen
inside the long-term cache. Latest explicit user corrections override historical
memory. History recall and live spending/availability tools remain available.

`memory_context_cache` has a fixed maximum TTL of 360 seconds. Keys retain user,
session, agent, normalized request/focus, retrieval settings and budget. Changed
requests/constraints use different keys; exact equivalent requests can hit the
same entry. This intentionally avoids guessing semantic equivalence and reusing
an inappropriate context. Entries are validated against user and ontology
revisions. A late result cannot repopulate a cache after its revision changed.

A memory publication invalidates the local SQLite cache transactionally. It does
not push freshly built context into every entry. A later prompt rebuilds its
relevant context. The service's existing expired-row cleanup and Temporal
scheduler are not one-minute remote memory/version polling. For an enterprise
cache in another cloud, bounded staleness lasts until TTL expiry unless another
invalidation transport is added; that transport is out of scope for this change.

## D1: active users, five-minute cadence

An active user has a saved chat message within 30 minutes. Opening a blank chat
alone does not count. D1 eligibility uses a five-minute timer, pending eligible L0
or missing embeddings, and a per-user lease. New turns do not reset that timer;
a running foreground request does not block learning.

Each job processes a bounded batch of up to twelve eligible L0 sources. It
extracts L1, reviews supported L2 relationships, then refreshes L3 or records a
validated reason for no profile change. D1 cannot evolve ontology. It retains
existing source validation: temporary tasks remain scoped; only explicit lasting
facts become durable, and observed patterns need three messages across two chats.
A successful cycle sets the next ordinary D1 eligibility five minutes later.
Large backlogs require multiple batches; this is not a promise to finish an
arbitrary volume inside five minutes.

## Concurrent learning publication

SQLite learning runs use a private temporary database snapshot with the existing
DeepAgent and validators. Foreground requests continue against the live database.
Model calls do not hold a live write transaction. Checkpoints remain in the
per-stage checkpoint database.

A successful job applies the owned delta in one short transaction. Publication
checks the per-user fencing token, a private-state revision fingerprint, consent boundary and ontology version. Cache epochs changed by other users’ shared aggregates do not invalidate private learning snapshots.
New messages alone are allowed; newer corrections, exclusions or another memory
publication invalidate the stale snapshot. New fact IDs are allocated in the live
database and citations are remapped, preventing collisions with other users'
concurrent inserts. Failed jobs do not publish partial notes, graph or profiles,
and their source reviews remain pending. Existing consent/exclusion boundaries
remain enforced.

This snapshot adapter targets the current SQLite installation; it is not a
Bigtable/Couchbase distributed transaction implementation. A cloud backend needs
an equivalent versioned staging/publication contract and cache invalidation
transport appropriate to its consistency guarantees.

## D2: daily and dependent on D1

Each user's daily target is captured once when its configured local-time window
opens (2 AM by default). D1 catches up through that fixed sequence, including for
inactive users. New messages belong to later D1 batches and cannot move today's
target indefinitely. D2 runs only when that target has no pending eligible L0.
Graph consolidation continues in bounded daily batches until the captured target is reviewed; only then is daily completion recorded and shared agent memory updated. One user's failure does not block other users. Exhausted D1 work is reported,
not silently bypassed to declare D2 complete.

D2 reconciles user-level L1/L2/L3 using the existing grounded consolidation agent.
The transaction projection phase follows the completed daily user D2 and uses the
same per-user writer lease; active foreground chat is allowed. Daily completion
is recorded independently of foreground activity. Existing explicit manual
consolidation remains available, with required D1 catch-up first.

## Separate shared agent memory

Four additional tables hold agent memory and its private provenance:

| Table | Purpose |
| --- | --- |
| `memory_agent_contributions` | Internal per-user completed-D2 contribution, revision and fixed-vocabulary domain presence; never returned as another user's context |
| `memory_agent_l1` | De-identified aggregate domain observations supported by at least three users |
| `memory_agent_l2` | Relationships between the agent and supported aggregate workflows |
| `memory_agent_l3` | Consolidated aggregate summary and publication revision |

A fifth table, `memory_learning_cycles`, tracks the five-minute timer, daily target
and completed daily day.

Shared aggregation is deterministic and deliberately conservative: it combines
category support evidenced in each contributor's L1, L2 and L3. It does not ask an
LLM to anonymize arbitrary personal prose. No names, user IDs, chat quotes,
transaction amounts, entity labels or individual preferences appear in published
agent memory. A threshold is a disclosure safeguard, not a formal differential
privacy guarantee. Generic workflow categories are not personalized conclusions.
Sparse evidence produces no shared pattern rather than invented learning.

Only relevant shared blocks fitting the context budget enter the harness, clearly
labeled separately from private user memory. Current user instructions and private
facts take precedence. Withdrawn source facts or disabled memory invalidate shared
results. The owner can inspect the aggregate L1/L2/L3 through **Agent Memory** in
Memory Explorer; raw contributions are not exposed there.

## Operational visibility

`/health` reports a 300-second D1 interval, 1,800-second active window, daily D2
snapshot dependency, 360-second cache TTL and `cache_polling=false`. The dashboard
shows active-user cadence rather than an inactivity timer. Existing user data is
retained; migration changes cadence settings and clears old cache entries.

Validation results are recorded with the implementation delivery. Unit/integration
fixtures do not establish a production answer-quality benchmark or unlimited
throughput. Real provider-backed runs are reported separately from fixtures.

## Validation on December 12, 2026

- Broad regression run: **230 passed**, one opt-in Temporal test skipped.
- Real local Temporal test: **2 passed**, including actual workflow dispatch,
  SQLite checkpoints and staged D1 publication with controlled model output.
- Isolated OpenAI/API smoke: four synthetic source statements, six recall
  questions, all six grounded answers checked. D1 completed in 15 model calls;
  D2 completed in four. Published state contained six L1 notes, five L2 entities,
  four L2 relationships and one L3 profile. No production user prompts or external
  browser/booking actions were replayed.
- Migration rehearsal on a consistent production database copy preserved all ten
  checked core table counts; SQLite integrity and foreign-key checks passed.

Raw test logs and the provider smoke report remain in ignored local runtime or
temporary files; they are not committed as user data.

After activation, authenticated live retrieval returned a miss followed by a hit
with a fixed **360-second** expiry. Headless browser verification opened the
owner-only Agent Memory view, received HTTP 200 and rendered with no page errors.
The view correctly showed no published patterns before the first eligible
three-user D2 cohort completed. The live memory service reported schema version
7 and `cache_polling=false`; main Aster and memory-service health checks passed.
