# Optional LLM evidence selection (Addition 1)

Implemented in `personal_agent/knowledge/selection.py`, between hybrid retrieval and final context assembly. The service startup injects a separate bounded ChatOpenAI selector using Aster's configured model. D1/D2 and storage semantics remain unchanged.

## Flow

1. Existing lexical, semantic and graph ranking produces an authorized, scoped candidate list.
2. Keep up to 32 candidates before the previous eight-note cutoff. Include original source timestamps, durable/session scope and supported relationships. The L3 profile is an optional whole block.
3. For complex/broad requests or context pressure, ask the selector to return ordered note/edge references and whether to include L3. Simple requests with sufficient context space skip the model.
4. Validate every reference, reject duplicates/unknown IDs/extra fields and require every selected relationship's supporting notes to be selected.
5. Re-read memory and compare evidence fingerprints after the model await. Correction, deletion, expiry, changed profile or graph invalidates the model result; use freshly retrieved deterministic context instead.
6. Context Builder assembles the original source text, enforces the token budget and retains dependency IDs. Diagnostic metadata is added only if there is remaining room.

The main harness supplies `current_request` separately from the combined retrieval query, so older conversation topics are not presented as additional current constraints. Other clients can continue using the existing query/session interface.

## Boundaries

This is extractive selection and ordering, not free-form memory rewriting. The model may select at most eight notes and twelve relationships, include/omit the existing L3 profile, or select no relevant evidence. It cannot create facts, edit stored memories, call tools or generate replacement source text. Context composition retains the existing JSON structure and provenance. No query-planner step (Addition 2) was added.

Selection input is bounded to 6,000 locally counted tokens, at most 32 notes/relationships and a bounded request/search-context length. Low-ranked candidates are removed when necessary to meet the input bound. Output is capped at 1,200 model tokens. Up to two selector calls run concurrently; the total six-second deadline includes queue wait. The production selector has no automatic provider retries. Failure, timeout or invalid output returns the existing deterministic assembly path. Caller cancellation propagates.

`PERSONAL_AGENT_MEMORY_EVIDENCE_SELECTION=0` disables selection on service restart. It is enabled by default in the production memory process. Embedded test engines must explicitly inject `selector_model`; their synchronous retrieval path remains deterministic. Remote HTTP retrieval, including synchronous clients, enters the asynchronous selection pipeline.

## Verification

`tests/test_memory_selection.py` exercises selection beyond the old cutoff, simple-request skipping, current-request/search-context separation, invalid references, graph citations, profile dependencies, input/output budgets, provider failures, timeouts, cancellation, tenant/session isolation and memory invalidation during a model call.

Opt-in real-model smoke/replay:

```
.venv/bin/python -m scripts.verify_memory_selection --output .runtime/memory-selection-verification.json --history-limit 8
```

This script uses a synthetic fixture and a temporary read-only-source SQLite backup for history. It has no browser or transaction tools. History mode sends eligible prompts/evidence to the configured model and should only be used with authorized data. Aggregate private reports stay under ignored `.runtime/`; raw historical text is not copied to repository artifacts.

Successful smoke checks verify both ordinary preference use (Marriott/beachfront/vegetarian) and an explicit current Hyatt override, with validated answer citations. They also verify simple lookup bypass and ownership/evidence/budget integrity for sampled user01 history. These checks establish integration and grounding for the cases exercised, not universal answer-quality gains or a published benchmark score.

## Release results — 2026-12-07

- Full regression suite: **1,011 passed, 47 skipped**.
- Focused selection/service/API checks: **54 passed**.
- Two synthetic real-model grounded-answer cases passed, including a current Hyatt override of the stored Marriott preference. The simple lookup skipped selection.
- Eight eligible user01 history prompts passed selection, ownership, evidence and budget checks on an isolated snapshot. All eight used the selector; observed end-to-end retrieval p50 was **1.93 seconds**, p95 **2.90 seconds**. This includes embedding/model calls in that replay, not just local rank fusion. It is a small integration sample, not a quality or latency guarantee.
- Production memory service restarted with `evidence_selection.enabled=true`; a real HTTPS retrieval reported `mode=llm`.
- Main app, owner inspector and subagent authorization checks passed. SQLite counts for accounts, conversations, messages, facts and L0–L3 were unchanged; account credentials matched. Backups were taken and the Temporal schedule was restored.
- `pip check` and `git diff --check` passed.
