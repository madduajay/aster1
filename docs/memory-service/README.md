# Running the Memory & Knowledge Service

`./.venv/bin/python manage.py start` starts the managed Memory & Knowledge process alongside Temporal and the existing availability services. It listens only on `https://aster.localhost:55474`. The main web app and ngrok URL stay unchanged. `dining_stack.py status` includes memory readiness. `dining_stack.py stop` stops the managed service; stopping only the web app leaves the shared service running for subagents.

The main app always connects remotely. Tests may explicitly instantiate `MemoryGateway(db, model, client, url='')`, using the same allowlisted dispatcher in process. Setting `ASTER_MEMORY_SERVICE_URL` selects remote transport for other clients; errors never trigger a local database fallback. Each role uses a separate runtime credential in `memory-service-secrets.json`. Harness-only APIs include inspection, corrections, settings and global ontology; dining/travel can only retrieve and propose evidence-backed notes. Public users continue to authenticate through the main app, which binds their user ID before invoking the service.

Light dreaming includes an independent extraction-coverage audit: compound-source omissions reopen the source for review, and failed audits leave it pending rather than falsely complete.

The service owns the existing Temporal `aster-memory-v1` worker and schedule. New service-managed users default to 15 minutes of idle time before light dreaming; existing saved preferences, including the earlier 30-minute default, are preserved. Daily deep dreaming follows the user's existing timezone/hour. Work defers while a user has an active run and validates the source watermark before writes. Owner backfill also invokes the service instead of creating another local memory engine.

## Components and storage

The seven modules are in `personal_agent/knowledge/`: repository, semantic, graph, ontology, writer, retrieval and context. `engine.py` composes them; `app.py` owns the separate process. L0–L3 remain in the existing on-disk SQLite file. Existing transcript/event triggers feed the durable L0 outbox; agent execution checkpoints remain separate and local.

Search uses normalized FAISS exact inner-product KNN over owned, eligible L1 vectors, with NumPy as an explicit alternative. Model/dimensions, tenant and session are filtered before constructing the index. Hybrid rank fusion combines semantic, lexical and evidence-backed graph signals. NetworkX stores no second authoritative graph: it builds a bounded graph view from persisted SQLite nodes/edges. Optional LLM evidence selection now runs before the eight-note cutoff for complex requests or context pressure; see `evidence-selection.md`. It selects existing references and preserves source text. Context Builder keeps whole evidence records under a 4,000-token default budget, with provenance and dependency IDs. No new raw-memory cache can retain forgotten content.

The optional `BigtableRepository` uses the Google Cloud Bigtable SDK with injected clients for tests. Its tenant-safe record and versioned snapshot exchange methods support read/write/delete and explicit migration tooling. SQLite is still the only live primary backend. No cloud resource is created and no user data is exported automatically. GCP IAM, table/family creation, native KNN, retention/deletion rules and replacing SQLite transactions require a separately validated cutover. This adapter must not be mistaken for a deployed Bigtable production migration.

## Replay and verification

```
.venv/bin/python -m pytest -q
.venv/bin/python -m personal_agent.knowledge.evaluation --user user01 --limit 64 --output .runtime/memory-service-replay.json
.venv/bin/python -m personal_agent.knowledge.evaluation --user user01 --limit 64 --semantic --output .runtime/memory-service-semantic-replay.json
```

Replay takes a read-only SQLite backup into a temporary directory. It samples visible non-secret user prompts, checks scope/ownership, graph evidence, dependencies and context budgets, and records timings without raw prompt text. Semantic mode sends those prompts to the configured embedding provider; use it only with authorized data. It has no booking/browser tools. These checks measure retrieval integrity, not official benchmark answer accuracy. `normalize_benchmark` accepts LoCoMo and LongMemEval fixture formats for a future answer-quality evaluation; full published datasets/judging and 100M-user load tests are not claimed.

See `verification.md`, `source-audit.md`, `upstream-manifest.json` and `implementation-plan.md` for algorithm mappings and provenance.
