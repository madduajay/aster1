# Versioned context memory and learning

Implemented contract, December 13, 2026. The repository includes a working local
SQLite authority and Redis harness adapters. The diagram describes the GKE /
Bigtable deployment target; it does not claim that cloud cutover has occurred.

## Foreground memory

The harness directly accesses two on-premises Redis cache groups. Its short-term
group stores accepted prompt turns, resolved contexts, uncovered event context,
and ongoing work. The long-term group stores one consistent fetched user view:
a publication manifest and the context JSON to which it points. LangGraph
checkpoints use a separate Redis database with no expiry. Redis must have
persistence and `noeviction`; a disposable cache policy is unsuitable for
checkpoints. Existing SQLite checkpoint threads are imported on first use,
including their parent chains and pending writes. The SQLite files are retained.

`Service.init_session` asynchronously preloads the user view. Foreground prompt
execution does not join the init task or acquire a lock held by preload. Atomic
cache writes prevent a delayed preload from replacing a newer publication.
Preload uses the published-view peek API and does not start model-based
materialization. A peek can satisfy a foreground lookup only for its existing,
unexpired, privacy-valid requested contexts; catalog membership alone is insufficient.

Every prompt is captured through the Memory Service before model execution.
The service applies the existing ownership and secret policy and retains the
durable outbox recovery path. Responses and tool events retain separate L0
positions. Structured activity can be ingested without fabricating a session.

On each prompt, the existing resolver validates the current topic and qualified
entity identities. Durable IDs are stable within a user across conversations.
Display labels such as C1 are catalog labels, not globally fixed domain codes.
Conversation display labels use separate namespaces: `T1`, `T2`, etc. identify
stable user-turn ordinals; `SC1`, `SC2`, etc. identify contexts inside one
conversation; `C1`, `C2`, etc. identify durable user contexts across conversations.
For example, `T2 · Session SC2 → Long-term C1 — Dining` is an explicit mapping.
Historical captures are relabelled on inspection without rewriting their evidence.
Comparisons select separate contexts for their individually qualified entities.
Ambiguous entities and unresolved routing cannot borrow broad user memory.
Relevant broad contexts can be explicitly selected as supporting contexts.

The harness uses selected cached L1/L2/L3 JSON, relevant uncovered events from
authorized conversations of the same user, and the current request/session/task
state. Historical conversation events are labelled evidence, not current
instructions or authorization. Explicit current instructions take precedence.
An additional legacy default-fact/profile lookup no longer bypasses this view.
Explicit history and live spending/availability tools remain available.

## Publications and coverage

`memory_publications` has a user-level counter independent of the consent /
correction revision in `users.memory_version`. A manifest is the commit point.
Each changed context has a complete replacement JSON payload, rather than a
patch chain. Unchanged contexts retain their previous payload versions:

| User head | Effective context versions |
|---|---|
| V1 | C1@V1, C2@V1 |
| V2 | C1@V1, C2@V2 |
| V3 | C1@V1, C2@V2, C3@V3 |

Coverage is keyed by **user, context payload version, context and conversation**.
Each conversation entry has `through_event_sequence`, `through_message_id` and
`through_turn`. The event sequence is a per-user ingestion position, not an
event timestamp or a global message ID. The turn number is a stable user-turn
ordinal within its conversation; withdrawal does not renumber later turns.
A late tool/assistant event can belong to a covered turn while having a newer
event sequence. It remains uncovered until a later successful publication.
Missing coverage means zero recorded coverage; it never means discard history.

D1 progress advances through a contiguous prefix of completed reviews. Failed
or unreviewed holes cannot be skipped. Policy-excluded events are not retained
as usable memory. Coverage records processing, not a guarantee that every fact
fits in the bounded Context Builder output. Explicit history retrieval remains
necessary for exhaustive historical questions.

`memory_view` returns the complete committed manifest, context payload versions,
per-conversation coverage, publication time, changed-context metadata and a
user-level `next_check_at`. A user with no usable memory receives
`head_version: null` and an empty context list; no V1 is invented.

The default check interval is six minutes, shortened by known evidence validity
boundaries. Checks happen on demand and during explicit new-chat preload; there
is no one-minute cache polling. A check can find the same version. The check
deadline is separate from physical cache retention (currently 24 hours).
Corrections, exclusions and source edits bypass cached visibility immediately.
Readers never fall through to an old context after a revocation rebuild.

D1 and D2 prepare Context Builder snapshots for **all known user contexts** before
publishing the next head. Builds share a two-context concurrency limit, retain
the existing identity, embedding, selection, graph, citation and token-budget
checks, and retry only failed contexts once. Persistent validation/provider
failure aborts publication with `snapshot_incomplete`: the prior validated head
and unprocessed L0 delta remain intact. No partial learning watermark is advanced.

Routine TTL/cold-cache refreshes read these ready immutable snapshots; they do
not repeat embeddings or LLM selection. Legacy `deferred_contexts` can still
describe a failed attempt at a newer snapshot. A prior payload remains usable
only while its privacy guard, materialization policy and evidence expiry are
valid; its original watermarks keep newer turns in the short-term overlay.

A context first encountered between D1 runs, or one made invalid by expiry or
revocation, retains a foreground fallback through the full retrieval/validation
pipeline for the **requested contexts only**. Unrelated contexts do not delay it.
Unavailable builds remain explicitly deferred, never verified absence. Valid
other contexts keep their sparse payload versions and coverage. A newer D1/D2
publication arriving during a fallback wins; the reader rechecks it instead of
overwriting it or rebuilding every context. The publication response records
`refresh` timings, built/reused IDs and retry causes. Prompt cache evidence carries
these as `last_publication_read`, distinct from the current Redis hit/miss.

## D1 and D2

D1 starts every five minutes for any user with eligible pending events, including
users without an active chat. Inputs are the latest working L1/L2/L3, its pending
L0 delta and transaction context. Existing extraction, ontology restrictions,
embedding, graph, profile and evidence checks are reused. Work remains bounded
in source batches; remaining work through the captured catch-up target is
eligible for continuation rather than being marked complete.

D2 runs daily after the user's D1 catch-up succeeds through a fixed daily cutoff.
The default local-time hour remains 2 AM, subject to the user's existing setting.
While D2 runs, that user's D1 waits. Chat and L0 ingestion continue. Leases,
heartbeats and fencing enforce this independently for each user.

D2 restores its retained previous-D2 state in a private database and replays
only its own L0 interval through the existing bounded extraction validators.
It then completes graph/profile consolidation. It does not start with latest
D1 output and replay the same raw data into it. Transaction totals are provided
to both stages. The existing deterministic transaction-to-L1/L2/L3 projection
is included in the atomic D2 publication and retained baseline. Totals do not
establish cuisine, venue or other preferences by inference.

On success, D2 becomes the latest working state. Its fixed cutoff determines
coverage; later L0 remains pending for the next D1. Existing reviews beyond the
cutoff are reopened where necessary. Other users can progress independently.
De-identified shared agent patterns continue to use the existing contribution
thresholds and privacy checks.

All model work runs against a private snapshot. The final short transaction
checks ownership, consent, source/private-state revision, ontology and fencing,
then commits memory, context payloads, manifest/head and stage progress together.
Failure does not publish a partial version or consume source coverage.

An existing installation has no historical D2-only snapshot. Its first retained
state is explicitly labelled `migration_bootstrap`, using existing validated
memory and completed coverage. It is not described as a prior D2 result. Each
subsequent successful D2 retains its own complete state. Withdrawal and source
visibility continue to constrain restored baselines.

## Storage additions

| Table | Responsibility |
|---|---|
| `memory_context_catalog` | Stable per-user topic/entity identities |
| `memory_context_bindings` | Session-context to durable-context memberships |
| `memory_publications` | Immutable user publication manifests |
| `memory_context_versions` | Context JSON, coverage and validity per payload version |
| `memory_publication_heads` | Committed user head |
| `memory_stage_baselines` | Explicit bootstrap / retained D2 state and cutoff |
| `memory_run_inputs` | Fixed job interval, baseline lineage and catch-up target |
| `memory_visibility_epochs` | Source edit / withdrawal invalidation |
| `memory_activity_sources` | Idempotent owned non-chat source provenance |
| `harness_memory_cache` | Explicit local SQLite cache adapter when Redis is not configured |

Existing L0–L3 tables remain authoritative locally. `memory_context_cache` remains
the service's compatibility retrieval cache; the new foreground path reads the
separate harness cache. No runtime database or credential is committed to Git.

## Configuration and operations

Set `ASTER_REDIS_URL`, `ASTER_REDIS_CONTEXT_URL`, and
`ASTER_REDIS_CHECKPOINT_URL`, or use private `.runtime/harness-storage.json`
with `redis_url`, `context_redis_url`, and `checkpoint_redis_url`. With no Redis
configuration, the explicitly named `sqlite-local` adapter remains available.
Configured Redis failures do not silently switch to another storage backend.
The local managed start can restart the workspace's configured loopback Redis.
Enterprise authentication/TLS and Redis HA are deployment responsibilities.

The live Memory Service now uses `LearningScheduler` locally. Set
`ASTER_MEMORY_SCHEDULER=external` when GKE DAGs own scheduling.
`deploy/airflow/aster_memory_dag.py` and `personal_agent.knowledge.worker` provide
the external trigger path with a separate scheduler credential. The worker
handles users independently with bounded concurrency. Retire the old memory
Temporal schedule using `scripts/retire_memory_temporal_schedule.py`; main-agent
and subagent Temporal workflows are unaffected. The compatibility activity
implementation is reused without starting a memory Temporal worker.

The Memory dashboard shows the stored harness view and per-prompt versions,
watermarks and uncovered events. Inspection does not refresh memory. Original
handoffs and retrieval ranking/builder traces remain available to evaluation;
trace citations are captured after live fact-ID remapping.

## Limits and deployment work

* Bigtable publication staging/conditional head updates, GKE deployment, IAM,
  Airflow installation and enterprise Redis provisioning have not been deployed
  by this local implementation. The DAG is a deployment template, not an executed
  cloud integration. No private data has been exported to GCP.
* Local cross-chat overlay recovery still uses the owned SQLite event log and
  context registry to hydrate Redis. A physical separation of the databases
  needs an authenticated event-sequence/short-term replication path and a remote
  consent epoch, rather than a shared local database assumption.
* Overlay delivery is bounded to 8,000 tokens; omissions are counted in the
  trace. The raw transcript remains available. Large catalogs currently return
  a complete user view; pagination and scale/load validation remain necessary
  before large enterprise rollouts.
* The activity API accepts owned card/other-agent events, but external system
  connectors and new source-specific projections are not fabricated. Structured
  events are retained as activity context; existing transaction projections are
  the implemented financial-memory path.
* Production checkpoint retention/archival, Redis failover and restore drills
  need operating policies. No checkpoint pruning is performed automatically.

## Verification

`tests/test_versioned_memory.py` covers sparse versions, absence of invented V1,
qualified identities, cross-chat coverage, stable turn ordinals, late events,
owned overlays, refresh deadlines, revocation, non-chat ingestion, per-user
serialization, independent D2 baselines, pending-delta handoff, delayed preload,
checkpoint restart and SQLite checkpoint migration. An optional real-Redis
interrupt/resume test uses `ASTER_TEST_REDIS_URL` and an isolated test thread.
The existing harness, service, cache, retrieval, entity, transaction, inspection
and dreaming regression suites are also exercised. These are deterministic
engineering tests; no real user prompt or paid evaluation is rerun.

Final local regression result: **260 passed, 1 skipped** across 19 memory,
harness, API, transaction, inspection and learning test modules. The optional
real-Redis interrupt/resume test was enabled and passed; the skipped test was
the isolated legacy Temporal integration. A copy of the live SQLite database
was upgraded first, with existing data counts preserved and no foreign-key
violations. The deployed local schema is version 10. The architecture PNG is
4800 × 2700, generated from editable SVG, with zero detected text overflows.
