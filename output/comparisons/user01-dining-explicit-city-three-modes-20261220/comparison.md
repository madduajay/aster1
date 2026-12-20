# Explicit-city dining comparison — user01

Show me 4 vegetarian-friendly Italian restaurants in the city of Scottsdale, Arizona, with outdoor seating and a quiet atmosphere.

The prompt was submitted once in each of three fresh conversations. No code, classifier configuration, weights or thresholds changed. No regression tests or separate evaluation jobs were launched. Default UI routing was restored to Auto GLiNER.

## Timings and calls

| Mode | Prompt | Response (s) | Analysis (s) | Local (s) | Analysis LLM (s) | Main model (s) | Foreground LLM calls | Result |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Auto GLiNER | #10465 | 3.317 | 2.559 | 1.240 | 1.311 | 0.000 | 1 | Asked for city (tool needs_input) |
| Auto Laya | #10467 | 6.272 | 5.494 | 1.020 | 4.465 | 0.000 | 1 | No catalog matches |
| LLM only | #10469 | 9.724 | 4.108 | 0.000 | 4.098 | 2.602 | 4 | No catalog matches |

Response time is backend run creation to the saved assistant response; later summaries/evaluations and browser painting/delivery are excluded. Each mode made one analysis LLM call. Auto modes made no main-model calls; LLM-only made two. The Auto modes used zero memory-context resolver LLM calls; LLM-only used one additional context-resolution call (2.207s). Thus LLM-only used four foreground LLM calls: one analysis, one context resolution and two main-model calls. Each made one dining_search_venues call and wrote its raw prompt once to L0. Runs completed without runtime errors, but none supplied restaurant recommendations.

## Extracted entities and provenance

### Auto GLiNER

| Entity type | Verbatim span | Backend | Score |
|---|---|---|---:|
| city | Scottsdale | gliner | 99.83% |
| country | Arizona | gliner | 99.84% |
| cuisine | Italian | gliner | 93.62% |
| vibe | quiet atmosphere | gliner | 99.17% |
| seating | outdoor seating | gliner | 97.65% |
| quantity | 4 | llm | 99.00% |
| dietary_requirement | vegetarian-friendly | llm | 66.00% |

### Auto Laya

| Entity type | Verbatim span | Backend | Score |
|---|---|---|---:|
| quantity | 4 | llm | 99.00% |
| dietary_requirement | vegetarian-friendly | llm | 98.00% |
| cuisine | Italian | llm | 99.00% |
| city | Scottsdale, Arizona | llm | 99.00% |
| seating | outdoor seating | llm | 98.00% |
| vibe | quiet atmosphere | llm | 98.00% |

### LLM only

| Entity type | Verbatim span | Backend | Score |
|---|---|---|---:|
| city | Scottsdale | llm | 99.00% |
| quantity | 4 | llm | 99.00% |
| other_entity (state) | Arizona | llm | 94.00% |
| cuisine | Italian | llm | 99.00% |
| dietary_requirement | vegetarian-friendly | llm | 98.00% |
| vibe | quiet atmosphere | llm | 98.00% |
| seating | outdoor seating | llm | 99.00% |

## Fallback fields

- **Auto GLiNER**: action, entities
- **Auto Laya**: intents, dialogue_act, action, topics, entities
- **LLM only**: topics, intents, complexity, dialogue_act, action, entities

GLiNER retained the Dining topic, recommend intent, low complexity and standalone dialogue classifications, plus its confident NER spans. Its action and entity repair needed one LLM call, supplying the missing count and uncertain dietary field. Laya kept its local complexity prediction; topic/intent completeness, dialogue/action and all entity extraction needed LLM review. LLM-only used the LLM for all six analysis fields. Native model scores and LLM self-reported scores are uncalibrated and should not be interpreted as correctness guarantees.

## Failures observed

1. **GLiNER city is now correct; state type is wrong.** It extracted city=Scottsdale but country=Arizona with high confidence. Those locked fields were retained during uncertain-field repair. The actual tool received location=Scottsdale, country=Arizona, returned needs_input with “Choose a supported city or clarify the destination,” and the final response asked for a city. Making the wording explicit corrected the earlier neighborhood error but did not fix state/country disambiguation.

2. **Laya resolved the city, but filter values remained unnormalized.** LLM NER returned the combined city span Scottsdale, Arizona; the tool received canonical location=Scottsdale, dietary_requirements=[vegetarian], seating=outdoor seating and vibes=[quiet atmosphere]. The catalog stores outdoor and quiet and performs literal normalized substring matching, so these longer filter phrases reject records. The zero-result response does not establish absence of matching restaurants.

3. **LLM-only normalized two filters but left the dietary value inconsistent.** Its city entity was Scottsdale and Arizona was other_entity with name=state. Its tool call used location=Scottsdale, Arizona, seating=outdoor and vibes=[quiet], but dietary_requirements=[vegetarian-friendly]. The catalog uses vegetarian; the longer dietary value still rejects records. It returned zero records.

These findings are captured without reruns, prompt substitutions, silent filter relaxation or fixes. The source-grounded normalization boundary, state/country entity validation and repair locks require attention before calling this a successful recommendation benchmark. All catalog data is local demonstration data.

## Savings interpretation

The Auto modes avoided the two main-model calls and the additional context-resolution call present in LLM-only, but GLiNER produced a clarification and the other modes produced no recommendations. Their shorter response times cannot be presented as savings on a successfully equivalent answer. Both Auto modes still needed one analysis LLM call; neither eliminated analysis/NER inference in this trial. Provider timings and differing repair prompts also prevent attributing the raw stage differences entirely to either local classifier.

Artifacts: runs.json, validation.json, code-unchanged.json, start.json and mode screenshots.
