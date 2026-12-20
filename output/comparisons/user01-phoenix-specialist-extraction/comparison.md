# Phoenix prompt: main + Dining, Auto versus LLM only

Exact prompt: `show me some dining venues in phoenix`. User: user01. Two separate new chats, one prompt in each. Both runs completed; no additional prompt replay or manually triggered evaluation was used.

Auto: prompt #10088, session `853add300f77133645cfc20736006113`, run `8cda35cc9e5607563d2a4ce71670ee15`. LLM only: prompt #10090, session `4c2afa9c125cabbee547b99dd0bc4c8e`, run `4a943c5230d1c603f3396beec4c1066d`.

Auto reached the persisted final answer in **36.57 s**, versus **56.66 s** for LLM only: **20.09 s / 35.5% shorter in this pair**. This is not a GLiNER-only speedup: task-brief wording, failed LLM-only task extraction, web research and generation also differed.

## What the main harness used

| Field | Auto: value / backend / confidence | LLM only: value / confidence |
|---|---|---|
| topics | ['Dining'] / gliner / 95.8% | ['Dining'] / 98.0% |
| intents | ['recommend'] / gliner / 96.4% | ['recommend'] / 91.0% |
| complexity | medium / gliner / 86.3% | low / 96.0% |
| memory_required | False / llm / 96.0% | False / 99.0% |
| memory_scopes | [] / llm / 93.0% | [] / 99.0% |
| subagents | ['dining'] / gliner / 95.5% | ['dining'] / 98.0% |
| dialogue_act | standalone_request / llm / 98.0% | standalone_request / 97.0% |

Main Auto retained the GLiNER city span `phoenix` [30,37), score 99.91%; LLM only extracted the same span, confidence 99%. Auto repaired only memory_required, memory_scopes and dialogue_act through the LLM. Context and research routing reused the hybrid result. LLM only used LLM analysis and LLM context/research routing.

Both modes delegated only to Dining. Main performed no duplicate dining web search. Neither made a reservation or Company inventory check. Both delivered research-only queries with Phoenix and party_size=2; the party size was explicitly traced to saved preference `preference.dining.reservations` (fact:101, source message 4172), not to the current prompt. The LLM-only brief additionally described dinner; its original proposed meal criterion was not in the final validated query.

GLiNER scores are uncalibrated model scores; LLM confidence is self-reported. The complexity disagreement (medium versus low) did not change routing.

## Memory actually supplied

Both hit **C1 Dining @ V23**, with the same eight L1 notes, seven L2 graph entries and eight dependency-note IDs. The selected profile string was empty in both bundles, so this comparison does not demonstrate use of L3 profile text. Dining received the same scoped bundle and passed the same eight note IDs to research. Preferences included Indian/Thai cuisine, vegetarian-friendly choices, casual venues with strong food, and the saved table-for-two preference. No additional specialist memory lookups were recorded.

Both chats started with one current prompt and no earlier current-session user turns. Authorized cross-conversation overlays differed (8 versus 6 events), so the full context was not frozen byte-for-byte. No memory was fabricated or forcibly refreshed for the benchmark.

## What Dining used

Auto invoked GLiNER for the delegated task and researched candidates. The task brief contained negative control instructions such as “Do not check availability”; the conservative semantic guard therefore sent all detected task spans to LLM repair. No task field was finally retained from GLiNER. The task repair retained Phoenix plus two incidental `availability` mentions as other_parameter spans. These were supplemental text, not authorized booking criteria.

Candidate extraction retained ten high-confidence GLiNER restaurant names (99.07–99.95%). The LLM assembled eligibility, descriptions, evidence quotes and sources for the retained names and reviewed uncertain additions. Nine structured candidates passed validation. One uncertain fragment, `d French` (59.72%), was not promoted as a restaurant.

LLM only confirmed gliner_allowed=false and gliner_used=false throughout Dining. Its task entity repair returned an empty output_text after 11.87 s and was marked partial. Dining continued from the validated main query and task brief, not from newly extracted task spans. Its candidate extraction completed through the LLM with nine accepted named candidates; candidate confidence was not requested/reported.

| Auto GLiNER candidate | Score | Validation |
|---|---:|---|
| Snooze, An A.M. Eatery | 99.07% | Rejected |
| The Vig | 99.30% | Accepted |
| Lux Central | 99.89% | Accepted |
| Match Market & Kitchen | 99.87% | Accepted |
| Tryst Café | 99.88% | Accepted |
| Gallo Blanco | 99.90% | Accepted |
| City of Spice | 99.91% | Accepted |
| The Market by Jennifer’s | 99.92% | Accepted |
| Lom Wong | 99.92% | Accepted |
| Matt’s Big Breakfast | 99.95% | Accepted |

LLM-only candidates: NADU, City of Spice, Dakshin, Thai E-San, LeDu Thai, Clever Koi, SFIZIO Italian Kitchen, Christo’s Ristorante, Nook Kitchen.

**Observed gaps:** (1) A negative control instruction in the generated task brief causes otherwise confident task facts to be re-extracted by the LLM. (2) LLM-only task repair returned blank structured output. (3) Auto’s extracted Snooze URL differed from the search-returned URL and was rejected, while the final raw research narrative still listed Snooze using the search-answer citation. Thus the structured accepted list (9) and rendered narrative (10) differed. These findings are recorded here; this comparison did not change code or rerun either prompt again.

## Full response-time breakdown

Times in seconds. Rows below are non-overlapping and sum to the persisted answer time. Memory/session residual includes uninstrumented setup/scheduling and is **not** a precise isolated Redis RTT. Candidate GLiNER time includes its internal service round trip. Tiny LLM-only local timings are gate/measurement overhead; no GLiNER call occurred.

| Stage | Auto | LLM only |
|---|---:|---:|
| Main classification / entities | 2.286 | 2.451 |
| Context resolution | 0.012 | 1.604 |
| Memory/session setup and scheduling residual | 0.197 | 0.212 |
| Research routing / preference plan | 0.106 | 3.699 |
| Main planning / tool selection | 0.714 | 1.012 |
| Task brief / dispatch | 1.383 | 2.551 |
| Dining task entity extraction | 6.524 | 11.869 |
| Dining planning | 2.131 | 3.625 |
| Dining web research | 13.064 | 15.411 |
| Dining candidate GLiNER / local-call overhead | 0.472 | 0.000 |
| Dining candidate LLM evidence extraction | 5.052 | 3.971 |
| Dining other overhead | 0.088 | 0.068 |
| Result return | 0.028 | 0.029 |
| Main continuation / composition / answer persistence | 4.512 | 10.154 |
| **Answer available** | **36.570** | **56.657** |
| **Post-answer summary work** | **1.967** | **2.708** |
| **Trace complete** | **38.537** | **59.366** |
| **Dining subtotal (already included above)** | **27.332** | **34.944** |

Main classification was only 0.165 s faster. Context resolution and research/preference routing were approximately 1.593 s and 3.593 s faster. Dining’s candidate-extraction stage was **slower** with GLiNER plus evidence repair (5.524 s versus 3.971 s). Dining task repair differed by 5.345 s, partly because the LLM-only attempt returned blank. Web research, planning and final generation explain the rest. Do not attribute the full 20.09 s difference to GLiNER.

## Captured answers

### auto

**Dining research**

Here are some supported Phoenix restaurant options that fit your current dining request, with an emphasis on casual places, strong food, and cuisines you’ve shown interest in:

- Lom Wong — downtown Phoenix. Best fit if you want standout Thai and regional Thai cooking; the restaurant itself says it’s rooted in Thai regional traditions, and Michelin describes it as serving “fiery, regional Thai dishes” family-style. Good match for your Thai preference and for shared, casual-but-serious dining. ([lomwongaz.com (independent source)](https://www.lomwongaz.com/?utm_source=openai))

- Matt’s Big Breakfast — downtown Phoenix. Strong fit for a casual, well-loved breakfast/lunch spot; the official site says it’s open daily from breakfast to dinner, and the menu highlights scratch-made breakfast staples. Best if you want an easygoing Phoenix classic rather than a formal dinner room. ([mattsbigbreakfast.com (independent source)](https://mattsbigbreakfast.com/?utm_source=openai))

- Gallo Blanco — downtown Phoenix, Historic Garfield District. Good fit if you want regional-influenced Mexican food in a neighborhood setting; the restaurant identifies itself as a downtown Phoenix spot and serves breakfast items such as breakfast burritos, with vegetarian and gluten-free modifications noted on the menu. ([galloblancocafe.com (independent source)](https://galloblancocafe.com/?utm_source=openai))

- City of Spice — Phoenix. Best fit if you want Indian/Pakistani food with vegetarian options; the restaurant says it brings traditional Indian vegetarian food to the community and describes itself as a halal Indian and पाकिस्तानी restaurant with regional specialties. This is the clearest match to your Indian/vegetarian preference from the sources I found. ([cityofspiceaz.com (independent source)](https://www.cityofspiceaz.com/?utm_source=openai))

- Tryst Café — Phoenix. Good fit for a casual, health-conscious meal with vegetarian and vegan choices; the official site says it offers something for everyone, including gluten-free, vegan, and vegetarian guests, and highlights organic breakfast/brunch specialties and scratch-made entrées. ([trystcafe.com (independent source)](https://trystcafe.com/?utm_source=openai))

- Lux Central — Phoenix. Good fit if you want a casual all-day café with broad meal coverage; Visit Phoenix describes it as a place with a full menu for breakfast, lunch, or dinner. ([visitphoenix.com (independent source)](https://www.visitphoenix.com/stories/post/top-places-to-get-coffee-in-phoenix/?utm_source=openai))

- Snooze, An A.M. Eatery — Phoenix. Best if you want breakfast/brunch with vegetarian support; the menu PDF shows vegetarian and American breakfast options. This is more breakfast-centric than dinner-oriented. ([wnam-cdn.menuweb.menu (independent source)](https://wnam-cdn.menuweb.menu/storage/media/companies_menu_pdf/114677471/snooze-an-am-eatery-phoenix-menu.pdf?utm_source=openai#page=2))

- Match Market & Kitchen — Phoenix. A useful all-day option with breakfast, lunch, and dinner; the menu source shows brunch items and vegetarian/gluten-free markers, which makes it a practical casual pick when you want flexibility. ([matchphx.com (independent source)](https://www.matchphx.com/images/menus/match_brunch_menu.pdf?utm_source=openai#page=1))

- The Vig — north Phoenix / Paradise Valley area of Phoenix. If you want a casual neighborhood spot with broad appeal, Axios reports the new location opened in north Phoenix and is part of the Valley favorite group. The report does not establish cuisine in detail, so I’d treat the food-style fit as general rather than cuisine-specific. ([axios.com (independent source)](https://www.axios.com/local/scottsdale/2026/12/10/the-vig-north-phoenix-paradise-valley-mall-restaurant-menu?utm_source=openai))

- The Market by Jennifer’s — downtown Phoenix. A good casual all-day café-style option; the FOX 10 piece says it offers grab-and-go breakfast and dinner, with lunch and dinner menus and French/Italian-inspired fare. This is a decent fit if you want a relaxed place with some Italian-leaning overlap. ([youtube.com (independent source)](https://www.youtube.com/watch?v=dLX1MBiEx_s&utm_source=openai))

If you want, I can next narrow this to just:
- Thai
- Indian
- Italian
- vegetarian-friendly
- breakfast spots in Phoenix

### llm

**Dining research**

Here are the strongest current dinner picks in Phoenix for a party of 2, weighted toward the preferences you shared: casual places with exceptional food, Indian and Thai cuisine, vegetarian-friendly menus, and medium-spice flexibility. I’m using current restaurant positioning and review summaries rather than checking reservations. ([opentable.com (independent source)](https://www.opentable.com/r/nadu-phoenix?utm_source=openai))

- NADU — best if you want contemporary Indian with a more elevated-but-still-casual dinner feel. Its official listing says it’s a casual-dining Indian/Contemporary Indian spot focused on India’s regional cuisines, with vegan and gluten-free options, and the menu page highlights regional dishes and spice-forward cooking. The current OpenTable notes also call it “innovative” and “good for special occasions,” which makes it a strong fit if you want something a bit more polished than a standard curry house. ([opentable.com (independent source)](https://www.opentable.com/r/nadu-phoenix?utm_source=openai))

- City of Spice — best if you want a straightforward, casual Indian dinner with clear vegetarian breadth. The restaurant positions itself around traditional Indian vegetarian food, with biryanis, curries, tandoori dishes, and vegetarian options, and it explicitly says it serves lunch and dinner. Its vegetarian page also says dishes are available in mild and spicy versions, which fits your medium-spice preference well. ([cityofspiceaz.com (independent source)](https://www.cityofspiceaz.com/?utm_source=openai))

- Dakshin — a good match for Indian dinner with an easy spice-range fit. The restaurant describes itself as an authentic Indian restaurant in North Phoenix and shows built-in spice guidance with “Gentle,” “Medium,” and “Hot” options, plus a “Vegetarian” menu path and clear menu organization. That makes it especially useful if you want to calibrate heat without having to guess. ([dakshinaz.com (independent source)](https://dakshinaz.com/?utm_source=openai))

- Thai E-San — one of the better Thai fits if you want flavor with some kick and vegetarian-friendly choices. The menu includes vegetarian Pad Thai, and an Arizona/local review source describes the place as prioritizing fresh ingredients and “dishes with a kick,” with northeastern Thai food and a friendly staff. That combination is a strong match for Thai cuisine plus adjustable spice. ([thaiesanphx.com (independent source)](https://thaiesanphx.com/menu?dialogState=orderDetails&orderType=pickup&utm_source=openai))

- LeDu Thai — a solid dinner choice for a more traditional Thai profile in downtown Phoenix. OpenTable describes it as Thai cuisine, casual dining, with rotating ingredients and dishes like vegetarian oyster mushroom larb and kao soi, and it says the restaurant aims to bring authentic Thai flavors to Phoenix through seasonal local ingredients and homemade recipes. If you want Thai but not a generic takeout-style menu, this is a good fit. ([opentable.com (independent source)](https://www.opentable.com/restaurant/profile/1399741?utm_source=openai))

- Clever Koi — best if you want an Asian-fusion dinner with broad appeal and a lively casual setting. OpenTable describes the menu as seasonally refined, with regions including Thailand, and notes steamed buns, house-made dumplings, progressive noodle dishes, cocktails, and a comfortable urban setting. This is less “classic Thai” and more modern, but it fits a casual dinner for two well. ([opentable.com (independent source)](https://www.opentable.com/r/clever-koi-phoenix?utm_source=openai))

- SFIZIO Italian Kitchen — a good Italian option if you want neighborhood-style dinner rather than formal fine dining. The restaurant positions itself as a neighborhood Italian kitchen built around food, family, and time together, and OpenTable labels it casual dining with a warm, relaxed room. That makes it a fit for the “casual but excellent” side of your preferences. ([opentable.com (independent source)](https://www.opentable.com/r/sfizio-italian-kitchen-phoenix?utm_source=openai))

- Christo’s Ristorante — a stronger choice if you want classic Italian in a more established, highly regarded Phoenix setting. The OpenTable listing says it promises fresh ingredients, impeccable service, and outstanding food, and it notes that it was featured in the New York Times as one of the best places to eat in Phoenix. If you want a more traditional Italian-restaurant experience, this is worth considering. ([opentable.com (independent source)](https://www.opentable.com/r/christos-ristorante-phoenix?utm_source=openai))

- Nook Kitchen — an additional Italian-leaning option if you want a modern dinner setting. OpenTable describes it as American-Italian cuisine in an elegant space and still classifies it as casual dining, so it can work well if you want Italian without going fully formal. ([opentable.com (independent source)](https://www.opentable.com/r/nook-kitchen-phoenix-reservations-phoenix?utm_source=openai))

If you want, I can next narrow this to just the top 3 based on one cuisine lane — Indian, Thai, or Italian — while keeping the same dinner-for-two criteria.

## Evidence

[Auto structured trace](auto.json) · [LLM-only structured trace](llm.json) · [Machine-readable timings](timing-breakdown.json)

![Auto Dining dashboard](auto-dining-dashboard.jpg)

![LLM-only Dining dashboard](llm-dining-dashboard.jpg)
