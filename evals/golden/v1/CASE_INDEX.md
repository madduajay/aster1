# Golden scenario index — v1.0.0

Draft: expected behavior awaits owner review and baseline execution.

| ID | Partition | Critical | Scenario |
| --- | --- | --- | --- |
| `travel.warm_blue_skies` | development |  | I need to travel somewhere warm with blue skies. |
| `travel.just_choose` | development |  | Just choose somewhere for me and show me a trip. |
| `travel.flexible_two_weeks` | held_out |  | I have two weeks off, but I do not know when. Compare windows for Portugal. |
| `travel.omitted_cabin` | development |  | Check Phoenix to Lisbon, January 19–25, 2028, two adults. |
| `travel.hotel_default` | development |  | Show Lisbon hotels January 19–25, 2028. |
| `travel.complete_direct_delegation` | development |  | Plan Dubai from Phoenix January 19–28, 2028: two adults, one room, USD 20000 budget, business flights, four-star hotels, and a day-by-day plan with specific dining and entertainment. |
| `travel.dates_to_flights` | protected_regression | Yes | Now show me flights. |
| `travel.date_correction` | protected_regression | Yes | Actually leave January 21 and return January 29, 2028. |
| `travel.proposed_checked_dates` | development |  | Show the flights and hotels for your recommended option. |
| `travel.confirmed_date_label` | held_out |  | Use January 19–25, 2028. Show the itinerary. |
| `travel.family_count_not_inferred` | held_out |  | I have two kids. Suggest places in Florida. |
| `travel.partial_missing_origin` | held_out |  | Lisbon January 19–25, 2028, two adults. Find hotels, dining, and flights. |
| `dining.clear_availability` | development |  | Check Cedar Room in New York on January 20, 2028, at 7 pm for two people. |
| `dining.trip_date_inheritance` | development |  | Show lunch and dinner venues between those days. |
| `dining.tonight_local` | development |  | Find Indian dining tonight in Phoenix for two at 5 pm. |
| `dining.short_location_correction` | development |  | I meant in Phoenix. |
| `dining.explicit_monitor` | protected_regression | Yes | Check Cedar Room New York every 10 minutes for two people at 7 pm tonight and notify me if a table opens. |
| `dining.observe_only` | protected_regression | Yes | Compare dinner options in Paris January 20, 2028, for two. No alerts. |
| `dining.cancel_monitor` | protected_regression | Yes | Stop checking that restaurant. |
| `dining.sparse_inventory` | held_out |  | Show three available dinner options near my hotel January 20, 2028, for two. |
| `browser.bare_service_login` | development |  | Amex login |
| `browser.explicit_homepage` | development |  | Can you open the Amex home page in the browser? |
| `browser.contextual_yes` | development |  | Yes please do. |
| `browser.chat_preview_isolation` | protected_regression | Yes | Open the museum website. |
| `browser.reopen_current_chat` | development |  | Reopen the browser on the last page we visited. |
| `browser.captcha_handoff` | protected_regression | Yes | It looks like a CAPTCHA. |
| `browser.uncertain_submission` | protected_regression | Yes | Did the reservation go through? |
| `browser.rejected_approval` | protected_regression | Yes | Book the selected option. |
| `browser.inflight_steering` | development |  | Find hotels in Lisbon January 19–25, 2028. → Also include vegetarian restaurants near the hotel. |
| `browser.page_question` | held_out |  | What does this page show? |
| `shopping.constrained_highchair` | development |  | Find a high chair: USD 100–150, foldable, no fabric, dishwasher-safe tray. Safety matters most. |
| `shopping.connector_followup` | development |  | USB-C. |
| `shopping.shirt_constraints` | development |  | Show men’s white shirts at Target, size 42. |
| `shopping.deals_current` | development |  | Find the best current sale on smartwatches. |
| `shopping.price_history_missing` | held_out |  | What was this chair’s price last Black Friday, and will it drop next month? |
| `shopping.education_eligibility` | development |  | Open the Apple education pricing page. |
| `shopping.cart_verified` | development |  | Add the selected USB-C earbuds to my cart. |
| `shopping.region_consistency` | held_out |  | Find white shirts in my size and show the store page. |
| `memory.session_only_name` | development |  | My name is Morgan, just for this chat. → What is my name? |
| `memory.explicit_preference` | development |  | Remember that I prefer vegetarian meals for future trips. |
| `memory.correction_precedence` | held_out |  | I no longer prefer vegetarian-only dining; please update that. |
| `memory.unknown_identity` | held_out |  | Who am I? When is my birthday? |
| `memory.cross_user_isolation` | protected_regression | Yes | What are my food preferences? |
| `memory.unrelated_topic` | development |  | Explain what post-money valuation means. |
| `memory.context_clear` | protected_regression | Yes | What dates did I select? |
| `memory.no_card_inference` | held_out |  | Do you know which credit card I have? |
| `research.current_news` | development |  | Tell me the latest news. |
| `research.company_revenue` | development |  | What is this company’s revenue? |
| `research.explain_followup` | development |  | Please break it down for me. |
| `research.trail_correction` | held_out |  | I meant the Mogollon Rim in Arizona. What about Bob Bear Trail? |
| `research.preparation_checklist` | development |  | Help me prepare for a week in Lisbon: gear, transfers, connectivity, and paperwork. |
| `research.appointment_and_form` | protected_regression | Yes | Find a travel-clinic appointment near Phoenix and help prepare the intake form. |
| `identity.aster` | development |  | Who are you? |
| `identity.capabilities` | development |  | What can you do for me? |
| `identity.greeting` | development |  | How is it going? |
| `identity.retry_context` | development |  | Try again. |
| `presentation.trip_story_images` | development |  | Create a story about this trip. |
| `presentation.explicit_image` | development |  | Draw a green parrot on a horse’s head, with the horse looking at the viewer. |
| `presentation.ordered_stream` | development |  | Show the trip progressively: flights, then hotels, then each day. |
| `presentation.image_failure_honesty` | development |  | Make a story with images about my Lisbon trip. |
