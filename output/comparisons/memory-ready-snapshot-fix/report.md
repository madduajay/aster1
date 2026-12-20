# Ready snapshots and cache-refresh delay fix

The fix is active in the local Aster app and Memory Service for every user. No full chat prompt or evaluation batch was rerun. The existing local authority remains SQLite with Redis harness caches; this verification does not claim GCP deployment.

## Cause of the earlier 83.6-second interval

The earlier Phoenix run (#10130) resolved its context at 1797491352.487725 and received its cache view at 1797491436.088126: 83.600 seconds apart. Publication V28 listed Dining and Spending as deferred after invalid evidence selections. The old read path treated any deferred/missing/expired context as a reason to rebuild every catalog context: nine sequential identity/retrieval/embedding/selection operations for user01. It could repeat the entire set when lazy access-path hydration changed the cache generation. D1 published V29 during that interval, but the reader continued and published context_refresh V30. Early traces were incomplete, so individual historical model-call timings cannot be reconstructed.

## Changed behavior

- D1 and D2 construct and validate Context Builder snapshots for every known user context before publishing the next user head. Builds use a shared limit of two concurrent contexts per kernel. The existing ownership, identity, embedding, hybrid ranking, evidence selection, ontology, graph, citation and output-budget validators remain in the path.
- Derived access paths are prepared before recording the generation token. Failed context builds get one retry for those contexts only. Persistent failure aborts the learning publication as snapshot_incomplete; the previous validated head and pending raw L0 delta remain intact.
- Cold/TTL cache refills read all valid published snapshots, preserving sparse context versions and conversation watermarks. They do not run snapshot model work just because Redis is cold, its six-minute check is due, or an older publication records a failed attempt at a newer snapshot.
- A previous payload is usable only while its privacy guard, policy and evidence expiry remain valid. Older watermarks continue to expose uncovered authorized conversation events. Missing, expired or privacy-invalidated contexts retain the full foreground retrieval/validation fallback for the requested contexts only; unrelated contexts do not block it.
- A new D1/D2 publication wins over an in-flight reader fallback. The reader adopts that publication instead of overwriting it or rebuilding unrelated contexts. Unknown/foreign context IDs are rejected. Expired or revoked rows are not returned as valid memory.
- Reads record built/reused IDs, per-context duration and publication/generation retries. Prompt cache evidence exposes the last publication read separately from the current Redis hit/miss. No background cache polling was added.

## Live local verification

Fresh, isolated Redis namespaces exercised the actual harness refresh, authenticated HTTPS Memory Service read and Redis write for all 25 users. Existing production cache keys were not evicted; temporary verification keys were removed afterwards. Each returned context JSON and its watermarks were compared exactly with its immutable stored row, and user ownership was checked. A second lookup verified the warm Redis path.

| Measurement | Result |
|---|---:|
| Users checked | 25 |
| user01 cold-client refresh, all 9 contexts | 22.754 ms |
| user01 Memory Service work | 7.79 ms |
| user01 warm Redis lookup | 1.978 ms |
| Median cold-client refresh across users | 15.160 ms |
| Maximum cold-client refresh across users | 22.754 ms |
| Snapshot builds/model calls on these ready-snapshot reads | 0 |
| Published payloads and watermarks unchanged | All |

An additional catalog/manifest audit found no unpublished known contexts for any of the 25 users. These are local ready-snapshot read measurements, not full assistant response times or a prediction of GCP/network latency. First-time, expired or revoked contexts may still need model work; those checks are deliberately retained.

## Verification coverage

Focused regressions cover cold/TTL reads on Redis and SQLite adapters, multiple users, exact watermarks, legacy deferred attempts, new contexts, unchanged sparse versions, expiry, privacy revocation, foreign owners, concurrent publication, bounded context builds, request-scoped diagnostics, retries and failure atomicity. Existing context-cache, cross-chat retrieval, entity scope/disambiguation, selection, specialist-memory and learning-cadence checks passed after updating the legacy retry-on-read expectation and making two five-minute scheduler fixtures use an explicit due time. The opt-in dedicated real-Redis checkpoint test remains skipped; the live snapshot-read verification above used the actual local Redis service.

[Live per-user measurements](live-read-verification.json)
