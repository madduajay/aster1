# Native DeepAgent follow-up fixes — user01

Aster now starts in Auto GLiNER. Explicit per-run Auto Laya and LLM-only remain available. System 1 and System 2 remain inside the main DeepAgent harness with one shared checkpoint thread per conversation.

Six final live runs: a fresh two-turn chat per mode. Times are backend run start to persisted answer, excluding asynchronous after-response memory/evaluation work. Foreground LLM counts include analysis and main calls. Memory resolution made no additional LLM calls in these six runs. These are single observations, not guaranteed or isolated causal savings.

| Mode | Hotel prompt | LLM calls | Follow-up | LLM calls | Prompt IDs |
|---|---:|---:|---:|---:|---|
| Auto GLiNER | 5.90s | 1 | 6.00s | 1 | 10361 / 10363 |
| Auto Laya | 8.70s | 1 | 9.02s | 2 | 10365 / 10367 |
| LLM only | 6.22s | 3 | 6.84s | 2 | 10369 / 10371 |

## What changed

1. Reuse source-validated model-resolved facts from the existing native checkpoint. NER examines the current prompt; historical city, dates, guests and room counts remain checkpoint evidence with their original message IDs.
2. Skip exact tool-action classification when a confident reasoning intent already requires System 2. This is a conservative route policy, not model confidence or permission to execute a tool.
3. For a confidently identified, closed comparison of existing results with an explicit no-new-lookup constraint, use native ProviderStrategy structured output to combine remaining interpretation and answer generation in one required main-model call. Keep separate fallback when route or scope is uncertain. Re-enter the native model node and refresh scoped memory if interpretation changes the task.
4. Use the actual native checkpoint result reference to flag contradictory standalone-dialogue predictions for LLM review, rather than trusting a high local score in isolation.

The deployment also separates GLiNER native classification/NER/action passes, keeps repair schemas independent of prompt IDs, and stores deferred repair input as structured data so normal redaction cannot corrupt serialized confidence values.

## Actual savings

| Mode | Hotel overall saved vs LLM-only | Follow-up overall saved vs LLM-only |
|---|---:|---:|
| Auto GLiNER | +0.33s | +0.84s |
| Auto Laya | -2.48s | -2.18s |

Positive values mean faster; negative means slower. GLiNER saved 0.33s overall on the hotel prompt and 0.84s on the follow-up in these observations. Laya was 2.48s and 2.18s slower. Do not attribute these entire differences to the local classifiers.

The defensible reductions are in calls: both Auto modes avoided two main-model calls on the simple request via native System 1 tool execution/rendering. GLiNER also avoided a separate analysis repair call on the follow-up by sharing the required main reasoning call. Laya could not safely share that call here: it returned Unknown topics/intent and low complexity, so uncertain-route review and LLM NER remained a separate call. Laya has no demonstrated classifier latency saving on this pair.

The raw local inference itself adds time: GLiNER 0.87s / 0.48s; Laya 1.40s / 1.92s. Standalone hotel analysis was slower than LLM-only for both local modes because each still needed one uncertain-field/NER call. GLiNER’s benefit here is avoiding main-model work and one sequential follow-up repair, not proving a faster isolated entity-analysis call.

## Timing breakdown

| Mode / turn | Local inference | Separate analysis LLM | Main-model round trips | Tool calls | Other foreground time | Total |
|---|---:|---:|---:|---:|---:|---:|
| Auto GLiNER simple | 0.87s | 4.13s | 0.00s | 0.04s | 0.86s | 5.90s |
| Auto GLiNER complex | 0.48s | 0.00s | 4.66s (includes repair + answer) | 0.00s | 0.86s | 6.00s |
| Auto Laya simple | 1.40s | 6.50s | 0.00s | 0.04s | 0.76s | 8.70s |
| Auto Laya complex | 1.92s | 4.79s | 1.49s | 0.00s | 0.82s | 9.02s |
| LLM only simple | 0.00s | 3.62s | 1.82s | 0.04s | 0.73s | 6.22s |
| LLM only complex | 0.00s | 2.77s | 3.21s | 0.00s | 0.85s | 6.84s |

Other foreground time includes checkpoint, memory, gateway, state preparation and persistence. Measured context-resolution work was 13–22ms per prompt; all selected long-term contexts were Redis hits. Pre-main analysis for the combined GLiNER follow-up is only the local stage, not the full interpretation latency. The shared 4.66s call must not be double-counted as both analysis and synthesis.

## Model fields and entities

### Auto GLiNER simple — #10361
- Locally retained labels: {"topics": ["Travel"], "intents": ["recommend"]}.
- Fields reviewed by LLM: topics, intents, complexity, dialogue_act, action, entities.
- Entity provenance: {"gliner": 5, "llm": 3}. Historical entities reused: 0.
- Final action / dialogue: travel_search_rooms / standalone_request.
- Review stage: separate structured analysis.

### Auto GLiNER complex — #10363
- Locally retained labels: {"topics": ["Travel"], "intents": ["compare", "explain", "recommend"]}.
- Fields reviewed by LLM: topics, intents, complexity, dialogue_act, entities, entity_conditions.
- Entity provenance: {"gliner": 4, "llm": 2}. Historical entities reused: 8.
- Final action / dialogue: planning_or_reasoning / follow_up.
- Review stage: combined native main call.

### Auto Laya simple — #10365
- Locally retained labels: {"topics": ["Travel"]}.
- Fields reviewed by LLM: intents, complexity, dialogue_act, action, topics, entities.
- Entity provenance: {"llm": 8}. Historical entities reused: 0.
- Final action / dialogue: travel_search_rooms / standalone_request.
- Review stage: separate structured analysis.

### Auto Laya complex — #10367
- Locally retained labels: {}.
- Fields reviewed by LLM: topics, intents, complexity, action, entities, dialogue_act.
- Entity provenance: {"llm": 5}. Historical entities reused: 8.
- Final action / dialogue: planning_or_reasoning / follow_up.
- Review stage: separate structured analysis.

### LLM only simple — #10369
- Locally retained labels: {}.
- Fields reviewed by LLM: topics, intents, complexity, dialogue_act, action, entities.
- Entity provenance: {"llm": 7}. Historical entities reused: 0.
- Final action / dialogue: travel_search_rooms / standalone_request.
- Review stage: separate structured analysis.

### LLM only complex — #10371
- Locally retained labels: {}.
- Fields reviewed by LLM: topics, intents, complexity, dialogue_act, action, entities.
- Entity provenance: {"llm": 4}. Historical entities reused: 7.
- Final action / dialogue: planning_or_reasoning / follow_up.
- Review stage: separate structured analysis.

## Before and after

| Mode | Prior follow-up | Current follow-up | Observed reduction | Foreground LLM calls |
|---|---:|---:|---:|---|
| Auto GLiNER | 13.87s | 6.00s | 7.88s | 2 → 1 |
| Auto Laya | 19.39s | 9.02s | 10.37s | 2 → 2 |
| LLM only | 11.03s | 6.84s | 4.20s | 2 → 2 |

LLM-only also became faster between runs, showing provider/output variability and the benefit of current-turn-only extraction. These before/after deltas are not all classifier savings.

## Verification and remaining limits

- Final relevant regression suite: 297 passed (51 warnings), plus JavaScript syntax and git whitespace checks.

- All searches preserved the eight requested filters and returned the same three record IDs. Every follow-up reused the original native ToolMessage without another inventory lookup. Each pair shares one native checkpoint; every prompt has exactly one raw L0 copy.
- Current extraction used only current message IDs. Prior facts stayed in native checkpoint evidence. Laya used LLM entities throughout; LLM-only bypassed both local models. Long-term memory, source checks, citations and existing guardrails stayed enabled.
- Auto GLiNER follow-up prose inaccurately calls Park Hyatt’s romantic amenity a romantic vibe. Its structured record has a lively vibe and a romantic amenity. This wording limitation is retained in the captured response; no additional validation LLM was added.
- Earlier attempts remain available: #10353 asked for a supplied guest count after an experimental combined NER/action pass; #10357 failed on redaction-corrupted serialized repair JSON before an actual provider call; #10359 had a 30s repair timeout and duplicated the hotel list through fallback. Those attempts are not included as successful final comparisons. The timeout’s provider-level cause was not established; keeping a stable schema does not guarantee future calls cannot time out.

Evidence: [runs](runs.json), [functional checks](validation.json), [native checkpoints](checkpoint-proof.json), [initial guest regression](initial-regression.json), [serialization failure](initial-serialization.json), [timeout attempt](initial-timeout.json).

Simple prompt: Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

Complex follow-up: Using only the three hotels you just listed, compare their total stay prices, pool amenities and locations. Rank them and recommend one for a romantic stay, explaining the tradeoffs and any missing evidence. Do not search again or recheck availability.
