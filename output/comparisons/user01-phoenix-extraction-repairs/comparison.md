# Phoenix comparison after extraction and rendering repairs

User01, exact prompt `show me some dining venues in phoenix`, one prompt per new chat. Final Auto prompt #10094; final LLM-only prompt #10096. Both completed. The selector was restored to Auto afterward.

## Changes applied to shared paths

- Negation is scoped to the affected clause. A negative control instruction no longer demotes an unrelated confident city, date or other entity. Locked field types remain outside the LLM repair schema. Citation hostnames/URL fragments are not treated as venue names.
- Structured extraction uses an adequate output budget and one bounded retry for blank, incomplete, malformed or schema-incomplete responses. The retry preserves locks, raises the token budget and records the response status/reason. Repeated failure remains explicitly partial. LLM-only bypasses GLiNER throughout.
- Candidate citation URLs are constrained to search-returned URLs and tied to the candidate’s own evidence entry. Quotes must contain the exact candidate. Raw research prose is no longer a recommendation output: research tool returns, success/partial sections and final rendering use accepted records. Legacy cached research cannot bypass the versioned validated output policy.

The code contains no user01 or Phoenix routing exception; these paths cover every user and Dining/Travel domain, including hotels and flights. Existing ownership, dates, current-criteria, citation, proximity and Company inventory checks remain enforced. Independent requested outputs remain separate.

## Final live verification

| Check | Auto #10094 | LLM only #10096 |
|---|---|---|
| Main classification | Hybrid; Dining / recommend / medium | LLM; Dining / recommend / low |
| Main entity | phoenix, GLiNER 99.91% | phoenix, LLM 99% |
| Dining task extraction | Completed, hybrid; Phoenix retained from GLiNER | Completed, LLM |
| Dining GLiNER used | Yes | No; disabled throughout |
| Blank task repair | None; first attempt completed | None; first attempt completed |
| Accepted and rendered candidates | 9; exact list match | 6; exact list match |
| Output policy | validated-candidates-v2 | validated-candidates-v2 |
| Answer available | 30.12 s | 45.60 s |
| Trace including post-answer work | 31.39 s | 46.95 s |

Auto was 15.48 s (34.0%) quicker in this pair. This is not a GLiNER-only speedup or a performance guarantee: provider/web latency, task briefs and extracted options differed. Both main and Dining used LLMs for planning, web research and source-dependent fields. Scores are uncalibrated GLiNER model scores or self-reported LLM estimates.

Both modes selected C1 Dining @ V23 from cache. The same eight L1 notes and seven L2 graph entries were supplied; selected profile text was empty. Research used saved Indian/Thai, vegetarian-friendly and casual dining preferences. Current-query/date/booking safeguards were unchanged.

## Full timings

Non-overlapping rows sum to answer-available time. Setup residual is not a separately measured Redis RTT; local-stage time includes internal transport. LLM-only local-stage numbers are gate/measurement overhead, not GLiNER inference.

| Stage | Auto seconds | LLM-only seconds |
|---|---:|---:|
| Main classification and entities | 1.934 | 1.805 |
| Context resolution | 0.011 | 1.662 |
| Memory/session setup and scheduling residual | 0.177 | 0.222 |
| Main research routing / preference planning | 0.074 | 3.228 |
| Main planning / task brief / dispatch | 2.118 | 3.616 |
| Dining task extraction | 2.841 | 8.014 |
| Dining planning | 2.419 | 2.401 |
| Dining web research | 11.172 | 18.469 |
| Dining candidate GLiNER / transport overhead | 0.411 | 0.000 |
| Dining candidate LLM evidence extraction | 5.935 | 3.042 |
| Dining other overhead | 0.097 | 0.059 |
| Result return | 0.024 | 0.027 |
| Main continuation / final composition | 2.906 | 3.056 |
| **Answer available** | **30.118** | **45.601** |
| **Post-answer summary** | **1.275** | **1.347** |
| **Trace complete** | **31.393** | **46.948** |
| **Dining subtotal (already included above)** | **22.874** | **31.985** |

## Entities, validation and final answers

### auto

Run `b5905ff50703f1dfdae0901ddff8eac3`, session `19002edd7fc82dae79ed4ce69c5531e0`.

Task extraction spans: city='Phoenix' (gliner), city='Phoenix' (gliner), other_parameter='table availability' (llm).

The Auto task text mentioned Phoenix twice at different offsets; both spans remained GLiNER-owned. Supplemental mentions do not override the validated query or authorize inventory checks.

Accepted candidates: Lom Wong, Glai Baan, BangRak, Thai E-San, Thai Basil, NADU, City of Spice, San Idli, Avanti Restaurant & Caterers of Distinction.

Rejections: [{"name": "Bang Rak", "reason": "No exact evidence quote for this candidate"}]. Rejected records do not appear as recommendations.

**Dining research**

- [Lom Wong (independent source)](https://www.lomwongaz.com/?utm_source=openai) — Phoenix Thai restaurant focused on regional cuisines of Thailand.

- [Glai Baan (independent source)](https://guide.michelin.com/us/en/arizona/phoenix_2875757/restaurant/glai-baan?utm_source=openai) — Phoenix Thai restaurant serving Thai street food designed for sharing.

- [BangRak (independent source)](https://bangrakaz.com/?utm_source=openai) — Phoenix Thai restaurant inspired by Bangkok’s Bang Rak district.

- [Thai E-San (independent source)](https://thaiesanphx.com/?utm_source=openai) — Midtown Phoenix Thai spot highlighting northeastern Thai flavors.

- [Thai Basil (independent source)](https://thaibasil-phoenix.com/?utm_source=openai) — Phoenix restaurant billed as fine Thai cuisine.

- [NADU (independent source)](https://www.naduphoenix.com/?utm_source=openai) — Phoenix Indian restaurant with vegetarian, vegan, halal, and gluten-free options.

- [City of Spice (independent source)](https://www.cityofspiceaz.com/?utm_source=openai) — Phoenix casual spot serving traditional Indian vegetarian food.

- [San Idli (independent source)](https://www.sanidli.com/?utm_source=openai) — Phoenix pure-vegetarian Indian restaurant specializing in idli and dosa.

- [Avanti Restaurant & Caterers of Distinction (independent source)](https://avanti-az.com/?utm_source=openai) — Phoenix Italian restaurant presented as classic Italian dining.

### llm

Run `c073824a51d872104bf934f7bd56cb4a`, session `8220d592317ef47c159afb69bd70b027`.

Task extraction spans: city='Phoenix, Arizona' (llm), other_parameter='casual places' (llm), other_parameter='exceptional food' (llm), other_parameter='medium spice' (llm), other_parameter='regional cooking traditions' (llm), cuisine='Indian cuisine' (llm), cuisine='Thai cuisine' (llm), dietary_requirement='vegetarian-friendly menus' (llm).

No GLiNER extraction was invoked. The task repair returned valid structured output on its first attempt.

Accepted candidates: Thai E-San, Lom Wong, NADU, Indian Delhi Palace, Chennai Chettinaad Palace, New India Bazaar.

Rejections: [{"name": "Vayal's Indian Kitchen", "reason": "Candidate name is absent from the research prose"}]. Rejected records do not appear as recommendations.

**Dining research**

- [Thai E-San (independent source)](https://thaiesanphx.com/?utm_source=openai) — Northeastern Thai/Isan cooking in Phoenix with vegetarian pad Thai and stir-fried ginger.

- [Lom Wong (independent source)](https://www.youtube.com/watch?v=4Hv5N-o5sJw&utm_source=openai) — Regional Thai restaurant in Phoenix focused on cuisine from all over Thailand.

- [NADU (independent source)](https://www.opentable.com/r/nadu-phoenix?utm_source=openai) — OpenTable describes it as casual dining with a focus on deeply regional India.

- [Indian Delhi Palace (independent source)](https://whatsvegetarian.com/restaurants/indian-delhi-palace/?utm_source=openai) — Casual, family-style Indian restaurant with vegetarian entrées like chana masala and malai kofta.

- [Chennai Chettinaad Palace (independent source)](https://www.opentable.com/r/chennai-chettinaad-palace?utm_source=openai) — OpenTable calls it casual dining with authentic Indian vegetarian and non-vegetarian options.

- [New India Bazaar (independent source)](https://wnam-cdn.menuweb.menu/storage/media/companies_menu_pdf/86486880/new-india-bazaar-phoenix-menu.pdf?utm_source=openai#page=2) — Phoenix Indian restaurant with a dedicated vegetarian category on the menu.

## Validation and provenance

Focused extraction, mode isolation, research ownership, source/proximity validation, rendering, hotel/flight and inventory-completion regression checks passed. The final focused run passed 64 checks; an earlier broader run passed 84. Blank/incomplete/malformed repair recovery is tested in both modes, including keeping locks and bypassing GLiNER in LLM-only mode. No manually requested DeepEval or AgentEvals batch was run.

An earlier verification prompt #10092 exposed a name/source pairing gap and was not counted as a passing benchmark. Per-entry citation and exact-quote checks, citation-metadata filtering and the v2 output policy were added before the final #10094/#10096 pair. Its saved history is retained for audit; no failed run was erased.

[Auto full trace](auto.json) · [LLM-only full trace](llm.json) · [Verification assertions](verification.json) · [Timing data](timing-breakdown.json)

![Retained GLiNER fields](auto-retained-fields-dashboard.jpg)

![Auto final response](auto-answer.jpg)

![LLM-only final response](llm-answer.jpg)
