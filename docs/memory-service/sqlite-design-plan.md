# SQLite adaptation of the Bigtable design

Scope: Parts A–C of the supplied database design, plus applicable consistency and implementation guidance. Parts D, E and F are excluded. Part G guides the connections among included components only. Existing consent, ownership and forgetting behavior stays enforced.

SQLite remains authoritative. Existing core tables and identifiers are retained to preserve foreign keys, evidence, checkpoints and clients. The PDF explicitly permits a different physical table count: SQLite uses typed columns, foreign keys, transactions and indexes instead of wide column families. `aster_*` views expose the document's logical table names; additional metadata tables extend existing core records without rewriting their contents.

Implementation sequence:

1. Transactional, idempotent storage migration: durable per-customer L0 sequence; enriched L1/node metadata; reverse graph and entity alias indexes; domain/type L3 summaries; normalized ontology definitions/rules/version pointers; active registry, due index and execution metadata.
2. Route repository reads through these access paths. Keep forward graph edges authoritative, scope reverse reads by customer, validate evidence and lifecycle, and select relevant L3 domain summaries with global fallback. Maintain all secondary indexes in the same SQLite transaction as source writes.
3. Integrate dreaming with fenced customer leases, indexed scheduling, execution reporting, and contiguous reviewed L0 frontiers. Preserve the existing LLM extraction, validation and profile synthesis; never regenerate historical knowledge during schema migration.
4. Expose authenticated memory-service operations for storage status, scoped graph/entity lookup.
5. Test migrations against old and populated databases, duplicate ingestion, restart, cross-user isolation, reverse-index invalidation, domain profile citations, ontology normalization, leases and scheduling, plus the existing regression suite. Back up the live database before deployment and verify existing core records and account hashes.

Shared graph references are explicit public catalog records only. Existing personal nodes are not automatically merged across users. Customer graph edges and evidence always remain private. Bigtable remains an optional export adapter, not a claimed live backend or a claim of SQLite capacity for 100 million users.

## Resulting storage and service contract

There are 14 included logical tables (7 core memory, 4 ontology, 3 dreaming), exposed with the PDF's `aster_*` names as read-only views. Underneath, existing canonical tables retain their names and IDs; added typed tables hold metadata and secondary access paths. SQLite updates the source and index in one transaction, unlike the staged multi-table publication needed for a future Bigtable primary backend.

- L0: per-customer sequence allocation and commitment happen atomically with capture. Original event timestamps, payload redaction and evidence IDs remain intact. Migration does not re-extract historical messages or change eligibility.
- L1: domain, category, semantic/episodic/prospective type, confidence, lifecycle, version and provenance extend the existing notes. Float32 embeddings remain on L1 only. Repository reads enforce note validity before semantic and graph retrieval.
- L2: outgoing edges remain authoritative. Reverse and typed alias indexes are maintained transactionally. References to explicitly curated public catalog entities may be shared; personal nodes/edges and all source evidence remain customer scoped. Unknown names stay private, and hotel brands are not merged with parent companies by fuzzy similarity.
- L3: global and domain profile rows partition already validated LLM sentences, retaining exact note/node/edge citations and evidence watermarks. Retrieval chooses the relevant domain, with global fallback. Session-specific plans remain scoped L1 context; they are not silently promoted into cross-chat active-intent profiles. A mixed-domain sentence stays intact rather than being rewritten by another LLM call.
- Ontology: normalized entity, relationship, declarative validation-rule and version tables retain every published version and namespace pointers. The manager reads validated definitions and caches immutable published versions. Existing evidence-checked additive evolution remains in place; this change adds no new approval flow. Rules are validation declarations, not executable generated code or a new inference engine.
- Dreaming: dirty-customer scheduling repairs due rows and uses indexed due-time candidates and schedule tokens. Customer leases carry monotonic fencing tokens checked by all guarded writes and embedding commits. A worker from an expired attempt cannot publish or fail a newer attempt, even with the same job ID. L0 processing frontiers advance only through the contiguous reviewed prefix. Existing D1/D2 LLM tools, grounding, evidence checks and Temporal execution remain in place. Source/index changes are transactionally visible; this is not a new whole-run staged snapshot protocol.

Authenticated internal service operations, retaining existing caller and user isolation:

- `POST /v1/storage_status`: registry, scoped schedule state, available summary domains and schema version.
- `POST /v1/resolve_entity`, args `[entity_type, alias]`: exact normalized typed entity lookup for that user.
- `POST /v1/incoming_edges`, args `[target_entity_id]`: evidence-eligible private incoming relationships.
- Existing retrieval, dreaming, inspection and ontology operations retain their contracts. The memory inspector response also includes storage state; no direct client access to SQLite is introduced.

D, E and F are excluded. G is applied only to the included components' connections and prompt/dreaming access patterns. No enterprise, world-model, proactive, governance or audit tables are created. Existing protections continue to apply. No GCP resources, Redis, Pub/Sub migration or new external library is required.

## Validation and deployment

- Full regression: **1,075 passed, 47 skipped**. The additional dirty-user schedule initialization test also passes in the final scheduler/API run (**20 passed, 1 skipped**).
- Isolated live-database migration/restart preserved all rows in 15 core tables, including accounts, raw history, notes, embeddings, graph evidence, ontology versions and prior dream executions. Foreign-key and SQLite integrity checks passed.
- 25 recent user01 prompts were replayed through deterministic retrieval on that isolated copy. All returned note and graph dependencies remained eligible for the correct user/chat. No LLM or external action was invoked by the rehearsal.
- Live SQLite backed up before upgrade. The live migration preserved all 15 checked core tables byte-for-byte at the record level, and account credential hashes were verified unchanged after startup.
- Memory service restarted healthy at `https://aster.localhost:55474`; main Aster restarted healthy at `https://aster.localhost:55468`. Temporal and availability services retained their existing processes/state.

Private aggregate reports (not committed): `.runtime/storage-design-rehearsal.json` and `.runtime/storage-design-deployment.json`. Existing data was migrated; historical dreaming was not rerun to fabricate or regenerate summaries.
