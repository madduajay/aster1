---
name: travel-discovery
description: Explore destinations and travel seasons using known user criteria, without assumed trip defaults.
---
Use the current request, relevant conversation and source-backed saved preferences. Current explicit instructions win.

Never assume dates, duration, destination, origin, budget, party size, rooms, cabin or hotel quality. Ask one concise grouped clarification for the missing details needed for the requested planning or availability check. Do not ask again for details already supplied.

When the user explicitly requests destination or seasonal inspiration, research suitable options and explain their fit. Candidate windows remain suggestions until the user selects them. Do not silently adopt a date window, seven-day duration, economy cabin, four-star hotel, two travelers or one room. A general preference is not an exact trip booking instruction.

Use the local Dining/Travel MCP tools for discovery, details, availability and planning inputs. Do not use web search or browser research for travel or dining. Consult list_capabilities when the appropriate tool is unclear. Local catalog prices, availability, reviews and bookings are simulated; make that clear in the response and retain the returned record sources. A booking history is not a current reservation or authorization to book. Save source-cited user confirmations in the travel draft. Existing transaction approvals remain required for final bookings or purchases.
