# Native DeepAgent replacements — user01

Six final live browser runs. Times are backend run start to persisted answer; classification time includes local processing and any uncertain-field LLM fallback. LLM counts include classification and main reasoning/tool-selection calls. They exclude background dreaming and evaluation. No evaluations were manually triggered.

| Mode | Simple prompt | LLM calls | Complex follow-up | LLM calls |
|---|---:|---:|---:|---:|
| Auto GLiNER | 1.12s (#10321) | 0 | 11.17s (#10323) | 2 |
| Auto Laya | 1.03s (#10325) | 0 | 5.62s (#10327) | 2 |
| LLM only | 4.21s (#10333) | 3 | 11.05s (#10335) | 2 |

Simple prompt: Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

Complex follow-up: Using only the three hotels you just listed, compare their total stay prices, pool amenities and locations. Rank them and recommend one for a romantic stay, explaining the tradeoffs and any missing evidence. Do not search again or recheck availability.

## Classifier attribution

| Mode | Simple classification | Complex classification | Complex fallback fields |
|---|---:|---:|---|
| Auto GLiNER | 0.282s | 8.531s | topics, complexity, dialogue_act, entities, entity_conditions |
| Auto Laya | 0.336s | 3.476s | topics, intents, complexity, entities, entity_conditions |
| LLM only | 1.124s | 5.943s | topics, intents, complexity, dialogue_act, entities |

For the simple request, GLiNER classification took 0.282s versus 1.124s in LLM-only mode: a measured 0.842s stage difference. Laya took 0.336s: a measured 0.788s stage difference. Each avoided one classification LLM call. Both then selected the same shared zero-LLM System 1 workflow, avoiding the two main-model calls required by LLM-only mode; these additional savings belong to the deterministic harness path and should not be attributed solely to the classifier.

On the complex request every mode used one classification/fallback call and one main-model synthesis call. GLiNER classification was 2.588s slower than LLM-only in this sample; Laya was 2.467s faster. These are observed stage differences from single runs with different fallback fields and provider latency, not a controlled estimate of classifier-only causal savings. No complex-path LLM call was eliminated.

## Verified behavior

- The same three hotel records satisfy stars, pool, dates, occupancy and room-count constraints in every mode.
- Simple requests call the named travel_search_rooms tool once and present one result list.
- All three follow-ups reuse the original three records through native checkpoint messages, with no new catalog lookup.
- Each simple/follow-up pair uses one native checkpoint thread. Exact results occur in native ToolMessages; parallel metadata contains compact references.
- Each user prompt has exactly one raw L0 message record. Shared Redis long-term memory and context resolution remain active.
- GLiNER and Laya simple paths use zero LLM calls; LLM-only bypasses both local classifiers.
- These follow-ups require main-harness reasoning but do not require a specialist. Specialist execution, nearby-hotel dining inside a native tool node, ownership, approval resume and uncertain outcomes have separate regression coverage.

## Implementation

All six reviewed areas now use native framework mechanisms: named typed MCP tools through the official compatible adapter; native specialist model/tool planning and checkpointed nearby-dining execution; a reusable main graph with RunContext/ToolRuntime and native steering interrupts; canonical ToolMessages with compact provenance; provider-native response schemas plus citation-safe rendering; and public harness-profile configuration.

Legacy hidden tool aliases remain only for already-persisted paused checkpoints. The registry input schemas are stable across turns. Source-grounded argument checks, signed approvals, context ownership, ontology, watermarks, raw L0 capture, shared memory and zero-LLM middleware remain.

## Verification repair

The first LLM-only attempt repeated canonical inventory in a model-generated list. Verification exposed that the general citation-reference schema replaced the canonical-only schema later in middleware. The final binding selects CanonicalAnswer (parts has maxItems=0) for a fully completed simple lookup, and AsterAnswer for requested narrative. A regression now asserts the actual provider schema. Earlier attempts #10329 and #10331 are retained in initial-llm-presentation.json; final comparisons use #10333/#10335.

## Evidence

- [Captured runs and classification details](runs.json)
- [Validation checks](validation.json)
- [Native checkpoint proof](checkpoint-proof.json)
- [Final browser response](llm-only-follow-up.png)

151 focused regression checks passed on the final code. Live comparisons use local demonstration inventory, not live supplier availability. All changes remain uncommitted; no commit or push was requested.
