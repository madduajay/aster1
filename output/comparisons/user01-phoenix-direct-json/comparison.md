# Phoenix: direct JSON research comparison

Exact prompt: `show me some dining venues in phoenix`, user01. Final runs: Auto #10106 and LLM only #10108, each in a fresh chat. Both completed. The original diagnostic pair #10102/#10104 is preserved in `initial-citation-parser-check/`; it exposed a trailing-period URL parsing bug which was fixed before the final pair.

## Final implementation

Dining and Travel web research calls return strict domain-specific JSON directly. Restaurant/hotel records include a name, a single cited evidence/description paragraph and source URLs; hotel records add stars, flight records add operating carrier/connection facts, and hotel-relative dining adds placement. Sightseeing also returns JSON directly. Existing evidence fields are mapped from that paragraph locally; no model regenerates a quote or description from research prose. User-prompt interpretation still uses GLiNER in Auto and LLM fallback for uncertain fields. LLM only bypasses GLiNER entirely.

Validation checks independent provider URL metadata, safe/domain-allowed citations, record-owned links and named evidence, hotel star constraints, supported flight routes, and exact-hotel proximity/placement. Only accepted records can reach tool output and final rendering. Generated JSON URLs alone cannot establish citations. Sentence punctuation after plain URLs is excluded from URL matching. Blank/malformed/incomplete candidate JSON has one bounded research retry; valid responses receive no routine second extraction call. Sightseeing incomplete/malformed output fails explicitly rather than issuing an extraction call.

Memory and eval dashboards now label `research_records · direct_json_research`, actual research attempts and post-research extraction calls. Legacy cached output is excluded through the versioned output policy.

## Final live results

| Metric | Auto #10106 | LLM only #10108 |
|---|---:|---:|
| Answer ready | 19.926 s | 37.564 s |
| Dining total | 12.512 s | 20.373 s |
| Trace including post-answer summary | 21.678 s | 39.136 s |
| Web research returning JSON | 9.675 s | 14.950 s |
| Research calls | 1 | 1 |
| Post-research GLiNER calls | 0 | 0 |
| Post-research extraction LLM calls | 0 | 0 |
| Validated and displayed venues | 5 | 6 |

Answer-ready time is server run creation to persisted answer, not browser first-token latency. The trace also includes work after the answer. Each mode ran once on the corrected implementation; search results and model timings vary. These are observations, not a controlled benchmark.

## Attribution: what actually saves work

- Direct JSON removes the post-research GLiNER pass and extraction LLM pass for both modes. This simplification is not a GLiNER saving.
- Auto retains confident GLiNER topic/intent/complexity/subagent fields and Phoenix entity spans; uncertain memory/dialogue fields still use the LLM. Context/research routing can reuse those classifications. Main query provenance is reused by Dining in both modes, so neither needs an extra task-parsing LLM call in this pair. That shared reuse is not a GLiNER saving.
- Web research, specialist planning and final composition still use LLMs. Differences in those timings are not credited to GLiNER.

| Comparable interpretation stage | Auto seconds | LLM-only seconds |
|---|---:|---:|
| Main prompt analysis | 1.693 | 3.842 |
| Main context resolver | 0.012 | 1.209 |
| Main research routing and preference planning | 0.084 | 4.873 |

## Complete non-overlapping breakdown

The rows sum exactly to answer-ready time. Memory/session residual includes orchestration and memory setup; it is not a separately measured Redis round trip. Dining overhead includes local validation and result assembly.

| Stage | Auto seconds | LLM-only seconds |
|---|---:|---:|
| Main prompt analysis | 1.693 | 3.842 |
| Main context resolver | 0.012 | 1.209 |
| Memory/session setup residual | 0.169 | 0.190 |
| Main research routing and preference planning | 0.084 | 4.873 |
| Main planning, task brief and dispatch | 2.373 | 3.771 |
| Dining task interpretation and validated query reuse | 0.122 | 0.000 |
| Dining planning | 2.639 | 5.375 |
| Dining web research returning JSON | 9.675 | 14.950 |
| Post-research extraction | 0.000 | 0.000 |
| Dining validation and other overhead | 0.076 | 0.048 |
| Result return | 0.023 | 0.030 |
| Main final continuation and composition | 3.058 | 3.276 |

## auto

Prompt #10106; run `c4ce48b732aa423cf28e1924727b58a1`; session `c6f56a9326b376b2ceb931c6c55caa19`.

Classification: `{"topics": ["Dining"], "intents": ["recommend"], "complexity": "medium", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.9581979513168335, "intents": 0.9644677639007568, "complexity": 0.8626080751419067, "memory_required": 0.98, "memory_scopes": 0.99, "subagents": 0.9550533294677734, "dialogue_act": 0.99}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10106, "start": 30, "end": 37, "confidence": 0.9991476535797119, "condition": "stated", "name": null}]}`.

Main field provenance: `{"topics": {"backend": "gliner", "confidence": 0.9581979513168335, "score_type": "model_score_uncalibrated", "status": "resolved", "value_scores": {"Dining": 0.9581979513168335}}, "intents": {"backend": "gliner", "confidence": 0.9644677639007568, "score_type": "model_score_uncalibrated", "status": "resolved", "value_scores": {"recommend": 0.9644677639007568}}, "complexity": {"backend": "gliner", "confidence": 0.8626080751419067, "score_type": "model_score_uncalibrated", "status": "resolved"}, "memory_required": {"backend": "llm", "status": "resolved", "confidence": 0.98, "score_type": "llm_self_reported", "retained_values": [], "value_scores": {}, "llm_confidence": 0.98, "reason": "low_confidence"}, "memory_scopes": {"backend": "llm", "status": "resolved", "confidence": 0.99, "score_type": "llm_self_reported", "retained_values": [], "value_scores": {}, "llm_confidence": 0.99, "reason": "uncertain_labels"}, "subagents": {"backend": "gliner", "confidence": 0.9550533294677734, "score_type": "model_score_uncalibrated", "status": "resolved", "value_scores": {"dining": 0.9550533294677734}}, "dialogue_act": {"backend": "llm", "status": "resolved", "confidence": 0.99, "score_type": "llm_self_reported", "retained_values": [], "value_scores": {}, "llm_confidence": 0.99, "reason": "low_confidence"}}`.

Context/cache: `{"topic": "Dining", "method": "hybrid", "cache_hit": true, "contexts": [{"version": 23, "context_label": "C1", "label": "Dining", "cache_hit": true}]}`.

Dining task interpretation: `{"stage": "task", "domain": "dining", "mode": "auto", "status": "completed", "gliner_used": true, "model": "fastino/gliner2.5-base-v1", "revision": "07d99c0ba5d15cb3b24e0a236fa99bdd4ef87a5c", "fallback_reason": null, "threshold": 0.85, "score_type": "model_score_uncalibrated", "locked_entities": [{"type": "city", "text": "Phoenix", "start": 22, "end": 29, "confidence": 0.9997285008430481}, {"type": "city", "text": "Phoenix", "start": 105, "end": 112, "confidence": 0.9997542500495911}], "uncertain_entities": [{"type": "other_parameter", "text": "reservation availability", "start": 167, "end": 191, "confidence": 0.5240185856819153}], "discarded_entities": [], "entities": [{"type": "city", "text": "Phoenix", "start": 22, "end": 29, "confidence": 0.9997285008430481, "backend": "gliner"}, {"type": "city", "text": "Phoenix", "start": 105, "end": 112, "confidence": 0.9997542500495911, "backend": "gliner"}], "field_sources": {"city": {"backend": "gliner", "status": "resolved"}}, "timings_ms": {"gliner": 122.01, "llm": 0}, "backend": "gliner+validated_query", "reused_query_fields": [{"query_index": 0, "field": "location", "value": "Phoenix", "backend": "validated_main_query", "provenance": {"query_index": 0, "field": "location", "source_message_ids": [10106]}}, {"query_index": 0, "field": "party_size", "value": 2, "backend": "validated_main_query", "provenance": {"query_index": 0, "field": "party_size", "source_kind": "saved_preference", "memory_key": "preference.dining.reservations", "source_message": null, "source_message_ids": []}}], "llm_requested_fields": [], "llm_used": false, "llm_attempts": [], "work_reuse": {"task_llm_calls_avoided": 1, "attribution": "validated_main_query_reuse_not_gliner", "reason": "All supplied query fields have validated main-harness provenance; original requirements remain in the task brief"}}`.

Rejected records: `[{"name": "Avanti Restaurant & Caterers of Distinction", "reason": "Candidate name is absent from the research prose"}, {"name": "Christo's Ristorante", "reason": "Candidate name is absent from the research prose"}, {"name": "Urban Fraîche Restaurant", "reason": "Candidate name is absent from the research prose"}]`.

**Dining research**

- [Thai E-San (independent source)](https://thaiesanphx.com/) — Thai E-San is a Phoenix Thai restaurant that says it has been serving the city since 2011 and focuses on the fresh, bold flavors of northeastern Thailand, which fits a casual, regional-cuisine preference. Source: [Thai E-San official site (independent source)](https://thaiesanphx.com/).

- [BangRak (independent source)](https://bangrakaz.com/) — BangRak is a Phoenix Thai restaurant in Midtown inspired by Bangkok’s Bang Rak district and its street-food culture, so it is a strong Phoenix option for Thai food with a lively, food-first character. Source: [BangRak official site (independent source)](https://bangrakaz.com/).

- [City of Spice (independent source)](https://www.cityofspiceaz.com/) — City of Spice is a Phoenix halal Indian and Pakistani restaurant that describes itself as serving authentic Indian cuisine with bold flavors, making it relevant for Indian-food preferences. Source: [City of Spice official site (independent source)](https://www.cityofspiceaz.com/).

- [Lemon Restaurant & Lounge (independent source)](https://lemonrestaurant.us/) — Lemon Restaurant & Lounge describes itself as a Phoenix Mediterranean restaurant with authentic dishes and an oasis-style setting, which may suit diners looking for Mediterranean food with a lounge atmosphere. Source: [Lemon official site (independent source)](https://lemonrestaurant.us/).

- [Pita Bistro Mediterranean Kitchen (independent source)](https://www.eatpb.com/) — Pita Bistro Mediterranean Kitchen says it has been serving Phoenix since 2014 with authentic Middle Eastern cuisine, giving another Phoenix option for Mediterranean/Middle Eastern flavors. Source: [Pita Bistro official site (independent source)](https://www.eatpb.com/).

## llm

Prompt #10108; run `b6d6cae55cfce83281e952176448b414`; session `616b47cc77f7464769faa6c637628880`.

Classification: `{"topics": ["Dining"], "intents": ["recommend"], "complexity": "low", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.99, "intents": 0.93, "complexity": 0.98, "memory_required": 0.97, "memory_scopes": 0.98, "subagents": 0.99, "dialogue_act": 0.98}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10108, "start": 30, "end": 37, "confidence": 0.99, "condition": "stated", "name": null}]}`.

Main field provenance: `{"topics": {"backend": "llm", "status": "resolved", "confidence": 0.99, "score_type": "llm_self_reported"}, "intents": {"backend": "llm", "status": "resolved", "confidence": 0.93, "score_type": "llm_self_reported"}, "complexity": {"backend": "llm", "status": "resolved", "confidence": 0.98, "score_type": "llm_self_reported"}, "memory_required": {"backend": "llm", "status": "resolved", "confidence": 0.97, "score_type": "llm_self_reported"}, "memory_scopes": {"backend": "llm", "status": "resolved", "confidence": 0.98, "score_type": "llm_self_reported"}, "subagents": {"backend": "llm", "status": "resolved", "confidence": 0.99, "score_type": "llm_self_reported"}, "dialogue_act": {"backend": "llm", "status": "resolved", "confidence": 0.98, "score_type": "llm_self_reported"}}`.

Context/cache: `{"topic": "Dining", "method": "llm", "cache_hit": true, "contexts": [{"version": 23, "context_label": "C1", "label": "Dining", "cache_hit": true}]}`.

Dining task interpretation: `{"stage": "task", "domain": "dining", "mode": "llm", "status": "completed", "gliner_used": false, "model": null, "revision": null, "fallback_reason": "forced_llm", "threshold": 0.85, "score_type": "model_score_uncalibrated", "locked_entities": [], "uncertain_entities": [], "discarded_entities": [], "entities": [], "field_sources": {}, "timings_ms": {"gliner": 0.01, "llm": 0}, "backend": "validated_query", "reused_query_fields": [{"query_index": 0, "field": "location", "value": "Phoenix", "backend": "validated_main_query", "provenance": {"query_index": 0, "field": "location", "source_message_ids": [10108]}}, {"query_index": 0, "field": "party_size", "value": 2, "backend": "validated_main_query", "provenance": {"query_index": 0, "field": "party_size", "source_kind": "saved_preference", "memory_key": "preference.dining.reservations", "source_message": null, "source_message_ids": []}}], "llm_requested_fields": [], "llm_used": false, "llm_attempts": [], "work_reuse": {"task_llm_calls_avoided": 1, "attribution": "validated_main_query_reuse_not_gliner", "reason": "All supplied query fields have validated main-harness provenance; original requirements remain in the task brief"}}`.

Rejected records: `[{"name": "Sogno Toscano - Arcadia", "reason": "Candidate name is absent from the research prose"}]`.

**Dining research**

- [INDIBAR (independent source)](https://www.opentable.com/r/indibar-paradise-valley) — INDIBAR in Paradise Valley fits the user’s casual-but-exceptional dinner brief especially well: its OpenTable listing describes it as a casual-elegant, vegetarian-friendly Indian restaurant with a contemporary lens on regional Indian cuisine, plus lunch and dinner service and a neighborhood setting in Paradise Valley. Review-style signals in the listing also highlight its Michelin Guide Southwest 2026 Selection, James Beard Foundation semifinalist status, and strong fit for vegetarian diners. Sources: https://www.opentable.com/r/indibar-paradise-valley

- [NADU (independent source)](https://www.opentable.com/r/nadu-phoenix) — NADU in Phoenix is a strong match for regional Indian cooking and medium-spice flexibility: its OpenTable page says the concept is rooted in showing the rich regional culinary landscapes of India, identifies the restaurant as casual dining, and notes gluten-free and vegan options. The listing also points to a broader-than-standard menu with vegetarian-friendly options and a modern approach that still centers regional Indian food. Sources: https://www.opentable.com/r/nadu-phoenix

- [City of Spice (independent source)](https://www.cityofspiceaz.com/) — City of Spice is a Phoenix-area Indian/Pakistani option that leans vegetarian-friendly and traditional; its official site says the restaurant was established to bring traditional Indian vegetarian food to the local community, while a Phoenix New Times feature highlights standout south-Indian Chettinad curry and a broad menu of vegetarian appetizers and entrees. That makes it a good fit for diners wanting regional cooking traditions and a spice-forward but accessible dinner. Sources: https://www.cityofspiceaz.com/ and https://www.phoenixnewtimes.com/food-drink/best-indian-food-in-phoenix-40636326/

- [Nook Kitchen (independent source)](https://nookkitchen.com/) — Nook Kitchen in Arcadia is a solid Italian-leaning dinner choice for someone who wants casual but polished food rather than a formal tasting menu. Its official site describes house-made pastas, wood-fired Neapolitan pizza, seasonal plates, and a room suited to date night or a late bite; the OpenTable listing adds vegetarian, vegan, and gluten-free fare plus a casual-dining profile. Neighborhood context: Arcadia on Indian School Road. Sources: https://nookkitchen.com/ and https://www.opentable.com/r/nook-kitchen-phoenix-reservations-phoenix

- [Lom Wong (independent source)](https://www.youtube.com/watch?v=4Hv5N-o5sJw) — Lom Wong is a standout for regional Thai cooking in downtown Phoenix. A Check, Please! Arizona video describes it as a downtown Phoenix restaurant presenting cuisine from all over Thailand with a focus on a flavorful, authentic meal and a welcoming place to gather; that strongly matches the user’s interest in regional traditions and Thai food. This is a particularly good fit if the goal is a dinner that feels distinctive rather than generic Thai-American. Sources: https://www.youtube.com/watch?v=4Hv5N-o5sJw

- [Thai E-San (independent source)](https://www.youtube.com/watch?v=MHNrlTOLFyA) — Thai E-San in North Phoenix is a good match for diners who want traditional Thai with more spice. A Check, Please! Arizona segment says the restaurant emphasizes northeast Thai cuisine, uses fresh ingredients, and is known for dishes with a kick in a welcoming environment. Neighborhood context: North Phoenix. Sources: https://www.youtube.com/watch?v=MHNrlTOLFyA

## Verification

134 focused domain/routing/mode checks passed before the final punctuation fix; 99 related research/evidence checks and 29 legacy evidence/repair checks passed after that fix. JavaScript syntax and whitespace checks passed. Both live final responses contain exactly the accepted candidates. No Company inventory check or booking was requested. No manual DeepEval or AgentEvals batch was triggered.

[Auto capture](auto.json) · [LLM-only capture](llm.json) · [Verification](verification.json) · [Timing data](timing-breakdown.json)

![Direct JSON dashboard](direct-json-dashboard.jpg)

![Auto answer](auto-answer.jpg)

![LLM-only answer](llm-answer.jpg)
