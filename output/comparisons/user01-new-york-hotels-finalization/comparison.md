# New York hotels: three-mode comparison

Exact user01 prompt: `show me hotels in new york 5 star for 2 people with swimming pool, check in dec 21st and checkout dec 30th`. Each mode ran once in a separate fresh chat. This is a live execution comparison, not a frozen-input benchmark or an evaluation batch. No code changes were made during these executions.

All three latest runs had source-verification gaps; direct successful completion did not activate. See [the latency investigation](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/final-response-investigation.md) for the guard outcomes and interpretation.

## Response times

| Metric | Auto Laya | Auto GLiNER | LLM only |
|---|---:|---:|---:|
| Answer ready | 54.422 s | 51.296 s | 62.042 s |
| Run trace including post-answer summary | 55.849 s | 52.540 s | 63.771 s |
| Local inference | 0.959 s | 0.446 s | 0.000 s |
| Classification LLM | 4.684 s | 2.884 s | 6.346 s |
| Classification plus context resolution | 5.654 s | 3.342 s | 8.248 s |
| Travel subtotal | 34.669 s | 32.670 s | 34.811 s |

Answer-ready time is run creation to the saved final answer, not browser first-token latency. The full trace includes post-answer session summarization.

## Observed savings versus LLM only

Positive means faster; negative means slower.

| Stage difference | Auto Laya | Auto GLiNER |
|---|---:|---:|
| Classification alone | +0.703 s | +3.016 s |
| Classification plus context resolution | +2.594 s | +4.906 s |
| Whole answer | +7.619 s | +10.745 s |

Auto Laya: context-router LLM calls avoided = 1; research-router LLM calls avoided = 0.

Auto GLiNER: context-router LLM calls avoided = 1; research-router LLM calls avoided = 0.

These call counts are recorded from actual routing paths; the Travel workflow retains semantic routing when required. Local models still pay their inference cost and may still need an LLM repair call. Classification alone and classification plus context resolution isolate the measured stages affected by local analysis. Research routing and preference interpretation remain LLM calls in all modes; their timing differences are not counted as local-classifier savings. Even the isolated stage differences include normal provider latency variation, so they are observations rather than a causal average. Overall research, inventory fan-out, plan-update and answer-generation differences cannot all be attributed to the local model. One sample per mode does not establish a causal average or token/dollar savings.

## Workload and plan-update checks

Every mode uses the same up-to-five hotel limit. A shorter valid list does not trigger filler research. Explicit user counts still permit bounded additional batches. An empty pool shortlist caused by source verification can use one targeted recovery with different sources, within the existing time budget. Plan update outcomes are audited from tool results and draft events.

## Fields, constraints and specialist behavior

### Auto Laya

Prompt #10178.

Retained local values: `{"topics": {"value": ["Travel"], "scores": {"Travel": 0.9974}}, "intents": {"value": ["recommend"], "scores": {"recommend": 0.968}}, "subagents": {"value": ["travel"], "scores": {"travel": 0.9242}, "confidence": 0.9242}}`.

LLM repair fields: `["intents", "complexity", "memory_required", "memory_scopes", "dialogue_act", "topics", "entities"]`. For retained topic/intent labels, repair can add uncertain labels but cannot replace retained values.

Entities and source backends: `[{"type": "city", "source_message": 10178, "start": 18, "end": 26, "backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported", "condition_backend": "llm"}, {"type": "star_rating", "source_message": 10178, "start": 27, "end": 33, "backend": "llm", "confidence": 0.98, "score_type": "llm_self_reported", "condition_backend": "llm"}, {"type": "adults", "source_message": 10178, "start": 38, "end": 46, "backend": "llm", "confidence": 0.98, "score_type": "llm_self_reported", "condition_backend": "llm"}, {"type": "amenity", "source_message": 10178, "start": 52, "end": 65, "backend": "llm", "confidence": 0.98, "score_type": "llm_self_reported", "condition_backend": "llm"}, {"type": "check_in", "source_message": 10178, "start": 76, "end": 84, "backend": "llm", "confidence": 0.98, "score_type": "llm_self_reported", "condition_backend": "llm"}, {"type": "check_out", "source_message": 10178, "start": 98, "end": 106, "backend": "llm", "confidence": 0.98, "score_type": "llm_self_reported", "condition_backend": "llm"}]`.

Final classification: `{"topics": ["Travel"], "intents": ["recommend"], "complexity": "low", "memory_required": false, "memory_scopes": [], "subagents": ["travel"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.99, "intents": 0.968, "memory_scopes": 0.9, "subagents": 0.9242, "complexity": 0.88, "memory_required": 0.93, "dialogue_act": 0.97}, "entities": [{"type": "city", "text": "new york", "source_message": 10178, "start": 18, "end": 26, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "star_rating", "text": "5 star", "source_message": 10178, "start": 27, "end": 33, "confidence": 0.98, "condition": "stated", "name": null}, {"type": "adults", "text": "2 people", "source_message": 10178, "start": 38, "end": 46, "confidence": 0.98, "condition": "stated", "name": null}, {"type": "amenity", "text": "swimming pool", "source_message": 10178, "start": 52, "end": 65, "confidence": 0.98, "condition": "stated", "name": null}, {"type": "check_in", "text": "dec 21st", "source_message": 10178, "start": 76, "end": 84, "confidence": 0.98, "condition": "stated", "name": null}, {"type": "check_out", "text": "dec 30th", "source_message": 10178, "start": 98, "end": 106, "confidence": 0.98, "condition": "stated", "name": null}]}`.

Routing: `{"context_resolver": {"backend": "hybrid", "reason": null}, "research_router": {"backend": "llm", "reason": "Full conversation and memory interpretation"}}`.

Travel queries: `[{"domain": "hotels", "criteria": {"destination": "New York", "check_in": "2026-12-21", "check_out": "2026-12-30", "guests": 2, "stars": 5, "rooms": 1}, "query_id": "", "research": false, "research_only": false, "research_goal": ""}]`.

Required constraints preserved: `{"destination": true, "five_stars": true, "two_guests": true, "check_in": true, "check_out": true, "pool_in_task_brief": true}`.

Room-count provenance: `[{"query_index": 0, "field": "rooms", "source_kind": "saved_preference", "memory_key": "preference.travel.rooms", "source_message": null, "source_message_ids": []}]`.

Research calls: 2; validated candidate names: `[]`.

Main tools: `["delegate_travel", "update_travel_plan"]`.

Response contract: `[{"structured_response_sufficient": false}]`; direct completion: `[]`; composition: `[{"method": "selected_excerpts", "parts": 2, "llm_used": true, "duration_seconds": 1.206681}]`.

Count policy: `{"hotels": {"count": 5, "explicit": false}}`. Plan saves: 1; plan errors: `[]`; omitted fields: `[]`.

Accepted hotels: 0. Pool source confirmations: `[]`.
### Auto GLiNER

Prompt #10180.

Retained local values: `{"intents": {"value": ["recommend"], "scores": {"recommend": 0.957705020904541}}, "memory_required": {"value": true, "scores": {}, "confidence": 0.8707613348960876}, "subagents": {"value": ["travel"], "scores": {"travel": 0.9207157492637634}, "confidence": 0.9207157492637634}, "dialogue_act": {"value": "standalone_request", "scores": {}, "confidence": 0.8935682773590088}}`.

LLM repair fields: `["topics", "intents", "complexity", "memory_scopes", "entities"]`. For retained topic/intent labels, repair can add uncertain labels but cannot replace retained values.

Entities and source backends: `[{"type": "city", "source_message": 10180, "start": 18, "end": 26, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.9969845414161682, "condition_backend": "gliner"}, {"type": "check_in", "source_message": 10180, "start": 76, "end": 84, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.998976469039917, "condition_backend": "gliner"}, {"type": "check_out", "source_message": 10180, "start": 98, "end": 106, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.9964519739151001, "condition_backend": "gliner"}, {"type": "star_rating", "source_message": 10180, "start": 27, "end": 33, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.9704290628433228, "condition_backend": "gliner"}, {"type": "amenity", "source_message": 10180, "start": 52, "end": 65, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.9916118383407593, "condition_backend": "gliner"}]`.

Final classification: `{"topics": ["Travel"], "intents": ["recommend"], "complexity": "low", "memory_required": true, "memory_scopes": ["user_context"], "subagents": ["travel"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.98, "intents": 0.94, "complexity": 0.99, "memory_required": 0.8707613348960876, "memory_scopes": 0.81, "subagents": 0.9207157492637634, "dialogue_act": 0.8935682773590088}, "entities": [{"type": "city", "text": "new york", "source_message": 10180, "start": 18, "end": 26, "confidence": 0.9969845414161682, "condition": "stated", "name": null}, {"type": "check_in", "text": "dec 21st", "source_message": 10180, "start": 76, "end": 84, "confidence": 0.998976469039917, "condition": "stated", "name": null}, {"type": "check_out", "text": "dec 30th", "source_message": 10180, "start": 98, "end": 106, "confidence": 0.9964519739151001, "condition": "stated", "name": null}, {"type": "star_rating", "text": "5 star", "source_message": 10180, "start": 27, "end": 33, "confidence": 0.9704290628433228, "condition": "stated", "name": null}, {"type": "amenity", "text": "swimming pool", "source_message": 10180, "start": 52, "end": 65, "confidence": 0.9916118383407593, "condition": "stated", "name": null}]}`.

Routing: `{"context_resolver": {"backend": "hybrid", "reason": null}, "research_router": {"backend": "llm", "reason": "Full conversation and memory interpretation"}}`.

Travel queries: `[{"domain": "hotels", "criteria": {"destination": "New York", "check_in": "2026-12-21", "check_out": "2026-12-30", "guests": 2, "stars": 5, "rooms": 1}, "query_id": "", "research": false, "research_only": false, "research_goal": ""}]`.

Required constraints preserved: `{"destination": true, "five_stars": true, "two_guests": true, "check_in": true, "check_out": true, "pool_in_task_brief": true}`.

Room-count provenance: `[{"query_index": 0, "field": "rooms", "source_kind": "saved_preference", "memory_key": "preference.travel.rooms", "source_message": null, "source_message_ids": []}]`.

Research calls: 2; validated candidate names: `[]`.

Main tools: `["delegate_travel", "update_travel_plan"]`.

Response contract: `[{"structured_response_sufficient": false}]`; direct completion: `[]`; composition: `[{"method": "selected_excerpts", "parts": 1, "llm_used": true, "duration_seconds": 1.456204}]`.

Count policy: `{"hotels": {"count": 5, "explicit": false}}`. Plan saves: 1; plan errors: `[]`; omitted fields: `[]`.

Accepted hotels: 0. Pool source confirmations: `[]`.
### LLM only

Prompt #10182.

Retained local values: `{}`.

LLM repair fields: `["topics", "intents", "complexity", "memory_required", "memory_scopes", "subagents", "dialogue_act", "entities"]`. For retained topic/intent labels, repair can add uncertain labels but cannot replace retained values.

Entities and source backends: `[{"type": "city", "source_message": 10182, "start": 18, "end": 26, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}, {"type": "star_rating", "source_message": 10182, "start": 27, "end": 33, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}, {"type": "party_size", "source_message": 10182, "start": 38, "end": 46, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}, {"type": "amenity", "source_message": 10182, "start": 52, "end": 65, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}, {"type": "check_in", "source_message": 10182, "start": 76, "end": 84, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}, {"type": "check_out", "source_message": 10182, "start": 98, "end": 106, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}]`.

Final classification: `{"topics": ["Travel"], "intents": ["recommend", "check_availability"], "complexity": "low", "memory_required": false, "memory_scopes": [], "subagents": ["travel"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.99, "intents": 0.91, "complexity": 0.94, "memory_required": 0.98, "memory_scopes": 0.99, "subagents": 0.99, "dialogue_act": 0.97}, "entities": [{"type": "city", "text": "new york", "source_message": 10182, "start": 18, "end": 26, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "star_rating", "text": "5 star", "source_message": 10182, "start": 27, "end": 33, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "party_size", "text": "2 people", "source_message": 10182, "start": 38, "end": 46, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "amenity", "text": "swimming pool", "source_message": 10182, "start": 52, "end": 65, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "check_in", "text": "dec 21st", "source_message": 10182, "start": 76, "end": 84, "confidence": 0.99, "condition": "stated", "name": null}, {"type": "check_out", "text": "dec 30th", "source_message": 10182, "start": 98, "end": 106, "confidence": 0.99, "condition": "stated", "name": null}]}`.

Routing: `{"context_resolver": {"backend": "llm", "reason": null}, "research_router": {"backend": "llm", "reason": "Full conversation and memory interpretation"}}`.

Travel queries: `[{"domain": "hotels", "criteria": {"destination": "New York", "check_in": "2026-12-21", "check_out": "2026-12-30", "guests": 2, "stars": 5, "rooms": 1}, "query_id": "", "research": false, "research_only": false, "research_goal": ""}]`.

Required constraints preserved: `{"destination": true, "five_stars": true, "two_guests": true, "check_in": true, "check_out": true, "pool_in_task_brief": true}`.

Room-count provenance: `[{"query_index": 0, "field": "rooms", "source_kind": "saved_preference", "memory_key": "preference.travel.rooms", "source_message": null, "source_message_ids": []}]`.

Research calls: 2; validated candidate names: `[]`.

Main tools: `["delegate_travel", "update_travel_plan"]`.

Response contract: `[{"structured_response_sufficient": false}]`; direct completion: `[]`; composition: `[{"method": "selected_excerpts", "parts": 1, "llm_used": true, "duration_seconds": 1.618827}]`.

Count policy: `{"hotels": {"count": 5, "explicit": false}}`. Plan saves: 1; plan errors: `[]`; omitted fields: `[{"fields": [{"field": "rooms", "reason": "Value is not stated in user evidence"}]}]`.

Accepted hotels: 0. Pool source confirmations: `[]`.

Dates resolved to December 21–30, 2026. The swimming-pool request is carried in the scoped Travel prompt/task requirements; it is not represented as a native Company inventory filter. Each accepted pool candidate also requires a verified excerpt on a cited readable source bound to that property; source-read errors and mismatches are recorded as rejections. Complete validated briefs skipped repeated specialist extraction. Research returned JSON directly and kept citation, identity and star-rating checks. Post-research extraction calls were zero.

## Constraint evidence requiring attention


Auto Laya: `[]`.

Auto GLiNER: `[]`.

LLM only: `[]`.

Availability/price values are the application’s Company-tool results. No booking was requested or executed. The comparison does not independently certify real-world hotel inventory, amenities or prices.

Capture completeness flags by mode: {"laya": false, "auto": false, "llm": false}. Phase boundaries and independently captured Travel steps used for timing are present.

## Full stage breakdown

An empty validated result is a faster failure, not a quality-equivalent performance gain. No claim is made that every mode produced the same hotel options. Rows sum to answer-ready time. Nested Company requests may overlap; the inventory-tool row uses the enclosing tool interval, rather than adding parallel RPC times. The final row includes subsequent main-harness plan updates.

| Stage | Auto Laya | Auto GLiNER | LLM only |
|---|---:|---:|---:|
| Prompt classification and repair | 5.643 | 3.330 | 6.346 |
| Context resolver | 0.011 | 0.011 | 1.902 |
| Session/memory preparation residual | 0.183 | 0.169 | 0.219 |
| Main routing, task brief and dispatch | 9.006 | 10.514 | 12.178 |
| Travel brief reuse | 0.000 | 0.000 | 0.000 |
| Travel planning | 5.592 | 4.075 | 4.149 |
| Travel JSON web research | 28.292 | 28.323 | 28.861 |
| Travel pool source validation | 0.726 | 0.212 | 1.740 |
| Travel inventory tool | 0.003 | 0.002 | 0.003 |
| Travel validation and other overhead | 0.056 | 0.057 | 0.059 |
| Result return, main plan updates and final response | 4.910 | 4.603 | 6.586 |

## Memory

| Mode | Cache hit | User head | Note IDs |
|---|---|---:|---|
| Auto Laya | True | 41 | `["fact:123", "fact:111", "fact:124", "fact:751", "fact:112", "fact:114"]` |
| Auto GLiNER | True | 42 | `["fact:123", "fact:111", "fact:124", "fact:751", "fact:112", "fact:113", "fact:114", "fact:120"]` |
| LLM only | True | 42 | `["fact:123", "fact:111", "fact:124", "fact:751", "fact:112", "fact:113", "fact:114", "fact:120"]` |

Memory heads and payload fingerprints are recorded by mode. Live memory may change between executions; no frozen-memory comparison is claimed. Payload fingerprints and the last snapshot-read diagnostics are preserved in verification.json. Historical fill metadata on a cache hit is not asserted to be work repeated on that prompt.

## Auto Laya response

**Travel dates:** Dec 21, 2026 → Dec 30, 2026.

- New York: availability could not be checked.

I couldn’t verify any New York 5-star hotels with a pool from this run that met all of your filters.

- The research service returned **no sourced candidates matched the requested criteria**.

## Auto GLiNER response

**Travel dates:** Dec 21, 2026 → Dec 30, 2026.

- New York: availability could not be checked.

## LLM only response

**Travel dates:** Dec 21, 2026 → Dec 30, 2026.

- New York: availability could not be checked.

- I checked New York 5-star hotels for 2 guests with a pool for Dec 21–30, 2026, and this run returned **no sourced candidates matched the requested criteria**.
- I also saved your trip details in the draft: New York, 2 travelers, 5-star, pool, Dec 21–30, 2026.

[Timing data](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/timing-breakdown.json) · [Verification](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/verification.json) · [Laya](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/laya.json) · [GLiNER](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/auto.json) · [LLM only](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/llm.json)

![Laya result](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/laya-answer.jpg)

![GLiNER result](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/auto-answer.jpg)

![LLM-only result](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/llm-answer.jpg)
