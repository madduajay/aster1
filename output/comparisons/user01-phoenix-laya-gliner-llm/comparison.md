# Phoenix: Auto Laya, Auto GLiNER and LLM only

Exact prompt: `show me some dining venues in phoenix`, user01. Each final mode ran once in a fresh chat on the same final implementation. Earlier diagnostic runs are excluded: #10110 failed because the separate Memory Service had not yet loaded the new mode; #10112 completed before a citation-subset correction. The latter capture is preserved in `diagnostic-before-citation-trim/`. Startup serialization, Memory Service support and native-confidence gating were corrected before these final runs.

## Implemented for all users

- Routing now offers Auto GLiNER (`auto`, unchanged default), Auto Laya (`laya`), and LLM only (`llm`). Mode selection persists per prompt and follows specialist/monitor tasks. LLM-only bypasses both local models; Auto Laya never invokes GLiNER.
- Laya runs locally on CPU using `laya==0.6.0` with the classic English `convaiinnovations/laya` checkpoint pinned to reviewed revision `55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851`. The optional Vega reader is not used. No prompt or memory is sent to Laya Studio. The existing OpenAI LLM handles uncertain fields and entity spans, as approved.
- All seven groups share Aster’s labels: topics, intents, complexity, memory_required, memory_scopes, subagents and dialogue_act. Binary decisions retain multi-label capability and keep individual choice sets small. Truncation, unsupported language, busy/loading/unavailable models and invalid responses fall back explicitly. Native confidence and option probability are stored separately. Gating uses the smaller; neither is claimed calibrated on Aster.
- Confident local fields remain locked during strict field-level LLM repair. Uncertain Laya topics also require specialist-routing review so a guessed Travel label cannot silently add a Travel delegation.
- Complete validated Dining/Travel briefs still skip GLiNER and extra LLM parsing in every mode. Research returns JSON directly; no post-research extraction step is reintroduced.
- The live comparison exposed whole-record rejection when one of several URLs was not repeated in the evidence paragraph. The final validator retains entry-owned, provider-verified cited URLs and drops unsupported extras, preserving valid venues and all identity/proximity/rating/route checks. The output policy is versioned to exclude older cached records.
- Model loading is serialized to avoid a Transformers lazy-import race; inference remains on dedicated bounded workers. The separate Memory Service now accepts the new mode. A consistent database backup was preserved before migration; all 17 original analysis rows were verified unchanged.

## Final results

| Metric | Auto Laya | Auto GLiNER | LLM only |
|---|---:|---:|---:|
| Answer ready | 34.931 s | 24.024 s | 34.267 s |
| Full trace including post-answer summary | 36.593 s | 25.737 s | 35.666 s |
| Dining subtotal | 16.991 s | 13.814 s | 18.318 s |
| Main prompt analysis | 3.658 s | 1.572 s | 2.139 s |
| Context resolver | 1.879 s | 0.012 s | 1.824 s |
| Research routing / preference planning | 3.765 s | 0.043 s | 3.432 s |
| Dining JSON research | 13.031 s | 11.679 s | 15.136 s |
| Local classification heads retained | 0 | 4 | 0 |
| Validated venues displayed | 7 | 8 | 6 |
| Specialist extra parsing calls | 0 | 0 | 0 |
| Post-research extraction calls | 0 | 0 | 0 |

Answer-ready time is server run creation to the persisted answer, not browser first-token latency. Each mode ran once; search results, answer length, provider/model timings and memory setup can differ. Overall response-time differences are not automatically classifier savings.

## What the local classifiers actually did

### Auto Laya

Prompt #10114. Final analysis backend: `llm`. Local heads retained: none.

GLiNER inference: 0.000 s; Laya inference: 1.630 s; classification LLM: 2.027 s.

Field provenance: `{"topics": "llm", "intents": "llm", "complexity": "llm", "memory_required": "llm", "memory_scopes": "llm", "subagents": "llm", "dialogue_act": "llm"}`.

Downstream routing: `{"context_resolver": {"backend": "llm", "reason": null}, "research_router": {"backend": "llm", "reason": "Full conversation and memory interpretation"}}`.

Final prediction: `{"topics": ["Dining"], "intents": ["recommend"], "complexity": "low", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.99, "intents": 0.93, "memory_scopes": 0.96, "subagents": 0.98, "complexity": 0.98, "memory_required": 0.97, "dialogue_act": 0.96}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10114, "start": 30, "end": 37, "confidence": 0.99, "condition": "stated", "name": null}]}`.
### Auto GLiNER

Prompt #10116. Final analysis backend: `hybrid`. Local heads retained: topics, intents, complexity, subagents.

GLiNER inference: 0.483 s; Laya inference: 0.000 s; classification LLM: 1.088 s.

Field provenance: `{"topics": "gliner", "intents": "gliner", "complexity": "gliner", "memory_required": "llm", "memory_scopes": "llm", "subagents": "gliner", "dialogue_act": "llm"}`.

Downstream routing: `{"context_resolver": {"backend": "hybrid", "reason": null}, "research_router": {"backend": "hybrid", "reason": "Source-checked field-level classification"}}`.

Final prediction: `{"topics": ["Dining"], "intents": ["recommend"], "complexity": "medium", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.9581979513168335, "intents": 0.9644677639007568, "complexity": 0.8626080751419067, "memory_required": 0.96, "memory_scopes": 0.99, "subagents": 0.9550533294677734, "dialogue_act": 0.98}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10116, "start": 30, "end": 37, "confidence": 0.9991476535797119, "condition": "stated", "name": null}]}`.
### LLM only

Prompt #10118. Final analysis backend: `llm`. Local heads retained: none.

GLiNER inference: 0.000 s; Laya inference: 0.000 s; classification LLM: 2.139 s.

Field provenance: `{"topics": "llm", "intents": "llm", "complexity": "llm", "memory_required": "llm", "memory_scopes": "llm", "subagents": "llm", "dialogue_act": "llm"}`.

Downstream routing: `{"context_resolver": {"backend": "llm", "reason": null}, "research_router": {"backend": "llm", "reason": "Full conversation and memory interpretation"}}`.

Final prediction: `{"topics": ["Dining"], "intents": ["recommend"], "complexity": "low", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.99, "intents": 0.95, "complexity": 0.98, "memory_required": 0.98, "memory_scopes": 0.99, "subagents": 0.99, "dialogue_act": 0.98}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10118, "start": 30, "end": 37, "confidence": 0.99, "condition": "stated", "name": null}]}`.

Laya’s local attempt and every native option probability remain in its capture and dashboard, including rejected/uncertain decisions. If all final fields are LLM-sourced, the Laya attempt saved no classification LLM work on this prompt. It added measured local inference time before fallback. Do not reduce the confidence gate merely to report a speedup. GLiNER gains can be credited only where its retained classifications remove or reduce actual later work. Web research/planning/generation timing differences are not credited to either local classifier.

## Complete timing breakdown

Rows sum to answer-ready time. Memory/session setup is a residual, not an isolated Redis RTT.

| Stage | Auto Laya | Auto GLiNER | LLM only |
|---|---:|---:|---:|
| Main prompt analysis | 3.658 | 1.572 | 2.139 |
| Main context resolver | 1.879 | 0.012 | 1.824 |
| Memory/session setup residual | 0.201 | 0.187 | 0.210 |
| Main research routing and preference planning | 3.765 | 0.043 | 3.432 |
| Main planning, brief and dispatch | 4.626 | 4.850 | 4.648 |
| Dining brief reuse | 0.000 | 0.000 | 0.000 |
| Dining planning | 3.876 | 2.079 | 3.130 |
| Dining JSON web research | 13.031 | 11.679 | 15.136 |
| Post-research extraction | 0.000 | 0.000 | 0.000 |
| Dining validation and other overhead | 0.084 | 0.056 | 0.053 |
| Result return | 0.032 | 0.027 | 0.029 |
| Main final continuation and composition | 3.779 | 3.520 | 3.666 |

## Auto Laya response

**Dining research**

- [Star of India (independent source)](https://www.starofindiaphoenix.com/menu.php) — Star of India in Ahwatukee Phoenix fits the Indian-cuisine request with a long-running Punjabi/North Indian menu, clearly marked vegetarian items, and dinner service Tue–Sun from 5–9 PM. The restaurant’s own menu highlights vegetarian options and classic curry/tandoor dishes, so it is a strong match for vegetarian-friendly Indian dining with adjustable spice. Atmosphere details are limited on the official page, but the offering reads as a traditional, full-service neighborhood Indian restaurant. Sources: https://www.starofindiaphoenix.com/menu.php, https://www.cityofspiceaz.com/

- [City of Spice (independent source)](https://www.cityofspiceaz.com/) — City of Spice in Phoenix is an Indian and Pakistani restaurant that says it serves aromatic biryanis, spicy curries, tandoori dishes, and flavorful vegetarian options, making it a strong vegetarian-friendly Indian pick with medium-to-hot spice potential. The official site describes it as vibrant, with warm hospitality and generous portions, which suggests an energetic casual-dining atmosphere rather than fine dining. Good fit if you want robust regional flavors and a broad menu. Sources: https://www.cityofspiceaz.com/, https://www.cityofspice.com/menu (unverified link)

- [Dakshin (independent source)](https://dakshinaz.com/) — Dakshin in Desert Ridge Phoenix is an authentic Indian restaurant with a dedicated vegetarian-oriented presentation on its site, including a clear menu and vegetarian callout. The restaurant positions itself for dining and catering, which suggests a sit-down, family-friendly format suitable for vegetarian Indian meals and spice levels that can likely be tuned to preference. Atmosphere is presented as polished and contemporary rather than street-food casual. Sources: https://dakshinaz.com/

- [Thai E-San (independent source)](https://thaiesanphx.com/menu?dialogState=orderDetails&orderType=delivery) — Thai E-San in Phoenix is a strong Thai option for medium spice because its menu includes explicitly spicy dishes and a vegetarian Pad Thai, and outside coverage says the restaurant is known for dishes with a kick. The official ordering menu shows broad Thai choices, while the review-style coverage suggests a friendly, no-fuss neighborhood spot where you can ask staff for guidance if you want spice moderated. This is a good fit for someone wanting Thai food that can be dialed toward medium heat with vegetarian choices. Sources: https://thaiesanphx.com/menu?dialogState=orderDetails&orderType=delivery, https://www.youtube.com/watch?v=MHNrlTOLFyA

- [BangRak (independent source)](https://bangrakaz.com/) — BangRak in Phoenix is a Thai street-food restaurant that says it is inspired by Bangkok’s Bang Rak district and that it offers vegetarian and vegan choices. That makes it a good fit for a lively Thai meal with flexibility for vegetarian diners, and the street-food framing suggests a more energetic, modern casual atmosphere. The official site does not clearly state spice levels, so medium spice is possible but not explicitly confirmed. Sources: https://bangrakaz.com/

- [Wild Thaiger (independent source)](https://www.wildthaiger.com/dinner-menu) — Wild Thaiger in Phoenix is a Thai restaurant whose dinner menu includes vegetarian fresh rolls and a spicy green curry, so it fits both vegetarian-friendly and medium-spice-leaning Thai dining. The menu also suggests a broad, dinner-focused Thai offering, which usually works well for a full restaurant meal rather than a quick takeout-only stop. Atmosphere is not deeply described on the menu page, but the restaurant presents itself as a full-service Thai dinner spot. Sources: https://www.wildthaiger.com/dinner-menu

- [North Italia (independent source)](https://wnam-cdn.menuweb.menu/storage/media/companies_menu_pdf/114792739/north-italia-phoenix-menu.pdf#page=8) — North Italia in Phoenix is an Italian option with a published menu that includes a vegetarian section, making it a dependable pick for vegetarian-friendly Italian dining. The brand’s menu presentation points to a polished, contemporary Italian restaurant atmosphere rather than a red-sauce-only trattoria. Spice level is not a major theme for Italian cuisine here, but it can work well for a mixed-cuisine shortlist where one restaurant should cover Italian preferences. Sources: https://wnam-cdn.menuweb.menu/storage/media/companies_menu_pdf/114792739/north-italia-phoenix-menu.pdf#page=8

Rejected records: `[]`.

## Auto GLiNER response

- Dining: availability could not be checked.

**Dining research**

- [Pizzeria Bianco (independent source)](https://www.phoenixtourism.org/best-restaurants-in-phoenix/) — Pizzeria Bianco in downtown Phoenix is a landmark pizza destination and a strong fit for a casual-but-highly regarded meal; Phoenix Tourism highlights it as the city’s most famous restaurant and notes its acclaimed wood-fired pies and James Beard recognition. Source: [Phoenix Tourism (independent source)](https://www.phoenixtourism.org/best-restaurants-in-phoenix/) and [Eater Phoenix (independent source)](https://phoenix.eater.com/maps/best-restaurants-phoenix-arizona).

- [Tratto (independent source)](https://www.phoenixtourism.org/best-restaurants-in-phoenix/) — Tratto is an Italian restaurant in Phoenix that Phoenix Tourism describes as a modern Italian spot, and Eater Phoenix includes it among the city’s best restaurants. It matches a preference for Italian cuisine and a more food-focused dining experience. Source: [Phoenix Tourism (independent source)](https://www.phoenixtourism.org/best-restaurants-in-phoenix/) and [Eater Phoenix (independent source)](https://phoenix.eater.com/maps/best-restaurants-phoenix-arizona).

- [Lom Wong (independent source)](https://www.youtube.com/watch?v=4Hv5N-o5sJw) — Lom Wong is a Downtown Phoenix Thai restaurant that local coverage describes as serving cuisine from all over Thailand, with a gathering-friendly dining room and a focus on authentic flavors. That makes it a strong match for Thai cuisine and a more regional, experience-driven meal. Source: [Check, Please! Arizona on YouTube (independent source)](https://www.youtube.com/watch?v=4Hv5N-o5sJw) and [Eater Phoenix (independent source)](https://phoenix.eater.com/maps/best-restaurants-phoenix-arizona).

- [Thai E-San (independent source)](https://thaiesanphx.com/) — Thai E-San in Midtown Phoenix says it has served the city since 2011 and specializes in the fresh, bold flavors of northeastern Thailand, with curries, noodle dishes, fried rice, and a vegetarian pad Thai at lunch. It is a strong fit for Thai cuisine and vegetarian-friendly ordering. Source: [Thai E-San official site (independent source)](https://thaiesanphx.com/) and [Eater Phoenix (independent source)](https://phoenix.eater.com/maps/best-restaurants-phoenix-arizona).

- [BangRak (independent source)](https://bangrakaz.com/) — BangRak is a brand-new Thai restaurant in Phoenix inspired by Bangkok’s Bang Rak district and its street-food culture; its official site also highlights vegetarian dishes and vegan choices. It fits a Thai-leaning, casual dining request well. Source: [BangRak official site (independent source)](https://bangrakaz.com/) and [Eater Phoenix (independent source)](https://phoenix.eater.com/maps/best-restaurants-phoenix-arizona).

- [Mantra Indian Cuisine (independent source)](https://azmantra.com/) — Mantra Indian Cuisine in Phoenix presents itself as Northern Indian-focused and says its chefs prepare vegetarian, vegan, chicken, lamb, and seafood dishes. That makes it a solid option for Indian cuisine and vegetarian-friendly dining. Source: [Mantra Indian Cuisine official site (independent source)](https://azmantra.com/) and [Eater Phoenix (independent source)](https://phoenix.eater.com/maps/best-restaurants-phoenix-arizona).

- [City of Spice (independent source)](https://www.cityofspiceaz.com/) — City of Spice in Phoenix says it was established to bring traditional Indian vegetarian food to the local community, and its site also describes the restaurant as a halal Indian and Pakistani spot. It is a strong match if you want Indian food with a vegetarian emphasis. Source: [City of Spice official site (independent source)](https://www.cityofspiceaz.com/) and [Phoenix Vegetarian guide (independent source)](https://www.visitphoenix.com/stories/post/vegetarian-in-phoenix/).

- [Thai Basil (independent source)](https://thaibasil-phoenix.com/) — Thai Basil’s Phoenix site describes the restaurant as fine Thai cuisine, and another official ordering site notes it is in Phoenix, Arizona. It is a straightforward option for Thai food if you want a more classic Thai restaurant rather than a fusion concept. Source: [Thai Basil official site (independent source)](https://thaibasil-phoenix.com/) and [Thai Basil ordering site (independent source)](https://www.orderthaibasilahwatukee.com/).

Rejected records: `[]`.

## LLM only response

**Dining research**

- [Feel in India (independent source)](https://phoenix.eater.com/venue/115995/feel-in-india) — Feel in India is a small, counter-service Phoenix spot in a halal-market setting at 3514 North 24th Street; Eater describes it as a tiny gem with just a few tables, and highlights fragrant Hyderabadi chicken dum biryani with deep flavor and caramelized onions, making it a strong casual choice for spice-forward Indian food and vegetarian-friendly ordering nearby in the same corridor. Sources: https://phoenix.eater.com/venue/115995/feel-in-india and https://phoenix.eater.com/maps/best-indian-restaurants-food-phoenix.

- [Nook Kitchen (independent source)](https://www.opentable.com/r/nook-kitchen-phoenix-reservations-phoenix) — Nook Kitchen is a Phoenix Italian-American option at 4231 E Indian School Rd that Eater/OpenTable describe as serving American-Italian cuisine with vegetarian, vegan, and gluten-free fare, plus wood-fired pizza; that makes it a flexible casual pick for mixed diets and an easy fit for a relaxed meal focused on pizza and pasta. Sources: https://www.opentable.com/r/nook-kitchen-phoenix-reservations-phoenix and https://phoenix.eater.com/maps/best-restaurants-phoenix-arizona.

- [Chilte (independent source)](https://phoenix.eater.com/maps/best-restaurants-phoenix-arizona) — Chilte is one of Phoenix’s most original dining rooms, with Eater noting its farmers-market and food-truck roots and chef-driven approach; Visit Phoenix frames it within the city’s Sonoran/regional food story, with ingredients like nopales, chiltepin chiles, and heirloom corn appearing in the broader local regional-cooking conversation. This is a strong choice if you want inventive regional cooking in a lively, distinctive room. Sources: https://phoenix.eater.com/maps/best-restaurants-phoenix-arizona and https://www.visitphoenix.com/things-to-do/restaurants/cuisine-types/sonoran-food/.

- [Lom Wong (independent source)](https://www.youtube.com/watch?v=4Hv5N-o5sJw) — Lom Wong is a downtown Phoenix Thai restaurant that Arizona PBS describes as presenting cuisine from all over Thailand, with an emphasis on people gathering and eating together in a flavorful, authentic setting; that makes it a notable pick for Thai food with depth rather than a generic menu. Its regional focus aligns well with diners who want medium-spice, shareable Thai cooking. Source: https://www.youtube.com/watch?v=4Hv5N-o5sJw.

- [Dahlia Tapas Tequila & Wine (independent source)](https://www.dahliatapas.com/) — Dahlia Tapas Tequila & Wine is a Phoenix Spanish tapas venue that explicitly says it is fully ADA-accessible and offers several vegan and vegetarian dishes, with much of the menu naturally gluten-free. While not Indian or Thai, it is a good casual-to-upscale option for a mixed group that wants shareable plates and broad dietary flexibility. Source: https://www.dahliatapas.com/.

- [Roosevelt (independent source)](https://therooseveltphx.com/) — Roosevelt in central Phoenix is presented by the restaurant itself as ‘comfortable and sexy’ and ‘romantic,’ with music and the arts at the heart of the experience; that makes it a good atmosphere-first pick when you want a quieter, date-night-leaning room rather than cuisine specificity. Source: https://therooseveltphx.com/.

Rejected records: `[{"name": "Kai Restaurant", "reason": "Candidate name is absent from the research prose"}, {"name": "Feringhee Modern Indian Cuisine", "reason": "Candidate name is absent from the research prose"}]`.

## Verification

135 initial integration/regression checks passed; 108 classifier, context, mode and specialist checks passed after native-confidence correction; 47 targeted startup/mode checks and 97 classifier/evidence checks passed after the related fixes. JavaScript syntax and whitespace checks passed. Native offline loading verified both models in the same process. The Memory HTTP test verifies owned Laya context resolution. All final accepted names exactly match final rendered lists, specialist payload modes match their parents, complete briefs skip extra parsing, and no post-research extraction calls occur. No manual DeepEval/AgentEvals batch was triggered.

[Verification](verification.json) · [Timing data](timing-breakdown.json) · [Laya trace](laya.json) · [GLiNER trace](auto.json) · [LLM trace](llm.json)

![Laya analysis dashboard](laya-analysis-dashboard.jpg)

![Auto Laya response](laya-answer.jpg)

![Auto GLiNER response](auto-answer.jpg)

![LLM-only response](llm-answer.jpg)

## GLiNER attribution in this final pair

The observed GLiNER-versus-LLM-only gap was 10.243 seconds. Of that, 5.769 seconds was in main prompt analysis, context resolution and research routing combined. The context and research adapters avoided two LLM calls; prompt analysis still made one field-repair LLM call in Auto GLiNER, so its faster analysis is reduced work, not an eliminated call. The rest of the end-to-end gap was in research, planning and other timing differences and is not attributed to GLiNER. Auto Laya retained zero local classification groups, avoided neither routing call and added 1.630 seconds of local inference before full LLM fallback. This is one-prompt evidence, not an accuracy or causal speed guarantee.

Observed presentation limitation: the Auto GLiNER answer included an unnecessary “availability could not be checked” line even though the saved task was research-only and no Company availability call occurred. Its classifications remained Dining/recommend; this comparison does not claim an independently judged quality score for any response.
