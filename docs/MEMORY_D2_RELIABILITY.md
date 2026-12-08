# D2 progress and retry repair

The production trace for user01 showed repeated successful `read_memory_batch` calls and rejected graph reviews, with no accepted proposals, ending in `GraphRecursionError`. The former payload mixed full note lists, durable notes, the profile sample and a large graph. Graph review required long canonical note IDs while profile synthesis used `p*` aliases. A retry reused the same checkpoint conversation, including its stalled history.

The shared D2 implementation now:

- Sends a compact graph-review batch with `n*` references, evidence and ontology. Profile synthesis receives its separate bounded evidence sample only when invoked.
- Removes the read tool from subsequent model offers. A stale reread returns a small phase/status response rather than the complete batch.
- Resolves graph-review aliases to owned canonical note IDs before the existing grounding and persistence checks. `p*` profile aliases remain separate.
- Allows ontology proposals and relationship proposals during graph review. If the outstanding-note set and ontology version stop changing, forces graph review; four consecutive stalls fail explicitly.
- Keeps the 16 outer-model-call budget. The graph recursion allowance is 96 to accommodate framework/middleware nodes around those calls.
- Uses a fresh checkpoint thread per attempt while preserving accepted, idempotent database proposals and reviewed evidence.

The code is shared by every user's scheduled and manual D2 execution. No inference results are fabricated. Regression tests exercise compact aliases, stale rereads, tool offers, ontology evolution, profile synthesis and durable database writes.

Memory Explorer now labels the personal profile explicitly and shows a missing-personal-profile message even when a synthetic spending card is available.

The manual production repair targets identified on 2026-12-08 were user01 and user02. After explicit user approval to send the eligible memory/evidence payload to OpenAI with inference costs, both actual D2 runs completed in five outer model calls each. User01 has an active L3 profile with two explicit facts and three observed patterns; user02 has an active L3 profile with four observed patterns. The Temporal automatic memory sweep was restored. Headless Chrome verified both current personal profiles in Memory Explorer alongside the preserved synthetic spending summaries, with no browser errors or mobile overflow. The shared implementation applies to all users. Local regression checks: 75 passed, one skipped.
