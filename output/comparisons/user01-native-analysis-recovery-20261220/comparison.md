# Native analysis-failure recovery — user01 comparison

Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

222 focused regression tests passed, including 40 deliberate failure/recovery cases using the real native DeepAgent graph with injected provider outputs and catalog transport. Cases cover timeout, blank/schema-invalid analysis, bounded native retry, repeated recovery failure, invalid entity ownership/spans, changed source conversation and wrong user. No live failure injection or new production fault switch was introduced.

Native ProviderStrategy repairs only pending fields while retaining confident local fields and entity spans. Native ModelRetryMiddleware allows one retry for transient/provider schema errors. A native after-model hook validates the repair, hydrates scoped memory and resumes the same model/tool graph. Exhausted or invalid recovery stops the run; remembered inventory cannot substitute for a new lookup. No duplicate L0 submission or external orchestration was added.

GLiNER/Laya inference, schemas and thresholds are unchanged: GLiNER 80%, Laya 85%, LLM-only 85%. Default is Auto GLiNER.

## Live runs

All three runs succeeded on the first submitted attempt. Every run performed one fresh travel_search_rooms call, returned the same three catalog records with all requested filters, used the same C5 Travel cache version 56 / user head 57, and wrote its raw user prompt once. No recovery was needed in these ordinary reruns.

| Mode | Prompt | Response seconds | Analysis seconds | Local inference seconds | Analysis LLM seconds | Main model seconds | Foreground LLM calls |
|---|---|---:|---:|---:|---:|---:|---:|
| Auto GLiNER | #10441 | 4.162 | 3.175 | 1.484 | 1.682 | 0.000 | 1 |
| Auto Laya | #10443 | 6.236 | 5.461 | 1.116 | 4.335 | 0.000 | 1 |
| LLM only | #10445 | 10.580 | 7.768 | 0.000 | 7.758 | 2.040 | 3 |

LLM counts include analysis, main model and memory-context resolver. Each run used one analysis LLM call. Auto GLiNER and Auto Laya used no main reasoning calls; LLM-only used two main calls. All used zero memory-context resolver LLM calls. Timings end when the assistant response was saved, excluding the later background session digest.

## What the classifiers actually saved

GLiNER retained four routing fields (topic, intent, complexity, dialogue) and six current-turn entity spans. Only action and missing/disputed entities went to the LLM. Its complete analysis stage was 4.594 seconds faster than the LLM-only analysis in this trial, including its 1.484 seconds of local inference. This is an observed single-trial stage difference, not a controlled causal estimate.

Laya retained Travel as a topic candidate but sent all five routing heads for LLM review and used LLM NER for every entity. It did not eliminate a routing-head repair in this trial. Its faster measured analysis does not demonstrate a classifier latency saving: the repair schema/prompt differs, and provider latency varies.

The 2.040 seconds of main-model work omitted by the Auto modes is the shared System 1 execution-path benefit versus explicitly forced System 2, not a standalone GLiNER or Laya classification saving.

## Fallback fields

- **Auto GLiNER:** action, entities
- **Auto Laya:** intents, complexity, dialogue_act, action, topics, entities
- **LLM only:** topics, intents, complexity, dialogue_act, action, entities

Native checkpoint inspection confirms one human prompt, one native ToolMessage containing the original records, one compact turn record and no legacy duplicate journal for each conversation.

Artifacts: `runs.json`, `validation.json`, `checkpoint-proof.json`, `test-summary.json`, `tests.xml`, `unchanged-classifier-configuration.json`, and `hotel-rerun-proof.png`.
