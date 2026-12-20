# Compact combined-call prompt — user01 comparison

The native DeepAgent combined-call prompt now carries one interpretation envelope for pending fields. It no longer repeats the current message, prior conversation, full standalone classifier instructions, current prediction, task metadata or source keys for entity polarity. Locked core classifications, retained labels, candidate hints, necessary vocabularies and locked spans remain available. Current user text and exact tool results remain in native messages; historical entity facts and relevant memory remain in scoped context.

Shared L1/L2/L3 memory, publication versions/watermarks, uncovered events, prior resolved parameters and checkpoints were retained. Native ProviderStrategy output, locked-field merge checks, exact source validation, polarity checks, fallback, topic/entity rerouting and execution controls are unchanged. The answer schema and system prompt now apply inventory deduplication only to fresh canonical tables from the current turn; historical comparisons explicitly include requested prices, facts, rankings and tradeoffs.

No model, reasoning-effort or confidence settings changed. Aster starts in Auto GLiNER. Laya remains classification-only and uses the LLM for NER.

## Final live runs

Fresh two-turn chat per mode, user01. Total time is backend run start to persisted answer. LLM counts include separate analysis/NER/repair, memory-context resolver attempts and main calls, excluding asynchronous after-response work. The three pairs are single observations, not controlled causal latency measurements.

| Mode | Hotel total | LLM calls | Follow-up total | LLM calls | Prompt IDs |
|---|---:|---:|---:|---:|---|
| Auto GLiNER | 4.81s | 1 | 5.73s | 1 | 10397 / 10399 |
| Auto Laya | 10.64s | 4 | 6.68s | 2 | 10401 / 10403 |
| LLM only | 9.23s | 3 | 5.93s | 2 | 10405 / 10407 |

## Follow-up before and after

| Mode | Prior total | Current total | Prior main LLM | Current main LLM | Prior → current calls |
|---|---:|---:|---:|---:|---|
| Auto GLiNER | 8.91s | 5.73s | 7.60s | 4.40s | 1 → 1 |
| Auto Laya | 4.85s | 6.68s | 2.93s | 3.52s | 1 → 2 |
| LLM only | 4.29s | 5.93s | 1.45s | 2.78s | 2 → 2 |

## Measured prompt reduction

| Mode | Previous repair core characters | Compact repair characters | Previous → compact context-analysis characters |
|---|---:|---:|---|
| Auto GLiNER | 9960 | 7613 | 3143 → 1852 |
| Auto Laya | 10188 | 8039 | 2291 → 1787 |

The previous repair core excludes its former extra framing, so the character comparison is conservative. Character counts are not tokenizer counts. The scoped context comparison excludes retained memory and covers only the duplicated turn-analysis projection.

| Mode | Previous main input tokens | Current main input tokens | Previous main output / reasoning tokens | Current main output / reasoning tokens |
|---|---:|---:|---|---|
| Auto GLiNER | 32219 | 31265 | 1217 / 516 | 828 / 90 |
| Auto Laya | 31637 | 30639 | 516 / 45 | 635 / 46 |
| LLM only | 28473 | 28754 | 359 / 27 | 507 / 64 |

Provider output tokens include reasoning. Timing includes API/network/queue and generation; those components are not individually measured. Variations in response length and reasoning can outweigh input-token reductions.

## Stage breakdown

| Mode / turn | Local model | Separate analysis/NER LLM | Main LLM round trips | Tool execution | Other foreground | Total |
|---|---:|---:|---:|---:|---:|---:|
| Auto GLiNER simple | 0.87s | 3.01s | 0.00s | 0.05s | 0.88s | 4.81s |
| Auto GLiNER complex | 0.46s | 0.00s | 4.40s (interpretation + answer) | 0.00s | 0.88s | 5.73s |
| Auto Laya simple | 1.20s | 3.21s | 2.51s | 0.22s | 3.51s | 10.64s |
| Auto Laya complex | 1.06s | 1.28s | 3.52s (interpretation + answer) | 0.00s | 0.81s | 6.68s |
| LLM only simple | 0.00s | 5.28s | 2.98s | 0.04s | 0.93s | 9.23s |
| LLM only complex | 0.00s | 2.35s | 2.78s | 0.00s | 0.81s | 5.93s |

Other foreground time includes memory, checkpoint/state preparation and response persistence. The shared main-call duration is counted once. Pre-main analysis excludes NER/repair performed inside the main call.

## Actual classifier contribution

| Mode | Hotel overall saved vs LLM-only | Follow-up overall saved vs LLM-only | Separate follow-up analysis calls |
|---|---:|---:|---:|
| Auto GLiNER | +4.41s | +0.20s | 0 |
| Auto Laya | -1.42s | -0.75s | 1 |

Positive means faster. These overall deltas include all model/provider work and are not isolated classifier savings. The prompt reduction is a harness improvement, not GLiNER/Laya inference becoming faster.

For the hotel request, every mode used one separate analysis call. GLiNER took native System 1 execution/rendering; LLM-only forces System 2. Laya escalated to System 2 because its repair returned zero confidence for the empty additional-topic decision, despite retaining Travel at 99.58%. This also required one memory-context resolver call. These preserved uncertainty checks account for its four total calls. Main calls avoided by System 1 are an execution-policy benefit rather than pure classifier savings.

For the closed follow-up, confident local reasoning classification makes sharing remaining repair with the required native main call possible. Compare the recorded separate analysis counts with LLM-only; any additional entity-source repair remains explicitly counted. Shared NER adds work to the main call, so removing a sequential call does not imply that its whole latency was saved.

## Fields and entity provenance

### Auto GLiNER simple — #10397
- LLM-resolved fields: topics, intents, complexity, dialogue_act, action, entities.
- Separate analysis/repair calls: [{"fields": ["topics", "intents", "complexity", "dialogue_act", "action", "entities"], "status": "success", "duration_ms": 3006.83}].
- Entity provenance: {"gliner": 5, "llm": 3}. Current spans: 8; historical facts reused: 0.
- Entities: [["city", "New York"], ["check_in", "2026-12-21"], ["check_out", "2026-12-30"], ["rooms", "1"], ["amenity", "swimming pool"], ["quantity", "3"], ["adults", "2 people"], ["star_rating", "five-star"]].

### Auto GLiNER complex — #10399
- LLM-resolved fields: topics, intents, complexity, dialogue_act, entities, entity_conditions.
- Separate analysis/repair calls: [].
- Entity provenance: {"gliner": 4, "llm": 1}. Current spans: 5; historical facts reused: 8.
- Entities: [["occasion", "romantic stay"], ["other_parameter", "availability"], ["other_parameter", "tradeoffs"], ["amenity", "pool amenities"], ["quantity", "three"]].

### Auto Laya simple — #10401
- LLM-resolved fields: intents, complexity, dialogue_act, action, topics, entities.
- Separate analysis/repair calls: [{"fields": ["intents", "complexity", "dialogue_act", "action", "topics", "entities"], "status": "success", "duration_ms": 3207.67}].
- Entity provenance: {"llm": 8}. Current spans: 8; historical facts reused: 0.
- Entities: [["city", "New York"], ["quantity", "3"], ["check_in", "2026-12-21"], ["check_out", "2026-12-30"], ["adults", "2 people"], ["rooms", "1 room"], ["star_rating", "five-star"], ["amenity", "swimming pool"]].

### Auto Laya complex — #10403
- LLM-resolved fields: topics, complexity, intents, entities, dialogue_act.
- Separate analysis/repair calls: [{"status": "success", "fields": ["entities"], "reason": "invalid_entity_sources_only", "duration_ms": 1283.72}].
- Entity provenance: {"llm": 1}. Current spans: 1; historical facts reused: 8.
- Entities: [["quantity", "three"]].

### LLM only simple — #10405
- LLM-resolved fields: topics, intents, complexity, dialogue_act, action, entities.
- Separate analysis/repair calls: [{"fields": ["topics", "intents", "complexity", "dialogue_act", "action", "entities"], "status": "success", "duration_ms": 5279.37}].
- Entity provenance: {"llm": 8}. Current spans: 8; historical facts reused: 0.
- Entities: [["city", "New York"], ["quantity", "3"], ["check_in", "2026-12-21"], ["check_out", "2026-12-30"], ["adults", "2 people"], ["rooms", "1 room"], ["star_rating", "five-star"], ["amenity", "swimming pool"]].

### LLM only complex — #10407
- LLM-resolved fields: topics, intents, complexity, dialogue_act, action, entities.
- Separate analysis/repair calls: [{"fields": ["topics", "intents", "complexity", "dialogue_act", "action", "entities"], "status": "success", "duration_ms": 2348.34}].
- Entity provenance: {}. Current spans: 0; historical facts reused: 8.
- Entities: [].

## Verification and limits

- Final relevant regression suite: 310 passed (51 warnings); git whitespace checks passed.

- See validation.json and checkpoint-proof.json for current functional checks. Each pair must preserve the same eight requested filters, three inventory IDs, one native lookup, reuse without rechecks, source-valid current entities, owned checkpoint facts, Redis memory and one L0 write per prompt.
- Initial #10393/#10395 is retained in initial-reference-ner.json: generic three hotels was mislabeled as a named hotel, causing context refresh and a second main call. The compact prompt restored its explicit generic-reference rule before the final comparison pairs. The initial 16.90s outcome is not hidden or counted as a successful speedup.
- The final Laya follow-up required an extra entity-only source repair (1.28s); classifications and valid fields were retained. Its two total calls do not demonstrate a net call saving versus LLM-only on this sample.
- Comparison prose still makes unsupported claims that St. Regis has fewer amenities than Aman/Park Hyatt. The recorded lists do not establish that distinction. This is a synthesis limitation retained in the responses, not evidence of missing source records; no additional validation LLM was added.
- Complete entity recall and ranking quality are not established by source-validity checks alone; empty or differing entity lists and full response text are preserved in runs.json. No extra semantic-validation LLM was added.
- Baseline: user01-laya-routing-20261220. This report preserves actual output/token differences rather than assuming repeated calls have identical provider timing.

Hotel request: Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

Follow-up: Using only the three hotels you just listed, compare their total stay prices, pool amenities and locations. Rank them and recommend one for a romantic stay, explaining the tradeoffs and any missing evidence. Do not search again or recheck availability.

Evidence: [runs](runs.json), [functional checks](validation.json), [native checkpoints](checkpoint-proof.json).

Dashboard proof: [preserved memory and combined-call timing](compact-dashboard.png).
