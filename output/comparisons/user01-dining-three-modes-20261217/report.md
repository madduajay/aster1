# User01 dining comparison

> Show me 3 vegetarian-friendly Indian restaurants in Phoenix for dinner.

| Mode / prompt | Answer | Classification | Foreground LLM calls | Overall difference vs LLM only |
|---|---:|---:|---:|---:|
| Auto GLiNER / #10251 | 11.041 s | 2.027 s | 5 | 8.198 s |
| Auto Laya / #10253 | 13.820 s | 4.383 s | 5 | 5.419 s |
| LLM only / #10255 | 19.239 s | 2.771 s | 7 | 0.000 s |

## What the classifiers saved

GLiNER's classification stage was 0.744 s faster than the full LLM classification. Laya's was 1.612 s slower. Each mode still made one classification LLM call; no classification LLM call was eliminated in this example.

Both Auto modes reused accepted analysis for context resolution and research routing. LLM-only performed those two decisions again with separate LLM invocations. This reuse policy, which could also be applied to an LLM-generated classification, avoids two calls; it is not a speedup unique to either local model. Context resolution took 0.014–0.015 s in Auto versus 2.784 s in LLM-only. The separate routing call has no isolated timer, so its latency cannot be cleanly attributed. Remaining differences include downstream generation time and normal single-run variability.

## Foreground logical LLM invocations

| Operation | GLiNER | Laya | LLM only |
|---|---:|---:|---:|
| turn classification | 1 | 1 | 1 |
| context resolution | 0 | 0 | 1 |
| research routing | 0 | 0 | 1 |
| main model tool selection and answer | 2 | 2 | 2 |
| delegation task brief | 1 | 1 | 1 |
| response composition | 1 | 1 | 1 |
| dining specialist planning | 0 | 0 | 0 |

## Extracted entities and fallback

- Auto GLiNER: dietary_requirement=vegetarian, cuisine=Indian, city=Phoenix, meal=dinner.
  LLM fields: topics, dialogue_act, entities (uncertain-field repair).
- Auto Laya: dietary_requirement=vegetarian, cuisine=Indian, city=Phoenix, meal=dinner.
  LLM fields: complexity, dialogue_act, topics, intents, entities (uncertain-field repair).
- LLM only: quantity=3, dietary_requirement=vegetarian-friendly, cuisine=Indian, city=Phoenix, meal=dinner.
  LLM fields: topics, intents, complexity, dialogue_act, entities (full analysis, not fallback).

GLiNER retained recommendation intent and complexity, and supplied the Phoenix city span. Cuisine, meal and vegetarian spans in the Auto results were supplied by the shared grounded parser. Laya retained Dining/recommend labels but requested LLM repair across all core classification heads and entities. Only LLM-only emitted an explicit quantity=3 entity.

## Problems exposed

All three requests unnecessarily escalated to System 2 because the shared capability parser marked `3` and the `-friendly` suffix as unresolved. All invoked Dining once. Dining made one local MCP lookup and zero planning LLM calls. Nevertheless, the prompt incurred main tool selection/answer, delegation-brief and response-composition calls.

All returned ten venues rather than three. The MCP payload used `limit: 10` and did not include an explicit vegetarian dietary filter. Only five of the ten returned catalog rows were tagged vegetarian, so extraction did not translate into faithful execution. The same restaurant records were returned in all three modes.

All runs used separate fresh conversations with user01 and hit the same V46 memory head. These are local demonstration records. Counts exclude embeddings, background summary/evaluation/dreaming and transport retries. One run per mode provides observed differences, not a statistical latency guarantee. No application code was changed for this comparison.
