# Aster Memory & Knowledge Service

Decision: preserve the existing SQLite database and evidence/consent/version semantics. Run a separate authenticated HTTPS service on 55474. Main harness, subagents, memory explorer and background workers use that boundary. Chat/event writes remain transactional in the application database; existing SQLite triggers capture a durable outbox for service ingestion. Per-agent LangGraph checkpoints remain execution state, not shared knowledge.

## Seven components

| Component | Implementation | Algorithm references |
|---|---|---|
| Retrieval | L3-first, lexical + semantic reciprocal-rank fusion, scoped graph expansion | Hindsight, Mem0 |
| Semantic search | Normalized NumPy vectors and FAISS IndexFlatIP; filter ownership/session/model before indexing | Hindsight, Mem0 |
| Graph engine | NetworkX MultiDiGraph, evidence-gated temporal edges, existing entity identity | Graphiti |
| Ontology manager | Pydantic typed schema validation, existing grounded additive LLM evolution | Cognee, Graphiti |
| Memory writer | Existing exact-source extraction, dedup/update, correction/deletion/version invalidation, D1/D2 agents | Mem0, Graphiti |
| Repository | Existing SQLite schema behind a single DAL; optional Bigtable SDK record/snapshot adapter | Aster |
| Context builder | Evidence blocks, stable priority/dedup, tokenizer budget and provenance | Letta, Hindsight |

## Delivery and verification

1. Pin and audit upstream source/license manifests; compare algorithms. Do not deploy five competing memory platforms or replace DeepAgents.
2. Build components and typed, allowlisted service operations. Use an identical embedded transport for isolated tests, with no local fallback when remote service is configured.
3. Route legacy memory, model tools, subagent reads/proposals, inspector, commands and dreaming through service. The memory process owns the Temporal worker. Preserve saved schedules; new service-managed users default to the proposed 15-minute idle cadence.
4. Test components, authenticated HTTP boundary, ownership/session isolation, correction/deletion/consent, temporal graph and budget limits. Run full regressions.
5. Replay representative sanitized user01 queries against an isolated snapshot, without browser/booking tools. Report prompt count, retrieval/provenance and latency. Provide adapters for LoCoMo/LongMemEval evaluation; distinguish local smoke tests from official benchmark scores.
6. Validate local process lifecycle/TLS and live read-only retrieval. Bigtable adapter tests use a fake SDK client; cloud IAM, migration, native KNN and 100M-user capacity require GCP integration/load testing and are not implied by local tests.

## Storage and operational constraints

SQLite remains authoritative. Bigtable support is an optional SDK snapshot/record adapter, not an automatic migration or a substitute for cross-record SQL transactions. A future primary Bigtable rollout must replace the existing transactional storage implementation and validate correction/deletion propagation before cutover. No data is sent to GCP in this build.

Service availability errors must be visible, not silently bypass the boundary. Service secrets stay in mode-0600 runtime files. Only the harness credential can inspect ontology or manage memory; subagent credentials are limited to scoped retrieve/propose. The existing owner UI authorization remains required before the trusted harness invokes owner operations. Payloads and provider keys must not appear in service logs.
