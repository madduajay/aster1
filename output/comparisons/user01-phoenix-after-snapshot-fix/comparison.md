# Phoenix comparison after ready-snapshot serving

Exact prompt: `show me some dining venues in phoenix`, user01. Each comparison mode was executed in a separate fresh chat with current user memory. These are new live executions, not evaluations or frozen historical replays. No implementation changes were made during the comparison.

## Full response times

| Metric | Auto Laya | Auto GLiNER | LLM only |
|---|---:|---:|---:|
| Answer ready | 27.381 s | 26.997 s | 32.624 s |
| Run trace including post-answer summary | 29.045 s | 28.554 s | 34.321 s |
| Local inference | 0.807 s | 0.333 s | 0.000 s |
| Classification LLM / repair | 2.691 s | 1.342 s | 2.573 s |
| Classification + context + research routing | 3.608 s | 1.726 s | 7.523 s |
| Dining subtotal | 17.031 s | 17.267 s | 15.173 s |

Answer-ready time is server run creation to the saved final response. The full trace also includes post-answer session summarization. Browser first-token/network-render latency was not measured.

## What was actually retained and repaired

### Auto Laya

Prompt #10138; backend `hybrid`.

Local retained values: `{"topics": {"value": ["Dining"], "scores": {"Dining": 0.9983}}, "intents": {"value": ["recommend"], "scores": {"recommend": 0.8852}}, "subagents": {"value": ["dining"], "scores": {"dining": 0.9293}, "confidence": 0.9293}}`.

Fields requested from LLM: `["intents", "complexity", "memory_required", "memory_scopes", "dialogue_act", "topics", "entities"]`. Topics/intents already retained locally are read-only; an LLM coverage check supplies only uncertain additions.

Entity provenance: `[{"type": "city", "source_message": 10138, "start": 30, "end": 37, "backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported", "condition_backend": "llm"}]`.

Final classification: `{"topics": ["Dining"], "intents": ["recommend"], "complexity": "low", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.98, "intents": 0.8852, "memory_scopes": 0.96, "subagents": 0.9293, "complexity": 0.99, "memory_required": 0.95, "dialogue_act": 0.98}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10138, "start": 30, "end": 37, "confidence": 0.99, "condition": "stated", "name": null}]}`.

Downstream stages: `{"context_resolver": {"backend": "hybrid", "reason": null}, "research_router": {"backend": "hybrid", "reason": "Source-checked field-level classification"}}`.
### Auto GLiNER

Prompt #10140; backend `hybrid`.

Local retained values: `{"topics": {"value": ["Dining"], "scores": {"Dining": 0.9581979513168335}, "confidence": 0.9581979513168335}, "intents": {"value": ["recommend"], "scores": {"recommend": 0.9644677639007568}, "confidence": 0.9644677639007568}, "complexity": {"value": "medium", "scores": {}, "confidence": 0.8626080751419067}, "subagents": {"value": ["dining"], "scores": {"dining": 0.9550533294677734}, "confidence": 0.9550533294677734}}`.

Fields requested from LLM: `["memory_required", "memory_scopes", "dialogue_act"]`. Topics/intents already retained locally are read-only; an LLM coverage check supplies only uncertain additions.

Entity provenance: `[{"type": "city", "source_message": 10140, "start": 30, "end": 37, "backend": "gliner", "score_type": "model_score_uncalibrated", "confidence": 0.9991476535797119, "condition_backend": "gliner"}]`.

Final classification: `{"topics": ["Dining"], "intents": ["recommend"], "complexity": "medium", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.9581979513168335, "intents": 0.9644677639007568, "complexity": 0.8626080751419067, "memory_required": 0.96, "memory_scopes": 0.94, "subagents": 0.9550533294677734, "dialogue_act": 0.98}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10140, "start": 30, "end": 37, "confidence": 0.9991476535797119, "condition": "stated", "name": null}]}`.

Downstream stages: `{"context_resolver": {"backend": "hybrid", "reason": null}, "research_router": {"backend": "hybrid", "reason": "Source-checked field-level classification"}}`.
### LLM only

Prompt #10142; backend `llm`.

Local retained values: `{}`.

Fields requested from LLM: `["topics", "intents", "complexity", "memory_required", "memory_scopes", "subagents", "dialogue_act", "entities"]`. Topics/intents already retained locally are read-only; an LLM coverage check supplies only uncertain additions.

Entity provenance: `[{"type": "city", "source_message": 10142, "start": 30, "end": 37, "backend": "llm", "condition_backend": "llm", "confidence": 0.99, "score_type": "llm_self_reported"}]`.

Final classification: `{"topics": ["Dining"], "intents": ["recommend"], "complexity": "low", "memory_required": false, "memory_scopes": [], "subagents": ["dining"], "dialogue_act": "standalone_request", "confidence": {"topics": 0.99, "intents": 0.93, "complexity": 0.98, "memory_required": 0.97, "memory_scopes": 0.96, "subagents": 0.99, "dialogue_act": 0.98}, "entities": [{"type": "city", "text": "phoenix", "source_message": 10142, "start": 30, "end": 37, "confidence": 0.99, "condition": "stated", "name": null}]}`.

Downstream stages: `{"context_resolver": {"backend": "llm", "reason": null}, "research_router": {"backend": "llm", "reason": "Full conversation and memory interpretation"}}`.

In all comparison runs, main delegated only to Dining. Dining inherited the selected mode and reused the complete validated brief: zero repeated local parsing and zero extra parsing LLM calls. Its planning and web research still used LLMs and returned candidate JSON directly. Post-research extraction calls were zero. Only validated candidate names appear in the final response. Brief reuse and direct JSON research benefit every mode and are not credited to either classifier.

## Savings attributable to classifier-related work

| Observed difference versus LLM only (positive = faster) | Auto Laya | Auto GLiNER |
|---|---:|---:|
| Classification alone | -0.925 s | +0.898 s |
| Classification + context + research routing | +3.916 s | +5.798 s |
| Whole answer time | +5.243 s | +5.627 s |

Structural evidence: both Auto modes still made one logical classification/field-repair LLM call. They avoided 1 context-router and 1 research-router LLM calls in the Laya run, and 1 plus 1 respectively in the GLiNER run. The classifier-related row subtracts local inference and repair overhead as well as the later routing work. It is the relevant observed latency comparison, not a claim that every second of the overall difference came from the local model. One execution per mode cannot establish a causal average; model/provider timings vary. Token or monetary savings were not instrumented.

## Memory refresh verification and comparison limits

| Comparison run | Cache hit | Publication head | Selected contexts |
|---|---|---:|---|
| Auto Laya | True | 33 | `[{"version": 33, "context_label": "C1", "label": "Dining", "cache_hit": true}]` |
| Auto GLiNER | True | 33 | `[{"version": 33, "context_label": "C1", "label": "Dining", "cache_hit": true}]` |
| LLM only | True | 34 | `[{"version": 34, "context_label": "C1", "label": "Dining", "cache_hit": true}]` |

Snapshot serving is active. For each mode, verification.json includes the last publication-read diagnostic (which may belong to the earlier cache fill when the prompt is a Redis hit). No snapshot build is attributed to this prompt solely from historical fill metadata.

Auto Laya (#10138) and Auto GLiNER (#10140) used the same V33 profile, notes and graph payload. LLM only (#10142) used V34 after D1 published during the comparison. All three received the same eight L1 note records; V34 changed the L3 summary and selected L2 edges. Consequently the whole-response measurements are live observations, not an identical-memory benchmark. Both Auto modes avoided one context-router and one research-router LLM call; those call reductions are directly recorded. Saved memory and uncovered historical turns remained live and could change between runs. This is not a frozen-input benchmark. The specialist payload note IDs and memory fingerprints are in verification.json for comparison. Candidate counts/answer lengths and web research work can differ and affect total response time.

## Complete stage breakdown

Rows sum to answer-ready time. The session/memory row is residual setup time, not an isolated Redis network round trip. Dining overhead includes deterministic validation and other uninstrumented specialist work.

| Stage | Auto Laya | Auto GLiNER | LLM only |
|---|---:|---:|---:|
| Prompt classification and repair | 3.498 | 1.675 | 2.573 |
| Context resolver | 0.013 | 0.013 | 1.234 |
| Session and memory preparation residual | 0.194 | 0.197 | 0.218 |
| Research routing and preference brief | 0.097 | 0.038 | 3.717 |
| Main planning, task brief and dispatch | 2.654 | 2.998 | 5.649 |
| Dining brief reuse | 0.000 | 0.000 | 0.000 |
| Dining planning | 1.794 | 2.199 | 2.808 |
| Dining JSON web research | 15.193 | 15.034 | 12.327 |
| Post-research extraction | 0.000 | 0.000 | 0.000 |
| Dining validation and other overhead | 0.045 | 0.034 | 0.038 |
| Result return | 0.029 | 0.019 | 0.028 |
| Main continuation and final response | 3.865 | 4.790 | 4.033 |

## Auto Laya final response

**Dining research**

- [NADU (independent source)](https://www.naduphoenix.com/) — NADU is a North Phoenix Indian restaurant at 21001 N Tatum Blvd Ste 40-1360, Phoenix, AZ 85050, and its own site says the menu is curated around authentic yet contemporary Indian cooking with fresh, locally sourced ingredients and that it can accommodate vegetarian, vegan, halal, and gluten-free diets. That makes it a strong fit for a casual, food-first Indian option in Phoenix: https://www.naduphoenix.com/ and https://www.opentable.com/r/nadu-phoenix

- [BangRak (independent source)](https://bangrakaz.com/) — BangRak is a Midtown Phoenix Thai restaurant whose official site describes it as inspired by Bangkok’s Bang Rak district and street-food culture, with a casual space, craft cocktails, and vegetarian and vegan choices. That combination fits a relaxed Phoenix dinner or lunch pick with clear vegetarian-friendly Thai options: https://bangrakaz.com/

- [Thai E-San (independent source)](https://thaiesanphx.com/) — Thai E-San is a Phoenix Thai restaurant at 616 W Indian School Rd, Phoenix, AZ 85013, and its official site describes it as serving fresh Thai food with a casual comfort setting, vegan options, dine-in service, and a welcoming space for locals and visitors. Its own materials and local coverage also emphasize northeastern Thai flavors and dishes with a kick, which aligns well with a casual, flavorful Thai choice in Phoenix: https://thaiesanphx.com/ and https://azpbs.org/checkplease/2025/03/thai-e-san-a-little-spice-in-your-life/

- [Lom Wong (independent source)](https://www.opentable.com/r/lom-wong-phoenix) — Lom Wong is a downtown Phoenix Thai restaurant at 218 E Portland St, Phoenix, AZ 85004, and its restaurant listings describe it as a casual-dress place serving regional, homestyle Thai dishes from several parts of Thailand, with family-style service and dietary-friendly options such as vegan and gluten-free choices. That makes it a strong Phoenix pick for regional Thai cooking with a more distinctive, chef-driven profile: https://www.opentable.com/r/lom-wong-phoenix and https://phoenix.eater.com/venue/93718/lom-wong

- [Desi Street Bytes (independent source)](https://desistreetbytes.com/) — Desi Street Bytes is a Phoenix-area South Indian vegetarian and vegan restaurant that describes itself as a fast-casual, authentic veg-and-vegan South Indian spot serving Phoenix and Chandler. For a casual Phoenix dining option with a strong vegetarian focus and South Indian regional cooking, its official site is a direct match: https://desistreetbytes.com/

- [City of Spice (independent source)](https://www.cityofspiceaz.com/) — City of Spice in Phoenix describes itself as a gateway to authentic Indian cuisine and says it was established to bring traditional Indian vegetarian food to the local community. It also presents itself as casual dining, so it fits well if the goal is a relaxed Phoenix Indian restaurant with vegetarian emphasis: https://www.cityofspiceaz.com/

- [Thai Basil (independent source)](https://www.orderthaibasilahwatukee.com/) — Thai Basil’s Phoenix ordering site describes the restaurant as authentic Thai cuisine in Phoenix with casual dining, good for groups and kids, plus vegan and vegetarian options. That makes it a practical casual Thai choice in Phoenix when vegetarian-friendly dishes matter: https://www.orderthaibasilahwatukee.com/

Validation rejections: `[{"name": "LeDu Thai Restaurant", "reason": "Candidate name is absent from the research prose"}]`.

## Auto GLiNER final response

**Dining research**

- [City of Spice (independent source)](https://www.cityofspiceaz.com/) — City of Spice in Phoenix is a casual Indian and Pakistani restaurant at 2945 E Bell Rd that says it was established to bring traditional Indian vegetarian food to the local community; its site also highlights vegan and gluten-free options, which fits a vegetarian-friendly, casual-dining preference. ([cityofspiceaz.com (independent source)](https://www.cityofspiceaz.com/))

- [Mantra Indian Cuisine (independent source)](https://azmantra.com/) — Mantra Indian Cuisine is in Phoenix at 1609 E Bell Road #B4 and says its chefs prepare vegetarian, vegan, chicken, lamb, and seafood dishes rooted primarily in Northern India; the site also says it is suitable for a quick lunch or an evening out. That makes it a good Phoenix option for Indian food with broad vegetarian coverage. ([azmantra.com (independent source)](https://azmantra.com/))

- [Thai Basil (independent source)](https://www.orderthaibasilahwatukee.com/) — Thai Basil’s Phoenix site says it serves authentic Thai cuisine and notes lots of vegetarian options, which aligns well with the user’s Thai-and-vegetarian-friendly preference. The business is presented as a Phoenix restaurant, with separate Phoenix menu materials also listing a Downtown Phoenix location. ([orderthaibasilahwatukee.com (independent source)](https://www.orderthaibasilahwatukee.com/))

- [SFIZIO Italian Kitchen (independent source)](https://sfizioitalian.com/) — SFIZIO Italian Kitchen in Phoenix describes itself as an authentic Italian scratch-kitchen started by Chef Rocco Pezzano and says the menu is inspired by the Calabria region of Italy. That gives it a strong regional-Italian fit for someone who likes Italian and regional cooking traditions. ([sfizioitalian.com (independent source)](https://sfizioitalian.com/))

- [Dakshin (independent source)](https://dakshinaz.com/) — Dakshin in North Phoenix / Desert Ridge presents itself as an authentic Indian restaurant and explicitly highlights vegetarian service and a clear menu. This is a strong Phoenix match for Indian cuisine with vegetarian-friendly options. ([dakshinaz.com (independent source)](https://dakshinaz.com/))

- [Star of India (independent source)](https://www.starofindiaphoenix.com/menu.php) — Star of India in Ahwatukee Phoenix says it is a family-run Punjabi and North Indian kitchen serving the Phoenix valley for more than three decades, and its menu includes vegetarian items such as Gulab Jamun. It is a credible Phoenix Indian option with established local presence. ([starofindiaphoenix.com (independent source)](https://www.starofindiaphoenix.com/menu.php))

- [BangRak (independent source)](https://bangrakaz.com/) — BangRak in Midtown Phoenix says it is a brand-new Thai restaurant inspired by Bangkok’s Bang Rak street-food culture, and its site notes vegetarian and vegan choices. This is a good Phoenix Thai option when you want lively, food-forward Thai dining with plant-based flexibility. ([bangrakaz.com (independent source)](https://bangrakaz.com/))

- [Thai E-San (independent source)](https://thaiesanphx.com/) — Thai E-San in Midtown Phoenix says it has served Phoenix since 2011 and focuses on northeastern Thai flavors; its site also lists vegetarian pad Thai, and a Phoenix TV feature says the restaurant is known for dishes with a kick. That supports it as a Phoenix Thai choice with vegetarian-friendly coverage. ([thaiesanphx.com (independent source)](https://thaiesanphx.com/))

Validation rejections: `[{"name": "Avanti Restaurant & Caterers of Distinction", "reason": "Candidate name is absent from the research prose"}]`.

## LLM only final response

**Dining research**

- [Christo's Ristorante (independent source)](https://christosristorante.com/) — Christo's Ristorante in Phoenix is a long-running Italian restaurant with an intimate, cozy dining room that the restaurant describes as suitable for romantic dates; Arizona Restaurant Week also notes it can accommodate vegetarian and other special diets. That combination makes it a strong fit for an exceptional, quieter, date-night-leaning Italian meal with vegetarian support. Sources: [Christo's official site (independent source)](https://christosristorante.com/), [Arizona Restaurant Week listing (independent source)](https://arizonarestaurantweek.com/listing/christos-ristorante/), [OpenTable profile (independent source)](https://www.opentable.com/r/christos-ristorante-phoenix).

- [Avanti (independent source)](https://www.opentable.com/r/avanti-phoenix) — Avanti in Phoenix is an Italian restaurant with a quoted OpenTable description emphasizing candlelight and a quiet atmosphere, which aligns well with a casual-but-possibly-romantic setting. OpenTable identifies it as Italian, and Pearl notes vegetarian-friendly options; the fit for medium spice is unknown from the sources, but the atmosphere and cuisine match well. Sources: [OpenTable profile (independent source)](https://www.opentable.com/r/avanti-phoenix), [Pearl restaurant profile (independent source)](https://joinpearl.co/restaurants/phoenix/avanti).

- [Tutti Santi by Nina (independent source)](https://www.opentable.com/tutti-santi) — Tutti Santi by Nina in Phoenix is described by OpenTable as a traditional Italian family restaurant, with vegetarian/vegan category support on the listing. That makes it a plausible fit for someone seeking regional-tradition Italian cooking with vegetarian-friendly choices; the sources do not clearly establish a quiet or romantic room, so that part is unknown. Source: [OpenTable profile (independent source)](https://www.opentable.com/tutti-santi).

- [Nook Kitchen (independent source)](https://nookkitchen.com/) — Nook Kitchen in Phoenix is an Italian restaurant whose official site says it uses a Napoli oven from Italy and a seasonal menu, which supports a traditional-leaning Italian focus. The site also signals a flexible atmosphere, saying the space can suit a quiet Wednesday or a loud Friday; vegetarian support is shown in the menu file. Sources: [Official site (independent source)](https://nookkitchen.com/), [Menu PDF (independent source)](https://wnam-cdn.menuweb.menu/storage/media/companies_menu_pdf/114792739/north-italia-phoenix-menu.pdf#page=8).

- [NADU (independent source)](https://www.opentable.com/r/nadu-phoenix) — NADU in Phoenix centers regional Indian cooking: its OpenTable description says it showcases the cultural and gastronomic landscapes of India and emphasizes the deeply regional side of Indian cuisine. The menu excerpt includes a smoky, spicy goat curry and shows the restaurant is serious about regional traditions; vegetarian fit is not explicitly proven in the excerpt, so that part is unknown. Source: [OpenTable profile (independent source)](https://www.opentable.com/r/nadu-phoenix).

- [Dakshin (independent source)](https://dakshinaz.com/) — Dakshin in North Phoenix explicitly brands itself as an authentic Indian restaurant and highlights regional specials by request, plus vegetarian-related navigation on its site. The site also lists very spicy appetizers, so it clearly supports spice-forward cooking; the exact medium-spice comfort level is not guaranteed, but the cuisine, regional emphasis, and vegetarian orientation are well supported. Source: [Official site (independent source)](https://dakshinaz.com/).

- [New India Bazaar (independent source)](https://wnam-cdn.menuweb.menu/storage/media/companies_menu_pdf/86486880/new-india-bazaar-phoenix-menu.pdf#page=2) — New India Bazaar in Phoenix is identified on its menu PDF as an Indian restaurant with vegetarian categorization. The source is useful for confirming cuisine and vegetarian options, but it does not establish atmosphere, regional specialization, or spice level beyond general Indian menu context. Source: [Menu PDF (independent source)](https://wnam-cdn.menuweb.menu/storage/media/companies_menu_pdf/86486880/new-india-bazaar-phoenix-menu.pdf#page=2).

Validation rejections: `[{"name": "Star of India Indian Restaurant", "reason": "Candidate name is absent from the research prose"}]`.

## Captures

[Timings](timing-breakdown.json) · [Verification](verification.json) · [Laya](laya.json) · [GLiNER](auto.json) · [LLM only](llm.json)

![Auto Laya response](laya-answer.jpg)

![Auto GLiNER response](auto-answer.jpg)

![LLM-only response](llm-answer.jpg)
