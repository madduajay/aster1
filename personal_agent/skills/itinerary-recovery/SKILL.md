---
name: itinerary-recovery
description: Build or resume a day-by-day trip using saved checks and validated progress. Applies to itinerary planning and retry follow-ups; destination exploration and standalone flight or hotel checks stay in their existing workflows.
---

# Itinerary recovery

Treat “yes please” as acceptance of the preceding trip offer and “try again” as a continuation of the unfinished trip. Resolve the active destination and constraints from this chat's current draft and user evidence. A different earlier trip must not supply dates or cabin choices without supporting context.

Use the saved availability results, trip sections, composition gaps and validated day prefix as the work ledger. Preserve completed checks for unchanged criteria. Check only missing categories or criteria that the user changed; a repeat composition attempt is not a reason to research the same hotels again. A missing flight origin needs one focused question alongside useful hotel results, never an invented departure city.

Flights and hotels are prerequisites for a complete itinerary. Read each delegation's category status and missing fields. When composition returns missing_domains, delegate those categories with the known trip window. A hotel-only response does not satisfy a missing flight check.

Research sightseeing independently of accommodation and dining. A retry with known dates still needs source-grounded attraction records if none exist in the current run. Use web_search for the active destination and missing morning, afternoon or evening coverage. Never treat weather research, hotel descriptions or previously generated prose as verified attraction evidence.

With compose_trip, extend the saved cumulative prefix; never resubmit only the same first day. Use next_dates and the latest gap to choose the next work. Keep the original departure date, cover each trip date once in order, and set complete=true when every date is supplied. Set dining=[] to load checked meals automatically; use exact researched activity names and citations. The runtime can finish a stalled date skeleton from structured evidence, but every remaining day still passes the same source and availability checks.

Repair a needs_checks result through the named subagent, needs_research through targeted attraction research, and needs_plan through the specific dates, selections or budget correction requested. Once a repair has run, inspect its outcome before repeating it. If the same action produces no new evidence or validated dates, change the next action to address the gap. Do not consume the run budget repeating an unchanged prefix or unchanged successful inventory query.

If required information or evidence remains unavailable after bounded repairs, return checked flights/hotels and the validated days with the exact remaining gap. Label the itinerary incomplete and prices/availability by their check time. Do not claim completion, discard successful results, or tell the user to restart the whole request. Planning does not authorize bookings, payments or new monitoring.
