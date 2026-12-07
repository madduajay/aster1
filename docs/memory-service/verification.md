# Verification — 2026-12-07

The separate Memory & Knowledge Service is running locally on HTTPS port 55474. The existing Aster web app remains on 55468, and the memory inspector routes remain unchanged.

## Results

- Full regression run: **983 passed, 47 skipped** (167 seconds).
- Final targeted service run, including the subsequently added remote-permission regression: **23 passed**.
- Memory/dreaming/Temporal/backfill checks after the coverage repair: **59 passed, 1 skipped**.
- `pip check`: no broken requirements. `git diff --check`: clean.
- All managed services ready: Temporal, memory, three Company services, Dining and Travel agents.
- Real HTTPS checks passed for service retrieval, legacy context, Travel-scoped reads, denied Travel ontology access, main app health and owner inspector users/ontology/layer views.
- Account credential hashes match the initial pre-rollout backup. Counts were unchanged across rollout for users, sessions, messages, facts and every existing L0–L3 table.
- Existing Temporal dreaming schedule was restored after deployment.

## History replay

Both runs used read-only backups copied to temporary SQLite databases, sampling **64 eligible user01 prompts** across history. The source database was not modified by replay, and no actuation tools were available.

| Mode | Prompts | Ownership/session/evidence/budget checks | Local retrieval p50 / p95 |
|---|---:|---|---|
| Lexical + graph | 64 | Passed | 83 / 101 ms |
| Embeddings + FAISS + lexical + graph | 64 | Passed | 80 / 100 ms |

Timings include local retrieval and validation on a temporary snapshot. Query embeddings were computed in a batch before timing; these are **not** end-to-end provider/network latency numbers or production load-test claims. Replay checks retrieval integrity and provenance, not answer accuracy for every historical question.

## Live-model verification and a repaired omission

An isolated synthetic user supplied four prompts covering name, Marriott, beachfront preferences, Hawaii plans, budget and vegetarian food. The HTTP contract exercised real D1/D2 agents. Final results: four L0 experiences, six L1 notes, five L2 entities, four L2 relationships and one L3 profile. All six recall questions produced answers containing the expected information with valid evidence citations. No external actions were available.

The initial answer check exposed a real omission: D1 saved Marriott but omitted the beachfront preference from the same source message. The service now independently audits extraction coverage before D1 can finish, reopens incomplete source reviews and asks the agent to extract omitted assertions with distinct keys. Interrupted/failed audits also reopen that job's reviews. Tests cover compound-source omissions and audit failures so a partially processed source cannot remain incorrectly marked complete.

## Scope and remaining cloud validation

SQLite remains authoritative and all existing L0–L3 data is retained. Bigtable record/snapshot adapter tests use an injected fake SDK client, including tenant key separation, deletion and failed snapshot publication. No GCP migration or export occurred. Bigtable IAM/table integration, primary-backend transaction semantics, native KNN, full LoCoMo/LongMemEval answer scoring and large-scale throughput remain unvalidated. Benchmark schema importers are included; no published benchmark score or 100M-user capacity is claimed.

Private aggregate replay, rollout and live-model reports are under the ignored `.runtime/` directory; raw historical prompt text was not copied into repository artifacts.

## Subsequent Addition 1 release

Optional LLM evidence selection is now enabled before context assembly. The latest full regression run passed **1,011 tests with 47 skipped**; live selection and data preservation were verified after restart. See [evidence-selection.md](evidence-selection.md) for triggers, bounds, fallback behavior and real-model replay results.
