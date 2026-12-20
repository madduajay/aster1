# New York hotels: three-mode comparison

Exact user01 prompt: `show me hotels in new york 5 star for 2 people with swimming pool, check in dec 21st and checkout dec 30th`. Each mode ran once in a separate fresh chat. This is a live execution comparison, not a frozen-input benchmark or an evaluation batch. The selected runs are #10166 (Laya), #10170 (GLiNER), and #10172 (LLM only). After the completed Laya run, a separate failed GLiNER attempt exposed a parallel-tool cancellation bug; the per-query research guard was added and that failed attempt was replaced by #10170. Laya used a single research tool invocation and did not exercise that concurrency path. This is not a strictly identical-build or frozen-memory causal benchmark.

The requested fixes are active for all users: a stable up-to-five hotel limit; no filler pass for a valid shortlist; one bounded recovery for an empty citation/source result; local repair/omission of unsupported plan fields and redundant date windows; parallel research deduplication; and property-bound pool source verification. All three selected runs saved their plan once without a revision error. Pool-verified hotel counts were 2, 1 and 3 respectively.

GLiNER classification alone was 1.086 seconds faster than LLM only in this sample. Classification plus context resolution was 3.013 seconds faster, with one context-router LLM call avoided. Laya classification alone was 2.766 seconds slower, and classification plus context resolution was 4.053 seconds slower, with no routing call avoided. Neither local mode had a faster whole-answer result than LLM only. Task-brief reuse and direct JSON research applied in all three modes and are not local-classifier savings.

Web research took 32.293 seconds across two calls for Laya, 13.923 seconds in one call for GLiNER, and 20.415 seconds in one call for LLM only. Laya's extra call was source/citation recovery after an empty verified result, not an attempt to fill the five-option limit. Captured output lengths differed (8521, 2502 and 5391 characters). Live memory also changed from head V39 to V40 between Laya and GLiNER; GLiNER and LLM only had the same scoped memory fingerprint. These differences and provider latency prevent treating overall timing differences as causal classifier savings.

Availability and prices still come from Aster's local Company inventory service, not a live booking provider. The new pool verifier reads cited public source text. The existing rating check requires the sourced record to match the requested stars; it does not independently certify a hotel rating against a registry.

Validation: 180 focused tests passed before the parallel guard; the final 102-test focused suite, including the two new parallel-call cases, also passed. No manual evaluation batch was launched. Prior intermediate and failed execution captures are retained beside the final comparison files.

## Response times

| Metric | Auto Laya | Auto GLiNER | LLM only |
|---|---:|---:|---:|
| Answer ready | 65.953 s | 50.157 s | 47.055 s |
| Run trace including post-answer summary | 67.963 s | 53.906 s | 48.902 s |
| Local inference | 0.985 s | 0.466 s | 0.000 s |
| Classification LLM | 7.598 s | 4.266 s | 5.817 s |
| Classification plus context resolution | 11.809 s | 4.743 s | 7.756 s |
| Travel subtotal | 40.209 s | 22.363 s | 25.598 s |

Answer-ready time is run creation to the saved final answer, not browser first-token latency. The full trace includes post-answer session summarization.

## Observed savings versus LLM only

Positive means faster; negative means slower.

| Stage difference | Auto Laya | Auto GLiNER |
|---|---:|---:|
| Classification alone | -2.766 s | +1.086 s |
| Classification plus context resolution | -4.053 s | +3.013 s |
| Whole answer | -18.898 s | -3.102 s |

Auto Laya: context-router LLM calls avoided = 0; research-router LLM calls avoided = 0.

Auto GLiNER: context-router LLM calls avoided = 1; research-router LLM calls avoided = 0.

These call counts are recorded from actual routing paths; the Travel workflow retains semantic routing when required. Local models still pay their inference cost and may still need an LLM repair call. Classification alone and classification plus context resolution isolate the measured stages affected by local analysis. Research routing and preference interpretation remain LLM calls in all modes; their timing differences are not counted as local-classifier savings. Even the isolated stage differences include normal provider latency variation, so they are observations rather than a causal average. Overall research, inventory fan-out, plan-update and answer-generation differences cannot all be attributed to the local model. One sample per mode does not establish a causal average or token/dollar savings.

## Workload and plan-update checks

Every mode uses the same up-to-five hotel limit. A shorter valid list does not trigger filler research. Explicit user counts still permit bounded additional batches. An empty pool shortlist caused by source verification can use one targeted recovery with different sources, within the existing time budget. Plan update outcomes are audited from tool results and draft events.

## Fields, constraints and specialist behavior

### Auto Laya

Prompt #10166.

Retained local values: `{"topics": {"value": ["Travel"], "scores": {"Travel": 0.9974}}, "intents": {"value": ["recommend"], "scores": {"recommend": 0.968}}, "subagents": {"value": ["travel"], "scores": {"travel": 0.9242}, "confidence": 0.9242}}`.

LLM repair fields: `["intents", "complexity", "memory_required", "memory_scopes", "dialogue_act", "topics", "entities"]`. For retained topic/intent labels, repair can add uncertain labels but cannot replace retained values.

Entities and source backends: `[{"type": "city", "source_message": 10166, "start": 18, "end": 26, "backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported", "condition_backend": "llm"}, {"type": "star_rating", "source_message": 10166, "start": 27, "end": 33, "backend": "llm", "confidence": 0.98, "score_type": "llm_self_reported", "condition_backend": "llm"}, {"type": "party_size", "source_message": 10166, "start": 38, "end": 46, "backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported", "condition_backend": "llm"}, {"type": "amenity", "source_message": 10166, "start": 52, "end": 65, "backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported", "condition_backend": "llm"}, {"type": "check_in", "source_message": 10166, "start": 76, "end": 84, "backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported", "condition_backend": "llm"}, {"type": "check_out", "source_message": 10166, "start": 98, "end": 106, "backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported", "condition_backend": "llm"}]`.

Final classification: `{"topics": ["Travel"], "intents": ["recommend", "check_availability"], "complexity": "low", "memory_required": false, "memory_scopes": [], "subagents": ["travel"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.9, "intents": 0.93, "memory_scopes": 0.94, "subagents": 0.9242, "complexity": 0.98, "memory_required": 0.96, "dialogue_act": 0.97}, "entities": [{"type": "city", "text": "new york", "source_message": 10166, "start": 18, "end": 26, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "star_rating", "text": "5 star", "source_message": 10166, "start": 27, "end": 33, "confidence": 0.98, "condition": "stated", "name": null}, {"type": "party_size", "text": "2 people", "source_message": 10166, "start": 38, "end": 46, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "amenity", "text": "swimming pool", "source_message": 10166, "start": 52, "end": 65, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "check_in", "text": "dec 21st", "source_message": 10166, "start": 76, "end": 84, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "check_out", "text": "dec 30th", "source_message": 10166, "start": 98, "end": 106, "confidence": 0.99, "condition": "stated", "name": null}]}`.

Routing: `{"context_resolver": {"backend": "llm", "reason": null}, "research_router": {"backend": "llm", "reason": "Full conversation and memory interpretation"}}`.

Travel queries: `[{"domain": "hotels", "criteria": {"destination": "New York", "check_in": "2026-12-21", "check_out": "2026-12-30", "guests": 2, "stars": 5, "rooms": 1}, "query_id": "", "research": false, "research_only": false, "research_goal": ""}]`.

Required constraints preserved: `{"destination": true, "five_stars": true, "two_guests": true, "check_in": true, "check_out": true, "pool_in_task_brief": true}`.

Room-count provenance: `[{"query_index": 0, "field": "rooms", "source_kind": "saved_preference", "memory_key": "preference.travel.rooms", "source_message": null, "source_message_ids": []}]`.

Research calls: 2; validated candidate names: `["Mandarin Oriental, New York", "Equinox Hotel New York"]`.

Main tools: `["update_travel_plan"]`.

Count policy: `{"hotels": {"count": 5, "explicit": false}}`. Plan saves: 1; plan errors: `[]`; omitted fields: `[]`.

Accepted hotels: 2. Pool source confirmations: `[{"verified": true, "url": "https://www.mandarinoriental.com/en/new-york/manhattan/wellness/fitness", "excerpt": "75-foot lap pool"}, {"verified": true, "url": "https://equinox-hotels.com/nyc/wellness/pools/", "excerpt": "indoor saltwater lap pool"}]`.
### Auto GLiNER

Prompt #10170.

Retained local values: `{"intents": {"value": ["recommend"], "scores": {"recommend": 0.957705020904541}}, "memory_required": {"value": true, "scores": {}, "confidence": 0.8707613348960876}, "subagents": {"value": ["travel"], "scores": {"travel": 0.9207157492637634}, "confidence": 0.9207157492637634}, "dialogue_act": {"value": "standalone_request", "scores": {}, "confidence": 0.8935682773590088}}`.

LLM repair fields: `["topics", "intents", "complexity", "memory_scopes", "entities"]`. For retained topic/intent labels, repair can add uncertain labels but cannot replace retained values.

Entities and source backends: `[{"type": "city", "source_message": 10170, "start": 18, "end": 26, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.9969845414161682, "condition_backend": "gliner"}, {"type": "check_in", "source_message": 10170, "start": 76, "end": 84, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.998976469039917, "condition_backend": "gliner"}, {"type": "check_out", "source_message": 10170, "start": 98, "end": 106, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.9964519739151001, "condition_backend": "gliner"}, {"type": "star_rating", "source_message": 10170, "start": 27, "end": 33, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.9704290628433228, "condition_backend": "gliner"}, {"type": "amenity", "source_message": 10170, "start": 52, "end": 65, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.9916118383407593, "condition_backend": "gliner"}]`.

Final classification: `{"topics": ["Travel"], "intents": ["recommend"], "complexity": "low", "memory_required": true, "memory_scopes": ["user_context"], "subagents": ["travel"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.98, "intents": 0.957705020904541, "complexity": 0.96, "memory_required": 0.8707613348960876, "memory_scopes": 0.88, "subagents": 0.9207157492637634, "dialogue_act": 0.8935682773590088}, "entities": [{"type": "city", "text": "new york", "source_message": 10170, "start": 18, "end": 26, "confidence": 0.9969845414161682, "condition": "stated", "name": null}, {"type": "check_in", "text": "dec 21st", "source_message": 10170, "start": 76, "end": 84, "confidence": 0.998976469039917, "condition": "stated", "name": null}, {"type": "check_out", "text": "dec 30th", "source_message": 10170, "start": 98, "end": 106, "confidence": 0.9964519739151001, "condition": "stated", "name": null}, {"type": "star_rating", "text": "5 star", "source_message": 10170, "start": 27, "end": 33, "confidence": 0.9704290628433228, "condition": "stated", "name": null}, {"type": "amenity", "text": "swimming pool", "source_message": 10170, "start": 52, "end": 65, "confidence": 0.9916118383407593, "condition": "stated", "name": null}]}`.

Routing: `{"context_resolver": {"backend": "hybrid", "reason": null}, "research_router": {"backend": "llm", "reason": "Full conversation and memory interpretation"}}`.

Travel queries: `[{"domain": "hotels", "criteria": {"destination": "New York City", "check_in": "2026-12-21", "check_out": "2026-12-30", "guests": 2, "stars": 5, "rooms": 1}, "query_id": "", "research": false, "research_only": false, "research_goal": ""}]`.

Required constraints preserved: `{"destination": true, "five_stars": true, "two_guests": true, "check_in": true, "check_out": true, "pool_in_task_brief": true}`.

Room-count provenance: `[{"query_index": 0, "field": "rooms", "source_kind": "saved_preference", "memory_key": "preference.travel.rooms", "source_message": null, "source_message_ids": []}]`.

Research calls: 1; validated candidate names: `["Mandarin Oriental, New York"]`.

Main tools: `["delegate_travel", "update_travel_plan"]`.

Count policy: `{"hotels": {"count": 5, "explicit": false}}`. Plan saves: 1; plan errors: `[]`; omitted fields: `[{"fields": [{"field": "destination", "reason": "Value is not stated in user evidence"}]}]`.

Accepted hotels: 1. Pool source confirmations: `[{"verified": true, "url": "https://www.mandarinoriental.com/tr/new-york/manhattan/about", "excerpt": "\"Exclusive wellness amenities for hotel guests, including a 75-foot heated indoor lap pool\""}]`.
### LLM only

Prompt #10172.

Retained local values: `{}`.

LLM repair fields: `["topics", "intents", "complexity", "memory_required", "memory_scopes", "subagents", "dialogue_act", "entities"]`. For retained topic/intent labels, repair can add uncertain labels but cannot replace retained values.

Entities and source backends: `[{"type": "city", "source_message": 10172, "start": 18, "end": 26, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}, {"type": "star_rating", "source_message": 10172, "start": 27, "end": 33, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}, {"type": "party_size", "source_message": 10172, "start": 38, "end": 46, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}, {"type": "amenity", "source_message": 10172, "start": 52, "end": 65, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}, {"type": "check_in", "source_message": 10172, "start": 76, "end": 84, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}, {"type": "check_out", "source_message": 10172, "start": 98, "end": 106, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}]`.

Final classification: `{"topics": ["Travel"], "intents": ["recommend", "check_availability"], "complexity": "medium", "memory_required": false, "memory_scopes": [], "subagents": ["travel"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.99, "intents": 0.9, "complexity": 0.87, "memory_required": 0.92, "memory_scopes": 0.95, "subagents": 0.98, "dialogue_act": 0.94}, "entities": [{"type": "city", "text": "new york", "source_message": 10172, "start": 18, "end": 26, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "star_rating", "text": "5 star", "source_message": 10172, "start": 27, "end": 33, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "party_size", "text": "2 people", "source_message": 10172, "start": 38, "end": 46, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "amenity", "text": "swimming pool", "source_message": 10172, "start": 52, "end": 65, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "check_in", "text": "dec 21st", "source_message": 10172, "start": 76, "end": 84, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "check_out", "text": "dec 30th", "source_message": 10172, "start": 98, "end": 106, "confidence": 0.99, "condition": "stated", "name": null}]}`.

Routing: `{"context_resolver": {"backend": "llm", "reason": null}, "research_router": {"backend": "llm", "reason": "Full conversation and memory interpretation"}}`.

Travel queries: `[{"domain": "hotels", "criteria": {"destination": "New York", "check_in": "2026-12-21", "check_out": "2026-12-30", "guests": 2, "stars": 5, "rooms": 1}, "query_id": "", "research": false, "research_only": false, "research_goal": ""}]`.

Required constraints preserved: `{"destination": true, "five_stars": true, "two_guests": true, "check_in": true, "check_out": true, "pool_in_task_brief": true}`.

Room-count provenance: `[{"query_index": 0, "field": "rooms", "source_kind": "saved_preference", "memory_key": "preference.travel.rooms", "source_message": null, "source_message_ids": []}]`.

Research calls: 1; validated candidate names: `["Mandarin Oriental, New York", "Four Seasons Hotel New York Downtown", "Trump International Hotel & Tower New York"]`.

Main tools: `["delegate_travel", "update_travel_plan"]`.

Count policy: `{"hotels": {"count": 5, "explicit": false}}`. Plan saves: 1; plan errors: `[]`; omitted fields: `[]`.

Accepted hotels: 3. Pool source confirmations: `[{"verified": true, "url": "https://www.mandarinoriental.com/en/new-york/manhattan/about", "excerpt": "a 75-foot heated indoor lap pool"}, {"verified": true, "url": "https://www.forbestravelguide.com/hotels/new-york-city-new-york/four-seasons-hotel-new-york-downtown", "excerpt": "a 75-foot long heated pool"}, {"verified": true, "url": "https://registration.forbestravelguide.com/hotels/new-york-city-new-york/trump-international-hotel-tower-new-york", "excerpt": "a 55-foot indoor heated saltwater pool"}]`.

Dates resolved to December 21–30, 2026. The swimming-pool request is carried in the scoped Travel prompt/task requirements; it is not represented as a native Company inventory filter. Each accepted pool candidate also requires a verified excerpt on a cited readable source bound to that property; source-read errors and mismatches are recorded as rejections. Complete validated briefs skipped repeated specialist extraction. Research returned JSON directly and kept citation, identity and star-rating checks. Post-research extraction calls were zero.

## Constraint evidence requiring attention


Auto Laya: `[]`.

Auto GLiNER: `[]`.

LLM only: `[]`.

Availability/price values are the application’s Company-tool results. No booking was requested or executed. The comparison does not independently certify real-world hotel inventory, amenities or prices.

Capture completeness flags by mode: {"laya": true, "auto": false, "llm": false}. Phase boundaries and independently captured Travel steps used for timing are present.

## Full stage breakdown

An empty validated result is a faster failure, not a quality-equivalent performance gain. No claim is made that every mode produced the same hotel options. Rows sum to answer-ready time. Nested Company requests may overlap; the inventory-tool row uses the enclosing tool interval, rather than adding parallel RPC times. The final row includes subsequent main-harness plan updates.

| Stage | Auto Laya | Auto GLiNER | LLM only |
|---|---:|---:|---:|
| Prompt classification and repair | 8.583 | 4.731 | 5.817 |
| Context resolver | 3.226 | 0.012 | 1.939 |
| Session/memory preparation residual | 0.941 | 0.213 | 0.205 |
| Main routing, task brief and dispatch | 6.182 | 9.641 | 8.751 |
| Travel brief reuse | 0.000 | 0.000 | 0.000 |
| Travel planning | 4.613 | 4.866 | 4.002 |
| Travel JSON web research | 32.293 | 13.923 | 20.415 |
| Travel pool source validation | 2.914 | 1.417 | 1.074 |
| Travel inventory tool | 0.044 | 0.032 | 0.057 |
| Travel validation and other overhead | 0.344 | 2.125 | 0.050 |
| Result return, main plan updates and final response | 6.812 | 13.196 | 4.744 |

## Memory

| Mode | Cache hit | User head | Note IDs |
|---|---|---:|---|
| Auto Laya | True | 39 | `[]` |
| Auto GLiNER | True | 40 | `["fact:123", "fact:111", "fact:124", "fact:112", "fact:113", "fact:114", "fact:121", "note:355cfe4e58518e184b36f737afab514ce088f62409e9d015be87158331735ac6"]` |
| LLM only | True | 40 | `["fact:123", "fact:111", "fact:124", "fact:112", "fact:113", "fact:114", "fact:121", "note:355cfe4e58518e184b36f737afab514ce088f62409e9d015be87158331735ac6"]` |

Memory heads and payload fingerprints are recorded by mode. Live memory may change between executions; no frozen-memory comparison is claimed. Payload fingerprints and the last snapshot-read diagnostics are preserved in verification.json. Historical fill metadata on a cache hit is not asserted to be work repeated on that prompt.

## Auto Laya response

**Travel dates:** Dec 21, 2026 → Dec 30, 2026.

| Hotel | Stay | Room | Checked price |
| --- | --- | --- | --- |
| ![Venue photo](/api/venue-photos/e2eb38e2ff5b1861f59d075c3d42c93ec7e8386cd8d5a249348912428bb1c62e) [Mandarin Oriental, New York (independent source)](https://www.mandarinoriental.com/en/new-york/manhattan/wellness/fitness) — Mandarin Oriental, New York is presented by the brand as a Five Star luxury hotel and spa, and its official materials say guests have access to a 75-foot heated indoor lap pool. Re | 2026-12-21 to 2026-12-30 | 5-star · Deluxe room | 3150 USD total |
| ![Venue photo](/api/venue-photos/9c3e8680cb16fa45cb7988638b07052f45abadade0b2300113ecc531448e71b0) [Equinox Hotel New York (independent source)](https://equinox-hotels.com/nyc/wellness/pools/) — Equinox Hotel New York is a luxury Hudson Yards hotel in New York, and the official hotel site says it offers both an indoor saltwater lap pool and an outdoor rooftop pool and terr | 2026-12-21 to 2026-12-30 | 5-star · Deluxe room | 3150 USD total |

- I could verify 2 hotel options in this check.

## Auto GLiNER response

**Travel dates:** Dec 21, 2026 → Dec 30, 2026.

| Hotel | Stay | Room | Checked price |
| --- | --- | --- | --- |
| ![Venue photo](/api/venue-photos/f9ad9918b6eda8266b9862353466e95e90272e402ea21e02b1b707673296cad1) [Mandarin Oriental, New York (independent source)](https://www.mandarinoriental.com/tr/new-york/manhattan/about) — Mandarin Oriental, New York is an upper-floors Columbus Circle luxury hotel with a five-star pedigree; the official property page says it is the "World's Longest-Running Forbes Fiv | 2026-12-21 to 2026-12-30 | 5-star · Deluxe room | 3150 USD total |

- I could verify 1 hotel options in this check.

- **Mandarin Oriental, New York** — verified 5-star fit in New York City for **2 guests**, **Dec 21–30, 2026**. The hotel’s official page confirms a **75-foot heated indoor lap pool**, which matches your pool requirement. Source: https://www.mandarinoriental.com/tr/new-york/manhattan/about

## LLM only response

**Travel dates:** Dec 21, 2026 → Dec 30, 2026.

| Hotel | Stay | Room | Checked price |
| --- | --- | --- | --- |
| ![Venue photo](/api/venue-photos/e2eb38e2ff5b1861f59d075c3d42c93ec7e8386cd8d5a249348912428bb1c62e) [Mandarin Oriental, New York (independent source)](https://www.mandarinoriental.com/cs/new-york/manhattan/wellness/fitness) — Mandarin Oriental, New York is presented by the brand as a Five Star luxury hotel and spa, and its official materials say guests have access to a 75-foot heated indoor lap pool. Re | 2026-12-21 to 2026-12-30 | 5-star · Deluxe room | 3150 USD total |
| ![Venue photo](/api/venue-photos/23c8f3ab0aa6c680061cf806635e14b41b70bf87ad52ec81bf1fee362681c411) [Four Seasons Hotel New York Downtown (independent source)](https://www.forbestravelguide.com/hotels/new-york-city-new-york/four-seasons-hotel-new-york-downtown) — Four Seasons Hotel New York Downtown is an official 5-star Four Seasons property in Lower Manhattan, and the hotel states it has a 75-foot indoor lap pool with a sunlit lounge area | 2026-12-21 to 2026-12-30 | 5-star · Deluxe room | 3150 USD total |
| ![Venue photo](/api/venue-photos/fd0686d72e4a798a33ec76c290608d81cfc4c3d46442f679011d4c7e61fe3228) [Trump International Hotel & Tower New York (independent source)](https://registration.forbestravelguide.com/hotels/new-york-city-new-york/trump-international-hotel-tower-new-york) — Trump International Hotel & Tower New York appears in Forbes Travel Guide’s Five-Star New York listings, and Forbes notes the hotel has a 55-foot indoor heated saltwater pool. This | 2026-12-21 to 2026-12-30 | 5-star · Deluxe room | 3150 USD total |

- I could verify 3 hotel options in this check.

[Timing data](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-fixed-three-modes/timing-breakdown.json) · [Verification](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-fixed-three-modes/verification.json) · [Laya](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-fixed-three-modes/laya.json) · [GLiNER](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-fixed-three-modes/auto.json) · [LLM only](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-fixed-three-modes/llm.json)

![Laya result](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-fixed-three-modes/laya-answer.jpg)

![GLiNER result](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-fixed-three-modes/auto-answer.jpg)

![LLM-only result](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-fixed-three-modes/llm-answer.jpg)
