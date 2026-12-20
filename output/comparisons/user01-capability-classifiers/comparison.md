# Final capability-classifier comparison

> show me hotels in new york 5 star for 2 people and 1 room, check in dec 21st and checkout dec 30th

Each mode ran once in a separate fresh user01 conversation. All returned the same five room records: New York, five stars, two guests, one room, Dec 21–30, 2026. All modes now reuse the same validated context contract; the duplicate LLM-only semantic context call was removed. Earlier captures are preserved under before_context_reuse/.

| Operation / time | Auto GLiNER #10224 | Auto Laya #10226 | LLM only #10222 |
|---|---:|---:|---:|
| Prompt capture before run | 0.028s | 0.025s | 0.033s |
| Shared grounded parser | 0.002s | 0.002s | 0.084s |
| Action classification | 0.073s | 0.391s | 1.424s |
| Context resolution — no model call | 0.013s | 0.012s | 0.013s |
| Local MCP room search | 0.020s | 0.020s | 0.017s |
| Other shared work — residual | 0.362s | 0.218s | 0.249s |
| Run created → answer saved | 0.470s | 0.643s | 1.789s |
| Prompt saved → answer saved | 0.498s | 0.669s | 1.822s |
| Run created → background completion | 4.873s | 2.229s | 4.236s |

## Actual classifier contribution

- Auto GLiNER: 0.073s local action classification versus 1.424s LLM action classification: **1.352s less in the classifier stage**, avoiding one classification LLM invocation. No uncertain-field repair was required.
- Auto Laya: 0.391s local action classification versus 1.424s LLM action classification: **1.034s less in the classifier stage**, avoiding one classification LLM invocation. No uncertain-field repair was required.

Catalog matching, date/count parsing, context reuse, policy derivation, bypassing DeepAgent and deterministic formatting are shared architectural savings, not classifier-only savings. The old Laya 8.75s/6.68s analysis times used a larger fallback schema and mandatory LLM entity extraction, so their entire reduction cannot be credited to Laya inference.

## Operations in order

| Step | Auto GLiNER | Auto Laya | LLM only |
|---|---|---|---|
| New Chat initialization | Preloaded user publication cache | Same | Same |
| Save prompt | Application record, raw L0 through Memory Service, short-term Redis turn and mode audit | Same | Same |
| Ground arguments | Shared code matched six exact source spans: city, stars, people, rooms, check-in, checkout | Same | Same |
| Classify action | One local GLiNER call | One local Laya call | One LLM action-schema call |
| Derive execution policy | Code derives bounded complexity, relevant memory scope and gate-owned routing | Same | Same |
| Resolve Travel context | Validated contract; no additional model | Same | Same |
| Read long-term cache | User Travel C5; cache hit | Same | Same |
| Prepare conversation context | Current prompt plus eligible events beyond conversation watermarks | Same | Same |
| Gate and tool | Check required arguments; call travel_search_rooms once through local MCP | Same | Same |
| Rank and format | Local code uses explicit criteria plus four cached preferences; renders five hotel records and source links | Same | Same |
| Persist answer | Save response, short-term turn, L0 capture and memory dependencies; emit answer | Same | Same |
| After answer | Session summary and asynchronous evaluation observation | Same | Same |

The actual hotel search consumed the six explicit current parameters and four scoped Travel preference notes. Cached L1/L2/L3 context and eligible uncovered events were prepared, but neither native classifier received the long-term memory bundle. There were no earlier turns in each fresh chat. The prepared historical events were evidence, not new current-task instructions.

## Calls before the answer

| Call | GLiNER | Laya | LLM only |
|---|---:|---:|---:|
| Local classifier | 1 | 1 | 0 |
| Classification LLM | 0 | 0 | 1 |
| Context-resolution LLM | 0 | 0 | 0 |
| Local MCP business tool | 1 | 1 | 1 |
| DeepAgent / specialist / web / final-generation LLM | 0 | 0 | 0 |

LLM only bypassed both local models. It used the same System 1 execution and formatting path after its LLM accepted the action contract. Missing/ambiguous fields, unsupported requirements, additional tasks and entity qualification retain model fallback. Booking approval is unchanged.

## Versions

- GLiNER2.5 Base: fastino/gliner2.5-base-v1, model revision 07d99c0ba5d15cb3b24e0a236fa99bdd4ef87a5c; installed gliner2 2.2.0.
- Laya: convaiinnovations/laya, model revision 55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851; installed laya 0.6.0.
- Both native models run locally on CPU. Model option scores are not calibrated accuracy guarantees.

## Measurement limits

Single sequential observations, not controlled causal latency guarantees. Answer-ready timings end at persisted response. New Chat initialization, browser/network delivery, post-answer summarization and asynchronous evaluation are excluded from the answer-ready and answer-path call counts. Prompt-to-answer includes the recorded pre-run capture interval. Residual shared work includes cache/STM access, provenance, logging, normalization, formatting and persistence; it is not a separately instrumented Redis-read duration. Warm parser/cache and local MCP timing variation are not attributed to classifiers.

Validation included 164 focused classification/context/gate/specialist checks, 94 final source/interpretation guard checks and the additional matched-context-policy regression. Raw redacted captures, parameters and timings accompany this report.
