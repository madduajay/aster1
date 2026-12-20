# Laya complete-topic repair — user01, December 20, 2026

Working folder: `/Users/ajaybabum/Documents/Codex/aster1`. Fresh conversation for each mode; the complex follow-up uses the same checkpoint as its hotel request. No manually triggered DeepEval/AgentEvals run. Local catalog prices and facilities are demonstration records.

## Cause and change

The previous Laya hotel request (#10401) made four foreground LLM calls: one analysis/NER call, one memory-context resolver call and two main-model calls. Its local Travel label scored 0.9958, but the additions-only topic repair returned an empty list at confidence zero. The merge treated that as confidence in the whole topic decision and escalated.

New Laya repairs use native structured output with `complete_set_v1`: return the complete label set including locked local labels, with confidence in the whole decision and coverage. Topic/intent lists cannot be empty; the merge rejects removal of retained labels. Real low/zero confidence is preserved, not floored. The same standalone NER call resolves uncertain classifications. Laya never performs NER locally. This applies to every user/topic through the shared Laya repair contract.

GLiNER keeps additions semantics, local models, entity extraction, thresholds and routing. Existing saved deferred requests without the new marker retain their old protocol. No checkpoint, memory eligibility, validation or side-effect guard was removed.

## Prompts

Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

Using only the three hotels you just listed, compare their total stay prices, pool amenities and locations. Rank them and recommend one for a romantic stay, explaining the tradeoffs and any missing evidence. Do not search again or recheck availability.

## Measured response time and calls

Answer latency is backend run creation to the saved assistant answer; it excludes later memory-summary/background judging work and browser/network rendering. Calls include standalone analysis/NER, memory-context resolution and main model calls. Combined main answer/interpretation is counted once.

| Mode | Hotel prompt | Seconds | Analysis/NER + memory resolver + main = LLM calls | Follow-up | Seconds | LLM calls |
|---|---:|---:|---|---:|---:|---:|
| Auto GLiNER | #10409 | 4.208 | 1 + 0 + 0 = **1** | #10411 | 5.361 | 1 |
| Auto Laya | #10413 | 9.759 | 1 + 0 + 0 = **1** | #10415 | 6.083 | 1 |
| LLM only | #10417 | 7.316 | 1 + 0 + 2 = **3** | #10419 | 10.204 | 2 |

## Hotel timing breakdown

| Mode | Local inference | Analysis/NER LLM | Complete analysis stage | Main LLM roundtrips | MCP tool | Remaining orchestration/memory/checkpoints |
|---|---:|---:|---:|---:|---:|---:|
| Auto GLiNER | 0.985s | 2.163s | 3.157s | 0.000s | 0.049s | 1.001s |
| Auto Laya | 1.213s | 7.536s | 8.759s | 0.000s | 0.037s | 0.964s |
| LLM only | 0.000s | 4.445s | 4.462s | 2.042s | 0.048s | 0.764s |

The residual is a subtraction of measured spans, not a separately instrumented operation. No memory-context LLM call occurred in any final run.

## What actually saved calls or time

Laya hotel calls fell from 4 to 1. Whole-response latency fell from 10.644s to 9.759s (0.885s faster), despite a slower analysis/NER response in this sample. The redundant downstream resolver and two main calls disappeared; uncertainty checks remained.

Against the new LLM-only hotel run, GLiNER was 3.108s faster; Laya was 2.443s slower. Both Auto modes avoided two System 2 calls. Each still made one analysis/NER call. These are System 1 path savings, not a measurement of classifier-only causal savings.

Auto GLiNER follow-up was 4.843s faster than LLM-only and used one combined answer/interpretation call rather than two calls. Local inference cost 0.582s. Sharing interpretation with the required main call avoided a separate analysis/NER call; model-output and provider-latency differences also affect the observed delta.
Auto Laya follow-up was 4.121s faster than LLM-only and used one combined answer/interpretation call rather than two calls. Local inference cost 1.072s. Sharing interpretation with the required main call avoided a separate analysis/NER call; model-output and provider-latency differences also affect the observed delta.

Single samples are not a controlled causal benchmark. Laya did not show a hotel-latency improvement over LLM-only here. No claim is made that every saved second comes from a local classifier.

## Fields and provenance

For Laya #10413, retained Travel scored 0.9958, the complete topic decision scored 0.99, and merged topic confidence remained 0.99. The native gate selected direct_tool. All eight entities came from the LLM. Every mode supplied destination New York, 5 stars, 2 guests, 1 room, 3 results, swimming pool, check-in 2026-12-21 and checkout 2026-12-30.

| Mode / turn | Standalone fields sent to LLM | Interpretation fields shared with main call |
|---|---|---|
| Auto GLiNER / simple | topics, intents, complexity, dialogue_act, action, entities | None |
| Auto GLiNER / complex | None | topics, intents, complexity, dialogue_act, entities, entity_conditions |
| Auto Laya / simple | intents, complexity, dialogue_act, action, topics, entities | None |
| Auto Laya / complex | None | topics, complexity, intents, entities, dialogue_act |
| LLM only / simple | topics, intents, complexity, dialogue_act, action, entities | None |
| LLM only / complex | topics, intents, complexity, dialogue_act, action, entities | None |

The local scores and LLM self-reported confidence are not calibrated probabilities. Legitimately uncertain fields still go to the LLM; all fields in a repair share the already-required call, not one call per field.

## Functional verification

All six live runs completed and passed the recorded functional checks. Each pair has two native HumanMessages, one native ToolMessage holding the original three hotels, one shared native Redis checkpoint thread, no parallel full-record copy, no follow-up lookup, and exactly one raw L0 copy per prompt. All requested filters were preserved, the same three catalog records were used, memory remained on Redis with scoped service resolution, and no generic reference became a named hotel.

100 focused classification/repair tests passed (1 warning, 23.24s). The expanded legacy suite stopped after 100 passes and three older gatekeeper fixture failures: those fixtures omit action confidence and the model-selected tool_task now required by the native gate. Production GLiNER was not relaxed to accommodate incomplete fixtures. An additional 188 native harness tests passed (1 warning, 34.78s); exact files are recorded in validation.json. Git whitespace checks passed.

Output grounding checks verify original records, prices, source references and no repeat lookup. They do not establish that every qualitative comparison in generated prose is supported; the full responses are retained in runs.json.

Artifacts: [runs.json](runs.json), [validation.json](validation.json), [checkpoint-proof.json](checkpoint-proof.json), [Laya dashboard](laya-dashboard.png).
