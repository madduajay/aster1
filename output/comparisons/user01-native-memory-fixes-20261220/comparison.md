# Native DeepAgent tool-grounding and memory-context fixes

Final comparison for user01 on December 20, 2026. Both prompts ran sequentially in a fresh conversation for each mode. All six completed successfully on the same final build. Earlier diagnostic attempts are preserved separately and excluded from the final measurements.

## Exact prompts

Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

Using only the three hotels you just listed, compare their total stay prices, pool amenities and locations. Rank them and recommend one for a romantic stay, explaining the tradeoffs and any missing evidence. Do not search again or recheck availability.

## Response times and foreground LLM calls

| Mode | Prompt IDs | Hotel lookup | Lookup LLM calls | Follow-up | Follow-up LLM calls | Combined response time |
|---|---|---:|---:|---:|---:|---:|
| Auto GLiNER | 10309 → 10311 | 1.04s | 0 | 7.60s | 2 | 8.65s |
| Auto Laya | 10313 → 10315 | 0.86s | 0 | 7.20s | 2 | 8.06s |
| LLM only | 10317 → 10319 | 3.78s | 3 | 7.36s | 2 | 11.14s |

Times run from backend request creation to persisted answer, including analysis, memory, tools and response generation. Browser-network rendering and background digest/dreaming/evaluation work are excluded. Models were already loaded and the user’s memory cache was warm. These are single-run observations, not a repeated statistical benchmark.

LLM-only lookup: one capability-action classification call, one native model tool-selection call and one native final-answer call. Auto lookups: zero foreground LLM calls. Every follow-up: one classification/uncertainty-fallback call plus one main DeepAgent reasoning call. All final runs: zero memory-context resolver LLM calls. No specialist was needed.

## Tool and durable-state evidence

| Mode | Initial lookup | Follow-up lookup calls | Reused records | Memory method | Resolver latency |
|---|---|---:|---:|---|---:|
| Auto GLiNER | travel_search_rooms exactly once | 0 | 3 | native_checkpoint_reference | 17.57ms |
| Auto Laya | travel_search_rooms exactly once | 0 | 3 | native_checkpoint_reference | 16.71ms |
| LLM only | travel_search_rooms exactly once | 0 | 3 | native_checkpoint_reference | 17.61ms |

- Each initial lookup returned the same three records, preserving 3 results, 5 stars, swimming_pool, 2 guests, 1 room and 2026-12-21 through 2026-12-30.
- Reuse audits identify the exact prior message, native tool-call ID and three record IDs. All original successful ToolMessages remain in the native conversation checkpoint.
- Each two-turn conversation has one checkpoint thread, two human turns and exactly one successful catalog ToolMessage. No separate System 1 journal was created.
- All six context resolutions have no failure or validation errors and zero resolver model attempts. Follow-ups retain the first turn’s context ID.
- Every prompt and assistant answer has exactly one message-kind L0 record; there are no duplicate writes.
- No fresh catalog lookup, web search, availability recheck or specialist execution occurred on the follow-ups.
- All records and prices are local demonstration data. The visible answers retain this qualification.

## What GLiNER and Laya actually saved

| Mode | Simple analysis | Complex analysis | Simple analysis reduction vs LLM | Complex analysis reduction vs LLM |
|---|---:|---:|---:|---:|
| Auto GLiNER | 0.265s | 4.360s | 0.445s | 0.245s |
| Auto Laya | 0.203s | 4.072s | 0.507s | 0.533s |
| LLM only | 0.710s | 4.605s | 0.000s | 0.000s |

On the simple prompt, each local classifier avoided one action-classifier LLM call. System 1’s native zero-model completion also avoided two main model calls. The shared source-grounded parser supplies dates, counts and filters in every mode; those common parsing operations are not local entity-model savings.

The simple response improved by 2.74s with GLiNER and 2.91s with Laya. The measured classification-stage portions were 0.45s and 0.51s respectively.

Complex follow-ups retained LLM fallback for uncertain fields; every mode made two foreground LLM calls. GLiNER’s overall follow-up was slightly slower than LLM-only and Laya’s slightly faster. No reliable overall complex-query advantage can be inferred from one sample. Differences in fallback scope and provider response time affect analysis latency.

The shared memory fix independently removed the two unsuccessful resolver calls previously incurred in every mode. Previous resolver stages took approximately 11.33s (GLiNER), 12.37s (Laya), and 8.99s (LLM-only); the final source-referenced stages take about 17ms. This improvement applies to every classifier mode.

## Scope and implementation

- Native model middleware requires the registered read through provider tool_choice for an accepted bounded data task. It releases the requirement after the tool returns, including missing-input or error outcomes. Booking/mutation tools are excluded.
- The existing source-grounded parameter contract narrows the native tool input schema. This prevents nested malformed filters and preserves requested counts, dates and occupancy. Missing or uncertain inputs retain normal clarification; no customer defaults are added.
- The native before-agent hook restores checkpoint tool evidence before memory resolution. A closed existing-result request can carry its source/context reference to the Memory Service. The service verifies user, conversation, source-turn and context ownership before restoring it.
- Incidental topic labels, such as Lifestyle for a romantic hotel comparison, cannot block a closed result-set reference. New named subjects and ambiguous result sets retain full resolution and identity checks.
- Confident general follow-ups can also reuse their existing broad context from validated turn analysis; failed isolated scopes remain excluded as identities.
- Per-option citation mapping preserves each hotel’s actual approved record link.
- These policies have no user01 or hotel-name special cases. Tests cover multiple users, classifier modes, registered read capabilities and unrelated topic families, plus foreign/mismatched source rejection.

The framework mechanisms are native model middleware, dynamic tool schemas/tool_choice, ToolNode execution and checkpointed Human/AI/Tool messages. References: [LangChain middleware](https://docs.langchain.com/oss/python/langchain/middleware/custom), [dynamic tools](https://docs.langchain.com/oss/python/langchain/tools#dynamic-tool-selection).

## Validation

- Final focused regression suite: 123 passed. It includes native provider-streaming/tool-choice behavior, input contracts, zero-model Auto handling, source/context ownership and uncertainty, and real graph checkpoint reuse.
- Additional focused availability/presentation suite after typed input and citation fixes: 84 passed.
- All six live runs and the invariants in validation.json passed.
- git diff --check passed. No separate evaluator rerun or commit/push was performed.

## Artifacts

- runs.json — final per-run analysis, events, recorded execution and memory evidence.
- checkpoint-proof.json — native checkpoint thread/message/call evidence.
- validation.json — asserted final comparison invariants.
- llm-only-follow-up.jpg — final successful LLM-only comparison in the UI.
- Earlier diagnostic attempts — separate JSON artifacts; excluded from final table.
