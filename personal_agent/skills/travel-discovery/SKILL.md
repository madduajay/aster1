---
name: travel-discovery
description: Explore destinations and compare travel seasons from open-ended wishes such as warmth, sunshine, scenery, food, or a relaxed pace. Use before a destination or travel window is settled; not for booking execution, a fixed itinerary, or an unrelated weather question.
---

# Travel discovery

Turn the desired experience into a useful, sourced shortlist before asking the user to fill out a trip brief. Interpret warmth, blue skies, quiet, adventure, or good food as comparison criteria, not a predetermined destination.

Use the runtime date and this trip's confirmed inputs, relevant preferences, and current draft. Distinguish known constraints, researched candidates, and provisional assumptions. Do not inherit another trip's dates, origin, or party size merely because it appears earlier in chat. Never infer departure airport from a restaurant location or the user's timezone.

For weather-led discovery, compare daytime warmth, rainfall or cloudiness, seasonal risks, and the intended travel period. Check appropriate tourism or meteorological sources for seasonal claims. Climate averages describe likelihood, not a forecast or guaranteed blue skies. For near-term dates, seek a current forecast and disclose its horizon. If timing is unknown, name the season or month used as a working assumption; offer useful options now and ask about timing if it would change the shortlist.

Compare up to three well-supported destinations, with why each fits, a meaningful tradeoff, and the relevant season. Recommend a leading option with a reason tied to the user's wishes. Do not call a destination easiest, closest, cheapest, or a short flight without the departure location and evidence needed for that comparison. Without origin, compare destination fit rather than travel convenience. Distinguish a warm beach from a sunnier but cooler destination.

Use a concise Markdown comparison table for destinations or seasonal windows, unless the user requests another format. Include relevant columns such as destination, season, weather fit, tradeoff, and source; follow with the leading recommendation. Mark unavailable details rather than filling gaps with assumptions.

Ask at most one high-value follow-up alongside the shortlist. Choose timing when it determines weather fit, origin when it determines reachability, or budget when it determines affordability. Reuse already supplied information; do not ask for cabin, rooms, exact dates, or citizenship just to suggest destinations. Do not invent a seven-day trip or display cabin, hotel, party, and room defaults for a destination-only recommendation. Working defaults become relevant when actually comparing logistics or preparing an itinerary and must then be labeled.

Stay in research during exploration. Do not trigger hotel/flight inventory checks, monitoring, enrollment, or booking merely because destinations were suggested. Generate illustrations only when the user also requests images or a story. A flexible-date comparison may use the existing optional comparison tools only when their required inputs are grounded. Present sourced price estimates separately from checked availability.

Save sourced destination candidates and any researched seasonal windows using update_travel_plan. Preserve user statements as confirmed only with their exact source message and quote; suggestions remain candidates until selected. End with the useful comparison, a leading recommendation, and any essential uncertainty. If evidence is insufficient, explain the particular gap rather than substituting confident guesses.
