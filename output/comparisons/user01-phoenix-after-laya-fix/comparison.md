# Phoenix comparison after the Laya fix

Exact prompt: `show me some dining venues in phoenix`, user01. Each comparison mode was executed in a separate fresh chat with current user memory. These are new live executions, not evaluations or frozen historical replays. No implementation changes were made during the comparison.

## Full response times

| Metric | Auto Laya | Auto GLiNER | LLM only |
|---|---:|---:|---:|
| Answer ready | 24.432 s | 26.263 s | 34.842 s |
| Run trace including post-answer summary | 26.086 s | 29.195 s | 36.466 s |
| Local inference | 0.832 s | 0.384 s | 0.000 s |
| Classification LLM / repair | 3.183 s | 1.310 s | 2.134 s |
| Classification + context + research routing | 4.064 s | 1.744 s | 8.124 s |
| Dining subtotal | 15.371 s | 17.804 s | 18.925 s |

Answer-ready time is server run creation to the saved final response. The full trace also includes post-answer session summarization. Browser first-token/network-render latency was not measured.

## What was actually retained and repaired

### Auto Laya

Prompt #10136; backend `hybrid`.

Local retained values: `{"topics": {"value": ["Dining"], "scores": {"Dining": 0.9983}}, "intents": {"value": ["recommend"], "scores": {"recommend": 0.8852}}, "subagents": {"value": ["dining"], "scores": {"dining": 0.9293}, "confidence": 0.9293}}`.

Fields requested from LLM: `["intents", "complexity", "memory_required", "memory_scopes", "dialogue_act", "topics", "entities"]`. Topics/intents already retained locally are read-only; an LLM coverage check supplies only uncertain additions.

Entity provenance: `[{"type": "city", "source_message": 10136, "start": 30, "end": 37, "backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported", "condition_backend": "llm"}]`.

Final classification: `{"topics": ["Dining"], "intents": ["recommend"], "complexity": "low", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.99, "intents": 0.8852, "memory_scopes": 0.96, "subagents": 0.9293, "complexity": 0.98, "memory_required": 0.97, "dialogue_act": 0.98}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10136, "start": 30, "end": 37, "confidence": 0.99, "condition": "stated", "name": null}]}`.

Downstream stages: `{"context_resolver": {"backend": "hybrid", "reason": null}, "research_router": {"backend": "hybrid", "reason": "Source-checked field-level classification"}}`.
### Auto GLiNER

Prompt #10132; backend `hybrid`.

Local retained values: `{"topics": {"value": ["Dining"], "scores": {"Dining": 0.9581979513168335}, "confidence": 0.9581979513168335}, "intents": {"value": ["recommend"], "scores": {"recommend": 0.9644677639007568}, "confidence": 0.9644677639007568}, "complexity": {"value": "medium", "scores": {}, "confidence": 0.8626080751419067}, "subagents": {"value": ["dining"], "scores": {"dining": 0.9550533294677734}, "confidence": 0.9550533294677734}}`.

Fields requested from LLM: `["memory_required", "memory_scopes", "dialogue_act"]`. Topics/intents already retained locally are read-only; an LLM coverage check supplies only uncertain additions.

Entity provenance: `[{"type": "city", "source_message": 10132, "start": 30, "end": 37, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.9991476535797119, "condition_backend": "gliner"}]`.

Final classification: `{"topics": ["Dining"], "intents": ["recommend"], "complexity": "medium", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.9581979513168335, "intents": 0.9644677639007568, "complexity": 0.8626080751419067, "memory_required": 0.96, "memory_scopes": 0.95, "subagents": 0.9550533294677734, "dialogue_act": 0.99}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10132, "start": 30, "end": 37, "confidence": 0.9991476535797119, "condition": "stated", "name": null}]}`.

Downstream stages: `{"context_resolver": {"backend": "hybrid", "reason": null}, "research_router": {"backend": "hybrid", "reason": "Source-checked field-level classification"}}`.
### LLM only

Prompt #10134; backend `llm`.

Local retained values: `{}`.

Fields requested from LLM: `["topics", "intents", "complexity", "memory_required", "memory_scopes", "subagents", "dialogue_act", "entities"]`. Topics/intents already retained locally are read-only; an LLM coverage check supplies only uncertain additions.

Entity provenance: `[{"type": "city", "source_message": 10134, "start": 30, "end": 37, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}]`.

Final classification: `{"topics": ["Dining"], "intents": ["recommend", "research"], "complexity": "low", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.98, "intents": 0.93, "complexity": 0.96, "memory_required": 0.99, "memory_scopes": 0.99, "subagents": 0.98, "dialogue_act": 0.97}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10134, "start": 30, "end": 37, "confidence": 0.99, "condition": "stated", "name": null}]}`.

Downstream stages: `{"context_resolver": {"backend": "llm", "reason": null}, "research_router": {"backend": "llm", "reason": "Full conversation and memory interpretation"}}`.

In all comparison runs, main delegated only to Dining. Dining inherited the selected mode and reused the complete validated brief: zero repeated local parsing and zero extra parsing LLM calls. Its planning and web research still used LLMs and returned candidate JSON directly. Post-research extraction calls were zero. Only validated candidate names appear in the final response. Brief reuse and direct JSON research benefit every mode and are not credited to either classifier.

## Savings attributable to classifier-related work

| Observed difference versus LLM only (positive = faster) | Auto Laya | Auto GLiNER |
|---|---:|---:|
| Classification alone | -1.881 s | +0.441 s |
| Classification + context + research routing | +4.060 s | +6.380 s |
| Whole answer time | +10.410 s | +8.578 s |

Structural evidence: both Auto modes still made one logical classification/field-repair LLM call. They avoided 1 context-router and 1 research-router LLM calls in the Laya run, and 1 plus 1 respectively in the GLiNER run. The classifier-related row subtracts local inference and repair overhead as well as the later routing work. It is the relevant observed latency comparison, not a claim that every second of the overall difference came from the local model. One execution per warm mode cannot establish a causal average; model/provider timings vary. Token or monetary savings were not instrumented.

## Memory, cold-cache result and limitations

An initial Laya execution (#10130) took 106.445 s to answer. It missed the cache at publication head 30. Its persisted resolver and cache timestamps are 83.600 s apart during the refresh. Classification itself took 2.762 s. Early trace capture was incomplete, so this first result is retained separately rather than used to invent a detailed stage breakdown. Laya was repeated once with a warm cache for the comparison above; the slower first result has not been discarded.

| Comparison run | Cache hit | Publication head | Selected contexts |
|---|---|---:|---|
| Auto Laya | True | 32 | `[{"version": 32, "context_label": "C1", "label": "Dining", "cache_hit": true}]` |
| Auto GLiNER | True | 31 | `[{"version": 31, "context_label": "C1", "label": "Dining", "cache_hit": true}]` |
| LLM only | True | 31 | `[{"version": 31, "context_label": "C1", "label": "Dining", "cache_hit": true}]` |

GLiNER and LLM only received identical specialist profile/note/graph payload fingerprints at V31. The warm Laya repeat received V32 with a different note selection; its full-response result is therefore not a frozen-memory comparison. Saved memory and uncovered historical turns remained live and could change between runs. This is not a frozen-input benchmark. The specialist payload note IDs and memory fingerprints are in verification.json for comparison. Candidate counts/answer lengths and web research work can differ and affect total response time.

## Complete stage breakdown

Rows sum to answer-ready time. The session/memory row is residual setup time, not an isolated Redis network round trip. Dining overhead includes deterministic validation and other uninstrumented specialist work.

| Stage | Auto Laya | Auto GLiNER | LLM only |
|---|---:|---:|---:|
| Prompt classification and repair | 4.015 | 1.694 | 2.134 |
| Context resolver | 0.011 | 0.011 | 1.922 |
| Session and memory preparation residual | 0.206 | 0.218 | 0.202 |
| Research routing and preference brief | 0.037 | 0.039 | 4.067 |
| Main planning, task brief and dispatch | 2.423 | 2.303 | 4.101 |
| Dining brief reuse | 0.000 | 0.000 | 0.000 |
| Dining planning | 2.544 | 2.903 | 2.493 |
| Dining JSON web research | 12.793 | 14.857 | 16.393 |
| Post-research extraction | 0.000 | 0.000 | 0.000 |
| Dining validation and other overhead | 0.034 | 0.044 | 0.038 |
| Result return | 0.016 | 0.030 | 0.026 |
| Main continuation and final response | 2.352 | 4.164 | 3.464 |

## Auto Laya final response

**Dining research**

- [The Gladly (independent source)](https://www.thegladly.com/) — The Gladly is a Phoenix Biltmore neighborhood restaurant and whiskey bar with a dinner service, warm hospitality, and a bold New-American menu; it suits the user’s preference for casual places with exceptional food, even though its cuisine is not Indian or Thai. ([thegladly.com (independent source)](https://www.thegladly.com/))

- [Vincent on Camelback (independent source)](https://vincentsoncamelback.com/) — Vincent on Camelback in Phoenix serves dinner and describes its food as a blend of classic French recipes with Southwestern ingredients; the restaurant also notes a business-casual dress code, making it a more polished dinner option with an established fine-dining reputation. ([vincentsoncamelback.com (independent source)](https://vincentsoncamelback.com/))

- [PA’LA Kitchen 24th Street (independent source)](https://www.opentable.com/r/pala-phoenix) — PA’LA Kitchen 24th Street in Phoenix lists dinner service Tuesday through Sunday and describes a smart-casual, polished-but-relaxed experience with Mediterranean, South American, and international cooking, making it a credible dinner recommendation for two. ([opentable.com (independent source)](https://www.opentable.com/r/pala-phoenix))

- [Marigold Maison (independent source)](https://marigoldmaison.com/menu/) — Marigold Maison is presented as casually elegant and centered on Indian dishes, so it fits the user’s Indian-cuisine preference and can work as a dinner recommendation for two in Phoenix. ([marigoldmaison.com (independent source)](https://marigoldmaison.com/menu/))

Validation rejections: `[{"name": "NADU Phoenix", "reason": "Candidate name is absent from the research prose"}, {"name": "Star of India Indian Restaurant", "reason": "Candidate name is absent from the research prose"}, {"name": "First & Last Phoenix Restaurant + Bar", "reason": "Candidate name is absent from the research prose"}, {"name": "Latha Restaurant", "reason": "Candidate name is absent from the research prose"}, {"name": "Matilda’s Restaurant", "reason": "Candidate name is absent from the research prose"}, {"name": "Rokerij Restaurant", "reason": "Candidate name is absent from the research prose"}]`.

## Auto GLiNER final response

**Dining research**

- [Lom Wong (independent source)](https://www.opentable.com/r/lom-wong-reservations-phoenix?lang=en-US) — Lom Wong in Phoenix is a Thai dinner spot focused on regional Thai cooking from villages and small towns across Thailand, and its "Arai Kodai" dinner experience is built around a multi-course format with customization for allergies; OpenTable also notes the experience averages about $60–65 per person before tax and gratuity. That makes it a strong fit for regional-cuisine interest, but the supplied sources do not specifically verify vegetarian menu breadth or spice level. Source: [OpenTable (independent source)](https://www.opentable.com/r/lom-wong-reservations-phoenix?lang=en-US).

- [LeDu Thai (independent source)](https://www.opentable.com/r/ledu-thai-phoenix?ot_marketing=true) — LeDu Thai in Phoenix presents itself as a Thai restaurant centered on seasonal local ingredients and traditional homemade recipes, saying its menu evolves through the year and that it offers an inviting dining experience for Thai culture. This is a good match for a dinner recommendation that values seasonal cooking and regional Thai flavors, though the sources reviewed do not explicitly confirm vegetarian-friendly depth. Source: [OpenTable (independent source)](https://www.opentable.com/r/ledu-thai-phoenix?ot_marketing=true).

- [Homme Thai Supper Club (independent source)](https://www.opentable.com/r/homme-thai-supper-club-phoenix) — Homme Thai Supper Club in North Central Phoenix is listed as a Thai, casual-dining restaurant with dinner service Tue–Fri and weekend lunch/dinner hours; OpenTable describes it as a contemporary yet approachable supper club with fresh ingredients and a business-casual dress code. Its dinner-hours and Thai cuisine make it suitable for Phoenix dinner planning, but the available source does not spell out vegetarian or spice-specific fit. Source: [OpenTable (independent source)](https://www.opentable.com/r/homme-thai-supper-club-phoenix).

- [Thai E-San (independent source)](https://thaiesanphx.com/menu) — Thai E-San on West Indian School Road in Phoenix lists dinner-style menu categories including curries, noodles, fried rice, specialties, and a dedicated vegetarian pad Thai on its menu; it also shows lunch specials separately, which helps establish that the restaurant serves full-day Thai dining rather than only lunch. This is a strong match for Thai dinner dining and offers visible vegetarian options, though the source does not quantify spice levels beyond spicy dish names. Source: [Thai E-San menu (independent source)](https://thaiesanphx.com/menu) and [Thai E-San menu page (independent source)](https://thaiesanphx.com/menu?dialogState=orderDetails&orderType=pickup).

- [Star of India (independent source)](https://www.starofindiaphoenix.com/menu.php) — Star of India in Ahwatukee Phoenix explicitly lists "Dinner Tue–Sun, 5–9 PM" on its official menu page and identifies itself as Punjabi and North Indian cuisine. That makes it a straightforward Phoenix dinner option and a strong match for an Indian-cuisine preference; the reviewed source does not, however, fully detail vegetarian breadth or spice customization. Source: [Star of India menu (independent source)](https://www.starofindiaphoenix.com/menu.php).

- [Marigold Maison (independent source)](https://marigoldmaison.com/menu/) — Marigold Maison in Phoenix describes itself as "casually elegant" and says its menu is full of Indian dishes, with a relaxed atmosphere, eclectic décor, and outdoor seating; it also claims recognition such as Phoenix New Times' best Indian restaurant mention and OpenTable Diners' Choice language on its site. This is a good fit for a casual-but-polished Indian dinner, though the source does not explicitly verify vegetarian or spice preferences. Source: [Marigold Maison menu (independent source)](https://marigoldmaison.com/menu/).

- [Dakshin (independent source)](https://dakshinaz.com/) — Dakshin in North Phoenix describes itself as an authentic Indian restaurant in Desert Ridge and highlights its menu around biryani, handi dishes, and "very spicy appetizers," including vegetarian items like Cilantro Creamy Gobi & Paneer 65. That makes it a strong Phoenix dinner candidate for Indian food with visible vegetarian and spice-friendly signals, though the source is more menu-focused than reservation-focused. Source: [Dakshin official site (independent source)](https://dakshinaz.com/).

Validation rejections: `[]`.

## LLM only final response

**Dining research**

- [Lom Wong (independent source)](https://guide.michelin.com/us/en/arizona/phoenix_2875757/restaurants?millesime=2025) — Lom Wong is a downtown Phoenix Thai restaurant that Michelin lists in Phoenix and The Infatuation highlights as one of the city’s best dinner spots, praising its family-style regional Thai cooking, patio setting, and wine list that pairs well with spicy dishes. That makes it a particularly strong fit for the user’s Thai preference and for a casual-but-high-quality dinner. ([guide.michelin.com (independent source)](https://guide.michelin.com/us/en/arizona/phoenix_2875757/restaurants?millesime=2025))

- [Latha (independent source)](https://guide.michelin.com/gb/en/arizona/phoenix_2875757/restaurant/latha?millesime=df548b) — Latha is a downtown Phoenix restaurant in the historic Silva House, and Michelin says it spotlights food of the African diaspora with both a three-course prix fixe and an à la carte menu; The Infatuation describes it as one of the coolest places for a weekend dinner. This is a strong overall-quality pick, especially if the user values a thoughtful dinner room and seasonal-feeling menu structure, though it is not a cuisine match for the saved Indian/Thai preference. ([guide.michelin.com (independent source)](https://guide.michelin.com/gb/en/arizona/phoenix_2875757/restaurant/latha?millesime=df548b))

- [Glai Baan (independent source)](https://guide.michelin.com/us/en/arizona/phoenix_2875757/restaurants?millesime=2025) — Glai Baan is a Phoenix Thai restaurant listed by Michelin, and Tripadvisor identifies it as Thai and vegetarian friendly in Phoenix’s 85016 area. Because it is a Michelin-listed Thai spot with vegetarian-friendly menu signals, it fits the user’s Thai and vegetarian-leaning preferences well; dinner suitability is supported indirectly by its inclusion among Phoenix’s dinner-worthy Thai recommendations rather than by posted hours in the sources I found. ([guide.michelin.com (independent source)](https://guide.michelin.com/us/en/arizona/phoenix_2875757/restaurants?millesime=2025))

- [Pizzeria Bianco (independent source)](https://guide.michelin.com/us/en/arizona/phoenix_2875757/restaurants?millesime=2025) — Pizzeria Bianco is a Phoenix restaurant that Michelin includes in its Phoenix selection, and The Infatuation calls it a long-time Arizona favorite that still stands out in the city’s best-restaurant conversation. It is not a cuisine-preference match, but it is a strong all-around quality option for dinner in Phoenix when the priority is a highly regarded, well-known restaurant. ([guide.michelin.com (independent source)](https://guide.michelin.com/us/en/arizona/phoenix_2875757/restaurants?millesime=2025))

Validation rejections: `[]`.

## Captures

[Timings](timing-breakdown.json) · [Verification](verification.json) · [Laya](laya.json) · [GLiNER](auto.json) · [LLM only](llm.json) · [Initial cold Laya](cold-laya.json)

![Auto Laya response](laya-answer.jpg)

![Auto GLiNER response](auto-answer.jpg)

![LLM-only response](llm-answer.jpg)
