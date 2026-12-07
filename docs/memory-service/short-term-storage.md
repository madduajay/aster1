# Short-term storage and columns

The new `memory_context_cache` is the only table in this inventory with a general 600-second context TTL. Existing chat, work and checkpoint tables retain their current lifecycle. All timestamps are Unix seconds unless embedded in a serialized payload.

## Retrieved long-term memory cache

`application.sqlite` — scoped by user, session and agent. A null session means an explicitly session-independent durable read.

| Column | SQLite type | Meaning |
|---|---|---|
| `cache_key` | TEXT | Primary key: hash of request, scope, budget and retrieval policy. |
| `user_id` | TEXT | Owning user; foreign key. |
| `session_id` | TEXT | Session scope; nullable foreign key. |
| `agent` | TEXT | Bound caller role: harness, travel or dining. |
| `kind` | TEXT | context, facts, legacy_profile or preferences. |
| `payload_json` | TEXT | Built L1/L2/L3 context or supporting durable facts/profile block. |
| `memory_revision` | INTEGER | Monotonic user generation captured during the read. |
| `ontology_version` | INTEGER | Published ontology version captured during the read. |
| `created_at` | REAL | Entry creation time. |
| `expires_at` | REAL | Hard expiry; at most created_at + 600, earlier if source validity expires. |
| `last_accessed_at` | REAL | Most recent hit; does not extend expiry. |
| `hit_count` | INTEGER | Number of successful hits. |

## Chat context

`application.sqlite`

| Table | Columns |
|---|---|
| `messages` | `id`, `session_id`, `role`, `content`, `created` |
| `sessions` | `id`, `user_id`, `title`, `summary`, `covered`, `context_floor`, `created` |
| `summary_snapshots` | `session_id`, `covered`, `summary` |
| `summary_facts` | `session_id`, `fact_id` |
| `context_exclusions` | `message_id`, `reason` |
| `message_facts` | `message_id`, `fact_id` |
| `memory_response_notes` | `message_id`, `note_id` |

## Ongoing work

`application.sqlite`

| Table | Columns |
|---|---|
| `runs` | `id`, `user_id`, `session_id`, `status`, `approval`, `approval_id`, `created`, `error` |
| `events` | `id`, `run_id`, `kind`, `payload` |
| `run_followups` | `run_id`, `message_id`, `applied_at` |
| `run_usage` | `run_id`, `model_calls`, `searches`, `browser_steps`, `vision_calls`, `browser_failures` |
| `travel_plans` | `user_id`, `session_id`, `source_message_id`, `version`, `draft`, `updated` |
| `background_jobs` | `id`, `kind`, `user_id`, `payload`, `state`, `next_at`, `lease_until`, `lease_token`, `failures`, `last_error`, `updated` |
| `pending_memory_summaries` | `session_id`, `user_id`, `through_message` |
| `dining_watches` | `id`, `user_id`, `session_id`, `source_message`, `criteria`, `criteria_key`, `status`, `created`, `updated` |
| `source_scopes` | `run_id`, `domains` |

## Browser work and diagnostics

`application.sqlite`

| Table | Columns |
|---|---|
| `browser_use_tasks` | `id`, `user_id`, `run_id`, `call_id`, `objective`, `domains`, `action_domains`, `inspect_only`, `status`, `created`, `result`, `model_calls` |
| `browser_use_actions` | `id`, `task_id`, `seq`, `operation`, `category`, `status`, `decision`, `description`, `fingerprint`, `duplicate_key`, `before_state`, `after_state` |
| `browser_intents` | `id`, `user_id`, `run_id`, `call_id`, `base_key`, `state_key`, `status` |
| `browser_proposals` | `call_id`, `user_id`, `run_id`, `fingerprint`, `description` |
| `browser_receipts` | `call_id`, `run_id`, `status` |
| `browser_delegations` | `user_id`, `run_id`, `domain` |
| `browser_diagnostics` | `id`, `user_id`, `run_id`, `call_id`, `operation`, `code`, `detail`, `created` |
| `browser_use_diagnostics` | `id`, `task_id`, `seq`, `details`, `created` |

## Availability work

`availability.sqlite`

| Table | Columns |
|---|---|
| `tasks` | `id`, `user_id`, `session_id`, `role`, `envelope`, `result`, `updated` |
| `queries` | `id`, `user_id`, `session_id`, `domain`, `criteria`, `result`, `updated` |
| `subscriptions` | `id`, `user_id`, `request_id`, `domain`, `parent`, `expires`, `state`, `updated` |
| `monitors` | `id`, `user_id`, `session_id`, `envelope`, `expires`, `state`, `last_check`, `last_hash`, `last_result`, `schedule_id`, `anchor`, `next_check` |
| `inbox` | `id`, `query_id`, `payload`, `state`, `updated` |
| `changes` | `id`, `user_id`, `session_id`, `query_id`, `payload`, `created` |
| `delivery` | `id`, `state`, `payload`, `updated` |
| `venue_metadata` | `id`, `value`, `updated` |

## Agent state

`checkpoints.sqlite`

| Table | Columns |
|---|---|
| `checkpoints` | `thread_id`, `checkpoint_ns`, `checkpoint_id`, `parent_checkpoint_id`, `type`, `checkpoint`, `metadata` |
| `writes` | `thread_id`, `checkpoint_ns`, `checkpoint_id`, `task_id`, `task_path`, `idx`, `channel`, `type`, `value` |

The same `checkpoints` and `writes` schemas also exist in `travel-checkpoints.sqlite`, `dining-checkpoints.sqlite`, `d1-checkpoints.sqlite` and `d2-checkpoints.sqlite`. Checkpoints may retain context supplied during an earlier execution; cache expiration does not delete execution history.

## Runtime behavior

A matching read first checks the dedicated cache. Hits bypass long-term retrieval, embeddings, graph traversal and Context Builder work; small ownership/generation checks still run. Query, current request, budget, retrieval mode and policy are part of the identity. Repeated verbatim questions in the topic suffix are normalized without discarding other context. Different topics or incompatible scopes fetch fresh memory.

Writes affecting facts, notes, graph, profiles, ontology, visibility or consent invalidate affected rows in the same SQLite transaction. Misses hydrate current derived views, build context, and publish only if the generation is unchanged. Concurrent identical requests share an in-flight build for that generation. Transient selector failures are not cached.

Reads reject expiry at exactly 600 seconds; source validity can shorten it. The service purges expired rows at startup and every 30 seconds. Expiry is fixed, not sliding. No Redis or new database file is required. Cached results survive a process restart only while still valid.

The user registry has one additional support column: `context_version`. The additive cache migration is schema version 3; it preserves existing L0–L3 records and account data.

## Verification

Full suite: 1,178 passed, 47 skipped. Migration rehearsed on an isolated database copy, then applied to the running application after a private backup. All 15 checked core tables were unchanged by migration; integrity and foreign-key checks passed. Authenticated live retrieval returned identical context on a cache hit with a fixed 600-second expiry. Aster and the memory service were available after restart.
