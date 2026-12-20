# GLiNER native action and parameter extraction — user01

Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

Only GLiNER inference schemas/adapter changed. The same pinned fastino/gliner2.5-base-v1 weights are used. GLiNER remains at 80%; Laya, LLM-only, shared field repair, tool contracts and execution guards are unchanged. No commit or push was performed.

## Live comparison

Three fresh conversations, sequentially, with one submitted attempt per mode. All completed without recovery.

| Mode | Prompt | Response (s) | Analysis (s) | Local (s) | Analysis LLM (s) | Main model (s) | Foreground LLM calls |
|---|---|---:|---:|---:|---:|---:|---:|
| Auto GLiNER | #10453 | 2.203 | 1.226 | 1.218 | 0.000 | 0.000 | 0 |
| Auto Laya | #10455 | 7.454 | 6.791 | 1.089 | 5.693 | 0.000 | 1 |
| LLM only | #10457 | 11.057 | 8.480 | 0.000 | 8.471 | 1.905 | 3 |

Response time ends when the assistant answer is saved, excluding later session summaries/evaluations and browser delivery/paint. Foreground calls include analysis, main model and context resolution. All modes used the C5 Travel cache (payload V56, user head V57), one conversation checkpoint and one fresh travel_search_rooms call with identical parameters. They returned and cited the same three local demonstration records; prices and availability remain simulated. Each raw user prompt was written once to L0.

## GLiNER fields previously sent to the LLM

| Field | Local prediction | Model score |
|---|---|---:|
| Action | travel_search_rooms (native label: dated hotel search) | 94.43% |
| quantity | 3 | 98.77% |
| star_rating | five-star | 89.13% |

All eight current-turn entity spans came from GLiNER. No LLM classification, NER, main reasoning or response-generation call was needed for this prompt. Scores are native model scores, not calibrated correctness probabilities.

## What changed

GLiNER uses its native structured extraction API for Travel result count, star rating, traveler count and room count. The field names/descriptions separate these semantic roles without reading numbers, cities or dates in Python. Native list fields and disjoint NER candidates retain contradictory counts for the existing uncertainty checks. Model-facing action names distinguish dated hotel searches and undated discovery while mapping to unchanged registered tool IDs; no actions are removed. Non-Travel action schemas retain their previous definitions. The adapter deduplicates a generic date only when its exact span has one confident specific date role. Unmatched and ambiguous dates still require review. No regex, prompt lookup, hardcoded count/rating, weight change or confidence promotion selects these values.

The upstream schema interface supports these operations: [GLiNER2 classification](https://github.com/fastino-ai/GLiNER2/blob/main/tutorial/1-classification.md), [GLiNER2 structured fields](https://github.com/fastino-ai/GLiNER2/blob/main/gliner2/inference/schema.py).

## Actual savings

Compared with the preceding GLiNER run #10447, response time decreased from 4.015s to 2.203s (1.812s observed reduction). Analysis decreased from 3.038s to 1.226s. The definite improvement is elimination of its one uncertain-field LLM call, previously measured at 1.596s. Local inference now includes the native parameter pass and took 1.218s.

Against this LLM-only trial, GLiNER was 8.854s faster overall and 7.254s faster in analysis. It removed the analysis LLM call; System 1 additionally avoided the two main-model calls measured at 1.905s. Those two avoided calls are a shared System 1 benefit, not classifier-only savings.

Laya was 3.603s faster overall, but still sent every routing head for LLM review and used LLM NER. It did not eliminate a classifier/NER call in this trial; no standalone classifier saving is established. Its measured analysis difference (1.689s) includes different repair prompts/provider timings and its 1.089s local pass.

Single samples do not establish causal latency estimates: provider timing, token counts and differing schemas contribute. The reliable call-count change is GLiNER analysis 1 → 0 and total foreground calls 1 → 0; Laya remains 1 and explicit System 2 remains 3.

## Fallback fields

- **Auto GLiNER**: none
- **Auto Laya**: intents, complexity, dialogue_act, action, topics, entities
- **LLM only**: topics, intents, complexity, dialogue_act, action, entities

## Verification and scope

All 128 focused regression tests passed (0 failures, 0 errors). Results are in regressions.xml. Tests retain the 80% boundary, low-score fallback, exact source spans, conflicting counts, unmatched dates, ambiguous date roles, Laya LLM NER and LLM-only model isolation. mode-isolation.json proves _extract is the only changed TurnAnalyzer method; the Laya implementation, config, shared prompts/repair/merge, policy, tool contract and native harness files are unchanged.

The local model probes are broader than the target prompt and are retained for transparency. Many alternate wordings still need uncertain-field review; this change does not promise zero LLM calls for every travel request. They also exposed an existing model-level error for “Recommend hotels in Paris with a spa”: both the committed baseline and revised model select hotel amenities instead of discovery with high confidence (action-regressions.json). That separate pre-existing issue was not represented as fixed by this change, and no live rerun of that unrelated prompt was performed.

Artifacts: runs.json, validation.json, mode-isolation.json, regressions.xml, held-out-prompts.json, adapter-probe.json, and screenshots. UI routing restored to Auto GLiNER.
