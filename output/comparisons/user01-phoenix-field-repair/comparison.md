# Phoenix prompt after field-level fallback repair

> show me some dining venues in phoenix

Both runs used user01 and a fresh chat, sequentially. The same model revision and 85% GLiNER threshold were used. No code or thresholds changed between these two runs.

## Measured comparison

| Measure | Auto | LLM only |
|---|---|---|
| Prompt | #10084 | #10086 |
| Analysis backend | GLiNER + field-level LLM repair | LLM only |
| Analysis time | 1.794 s | 2.442 s |
| Local analysis | 0.404 s | Bypassed |
| LLM analysis | 1.390 s · three fields | 2.442 s · full analysis |
| Completed answer | 32.045 s | 38.636 s |
| End including summary | 34.228 s | 40.656 s |
| Context routing | Assembled hybrid decision | LLM |
| Research routing | Assembled hybrid decision | LLM |
| Actual subagent | Dining, 20.322 s | Dining, 22.528 s |
| LTM context / cache | Dining C1, hit at head V23 | Dining C1, hit at head V23 |

## Final values and provenance

GLiNER values retain their original model scores. LLM values use self-reported confidence estimates. These scores are not calibrated or directly interchangeable probabilities.

| Field | Auto value | Auto source / confidence | LLM-only value | LLM-only confidence |
|---|---|---|---|---:|
| topics | Dining | gliner · 95.82% | Dining, Travel | 98.0% |
| intents | recommend | gliner · 96.45% | recommend | 95.0% |
| complexity | medium | gliner · 86.26% | low | 99.0% |
| memory_required | False | llm · 98.00% | False | 98.0% |
| memory_scopes | None | llm · 96.00% | None | 97.0% |
| subagents | dining | gliner · 95.51% | dining | 99.0% |
| dialogue_act | standalone_request | llm · 99.00% | standalone_request | 98.0% |
| city entity | phoenix | GLiNER · 99.91% | phoenix | 99.0% |

The Phoenix entity keeps its exact source span [30, 37), type, condition and original GLiNER confidence. The LLM repair schema did not include an entities field, so it could not re-extract or replace this city.

## What changed

- GLiNER topic Dining, intent recommend, complexity medium, subagent dining, and the Phoenix city entity were retained. The LLM could resolve only memory_required, memory_scopes and dialogue_act.
- The weak General fallback label was discarded because a specific Dining topic was already confident; it was not treated as a second real topic.
- Auto’s LLM repair output schema excluded locked heads. Field merging enforces those locks independently of model instructions. Partially confident lists preserve accepted labels; entity repairs cannot overwrite confident spans.
- Both context and research routing consumed the assembled Auto decision, avoiding duplicate full classification/router calls for this complete standalone task. The main answer harness and Dining research still use their normal LLMs.
- References, contradictions, uncertain entity types, negation and unknown-domain entity coverage route the affected fields for repair. Entity identity, dates, locations, citations, ownership, current preference precedence and action approval checks remain enforced.
- If repair fails, retained GLiNER fields remain recorded and unresolved values stay unknown; the existing semantic router can handle the request rather than using invented defaults.
- The change is shared by all users and topics. There is no Phoenix or user01 branch in the implementation.

## Observed responses

Both runs supplied Phoenix dining recommendations using user01’s saved Indian/Thai and vegetarian-friendly preferences. Neither requested reservation dates or party size before doing recommendation research. No reservation availability or booking was requested by the prompt.

## Validation

The focused context, memory inspection, recommendation, research ownership, task-brief and analysis run passed 125 checks and found one stale test fixture that bypassed the Service constructor. The fixture was updated for the analyzer dependency. A final targeted run passed all 24 checks, including the previously failing case and the 17 field-selection/override tests. Static Python/JavaScript and whitespace checks also passed. No separate DeepEval or AgentEvals rerun was manually triggered.

## Timing limits

Auto’s final answer arrived 6.59 s earlier (17.1% shorter) in this pair. This is a single live comparison, not a general performance guarantee. External research, provider latency and generation differ across runs. Completed-answer time is measured from application run creation to the persisted final assistant message, not time to first streamed token. Trace-end time includes subsequent summary work.

## Full saved answers

### Auto — hybrid

**Dining research**

Here are Phoenix dining venues that best match the supplied preferences for Indian/Thai food, vegetarian-friendly options, and a more casual-but-strong-food fit:

- Desi Street Bytes — This is a veg and vegan South Indian restaurant serving Phoenix and Chandler, and it specifically emphasizes traditional South Indian vegetarian and vegan food, including Banthi Bojanam meals. Best fit if you want regional Indian cooking and vegetarian-first dining. ([desistreetbytes.com (independent source)](https://desistreetbytes.com/?utm_source=openai))

- City of Spice — The restaurant describes itself as authentic Indian cuisine with traditional dishes, biryanis, curries, tandoori items, and flavorful vegetarian options. It also identifies as a vibrant halal Indian and Pakistani restaurant. Good fit for Indian food with plenty of vegetarian choices. ([cityofspiceaz.com (independent source)](https://www.cityofspiceaz.com/?utm_source=openai))

- Mantra Indian Cuisine — Mantra says its chefs prepare vegetarian, vegan, chicken, lamb, and seafood dishes, and that the menu is primarily Northern Indian. Strong fit for Indian cuisine with clear vegetarian coverage. ([azmantra.com (independent source)](https://azmantra.com/?utm_source=openai))

- NADU — NADU’s description emphasizes regional Indian cooking and a modern, progressive format; OpenTable also labels it casual dining. This is a strong fit if you want regional Indian food in a more casual setting. ([opentable.com (independent source)](https://www.opentable.com/r/nadu-phoenix?utm_source=openai))

- Star of India Indian Restaurant — The menu identifies Punjabi & North Indian cuisine, and it lists a vegetarian dinner with samosa, two vegetable curries, daal, rice, raita, naan, dessert, and tea or coffee. Good fit for North Indian food and vegetarian dining. ([starofindiaphoenix.com (independent source)](https://www.starofindiaphoenix.com/menu.php?utm_source=openai))

- Honest Indian Cuisine — The menu highlights South Indian dishes and explicitly notes vegan options. Good fit if you want South Indian food with vegetarian/vegan flexibility. ([honestphoenix.com (independent source)](https://honestphoenix.com/wp-content/uploads/2024/04/Honest-menu.pdf?utm_source=openai#page=7))

- Thai E-San — The menu includes a vegetarian Pad Thai and other Thai dishes. Good fit for Thai food with at least some vegetarian support. ([thaiesanphx.com (independent source)](https://thaiesanphx.com/menu?dialogState=orderDetails&orderType=pickup&utm_source=openai))

- BangRak — BangRak says it is inspired by Bangkok’s Bang Rak district and street-food culture, and it explicitly notes vegetarian and vegan choices. Good fit for Thai food with vegetarian-friendly options. ([bangrakaz.com (independent source)](https://bangrakaz.com/?utm_source=openai))

- The Wild Thaiger — The dinner menu includes vegetarian fresh rolls and other Thai dishes like green curry with vegetables. Good fit for Thai food where vegetarian items are clearly available. ([wildthaiger.com (independent source)](https://www.wildthaiger.com/dinner-menu?utm_source=openai))

- Lom Wong — Arizona PBS describes it as a Downtown Phoenix restaurant presenting cuisine from all over Thailand. Good fit if you want Thai cuisine with a broader regional lens. ([youtube.com (independent source)](https://www.youtube.com/watch?v=4Hv5N-o5sJw&utm_source=openai))

If you want, I can next narrow this to the best 5 for:
- vegetarian-first
- more casual
- Thai only
- Indian only
- regional/south Indian focus

### LLM only

**Dining research**

Here are the strongest Phoenix options I found for your criteria, weighted toward casual-but-high-quality dining, with vegetarian-friendly and medium-spice-friendly choices where the sources support them.

1. NADU — Phoenix / Desert Ridge  
   Cuisine: contemporary regional Indian, with dishes from across India, including Hyderabad biryani, Kerala curries, Delhi street snacks, and Goa-inspired flavors. The site says the menu can accommodate vegetarian, vegan, halal, and gluten-free diets. Atmosphere: business-casual, with lunch and dinner service. Review/positioning highlight: the restaurant emphasizes an authentic-yet-modern approach to Indian regional cooking, which makes it a strong fit for someone who likes Indian food and wants variety beyond the standard curry list. ([naduphoenix.com (independent source)](https://www.naduphoenix.com/?utm_source=openai))

2. City of Spice — Phoenix  
   Cuisine: Indian and Pakistani, with a strong vegetarian focus, plus biryanis, curries, tandoori dishes, and street-food items. Atmosphere: casual dining, described as chill and warm. Review highlights on the site emphasize bold flavors, generous portions, attentive service, and inclusive options including vegan and gluten-free meals. This is a very direct fit for Indian food lovers who want a relaxed setting. ([cityofspiceaz.com (independent source)](https://www.cityofspiceaz.com/?utm_source=openai))

3. LeDu Thai — Phoenix  
   Cuisine: authentic Thai with locally sourced ingredients; the menu page text highlights dishes like green papaya salad and a Southern Thai curry paste dish, which suggests a good range from bright, fresh plates to richer curries. Atmosphere: casual dining. Fit notes: the source does not explicitly label spice levels, but Thai curries, papaya salad, and street-food style dishes usually give you good medium-spice flexibility if you ask for it. ([opentable.com (independent source)](https://www.opentable.com/r/ledu-thai-phoenix?ot_marketing=true&utm_source=openai))

4. BangRak — Midtown Phoenix  
   Cuisine: Thai street food, with green curry, drunken noodles, Yen Ta Fo, Som Tum Thai, and Som Tum Pla Ra on the menu. Atmosphere: casual, energetic, food-first, rooted in Bangkok street culture. Fit notes: the site explicitly says it offers vegetarian dishes and vegan choices, making it a strong option if you want Thai food with a broader set of vegetarian-friendly picks. ([bangrakaz.com (independent source)](https://bangrakaz.com/?utm_source=openai))

5. Pita Jungle — Downtown Phoenix  
   Cuisine: Mediterranean/healthy casual, with hummus, falafel, shawarma, chopped salads, and pita-based dishes. Atmosphere: neighborhood feel in a restored historic building, with an outdoor patio bar in downtown Phoenix. Fit notes: official materials say Pita Jungle offers a variety of gluten-free-friendly and vegetarian/vegan options, so this is a good non-Indian/Thai casual choice when you want something lighter but still flavorful. ([pitajungle.com (independent source)](https://pitajungle.com/locations/downtown-phoenix/?utm_source=openai))

6. Pita Jungle — Uptown Phoenix  
   Cuisine: same Mediterranean-focused menu family, with hummus, crispy falafels, shawarma, and salads. Atmosphere: casual neighborhood spot with a relaxed feel. Fit notes: because the menu is broad and plant-forward, it works well as an easy vegetarian-friendly fallback when you want high-quality casual dining without spice-heavy food. ([pitajungle.com (independent source)](https://pitajungle.com/locations/uptown-phoenix/?utm_source=openai))

7. Rusconi’s American Kitchen — Phoenix  
   Cuisine: contemporary American with strong local influences and a wood-burning grill. Atmosphere: casual dining. Review highlight: the listing describes the food as inventive, high-quality, and consistently well prepared. This is a good non-ethnic “chef-driven casual” pick if you want exceptional food in a relaxed setting. ([opentable.com (independent source)](https://www.opentable.com/rusconis-american-kitchen/?utm_source=openai))

8. Ocotillo — Phoenix  
   Cuisine: not fully detailed in the source, but it is presented as a casual dining restaurant with a large patio and unique, high-quality food. Vegetarian fit: HappyCow reviewers specifically mention several delicious vegan options and vegetarian options that can be made vegan. Atmosphere: casual with a large patio. This looks especially good if you want a lively, flexible option with plant-based support. ([happycow.net (independent source)](https://www.happycow.net/reviews/ocotillo-phoenix-275163?utm_source=openai))

9. Flower Child — Phoenix  
   Cuisine: healthy casual. The TripAdvisor listing notes vegetarian, vegan, and gluten-free options. Review highlights mention fresh-made food and a clean restaurant with efficient service during lunch. Atmosphere: bright, health-focused casual dining. This is a solid choice if you want an easy, reliable vegetarian-friendly meal rather than a spice-forward one. ([tripadvisor.com (independent source)](https://www.tripadvisor.com/Restaurant_Review-g31310-d8847040-Reviews-Flower_Child-Phoenix_Arizona.html?utm_source=openai))

10. Palma — Phoenix  
    Cuisine/details: the source is lighter on cuisine specifics, but it clearly positions Palma as a casual dining spot with vegan options, brunch, patio seating, and a lively music-forward atmosphere. Fit note: this is less targeted to Indian/Thai preferences, but it can work if you want a casual, energetic evening with flexible menu options. ([opentable.com (independent source)](https://www.opentable.com/r/palma-phoenix?ot_source=dimhour&utm_source=openai))

Best matches for your stated preferences:
- Indian: NADU, City of Spice. ([cityofspiceaz.com (independent source)](https://www.cityofspiceaz.com/?utm_source=openai))
- Thai: LeDu Thai, BangRak. ([opentable.com (independent source)](https://www.opentable.com/r/ledu-thai-phoenix?ot_marketing=true&utm_source=openai))
- Vegetarian-friendly: NADU, City of Spice, BangRak, Pita Jungle, Flower Child, Ocotillo. ([cityofspiceaz.com (independent source)](https://www.cityofspiceaz.com/?utm_source=openai))
- Casual but high-food-quality: NADU, City of Spice, LeDu Thai, Rusconi’s American Kitchen, Ocotillo. ([naduphoenix.com (independent source)](https://www.naduphoenix.com/?utm_source=openai))

If you want, I can next narrow this to a shorter “top 5 for dinner” list, or split it into “best Indian,” “best Thai,” and “best vegetarian-friendly casual” picks.

## Evidence

- [Auto JSON](auto.json)
- [LLM-only JSON](llm.json)
