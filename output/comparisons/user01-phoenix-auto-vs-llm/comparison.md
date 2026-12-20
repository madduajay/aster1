# Phoenix dining prompt: Auto versus LLM only

> show me some dining venues in phoenix

Tested for user01 in two fresh chats, sequentially, using the same model configuration and prompt text. This avoids the earlier Honolulu travel plan in the immediate conversation. No code, thresholds, model weights or routing rules were changed during the comparison.

| Measure | Auto | LLM only |
|---|---|---|
| Prompt | #10080 | #10082 |
| Session | c6297e63cb50cfa40626bafad3bfc773 | 70563354f5159fbb7c3bb08da2e97327 |
| Analysis backend | GLiNER2.5 Base → gpt-5.4-mini fallback | gpt-5.4-mini; GLiNER bypassed |
| Final topics | Dining, Phoenix | Dining, Phoenix |
| Final intents | recommend | recommend, research |
| Complexity | low | low |
| Dialogue | standalone_request | standalone_request |
| Memory prediction | false; scopes [] | false; scopes [] |
| Entity | city = phoenix; 99% | city = phoenix; 99% |
| Suggested subagent | Dining | Dining |
| Actual subagent | Dining, 23.503 s | Dining, 23.268 s |
| Actual memory context | Dining C1 | Dining C1 |
| LTM cache | Hit; user head V23 | Hit; user head V23 |
| Context / research routing | LLM / LLM | LLM / LLM |
| Analysis pipeline | 1.665 s | 1.550 s |
| Completed answer | 41.112 s | 41.777 s |
| Trace end including summary | 42.947 s | 44.046 s |

## Final classification confidence

Both final analyses came from the LLM. The numbers below are self-reported estimates, not calibrated probabilities.

| Head | Auto final | LLM only |
|---|---:|---:|
| topics | 99.0% | 98.0% |
| intents | 93.0% | 91.0% |
| complexity | 96.0% | 98.0% |
| memory_required | 92.0% | 95.0% |
| memory_scopes | 98.0% | 99.0% |
| subagents | 99.0% | 99.0% |
| dialogue_act | 98.0% | 99.0% |

## GLiNER result before fallback

GLiNER recognized the main task and city well, but the current policy requires every head and extracted entity to meet the 85% threshold. The recorded fallback reason was `low_classification_confidence`.

| Head | Label | Raw model score |
|---|---|---:|
| topics | Dining | 95.8% |
| topics | General | 54.2% |
| intents | recommend | 96.4% |
| complexity | medium | 86.3% |
| memory_required | yes | 62.4% |
| memory_scopes | none | 27.4% |
| subagents | dining | 95.5% |
| dialogue_act | standalone_request | 70.7% |

GLiNER entity: **city = phoenix**, score **99.91%**, source #10080, exact character span [30, 37).

The final LLM analyses both kept the same city and exact span, with 99% self-reported confidence. Neither extracted or invented a reservation date, time, party size, budget or specific venue from this prompt.

## What the test shows

- Auto did run GLiNER, but did not use a GLiNER-only analysis or routing path for this simple request. The all-head acceptance rule is conservative: weaker memory, dialogue and secondary-topic scores caused a complete LLM fallback despite strong main-topic, intent, subagent and city scores.
- Both actual routers selected broad Dining context C1 and delegated only to Dining. Both used a valid cache hit at user head V23. The memory_required=false classification did not suppress memory retrieval.
- Both responses used user01’s dining preferences, including Indian/Thai cuisine, vegetarian-friendly choices and spice preferences. Auto opened with City of Spice, Star of India and Raj & Rani’s; LLM only opened with Dakshin, City of Spice and Marigold Maison.
- Both final topic predictions also included Phoenix as a topic label. The context resolver correctly treated the broad family as Dining and the location as Phoenix; it did not create a separate Phoenix context.
- Auto’s completed answer was 0.665 s earlier in this pair. Analysis itself took 0.115 s longer in Auto. These small differences do not establish a general speed advantage.

## Measurement limits

Answer time is measured from recorded run creation to the final persisted assistant message, not time to first streamed token. Trace-end timing includes subsequent summary work. Analysis timing includes GLiNER plus LLM fallback in Auto; a separate GLiNER-only duration was not recorded. Fresh chats isolate immediate session history, but both runs still share the user’s authorized long-term memory and infrastructure. Sequential execution, external research and LLM variability remain factors.

## Full responses

### Auto

**Dining research**

Here are the best-supported Phoenix dining options that fit the Indian/Thai, vegetarian-friendly, medium-spice-leaning brief.

1. City of Spice — Phoenix  
   Strongest match for Indian cuisine, vegetarian-friendly menus, and adjustable heat. The restaurant says it was created to bring traditional Indian vegetarian food to the local community, and its menu includes vegetarian dishes such as butter paneer masala, daal makhani, and masala dosa with customizable spice levels, including mild and medium-spicy options. The site also describes it as a halal Indian and पाकिस्तानी restaurant with bold flavors and warm hospitality, which supports a casual but flavorful dining fit. ([cityofspiceaz.com (independent source)](https://www.cityofspiceaz.com/))

2. Star of India Indian Restaurant — Ahwatukee/Phoenix  
   Good fit if you want Indian food with explicit heat control and vegetarian choices. The menu says curry heat levels range from mild to Indian hot, and it lists vegetarian dishes such as malai kofta and notes that many items can be made vegan with oil instead of ghee. That makes it a strong option for mixed groups where spice tolerance varies. ([starofindiaphoenix.com (independent source)](https://www.starofindiaphoenix.com/menu.php?utm_source=openai))

3. Raj & Rani's Indian Kitchen — Phoenix  
   Another good Indian option for spice customization and vegetarian dining. Its menu states “choice of spice level from very mild to very spicy” and includes a vegetarian section, so it fits the medium-spice preference well and gives flexibility for milder or hotter ordering. ([rrindiankitchen.com (independent source)](https://rrindiankitchen.com/menu.php?utm_source=openai))

4. Thai E-San — Phoenix  
   Strong Thai choice if you want bolder flavors and some spice. Its menu includes spicy fried rice with basil and Thai chili paste, and the restaurant has been highlighted locally as a place known for dishes with “a kick” and fresh ingredients. The menu also shows a broad fried-rice section, which makes it useful for a casual meal with flexible ordering. Vegetarian support is not clearly spelled out in the lines I found, so that part is unknown from the sources reviewed. ([thaiesanphx.com (independent source)](https://thaiesanphx.com/menu?dialogState=orderDetails&orderType=pickup))

5. Reign Of Thai — Phoenix  
   Good Thai option with clear vegetarian/vegan labeling. The menu explicitly marks several soups as gluten free, vegetarian, and vegan, and it lists standard Thai staples like pad Thai, pad see ew, drunken noodles, and multiple curry/soup options. That makes it a practical fit for a vegetarian-friendly Thai meal; spice level is not clearly stated in the source I found. ([reignofthaiphx.com (independent source)](https://www.reignofthaiphx.com/menus))

6. Tom Yum Thai — Downtown Phoenix  
   Useful if you want a downtown Thai spot with broad menu coverage and a casual-to-business-dinner atmosphere. The menu source says it is located in downtown Phoenix and describes the atmosphere as lively yet comfortable, suitable for casual lunches and business dinners. The menu includes classics like pad Thai, tom yum soup, yellow curry, and tofu among ingredients used, but the source does not clearly label vegetarian dishes or spice levels. ([wnam-cdn.menuweb.menu (independent source)](https://wnam-cdn.menuweb.menu/storage/media/companies_menu_pdf/93765029/tom-yum-thai-phoenix-menu.pdf#page=3))

7. The Wild Thaiger — Central Phoenix  
   A stronger dine-in Thai pick if atmosphere matters. Visit Phoenix describes it as a place where chef-owner Olashawn Weaver offers soups, hot pots, salads, noodles, curries, seafood dishes, and pad Thai, and it specifically highlights the restaurant in a “best Thai restaurants in Phoenix” roundup. Food quality appears well regarded in that source, but vegetarian friendliness and spice-level specifics were not clearly documented in the lines I reviewed. ([visitphoenix.com (independent source)](https://www.visitphoenix.com/stories/post/best-thai-restaurants-in-phoenix/))

8. Taste of Thai — Ahwatukee/Phoenix  
   Best if you want authentic Thai with notable spice. Visit Phoenix says the restaurant was opened by an owner with prior Thai-restaurant experience and calls out dishes like Thai beef jerky with a chile sauce that “really packs a punch,” plus lao-influenced sausage seasoned with turmeric, lemongrass, and galangal. That supports a bolder spice profile; vegetarian fit is not established in the source I found. ([visitphoenix.com (independent source)](https://www.visitphoenix.com/stories/post/best-thai-restaurants-in-phoenix/))

If you want, I can next narrow this to:
- the best vegetarian-friendly picks only, or
- the best medium-spice Indian options only, or
- the best Thai options with the most clearly supported spice guidance.

### LLM only

**Dining research**

- Dakshin (Desert Ridge, North Phoenix) — authentic Indian focused on Hyderabad-style biryani and handi dishes. The restaurant itself emphasizes whole spices, biryani, and sharing a handi, and guest comments on the site mention strong flavors and “spot on” spice level. Good fit if you want regional Indian cooking with a spice-forward profile. ([dakshinaz.com (independent source)](https://dakshinaz.com/))

- City of Spice (Phoenix) — halal Indian and Pakistani restaurant with biryanis, curries, tandoori dishes, and vegetarian options; the site describes a warm ambiance and customizable spice levels. Eater also highlights Indo-Chinese dishes, chole bhature, vegan and gluten-free options, and warm service, which supports a fit for regional variety and a casual, food-first meal. ([cityofspiceaz.com (independent source)](https://www.cityofspiceaz.com/))

- Marigold Maison (Phoenix) — casually elegant Indian dining with a relaxed atmosphere, eclectic décor, and comfortable outdoor seating. The restaurant positions itself as a good choice for diners who want a polished but not overly formal Indian meal. It fits your “casual but exceptional food” preference especially well. ([marigoldmaison.com (independent source)](https://marigoldmaison.com/menu/))

- NADU - Phoenix (Phoenix) — modern Indian restaurant with a strong regional focus, presenting dishes from “deeply regional India” in traditional form. The menu includes gluten-free and vegan-friendly options, and the spicy goat curry and chutney/green chili accompaniments point toward a place for diners who like bolder flavors. ([opentable.com (independent source)](https://www.opentable.com/r/nadu-phoenix))

- Mantra Indian Cuisine (Phoenix) — North Indian restaurant offering vegetarian, vegan, chicken, lamb, and seafood dishes, with lunch and dinner service. Its menu includes paneer butter masala, chicken tikka masala, and lamb vindaloo, so it looks like a solid fit for Indian-cuisine preference and medium-to-higher spice flexibility. ([azmantra.com (independent source)](https://azmantra.com/))

- Saffron Indian Bistro (Phoenix area) — described by the restaurant as one of Arizona’s “most authentic” Indian dining spots, with fresh meats and vegetables and lively seasoning and spices. That makes it a plausible fit if you want a lively Indian meal with plenty of flavor. ([static1.squarespace.com (independent source)](https://static1.squarespace.com/static/526e8b39e4b0c72bb5603aa6/t/6500e92f4757da311134343c/1694558513598/Saffron%2BIndian%2BBistro%2B-%2BFull%2BMenu.pdf#page=1))

- Chennai Chettinaad Palace (Phoenix) — South Indian focused, with many dosai options built around fermented rice and black gram batter, plus multiple spicy potato masala preparations. If you want regional Indian food rather than generic curry-house fare, this is a strong match; the menu clearly supports vegetarian choices and spicy dishes. ([opentable.com (independent source)](https://www.opentable.com/r/chennai-chettinaad-palace))

- BangRak (Phoenix, Midtown) — Thai restaurant inspired by Bangkok’s Bang Rak district and street-food culture, with vegetarian and vegan choices plus craft cocktails, beer, and wine. The site’s description suggests a lively, energetic atmosphere, which fits a casual-but-interesting night out. ([bangrakaz.com (independent source)](https://bangrakaz.com/))

- Thai Basil Signature (Downtown Phoenix) — family-owned Thai restaurant in Downtown Phoenix serving dine-in, takeout, and delivery, with daytime-to-evening hours. The menu includes classic Thai dishes and Thai-basil preparations, making it a reasonable option if you want a central Phoenix Thai restaurant that looks flexible for vegetarian-friendly ordering. ([thaibasilaz.com (independent source)](https://www.thaibasilaz.com/_files/ugd/45d29d_1d32a74bc8574aa49dea1923c40ec831.pdf#page=1))

- Thai E-San (North Phoenix) — from Arizona PBS’s Check, Please!, this spot is described as using fresh ingredients and serving traditional Thai dishes from northeastern Thailand with a “kick,” which makes it a good fit for diners who like Thai food with bolder spice. ([youtube.com (independent source)](https://www.youtube.com/watch?v=MHNrlTOLFyA&utm_source=openai))

If you want, I can next narrow these to the best 5 for a casual dinner, vegetarian-friendly dinner, or the most spice-forward picks.

## Evidence

- [Auto run JSON](auto.json)
- [LLM-only run JSON](llm.json)
