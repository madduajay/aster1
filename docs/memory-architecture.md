# SQLite memory and dreaming agents

Aster retains separate execution checkpoints for the main agent, Dining, Travel,
D1 and D2. Persistent memories are shared between these agents for the same user;
they are never shared between user accounts. SQLite replaces both Redis and
PostgreSQL in the proposed diagrams. Temporal orchestrates maintenance; its own
local service database is separate from Aster's memory database.

| Layer | Stored content | Processing |
| --- | --- | --- |
| Working state | Agent plans, messages and tool execution state | Separate SQLite checkpoint files |
| L0 | Captured conversations and references to operational traces | Transactional outbox during each turn; sanitized materialized capture |
| L1 | Source-grounded facts, preferences, events and plans | D1 DeepAgent extraction; embeddings only here |
| L2 | User-specific typed entities and relationships, evidence, confidence and validity | D2 proposes graph updates against the ontology |
| L3 | Explicit facts plus labeled, evidence-backed cross-chat observations | D2 synthesis from diverse L1 evidence and L2 context |
| Ontology | Global entity types, inheritance, properties and relationship constraints | Seeded schema, then validated and versioned D2 proposals |

The memory tables live in `.runtime/application.sqlite`. FTS5 supports lexical
retrieval. L1 embedding vectors are SQLite BLOBs; bounded cosine ranking uses the
latest 1,000 eligible notes, with lexical fallback when embeddings are unavailable.
No Redis, PostgreSQL, pgvector, or separate vector service is required. L2 and L3
do not have embeddings. This local implementation should be benchmarked before
moving to a much larger or multi-host deployment.

## Capture and scheduling

D0 captures messages and selected tool-result events through SQLite triggers and
an outbox. User responses do not wait for model-based dreaming. Existing session
summaries and explicit memory commands continue to work.

A dedicated Temporal worker (`aster-memory-v1`) runs a minute sweep. D1 becomes
eligible after 30 minutes of user inactivity. It extracts new notes and embeds L1.
D2 runs daily after 02:00 in the user's configured timezone, after D1 has processed
new material. It catches up after downtime. Active foreground runs defer automatic
dreaming. Activities recheck eligibility before invoking a model, bound calls and
retries, and reject writes if the user resumes chatting or changes memory during
the run. Completed jobs and accepted proposals are idempotent.

D1 and D2 are actual DeepAgents with separate checkpoint databases. Their tools
only read memory, propose notes/relationships/profile/schema changes, and finish
the review. They have no browser, shell, general delegation, booking or messaging
tools. A separate structured model check verifies each proposal against its cited
evidence; deterministic ownership, schema, source and version checks gate writes.

D2 can write back to the ontology through additive proposals: new generic entity
types, parents for new types, properties and typed relationships. At least two
independent source messages must support a schema change. Accepted changes create
a new ontology version atomically; existing types and property definitions cannot
be overwritten. New hotel names are entity instances, not new ontology types.
Daily execution does not require a schema change.

## Scope, corrections and migration

Ordinary, explicit enduring self-declarations can become durable preferences.
Temporary plans and events stay scoped to the source chat. Aster does not promote
assistant suggestions or tool results into durable user preferences. Website
credentials are omitted from captured model input. Operational booking/payment
status remains authoritative in the existing application and provider state.

Existing active facts are mirrored into L1 without rewriting them. Historical
conversations are recorded as references and are not automatically re-extracted.
Correction, forgetting and chat context clearing invalidate dependent graph edges,
embeddings, profiles and recorded response dependencies. Forget-all establishes a
new extraction boundary so earlier conversations cannot recreate forgotten facts.
Forgetting personalization does not erase the raw conversation or operational audit
records; chat history remains a separate concern.

Explicit owner backfill is available with:

```bash
.venv/bin/python -m personal_agent.memory_backfill --users user01 user02 user03 user04 user05
```

This creates a consistent database backup, temporarily pauses automatic dreaming,
hydrates original user messages behind historical references, and processes bounded
D1/D2 batches. Up to four disjoint twelve-item batches run concurrently per
user, with at most two users active and four independent grounding calls in flight.
Both source and graph batches validate ownership and pending status. Consent boundaries, chat context floors and excluded source messages
remain enforced. It invokes the configured OpenAI API on eligible private data;
run it only with the owner's authorization for that processing. Progress and
outcomes are saved in `.runtime/memory-repair-*.json`. Active chats defer their
user's processing, and automatic scheduling is restored afterward.

D1 completion now requires an accountable disposition for every captured source:
validated extraction or a specific, independently checked skip explanation.
Assistant output is recorded as context rather than promoted to user evidence.
`memory_episode_reviews` records source coverage and note IDs. Unreviewed sources
remain queued even if an older job was incorrectly marked complete; a watermark
alone no longer consumes evidence. D2 records graph linkage or a validated skip
reason for each outstanding note in `memory_graph_reviews`, and must create/update
the profile or justify why no update is appropriate. Empty reviews cannot silently
finish when applicable sources or notes remain. These checks do not force a
particular number of memories or manufacture relationships.

L3 stores structured `explicit_fact` and `observed_pattern` insights in
`memory_l3_insights`. Each records confidence, source-note and optional graph-edge
citations, and first/last source timestamps. Explicit facts still require durable
notes. Observations require at least three independent user messages across two
chats, are labeled `Observed:`, have confidence at most 0.9, and expire 90 days
after their latest supporting message. They describe recurring requests or
interaction patterns, not inferred permanent tastes, sensitive traits, active
plans or booking status. Independent LLM grounding validates the claims against
original evidence quotes. Sparse evidence does not require a longer profile.

Profile evidence includes up to 180 eligible notes, selected across chats and
memory keys with priority for durable and graph-supported notes. The source
window for scoped notes is 90 days; event/tool traces, opt-outs, hypotheticals,
secrets and excluded sources are not profile evidence. Summary text is generated
from validated insights. Forgetting, exclusions, corrections and expiry invalidate
dependent profiles. Memory Explorer displays each insight's confidence, sources,
dates and expiry. To regenerate existing understanding without historical D1
extraction, run the owner-authorized backfill command with `--profiles-only`.

D2 invokes a dedicated structured LLM synthesis tool before accepting a generic
profile skip. It preserves validated durable facts separately and proposes only
observations in that synthesis step; independent grounding then checks the
combined profile. Mechanically counted recurring groups expose supporting
message/chat counts. Skipping when such groups exist requires an explicit,
independently validated disposition for every group, rather than a generic claim
that session-scoped notes are unsuitable for L3. Bounded failures remain failed
and retryable, even when all graph notes were already reviewed.

The LLM uses short per-job note/edge aliases, resolved to authoritative owned IDs
before storage. Every proposed insight is grounded independently; rejected claims
are omitted with an audit reason, while valid insights remain eligible. Optional
graph citations that do not match the insight's source notes are omitted and
audited rather than retained as evidence. A facts-only result cannot bypass
unreviewed recurring groups.

Main, Dining and Travel use the same scoped retrieval and candidate-note contract.
Dining/Travel access the authenticated internal HTTPS API with a service token and
user/session ownership checks. Candidate notes are queued for D1 review rather
than immediately becoming permanent memories. Retrieved text is evidence, never
an instruction overriding the current user request.

## Controls and diagnostics

- `/memory layers`: layer counts, ontology version and recent dreaming jobs.
- `/memory profile`: current L3 profile, with the previous profile as fallback.
- `/memory consolidate`: queue a manual D2 consolidation.
- `/memory dreaming on` or `/memory dreaming off`: automatic processing per user.
- Existing `/memory`, `/remember`, `/forget` and `/correct` commands remain.
- Authenticated `GET /api/memory/layers`, and
  `GET`/`PUT /api/memory/settings` expose inspection and per-user timing settings.
- `DELETE /api/memory/notes/{note_id}` withdraws an owned L1 note.

## Memory Explorer

Open `/memory` for the separate, read-only Memory Explorer. Regular users sign in
to Aster and see only their own L0–L3 state. The owner view adds a user selector
for all accounts and a global ontology workspace. L2 and ontology use interactive
node-and-arrow graphs with relationship labels, dragging, zoom/pan, and selection
details. Relationships link back to supporting L1 notes. Search and pagination
bound record loading; L1 shows embedding metadata rather than vector arrays.
The highlighted Global Ontology control is in the top owner navigation. L0 records
include review outcomes/reasons; dreaming activity shows reviewed sources/notes and
accepted updates, separately from whether the execution finished.

Owner access is separate from an Aster user account. On first inspector access,
Aster creates a local, mode-0600 `.runtime/memory-inspector-owner.key`. Choose
**Owner access** and paste that key to unlock a one-hour, signed, Secure/HttpOnly
session restricted to the memory API. The key is not placed in a URL or browser
storage. **Lock owner access** revokes the browser session; rotating the file
invalidates outstanding owner sessions. This credential does not authorize chat,
browser actions, or account changes. Do not share it with regular users.

| Endpoint | Access and content |
| --- | --- |
| `GET /memory` | UI shell; memory data requires authentication |
| `GET /api/memory/inspection/users` | Own account, or all accounts for an owner |
| `GET /api/memory/inspection/users/{id}` | Owned L0–L3 snapshot; owner may select any user |
| `GET /api/memory/inspection/ontology` | Owner-only current schema, version history and recent proposals |
| `POST /api/memory/inspection/owner-session` | Exchange the local owner key for a bounded inspection session |
| `DELETE /api/memory/inspection/owner-session` | Lock owner access in this browser |

Snapshot parameters: `layer=all|l0|l1|l2|l3`, `limit=1..100`, `offset`, and `q`.
Reads use a SQLite snapshot and do not run dreaming, materialize pending captures,
promote facts, or reconcile/delete memory. Pending message captures are reported
separately. Stored historical/excluded experiences remain inspectable by their
owner; extraction eligibility is shown. The existing `/api/memory/ontology` alias
now also requires owner access. Ontology remains available to memory agents
internally through the scoped memory store.

Personal long-term memory is shared across agents **within one user account**.
There is no agent-wide personal-memory pool across all users. The ontology schema
and packaged skills are global application knowledge; persistent agent checkpoint
files hold separately scoped user/chat/run execution state.

Environment switches are `PERSONAL_AGENT_MEMORY_DREAMING`,
`PERSONAL_AGENT_LAYERED_MEMORY`, and `PERSONAL_AGENT_SEMANTIC_MEMORY` (default `1`).
Disabling dreaming retains the legacy consolidation worker. Disabling layered
retrieval retains the previous context path. Keep a SQLite backup before rollout;
the migration adds tables and preserves existing accounts, chats, files, facts,
browser profiles, and operational tables.

## Verification

`python -m pytest` covers ownership, evidence validation, forgetting, migration,
actual scripted DeepAgent tool loops, ontology evolution and retrieval. The opt-in
`RUN_MEMORY_TEMPORAL_TESTS=1 python -m pytest tests/test_memory_temporal.py` launches
an isolated local Temporal server and verifies the worker, child workflow,
checkpoint and restart path. `python -m validation.memory_dreaming` uses paid real
model and embedding calls against isolated synthetic data, with no external
browser actions or changes to the user's memory.
