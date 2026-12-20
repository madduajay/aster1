# Model classification and entity extraction — user01

Six final live runs, two turns per mode in a fresh chat. Total time is backend run start to persisted answer. Analysis includes local inference, any entity extraction and LLM repair. LLM counts include analysis plus main harness calls and exclude asynchronous dreaming/evaluations. These are single observations, not a controlled causal benchmark or guarantee.

| Mode | Hotel total | Hotel analysis | Hotel LLM calls | Follow-up total | Follow-up analysis | Follow-up LLM calls |
|---|---:|---:|---:|---:|---:|---:|
| Auto GLiNER | 6.18s | 5.34s | 1 | 13.87s | 9.91s | 2 |
| Auto Laya | 6.75s | 5.98s | 1 | 19.39s | 16.84s | 2 |
| LLM only | 11.31s | 8.66s | 3 | 11.03s | 8.28s | 2 |

Simple prompt: Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

Follow-up: Using only the three hotels you just listed, compare their total stay prices, pool amenities and locations. Rank them and recommend one for a romantic stay, explaining the tradeoffs and any missing evidence. Do not search again or recheck availability.

## Observed savings versus LLM-only

| Mode | Hotel analysis saved | Hotel overall saved | Follow-up analysis saved | Follow-up overall saved |
|---|---:|---:|---:|---:|
| Auto GLiNER | +3.32s | +5.13s | -1.63s | -2.84s |
| Auto Laya | +2.68s | +4.56s | -8.56s | -8.36s |

Positive values mean faster; negative means slower. These stage differences measure the complete classification/extraction strategy, including fallback. They are not isolated pure encoder savings. Provider latency, different repair fields, scoped schemas, CPU contention and output length can vary between runs.

All six runs used one analysis LLM call: neither local classifier eliminated that call on these particular prompts. For the hotel search, each Auto mode then used zero main-model calls; LLM-only used two. Those two avoided calls belong to DeepAgent’s System 1 execution/rendering path. For the comparison, all modes used one main-model synthesis call and reused native tool results.

## Actual model work and fallback

### Auto GLiNER simple — #10341
- Model analysis times: {"gliner": 1025.36, "laya": 0, "llm": 4319.58} milliseconds.
- Retained local classification fields: intents, complexity.
- LLM requested fields: topics, dialogue_act, action, entities.
- Final entity provenance counts: {"gliner": 5, "llm": 3}.
- Native GLiNER inference breakdown: {"classification": 882.68, "entities": 138.42} milliseconds.

### Auto GLiNER complex — #10343
- Model analysis times: {"gliner": 1134.44, "laya": 0, "llm": 8774.86} milliseconds.
- Retained local classification fields: topics, intents, complexity.
- LLM requested fields: topics, intents, dialogue_act, action, entities, entity_conditions.
- Final entity provenance counts: {"gliner": 4, "llm": 9}.
- Native GLiNER inference breakdown: {"classification": 979.54, "entities": 152.86} milliseconds.

### Auto Laya simple — #10345
- Model analysis times: {"gliner": 0, "laya": 1341.83, "llm": 4638.38} milliseconds.
- Retained local classification fields: topics.
- LLM requested fields: intents, complexity, dialogue_act, action, topics, entities.
- Final entity provenance counts: {"llm": 8}.

### Auto Laya complex — #10347
- Model analysis times: {"gliner": 0, "laya": 2010.57, "llm": 14832.58} milliseconds.
- Retained local classification fields: dialogue_act.
- LLM requested fields: topics, intents, complexity, action, entities.
- Final entity provenance counts: {"llm": 12}.

### LLM only simple — #10349
- Model analysis times: {"gliner": 0, "laya": 0, "llm": 8662.48} milliseconds.
- Retained local classification fields: None.
- LLM requested fields: topics, intents, complexity, dialogue_act, action, entities.
- Final entity provenance counts: {"llm": 8}.

### LLM only complex — #10351
- Model analysis times: {"gliner": 0, "laya": 0, "llm": 8280.07} milliseconds.
- Retained local classification fields: None.
- LLM requested fields: topics, intents, complexity, dialogue_act, action, entities.
- Final entity provenance counts: {"llm": 10}.

## Implementation and boundaries

- GLiNER calls its native classification and entity-span APIs; Laya uses its native classifier with LLM entity spans; LLM-only uses one structured analysis for both and bypasses local models.
- Removed parser-first interpretation, post-model regex entity completion, keyword tool selection and active count extraction from raw prompts. Models select a registered capability; code binds its contract and validates/normalizes extracted values.
- Confident GLiNER entities remain locked during repair. LLM output groups spans by semantic type to expose omissions. City/date/count normalization, source validation, ownership, mutation approval, memory governance and result rendering remain application responsibilities inside native DeepAgent middleware/tool execution.
- Dashboard shows providers, confidence, fallback fields and GLiNER classification/NER timings. Legacy parser helpers remain for compatibility tests; live three-mode analysis does not call their proposals or spans.

## Verified behavior and limits

- All six runs completed. All three searches supplied every requested filter and returned the same three hotel IDs. All follow-ups reused the original records without new inventory calls.
- Each pair shares one native checkpoint thread; exact tool outputs live in native ToolMessages. Each prompt has one original L0 copy. Redis memory and successful context resolution remained active.
- 238 relevant regression tests passed, including native framework execution, zero-model System 1 with confident mocked model fields, all three modes across multiple users, ownership, constraints and tool-result reuse. JavaScript syntax and whitespace checks passed.
- Laya and LLM-only comparison prose overstates exclusivity of romantic tags: St. Regis is the only record with a romantic vibe, but Park Hyatt also carries romantic in amenities. The model should distinguish those fields. This wording limitation is preserved in the captured responses; no extra validation LLM was added.
- Earlier attempts #10337/#10339 exposed omitted guest/star extraction. They remain in initial-attempts.json; final comparisons use #10341/#10343, #10345/#10347 and #10349/#10351 after structured entity repair.

Dashboard proof:

![GLiNER model provenance on the memory dashboard](gliner-dashboard.png)

Evidence: [runs](runs.json), [functional checks](validation.json), [checkpoint proof](checkpoint-proof.json), [early attempts](initial-attempts.json).
