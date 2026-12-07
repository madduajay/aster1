# Source audit and algorithm decisions

Audit date: 2026-12-07. Exact commits, paths, hashes and repository-level licenses are recorded in `upstream-manifest.json`. Source was read from upstream GitHub; no third-party code or prompts were executed, and no framework implementation was copied into Aster. These are algorithm adaptations, not installations of the five complete systems.

| Source | License | Inspected behavior | Aster adaptation |
|---|---|---|---|
| Mem0 | Apache-2.0 | Historical ADD/UPDATE/DELETE classification versus current additive extraction; update/delete race handling; ingestion tests | Reuse exact-source atomic extraction, normalized durable-fact dedup, source-recency replacement, transactional deletion and consent boundaries. Avoid asking another LLM to overwrite all prior memories. |
| Graphiti | Apache-2.0 | Typed edge extraction, node dedup, episode reference times, valid/invalid dates and edge tests | Keep tenant/type/normalized-label identity; NetworkX MultiDiGraph over evidence-scoped edges. Enforce temporal bounds and exclude edges whose evidence was forgotten or belongs to another chat. |
| Cognee | Apache-2.0 | Ontology resolver interfaces, ontology-backed extraction and ontology tests | Validate typed entities, inheritance, allowed relationships and properties; reuse grounded additive ontology evolution in D2. Do not run a second graph persistence platform. |
| Hindsight | MIT | Hybrid retrieval/fusion, reflection prompts, retrieval/fusion tests | Reciprocal-rank fusion of lexical, semantic and graph signals; recency ordering for query-free recall. Keep evidence/provenance and bounded reflection in Aster's D2 agent. |
| Letta | Apache-2.0 | Memory block schema, block manager and update tests | Stable prioritized blocks, deduplication and whole-record context limits. DeepAgents remains Aster's harness. |

The current Letta repository had archived its server implementation. The audit pins its pre-archive parent `56ba9c25552605eec89de8ed3dc6394b625c1993` instead of claiming that current README-only sources contain a memory engine. Historical Mem0 source is pinned to `ad98f542f8c2c91507e61ac86f0d7de4a1374a79` (2025-04 era); current source is independently pinned. Repository licenses were read at the audited commits; this is provenance, not a legal opinion about every optional dependency or hosted offering.

## What is new versus reused

New: the independent HTTPS service, allowlisted role-authenticated transport, seven component interfaces, FAISS/NumPy indexing, NetworkX traversal, hybrid ranking, typed ontology schema verification, token-budgeted evidence blocks, Bigtable record adapter and evaluation harness.

Reused: SQLite L0–L3 tables, consent/exclusion rules, exact evidence validation, durable self-declaration policy, fact conflict handling, atomic invalidation, D1 and D2 DeepAgents, ontology proposals/versioning, Temporal retries and profile synthesis/grounding. The memory writer owns these existing algorithms inside the service rather than re-extracting a parallel memory system.

## Deliberate limits

No claim is made that lexical fallback is equivalent to semantic embeddings, that all framework capabilities were ported, or that local tests establish 100M-user readiness. FAISS exact search rebuilds only the bounded eligible tenant/session set on demand, avoiding a stale global cache after corrections/deletions. Tokenization uses cached cl100k_base; an offline cold start uses a conservative UTF-8 byte bound and never fetches vocabulary in the request path. Real cloud Bigtable IAM, native KNN, transactional migration, benchmark answer quality, sustained throughput and production-scale latency require separate measured validation.
