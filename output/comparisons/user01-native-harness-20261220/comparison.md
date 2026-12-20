# user01: native DeepAgent comparison — December 20, 2026

Six final runs, two turns per separate conversation. Times are backend request creation to persisted answer; network rendering, background session digest, dreaming and evaluations are excluded. Models were already loaded and long-term cache was warm. One sample per mode; this is a diagnostic comparison, not a controlled repeated latency benchmark.

## Exact prompts

Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

Using only the three hotels you just listed, compare their total stay prices, pool amenities and locations. Rank them and recommend one for a romantic stay, explaining the tradeoffs and any missing evidence. Do not search again or recheck availability.

## Measured results

| Mode | Prompt IDs | Hotel lookup | Foreground LLM calls | Complex follow-up | Foreground LLM calls | Earlier tool records reused |
|---|---|---:|---:|---:|---:|---|
| Auto GLiNER | 10281 → 10283 | 0.96s | 0 | 18.14s | 4 | Yes, all 3 |
| Auto Laya | 10285 → 10287 | 0.88s | 0 | 18.62s | 4 | Yes, all 3 |
| LLM only | 10289 → 10291 | 3.08s | 2 | 20.37s | 4 | No hotel tool results existed |

LLM-only did not execute the hotel tool. Its first answer listed names without prices or supporting tool records; its follow-up correctly declined to invent the missing comparison. Its response times therefore do not represent equivalent successful work. Both Auto modes used travel_search_rooms once and performed no fresh lookup, availability check, web search or specialist call on the follow-up.

Foreground LLM counts include recorded analysis calls, memory-context resolver attempts, and main DeepAgent model calls. They exclude background digest, dreaming and evaluation inference. Each complex run used 1 classification call + 2 failed context resolver calls + 1 DeepAgent reasoning call. Auto simple runs used none; LLM-only simple used 1 action classifier + 1 DeepAgent call.

## Classification attribution

| Mode | Simple analysis | Complex analysis | Simple classifier calls | Complex classifier calls |
|---|---:|---:|---:|---:|
| Auto GLiNER | 0.226s | 3.912s | 0 | 1 |
| Auto Laya | 0.197s | 3.497s | 0 | 1 |
| LLM only | 1.043s | 9.169s | 1 | 1 |

Auto GLiNER observed analysis-stage reduction versus LLM-only: simple 0.817s; complex 5.258s.

Auto Laya observed analysis-stage reduction versus LLM-only: simple 0.846s; complex 5.672s.

For simple requests, both local classifiers verified the capability action; the shared source-grounded parser supplied count, city, rating, pool, guests, rooms and dates. These were not GLiNER entity-model savings. Each Auto run avoided one action-classifier LLM call, and the native System 1 fast path avoided main-model execution. The incomplete LLM-only hotel response prevents a valid overall successful-work speedup claim.

For complex requests both Auto modes retained confident local fields and used one LLM fallback for uncertain fields. The observed analysis-stage reductions include different fallback payloads and provider latency variation; a single sample cannot establish an exact causal saving attributable solely to GLiNER or Laya.

## Remaining issues

- LLM-only failed to perform the requested hotel lookup, so no within-conversation tool-result reuse could be verified for that mode.
- All complex requests failed memory-context entity validation twice: “Focus name must match a cited entity value”. They used resolver fallback; saved tool evidence remained available in Auto checkpoint histories.

| Mode | Memory-context resolver | Outcome |
|---|---:|---|
| Auto GLiNER | 11.33s | Two invalid attempts, then fallback |
| Auto Laya | 12.37s | Two invalid attempts, then fallback |
| LLM only | 8.99s | Two invalid attempts, then fallback |

## Durable-state verification

- Both turns share one native checkpoint thread per conversation, confirmed by read-only native graph state inspection.
- Auto histories each retain exactly one successful dining_travel_tool result, used for travel_search_rooms. Follow-up reuse audits cite the first prompt, original call ID and all three record IDs.
- LLM-only history has both human turns and no ToolMessages.
- Every final prompt and assistant answer has exactly one corresponding message-kind L0 row; no duplicate L0 writes.
- No separate System 1 journal was created. System 1 execution and System 2 reasoning use the main DeepAgent checkpoint.

## Fixes required during execution

- Provider-native final responses now use the same strict schema as plain JSON dictionaries so Redis JSON checkpoint reloads do not produce unvalidated Pydantic constructor envelopes.
- Provider schema restricts supporting tool_call_ids to actual successful checkpoint ToolMessages. Existing citation validation remains enabled.
- Structured output from a previous turn is cleared at the next turn; reuse audits inspect the provider parsed response as well as message text.
- Initial diagnostic attempts were excluded from the final table. Their artifacts are preserved separately. No additional test suite or explicit evaluator rerun was launched.

## Artifacts

- runs.json: final runs, analysis, scoped audit records and recorded events.
- checkpoint-proof.json: read-only native checkpoint evidence.
- initial-attempts.json and schema-fix-attempts.json: preserved diagnostic attempts.
- final-chat.jpg: visible LLM-only follow-up result.
