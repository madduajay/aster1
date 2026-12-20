# Capability classifier comparison — same hotel request

Prompt: “show me hotels in new york 5 star for 2 people and 1 room, check in dec 21st and checkout dec 30th”.

Each mode ran once in a separate fresh user01 conversation. Dates resolved to Dec 21–30, 2026. All three returned the same five room records, preserving five stars, two guests and one room.

| Stage | Auto GLiNER #10218 | Auto Laya #10220 | LLM only #10216 |
|---|---:|---:|---:|
| Prompt capture before run | 0.028s | 0.028s | 0.030s |
| Shared grounded parameter parser | 0.002s | 0.002s | 0.083s |
| Capability action classifier | 0.081s | 0.366s | 1.178s |
| Travel context resolution | 0.012s | 0.012s | 4.263s |
| Local MCP room search | 0.130s | 0.020s | 0.021s |
| Other shared work (residual) | 0.220s | 0.218s | 0.256s |
| Run created → answer saved | 0.445s | 0.618s | 5.802s |
| Prompt saved → answer saved | 0.473s | 0.646s | 5.832s |
| Run created → post-answer completion | 2.630s | 2.680s | 7.802s |

Classifier-stage differences versus the same current LLM-only action contract: **GLiNER saved 1.097s**, **Laya saved 0.812s**, each avoiding one classification LLM invocation. No uncertain-field fallback was needed in either Auto run. GLiNER action score was 0.99998; Laya was 0.9426. These are uncalibrated model scores.

LLM only made two answer-path LLM invocations: action classification (1.178s) and the separately forced semantic context resolver (4.239s provider attempt, 4.264s total stage). Each Auto mode made zero answer-path LLM invocations. Both used the source-checked context adapter. The separate resolver-stage difference is an architectural reuse/mode-policy saving; it is not credited to local classifier inference.

Catalog matching, typed date/count extraction, required-field policy, memory scope derivation, avoiding repeated legacy classification heads, deterministic rendering and bypassing DeepAgent are shared architectural work. The old Laya 6.678s analysis versus the new 0.366s stage is not a pure Laya-model saving. The current LLM-only classifier also benefits from the smaller action schema.

## Operation sequence

1. New Chat initialized the user memory publication cache. This occurred before prompt submission and is outside the response timings above.
2. Aster saved the prompt, ingested raw L0 through the Memory Service, prepared the mode audit and recorded the current short-term Redis turn.
3. Shared code matched six source spans: New York, five stars, two people, one room, check-in and checkout. It nominated the registered travel_search_rooms action. Missing/ambiguous/unsupported content would retain fallback; no user-specific rule or default supplied a value.
4. GLiNER verified one capability action locally; Laya verified that same action locally; LLM only used one action-schema LLM call. No native entity-model pass was needed for already grounded arguments.
5. Policy derived the Travel topic, bounded complexity, user-context memory scope and gate-owned execution route. These were not seven extra model judgments.
6. Aster invoked Memory Service context resolution. Auto modes supplied their accepted source-checked action contract; LLM-only mode retained its semantic resolver call. All resolved to broad user Travel context C5.
7. All read C5 at V45 from the user’s Redis long-term cache. Four saved Travel preference notes were available and sent as soft ranking evidence. Four eligible beyond-watermark events were prepared in each run; their exact origins differ because the three requests ran sequentially in fresh conversations. The native classifier did not read those historical events. The actual room search consumed explicit current criteria plus the four saved preference notes.
8. The gate checked the registry-required parameters and selected direct execution. It did not construct a DeepAgent graph or delegate a specialist.
9. Main invoked the local MCP travel_search_rooms tool once. The owner came from the authenticated service boundary. The explicit arguments were New York, five stars, Dec 21–30 2026, two guests and one room, plus scoped preference text. The local catalog returned the same five priced demonstration room records in all modes.
10. Code rendered the returned records and their local source links with the simulated-data banner. It persisted the response, captured it to L0/short-term memory, saved memory dependencies, and emitted the answer. No final-answer LLM was invoked.
11. Session summarization continued after the answer. Evaluation observation is asynchronous and is excluded from the answer-path call counts. D1/D2, Temporal, web research and real supplier transactions were not part of this foreground request.

## Counts

| Operation | GLiNER | Laya | LLM only |
|---|---:|---:|---:|
| Local classifier calls | 1 | 1 | 0 |
| Classification LLM invocations | 0 | 0 | 1 |
| Context-resolver LLM invocations | 0 | 0 | 1 |
| Local MCP business-tool calls | 1 | 1 | 1 |
| DeepAgent / specialist / final-generation LLM calls | 0 | 0 | 0 |

## Limits and validation

Timings are single sequential observations, not controlled causal latency guarantees. Browser/network delivery and New Chat initialization are not timed. Prompt-to-answer includes the recorded prompt-capture interval; run-to-answer matches earlier reports. Other shared work is a residual including cache/STM operations, logging, normalization, formatting and persistence; it is not a separately instrumented Redis retrieval duration. Post-answer completion includes session summarization.

164 focused classification/context/gate/specialist checks passed, followed by 94 checks covering the final conversation-fact propagation, withdrawal and classification guards. JavaScript syntax and diff-whitespace checks also passed. The three actual chat results and the capability diagnostics on the memory dashboard were inspected. Redacted raw captures accompany this report.

## Exact local model versions

- GLiNER2.5 Base: `fastino/gliner2.5-base-v1`, revision `07d99c0ba5d15cb3b24e0a236fa99bdd4ef87a5c`, installed `gliner2==2.2.0`.
- Laya: `convaiinnovations/laya`, revision `55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851`, installed `laya==0.6.0`.
- Both run locally on CPU. Model names/revisions were checked against the installed manifests and package versions.
