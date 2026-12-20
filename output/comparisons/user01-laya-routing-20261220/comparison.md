# Laya routing repair and three-mode comparison — user01

Laya is classification-only. LLM NER remains mandatory in Auto Laya, including when NER shares the required main DeepAgent reasoning call. GLiNER handles classifications and entities with uncertain-field fallback. LLM-only handles both with the LLM and forces System 2. Aster still starts in Auto GLiNER.

## Final live runs

A fresh chat per mode, containing the same hotel request and complex follow-up. Total is backend run start to persisted answer. Foreground LLM calls include separate analysis and main calls; asynchronous after-response memory/dreaming/evaluation is excluded. No additional context-resolution LLM calls occurred. These are single observations, not a controlled causal benchmark.

| Mode | Hotel total | LLM calls | Follow-up total | LLM calls | Prompt IDs |
|---|---:|---:|---:|---:|---|
| Auto GLiNER | 6.05s | 1 | 8.91s | 1 | 10381 / 10383 |
| Auto Laya | 9.16s | 1 | 4.85s | 1 | 10385 / 10387 |
| LLM only | 7.86s | 3 | 4.29s | 2 | 10389 / 10391 |

## What was wrong and what changed

- Laya previously classified current intent, topic and complexity against text that also contained a prior request and assistant response. The encoder often classified old work: the earlier follow-up produced unknown intent/topic and a confident standalone label.
- Core classification now sees the current prompt. The relational dialogue head still reads relevant conversation context. The harness, LLM NER, memory and checkpoint handoff keep their authorized conversation context. No conversation history was removed from those components.
- Native question descriptions are shorter and distinct. Independent questions use bounded native batches of 16. Multi-label coverage checks remain. Redundant second opinions about bounded-task and standalone predictions were removed; uncertainty goes to the existing LLM path.
- The confidence threshold remains 0.85. Confident labels remain locked; unknown or weak fields are still repaired. This is question/input design, not evidence of probability calibration.
- A confident reasoning intent can now use the existing native ProviderStrategy interpretation-plus-answer path. The final Laya follow-up retained compare at 96.84%, skipped exact tool classification and shared remaining repair plus NER with one main model call.
- Fixed premature validation of incomplete topics: validate current entity sources separately, merge field repairs, then validate the completed Prediction. Regression coverage includes uncertain topics across both Auto modes and multiple users.
- If combined LLM NER returns an unsupported source span, repair only the invalid entities. Preserve valid spans and classifications; record repair attempts and latency. Source, polarity, memory, citation, ownership and execution guards remain enabled.

The native SDK question design follows the [Laya question documentation](https://laya.studio/docs/questions) and [pinned model card](https://huggingface.co/convaiinnovations/laya/blob/55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851/README.md): focused questions, short option descriptions, bounded choice sets and explicit uncertainty handling. The loaded model/revision were not changed.

## Actual classifier contribution

| Task | Auto GLiNER | Auto Laya |
|---|---|---|
| Hotel search | Local entities/labels retained; one separate uncertain-field analysis call still needed | Travel retained at 99.58%, but intent, complexity, dialogue and action still needed repair alongside LLM NER |
| Closed comparison | One separate analysis call avoided by sharing remaining fields with the required main call | One separate analysis call avoided after confident compare classification; NER still performed by the main LLM |

For the hotel search, neither local classifier eliminated the analysis LLM call. Both Auto modes avoided two main-model calls through System 1 tool execution/rendering; that is an execution-policy benefit, not two classification calls saved. LLM-only intentionally forces System 2, so its overall time is not a pure classifier benchmark.

For the follow-up, each Auto mode used one main call and zero separate analysis calls, versus one analysis plus one main call in LLM-only. This is the directly verified call reduction. Main-call NER has a cost, so subtracting pre-main analysis alone would overstate seconds saved by classification.

| Mode | Hotel overall saved vs LLM-only | Follow-up overall saved vs LLM-only |
|---|---:|---:|
| Auto GLiNER | +1.81s | -4.62s |
| Auto Laya | -1.30s | -0.56s |

Positive means faster; negative means slower. These observed overall deltas include provider queue/generation, output length, main reasoning, memory and persistence. They are not isolated causal classifier savings. The main_model_timings entries in runs.json retain provider token usage and round trips.

## Stage breakdown

| Mode / turn | Local model | Separate analysis / NER LLM | Main model round trips | Tool execution | Other foreground | Total |
|---|---:|---:|---:|---:|---:|---:|
| Auto GLiNER simple | 0.86s | 4.25s | 0.00s | 0.04s | 0.89s | 6.05s |
| Auto GLiNER complex | 0.44s | 0.00s | 7.60s (includes NER + repair + answer) | 0.00s | 0.86s | 8.91s |
| Auto Laya simple | 1.27s | 7.13s | 0.00s | 0.05s | 0.71s | 9.16s |
| Auto Laya complex | 1.05s | 0.00s | 2.93s (includes NER + repair + answer) | 0.00s | 0.87s | 4.85s |
| LLM only simple | 0.00s | 5.04s | 2.05s | 0.04s | 0.73s | 7.86s |
| LLM only complex | 0.00s | 1.81s | 1.45s | 0.00s | 1.02s | 4.29s |

Other foreground time includes checkpoint, memory, routing, state preparation and response persistence. Shared main-call time is counted once. The classifier_seconds field is pre-main analysis time; it excludes shared NER and must not be presented as complete NER latency.

## Before and after Laya

| Turn | Prior overall | Current overall | Prior local Laya | Current local Laya | Prior → current LLM calls |
|---|---:|---:|---:|---:|---|
| simple | 8.70s | 9.16s | 1.40s | 1.27s | 1 → 1 |
| complex | 9.02s | 4.85s | 1.92s | 1.05s | 2 → 1 |

The hotel search remains a weak case for Laya: it pays local classification overhead, and the mandatory NER call also repairs several classifications. The complex follow-up is the case with a demonstrated avoided sequential analysis call. Provider timing changes also affect these before/after totals.

## Field and entity provenance

### Auto GLiNER simple — #10381
- Locally retained classifications: {"topics": ["Travel"], "intents": ["recommend"]}.
- LLM-resolved fields: topics, intents, complexity, dialogue_act, action, entities.
- Entity provenance: {"gliner": 5, "llm": 3}. Historical model entities reused: 0.
- Separate LLM analysis/repair calls: [{"fields": ["topics", "intents", "complexity", "dialogue_act", "action", "entities"], "status": "success", "duration_ms": 4253.59}].
- Shared native main interpretation call: False.
- Local stage timing in milliseconds: {"classification": 247.3, "entities": 144.59, "action": 469.97}.

### Auto GLiNER complex — #10383
- Locally retained classifications: {"topics": ["Travel"], "intents": ["compare", "explain", "recommend"]}.
- LLM-resolved fields: topics, intents, complexity, dialogue_act, entities, entity_conditions.
- Entity provenance: {"gliner": 4, "llm": 2}. Historical model entities reused: 8.
- Separate LLM analysis/repair calls: [].
- Shared native main interpretation call: True.
- Local stage timing in milliseconds: {"classification": 295.26, "entities": 145.48, "action": 0}.

### Auto Laya simple — #10385
- Locally retained classifications: {"topics": ["Travel"]}.
- LLM-resolved fields: intents, complexity, dialogue_act, action, topics, entities.
- Entity provenance: {"llm": 8}. Historical model entities reused: 0.
- Separate LLM analysis/repair calls: [{"fields": ["intents", "complexity", "dialogue_act", "action", "topics", "entities"], "status": "success", "duration_ms": 7130.12}].
- Shared native main interpretation call: False.
- Local stage timing in milliseconds: {"current_task": 1169.67, "coverage": 99.25}.

### Auto Laya complex — #10387
- Locally retained classifications: {"intents": ["compare"]}.
- LLM-resolved fields: topics, complexity, intents, entities, dialogue_act.
- Entity provenance: {}. Historical model entities reused: 8.
- Separate LLM analysis/repair calls: [].
- Shared native main interpretation call: True.
- Local stage timing in milliseconds: {"current_task": 770.17, "dialogue": 176.14, "coverage": 96.42}.

### LLM only simple — #10389
- Locally retained classifications: {}.
- LLM-resolved fields: topics, intents, complexity, dialogue_act, action, entities.
- Entity provenance: {"llm": 8}. Historical model entities reused: 0.
- Separate LLM analysis/repair calls: [{"fields": ["topics", "intents", "complexity", "dialogue_act", "action", "entities"], "status": "success", "duration_ms": 5038.79}].
- Shared native main interpretation call: False.
- Local stage timing in milliseconds: {}.

### LLM only complex — #10391
- Locally retained classifications: {}.
- LLM-resolved fields: topics, intents, complexity, dialogue_act, action, entities.
- Entity provenance: {}. Historical model entities reused: 8.
- Separate LLM analysis/repair calls: [{"fields": ["topics", "intents", "complexity", "dialogue_act", "action", "entities"], "status": "success", "duration_ms": 1813.9}].
- Shared native main interpretation call: False.
- Local stage timing in milliseconds: {}.

## Verification and retained attempts

- Final relevant regression suite: 306 passed (51 warnings), plus JavaScript syntax and git whitespace checks.

- NER completeness limit: Laya and LLM-only follow-ups requested LLM NER but returned empty entity lists; both hotel searches extracted all eight required inputs. GLiNER retained six follow-up spans. The current prompt still conveyed romantic preference and no-new-search instructions to the main model. This comparison verifies provider provenance and source validity, not complete follow-up NER recall. No additional semantic-validation LLM was added.

- All three searches preserved destination, check-in/out, guests, rooms, stars, pool filter and count. They returned the same three IDs. Every follow-up reused the original native ToolMessage without a new lookup.
- Each pair shares one native checkpoint thread. Each prompt has one raw L0 copy. Source-checked prior facts, current-turn-only NER and Redis long-term context remained active. No GLiNER ran in Laya/LLM-only; all Laya entities have LLM provenance.
- First attempt #10373/#10375 exposed premature validation of pending topics. It is retained in initial-partial-validation-failure.json. The failed attempt is not a performance success; its legacy repair accounting can undercount a repair that failed before persistence.
- Intermediate #10377/#10379 completed but needed a second full repair because combined LLM NER normalized three into 3. It is retained in pre-entity-repair.json. The new repair path is limited to invalid spans and covered by regression checks.
- Final six runs above are the final build’s first fresh pair in each mode. No failed final run was silently replaced to obtain faster timings.

Evidence: [runs](runs.json), [functional checks](validation.json), [native checkpoints](checkpoint-proof.json), [local question checks](local-question-checks.json).

Hotel request: Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

Follow-up: Using only the three hotels you just listed, compare their total stay prices, pool amenities and locations. Rank them and recommend one for a romantic stay, explaining the tradeoffs and any missing evidence. Do not search again or recheck availability.

Dashboard proof: [Laya analysis and shared-call timing](laya-dashboard.png).
