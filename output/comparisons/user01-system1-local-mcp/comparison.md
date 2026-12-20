# System 1 local MCP comparison

Three separate fresh user01 chats used the same explicit hotel request: “show me hotels in new york 5 star for 2 people and 1 room, check in dec 21st and checkout dec 30th”.

All three returned the same five catalog records through `travel_search_rooms`, using the Travel context cache and saved preferences. Each preserved Dec 21–30, 2026, two guests, one room and five stars. No DeepAgent graph, specialist, web research or final-generation LLM was used.

| Mode | Prompt | Answer ready | Local classifier | Analysis LLM | Context resolution | Local MCP | Other work | Answer-path LLM calls |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Auto GLiNER | #10209 | 2.648s | 0.504s | 1.844s | 0.040s | 0.023s | 0.238s | 1 |
| Auto Laya | #10212 | 8.997s | 1.016s | 7.732s | 0.011s | 0.020s | 0.218s | 1 |
| LLM only | #10205 | 9.853s | 0.000s | 7.107s | 2.450s | 0.020s | 0.276s | 2 |

“Other work” is the measured residual, including memory I/O, raw/response persistence, gate preparation, rendering and application overhead. It is not a separately instrumented memory-retrieval duration. Answer ready ends at persisted response; post-answer session summarization, dreaming and asynchronous evaluation are excluded.

## What the classifiers actually saved

- **GLiNER:** local inference 0.504s plus uncertain-field repair 1.844s = 2.347s analysis, versus 7.107s LLM-only analysis: **4.760s less in the analysis stage in this observation**. It retained five local entity spans, the subagent head and the confident recommendation intent; unresolved heads/entities still used one LLM repair call.
- **Laya:** local inference 1.016s plus repair/entity extraction 7.732s = 8.748s analysis: **1.640s slower** than LLM-only analysis. It retained local subagent selection and a topic label in the hybrid result, but still needed one LLM call for uncertain fields and entity spans.
- **Both Auto modes avoided one separate context-resolver LLM call** using the source-checked hybrid classification path. LLM-only used a 2.428s resolver call; total resolver stages were 0.040s GLiNER, 0.011s Laya and 2.450s LLM-only. Thus answer-path LLM invocations were **1 / 1 / 2**, respectively.
- Overall observed differences versus LLM-only were **7.205s faster for Auto GLiNER** and **0.857s faster for Auto Laya**. These are single sequential observations, not controlled causal estimates: provider latency, fallback output and other overhead vary. Do not credit the whole difference to local inference.
- **Shared architectural savings:** all modes bypassed main graph routing/delegation, task-brief construction, specialist orchestration/research and final-response generation. Those savings come from System 1 plus local MCP, not GLiNER or Laya.

## Fallback fields

- Auto GLiNER: topics, intents, complexity, memory_required, memory_scopes, dialogue_act, entities.
- Auto Laya: intents, complexity, memory_required, memory_scopes, dialogue_act, topics, entities.
- LLM only: topics, intents, complexity, memory_required, memory_scopes, subagents, dialogue_act, entities.

## Scope and limitations

The local catalog contains 354 destinations, 42,480 dining venues, 28,320 hotels and 21,240 activities. Flight offers are generated on demand. Inventory, prices, reviews and booking changes are explicitly local demonstration data; no real supplier or charge is involved.

Complex or unsupported requests still use System 2 with local Dining/Travel MCP data. Missing required customer facts produce clarification; no dates, rooms, party sizes or budgets are silently assumed. The dashboard exposes the gate route, reason, tool and parameter provenance.

The live comparison found and corrected partial checkout-date overwriting, count-driven domain confusion, and an old inventory-provenance validator that rejected local-provider results. The final targeted suite passed 143 tests. Redacted per-run captures and summary.json accompany this report.
