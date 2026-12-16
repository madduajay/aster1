# Dining and travel availability

The brief model uses a strict schema whose field names are the actual provider parameter names (`location`, `preferred_time`, `check_in`, `check_out`, and so on). Known legacy aliases normalize before validation. A paraphrased quote may be repaired only from its exact owned, visible source message; the resulting value still needs field-specific evidence and the stored quote is actual source text. Primary parameters are independently checked against the same task's cited turns and selected recommendation/clarification chain, so a city-only answer preserves the original venue, date, time and party size. Losing a verified field is an internal consistency error, never a reason to ask the user to repeat it. A precise new time supersedes an older inferred meal restriction without inventing a replacement meal.

Before each delegation, main constructs `task_brief` from the visible conversation using a structured conversation model and cited-message validation. This is independent of long-term context resolution: a memory miss never removes established conversation facts. Each query carries its typed parameters once; the brief carries their source-message quotations, unresolved fields, validation errors and additional current requirements such as budget, accessibility or room type. Latest corrections override the same task's earlier details; unrelated tasks are kept separate. Relative dates are anchored to the cited message's local date. An explicit stay duration can establish checkout; no duration or room/guest count is defaulted. A recommendation can establish a selected venue's location, but cannot establish user authorization, dates or counts. The specialist derives research constraints from this brief while also receiving the separate context-selected long-term memory bundle. A new turn arriving during brief construction yields back to the main harness before delegation.

Aster delegates dining to an independent Dining DeepAgent and hotels/flights to an independent Travel DeepAgent. All three harnesses use GPT-5.4 mini. General-purpose and nested DeepAgents subagents are disabled in their harness profiles. Browsing, bookings and unrelated work stay in the main harness; Company does not book.

Research has one owner per domain: Dining researches restaurants, Travel researches hotels/flights and travel options, and main researches other topics such as sightseeing, shopping and benefits. The router supplies separate self-contained specialist goals, main goals and inventory domains. Main has no web-search tool for a specialist-only request; mixed-request searches are bound to main's assigned topics and successful identical main research is reused within the run. Main still resolves and passes every known conversation parameter, with cited evidence. `research_only` requests retain dates, party/guest counts, rooms and location when known, but absent booking fields do not prevent recommendations. They return `researched` results and sourced response sections without Company calls, availability claims or watches. Explicit availability requests retain the required-parameter validation and Company checks. A recommendation alone does not request an availability check.

The main harness sends a compact task: a specialist-scoped `prompt`, authorized `queries`, one `memory` bundle, execution `options`, and correlation/ownership IDs. The original mixed-topic user prompt and complete cited conversation brief remain in main's audit. A structured `role_prompt` describes only the assigned role; domain-tagged supplemental requirements retain only relevant facets. Verified parameters appear once in queries; their provenance crosses the boundary as source-message IDs rather than full mixed-topic quotations. Main retains dependency metadata, so Travel does not receive a downstream restaurant task, and Dining receives the selected hotel only as a location anchor instead of the whole hotel/flight request.

Main selects memory against each specialist's actual authorized task, independently of the primary topic chosen for the mixed user turn. General restaurant recommendations select the user's broad Dining context even if the original turn was routed to Travel alone. Named entities require an exact qualified context match; missing or ambiguous identity never selects another venue or substitutes general preferences for entity facts. Availability tasks may additionally use separately labelled broad preference context. A factual entity inquiry stays entity-only unless the resolved task explicitly needs personal preferences. Main refreshes the user manifest through the Memory Service when its cache hint/visibility requires it, then sends a domain-checked bundle from the harness cache. `memory.selection` records the policy, chosen IDs and any unmatched entities for inspection.

The bundle contains one combined L1/L2/L3 payload, context IDs/labels and payload versions, per-conversation watermarks, the user publication head and next-check time, plus relevant uncovered conversation events. The current mixed prompt is excluded from those events. No second legacy retrieval, flat preference copies or serialized recommendation brief is added; research derives its preference brief locally from this bundle. An unresolved entity context remains empty.

New task envelopes explicitly include `parent_run_id` and `parent_thread_id`. Main's checkpoint identity is `user_id:session_id:run_id`, constructed by the same helper for execution and handoff. A session identifies the whole chat; main's thread identifies one run's checkpoint state. Each specialist retains its independent thread (`role:user_id:session_id:request_id:execution_timestamp`) and reports both parent identifiers with that thread in its memory trace. The gateway verifies the echoed parent identifiers and stores the link per execution. Monitor rechecks retain the initiating parent run/thread. Older saved tasks can acquire lineage from owned main-run evidence without changing criteria; historical inspection labels derived parent identities rather than claiming they were originally sent. Memory Explorer displays session, parent run, parent thread and specialist checkpoint thread together.

Specialists do not automatically retrieve memory. If a particular detail is missing, `retrieve_shared_memory(context_id, reason)` may read that task-approved context once through the Memory Service's read-only `cached_contexts` facade over the same long-term cache. Owner, domain, privacy epoch, refresh deadline and row validity are checked; the facade never performs text search, publication, refresh or fallback retrieval. A newer head/version is reported to main rather than mixed into the task's snapshot. Misses, expiration and unavailable reads are returned as `memory_requests`. Historical monitors normalize their older envelope format on read; newly serialized tasks contain only the compact fields.

Transient booking parameters also retain their task scope: a room count from an earlier destination cannot become a new trip's room count merely because both turns concern travel. Cited resolver attributes identify each source turn's destination. Explicit instructions to reuse the earlier details permit reuse; established user preferences remain eligible through the selected memory bundle.

Availability specialists do not offer optional memory-note writes during lookups. Raw L0 capture and dreaming retain the learning path. Research precedes the required domain inventory tools; an application-controlled completion step finishes authorized checks skipped by the model using the existing criteria and sourced candidates. Completed checks are retained, and graph failures are logged rather than silently swallowed. If inventory remains incomplete or needs user input, final rendering keeps sourced hotel and dining recommendations and labels availability as unconfirmed alongside the specific status or missing fields.

Final response composition renders each inventory category and structured `response_sections` once, in canonical order, then retains other requested explanations and outputs separately. A bounded structured selection copies exact draft excerpts for additional requested parts; it cannot introduce new prose. Duplicate inventory lists, replacement dining anchors and unsolicited follow-up offers are excluded. If selection is unavailable or returns an ungrounded excerpt, structural composition removes overlapping managed sections while retaining independent requested content. The `response_composition` event records the method used. Hotel tables retain checked total prices when supplied. Unsupported inventory guarantees and unsupported claimed inventory prices are removed without discarding independent requested information. The first hotel in the canonical result is also the dining anchor; the model cannot supply a second, reordered hotel list.

Structural exclusion of duplicate inventory tables and replacement dining sections also runs after successful semantic selection; a selector's approval does not bypass this boundary. Separately labeled check-in/check-out (and departure/return) dates are parsed against their own cited text spans before generic date-range parsing, so a whole-message citation cannot turn checkout into check-in or lose an explicitly supplied checkout.

For dining around the first recommended hotel, the conversation brief records a cited `hotel_dining` request with query index and placement (`nearby`, `onsite`, or `both`). Once hotel research/checks finish, Travel returns the exact first returned hotel option, or the first sourced candidate if no checked option is available, as a handoff. Main's gateway then invokes Dining with that anchor, the cited task brief, parent execution IDs and Dining's context-selected memory bundle. Travel does no restaurant search. Each call has its own audit record. A prior chat's hotel cannot supply this anchor. Nearby research searches the surrounding neighborhood across restaurant and editorial sources, rather than restricting itself to the hotel's domain. Extracted venues require cited, quoted evidence identifying the restaurant and its relationship to the specific hotel; nearby requests reject on-site venues. The resulting section contains restaurant names, placement, source links and the hotel anchor. Missing proximity evidence or a timeout produces a specific dining gap while retaining hotels. Recommendation research does not invent reservation dates, run dining inventory, create watches or book a table. This bounded secondary step only runs when requested.

The router distinguishes hotel-linked restaurant recommendations from table availability using `hotel_nearby_dining`. Hotel stay dates alone do not request restaurant dates, meal times or inventory. The brief additionally records `hotel_dining.check_availability`; recommendation-only output carries `reservation_check_requested=false`. If the main model nevertheless tries a separate Dining lookup after that output, the gateway returns the already handled recommendation section rather than dispatching unrequested restaurant checks. Explicit restaurant availability and day-by-day meal itineraries retain their normal Dining path.

Both subagents also expose a read-only `web_search` tool backed by OpenAI Responses web search. Generic dining/hotel/flight queries discover sourced candidates, then call Company MCP with those exact venue/property names or airline/connection criteria. Candidate results include their Company check and research citations in one record. Star constraints are preserved. Failed or unmatched discovery produces an explicit gap rather than a generic hotel/default airline. A query can also set `research: true` for a named venue, property or airline. Web snippets never establish availability.

Memory Explorer → Conversations → a prompt → **Inspect subagent calls** shows each specialist query execution separately, including retries, errors, cancellations and monitor rechecks. The main gateway saves an immutable, credential-redacted JSON payload before dispatch, with user/session/source-message ownership, request/run IDs, specialist, start/end times and status. Successful replies add the specialist's reported checkpoint scope, model-call attempts, optional cache-tool outcomes and memory inputs passed to research. The payload view retains context labels/versions, conversation watermarks, L1/L2/L3 JSON, cited task facts and uncovered turns. These are observed data handoffs, not proof of facts influencing model reasoning. Inspection is owner-gated, paginated, read-only and independent of eval capture or a current cache refresh. Older `tasks` rows are available as explicitly labeled historical payload snapshots, without claiming complete retry history or execution-memory evidence. Individual text fields use the existing 40,000-character redaction bound.

Evaluation Studio also exposes these attempts under **Subagents**, with separate Dining/Travel filters and links between parent and specialist reports. Each card shows the exact redacted payload, known parameters, context/version references, research-memory inputs, returned result and its own evaluations. New specialist responses record bounded, timestamped planning decisions, tool calls, public research, candidate extraction and Company MCP calls with nested step IDs. A direct hotel-linked Dining research path records web/extraction steps even when its DeepAgent planning-loop count is zero. Hidden reasoning is never captured. Older attempts explicitly show missing step evidence.

The independent observer evaluates each completed specialist attempt separately against its own assigned task and output. Technical checks run locally; the separate Subagent LLM judges option requires approval to send redacted specialist assignments, scoped memory, captured steps and outputs to OpenAI, with inference costs. It defaults off and also requires the general judge setting. Evaluation never invokes an agent or replays a prompt, research or inventory check. Specialist technical checks cover outcome, owner/domain/parameter correlation and approved-context consistency; DeepEval covers response relevance, supplied-context relevance and task continuity. AgentEvals trajectory metrics require a complete captured tool trace. Eligible-pool memory coverage remains skipped without an independently captured candidate pool. Missing evidence and disabled judges produce explicit skips, never fabricated scores. Main-run reports and their original technical checks are retained. Reports are atomically published and deduplicated by immutable call ID.

The run list shows the latest evaluation for each specialist attempt. Earlier reports remain available through existing report links, and the main run links each attempt to its latest judgments. Specialist judges assess the assigned domain only, even when a legacy payload repeated the complete parent request.

Each specialist list entry, detail view and attempt card identifies the originating main prompt by message ID and original user text, separately from the rewritten specialist assignment. The owner can open its matching main evaluation directly. Parent resolution checks user, conversation, run and prompt identity; hidden/excluded messages stay unavailable rather than being restored from an old report. Search also matches the parent prompt preview.

Discovery results contain scoped child query IDs and `candidate_results` underneath the original query result, preserving the API's one-result-per-input contract. Watches and notifications use the unavailable child IDs, including mixed lists where another candidate is already available. Recurring monitors retain their candidate set and refresh those Company checks without restarting opening timers. Unchanged observations and opening callbacks share main-owned delivery deduplication.

For day-by-day requests, main calls `compose_trip` after delegations. The composer validates each date, checks dining names against Company results for that date, verifies attraction citations, preserves round-trip dates and prevents destination activities before arrival. Budget totals combine returned Company fares/room prices with explicitly labeled dining/activity/transport estimates. Gaps return to the harness for targeted checks or research; raw research lists are not appended as a second recommendation section.

Main entertainment research searches tourism/attraction sites and established travel publishers broadly, then extracts named attractions with original evidence quotations, cited HTTPS URLs and suitable day periods. Other main research retains its explicit publisher-domain scope. The composer allocates concrete records across dates, excluding travel/transfer windows; generic headings and tourism navigation labels cannot become attractions. It requests more research when a daily period has no supported activity instead of filling the stay with repeated museum labels. Markdown-table evidence is supported without rewriting quotations. Dining continues to use separately checked meal records and venue-diversity constraints.

Company flight clocks are configured inventory, not airline timetables: durations depend on route distance and connections, with IANA timezones for configured cities and UTC clocks for unconfigured locations. City/IATA aliases collapse into a single stop; distinct airports remain distinct. In an itinerary, Travel checks flights before aligning hotel check-in to destination arrival, unless the user explicitly supplies check-in. Main validates that exact adjustment and rejects changes to other criteria. Ordinary standalone hotel searches retain their supplied dates.

Budget parsing preserves symbols and currency codes. Non-USD totals use the ECB daily reference feed when it supports both currencies, retaining the rate date and source in the plan. Prices are converted rather than relabeled. Missing conversion data remains an internal composition gap; prices in different currencies are never silently summed.

Pending and recent criteria are loaded from user/chat-scoped structured task records. The router receives this state for short replies and corrections. Main binds explicit replies such as `1 room`, `From Phoenix`, cabin changes and ISO checkout corrections before delegation, retaining the other supplied criteria. Explicit counts are grounded in the current user text or scoped earlier input. Clearing chat context excludes older criteria.

No customer defaults are supplied for dates, duration, occupancy, rooms, passengers, dining party size, cabin, budget or hotel quality. Values require current conversation evidence or a relevant owned saved preference. Unknown fields required for an inventory check remain explicit gaps; research-only recommendations can proceed without them. Generic request words such as “flights” cannot bind as named hotel targets.

Travel handles travel exploration and flexible-date comparisons before inventory validation. Main continues to maintain typed, versioned chat drafts that separate confirmed inputs from sourced candidates; context clearing or excluded evidence invalidates them. Preparation reuses existing shopping, research and guarded browser tools. No new subagent or live-pricing provider is introduced.

Delegations and task envelopes accept `watch_policy` (`normal` by default, or `observe_only`). Exploration/comparison intent enforces observe-only in the gateway regardless of model arguments. Such checks return inventory without watches, schedules, workflow starts or delivery records; subagents also refuse watch registration for an observe-only task. Exploratory results do not become pending availability tasks for unrelated follow-ups. Existing explicit checks and monitoring retain normal behavior. Provider inventory does not establish market-wide cheapest pricing.

```mermaid
flowchart LR
  UI[Original Aster chat] --> Main[Main DeepAgent :55468]
  Main -->|delegate_dining / HTTP| Dining[Dining DeepAgent :55472]
  Main -->|delegate_travel / HTTP| Travel[Travel DeepAgent :55473]
  Dining -->|search_dining / MCP| CD[Company Dining :55469]
  Travel -->|search_hotels / MCP| CH[Company Hotels :55470]
  Travel -->|search_flights / MCP| CF[Company Flights :55471]
  CD -->|Signed webhook| Dining
  CH -->|Signed webhook| Travel
  CF -->|Signed webhook| Travel
  Dining & Travel --> T[Shared Temporal :7233]
  T -->|Main notification activity| UI
  Main & Dining & Travel --> S[Scoped availability.sqlite / WAL]
```

## Requests and openings

The main harness creates ownership/correlation envelopes. Tool arguments contain only criteria and optional explicit monitoring requests. Internal bearer authentication and per-domain HMAC signatures are stored in the ignored, mode-0600 `.runtime/availability-secrets.json`. All services bind to loopback. Callbacks are fixed in Company configuration, never model-selected.

Subagents expose `POST /v1/availability/query`, `GET /v1/requests/{id}`, `POST /v1/watches`, `POST /v1/watches/{id}/cancel`, and `/health`. Each query returns `completed`, `needs_input`, or `error`. Successful options include their Company provenance and check time. The travel harness can invoke hotel and flight search tools concurrently; a missing or failed category does not hide a successful independent category.

```mermaid
sequenceDiagram
  participant M as Aster main
  participant S as Dining / Travel subagent
  participant C as Domain Company MCP
  participant T as Temporal
  M->>S: Authenticated, scoped query
  S->>C: DeepAgent calls domain search tool
  C-->>S: Structured availability
  S-->>M: Results per category
  M->>T: Start main receiving workflow
  M->>S: Register unavailable watches
  S->>T: Start subagent watch workflow
  T->>C: Activity calls domain watch tool
  Note over C: Persist opening time and inventory/outbox
  C->>S: Signed opening webhook (10 / 20 / 30 seconds)
  S->>S: Validate correlation and persist inbox before ACK
  S->>T: Durable dispatcher signals subagent workflow
  T->>T: Update shared availability and signal main workflow
  T->>M: Activity atomically saves one chat message and alert
```

Company's only initially unavailable resources are Carbone in New York (10 seconds), The Fifth Avenue Hotel in New York (20 seconds), and Emirates first class to Dubai (30 seconds). Timers begin at watch acceptance. Inventory, opening transitions and undelivered callbacks survive restarts. Further searches for the same logical request/monitor retain the opened state. Cancellation gates delivery independently of the Company's callback timing.

Repeated checks in the same chat reuse main-generated query IDs, including supported resource/city/cabin aliases. Cancelling a watch gives a subsequent fresh request a new identity. Notification deduplication uses the main application's event ledger in the same transaction as chat and alerts, so loss of a cache update cannot duplicate a delivered message.

## Trip itineraries

Trip itineraries carry scoped destination, date-range and traveler-count context. Dining expands that context into breakfast, lunch and dinner checks without asking for separate meal dates. Discovery is shared across dates within each meal, while Company checks every date/meal individually and returns meal-specific slots. The main planner receives compact coverage; full results and citations remain in the shared store.

Dining-only follow-ups such as “in Paris between those days, for lunch and dinner” also resolve the full range from the same user's same-chat travel records after the context floor. They expand only the requested meals across all dates, retain the known party size, and do not turn the request into a full travel itinerary. A 19-day lunch/dinner follow-up therefore performs 38 Company meal checks.

Hotel and flight discovery counts are grounded in the originating user message separately for each category. Unspecified counts are sampled from four to seven once per run and remain stable through retries. Explicit counts are honored through extraction and Company checks, with bounded supplemental research for larger lists; a verified shortfall is stated rather than filled with invented options. Star ratings, rooms and passenger counts are not list lengths.

Venue options and concrete item recommendations use compact preview rows: a small photo, a clickable name, and one short description. Public source pages must match the item/venue before their published image is used. Raster photos are size-bounded, cached under `.runtime/venue-photos/`, and served through authenticated `/api/venue-photos/{key}` URLs; the existing self-only image CSP remains unchanged. Missing photos produce a neutral fallback. Metadata is presentation only and is excluded from availability-change deduplication. Personalized shopping prose stays in the user's chat instead of the shared public-image cache. Retail recommendations stay with the main agent; no shopping subagent was added.

The itinerary composer fills meals from checked results, excludes meals before arrival or close to departure, and explicitly renders breakfast, lunch, dinner and entertainment sections. It prefers different venues across meal types and rejects plans containing more than two visits to one venue. Repeat repairs target only the affected meals. Entertainment is researched by the main harness separately from dining; no new subagent is introduced.

## Monitoring

Only an explicit user request creates a native Temporal Schedule. The main agent immediately checks the valid requested categories, then checks at the interval requested in the originating user message using the same HTTP/DeepAgent/MCP path. The default is five minutes when unspecified; all intervals have a one-minute minimum. The saved cadence drives both Temporal and the displayed acknowledgement/panel. Existing schedules without cadence metadata recover it from their owned originating message and are updated in place. An unavailable one-off request creates an opening watch only. An opening does not stop an explicit monitor.

Schedules use `SKIP` overlap, a five-minute catch-up window, a two-minute execution bound, and an end date. Earlier user deadlines take precedence. Unchanged results stay quiet; changes, failures, recovery and needed input appear in the original chat. The background panel shows status, last check, next check and cancellation controls. Main owns all chat and alert writes. Dismissal marks alerts read without deleting chat messages.

## Storage and restart compatibility

- `.runtime/availability.sqlite`: scoped requests, snapshots, subscriptions, monitor references, webhook inbox, delivery outbox and notification deduplication. No agent reads Temporal's internal database.
- `.runtime/checkpoints.sqlite`: main checkpoints; `dining-checkpoints.sqlite` and `travel-checkpoints.sqlite`: independent subagent checkpoints, scoped by role/user/chat/request/execution.
- `.runtime/company/*-inventory.sqlite`: independent Company inventory and webhook outboxes.
- `.runtime/application.sqlite`: main-owned chat, alerts, authoritative delivery deduplication and compatibility projections. Existing table names and foreign keys remain intact.
- `.runtime/temporal.sqlite`: owned exclusively by Temporal. Main queue `aster-main-v3`; subagent queues `aster-dining-v3` and `aster-travel-v3`. Legacy queue `aster-dining` retains `DiningWorkflow`, `DiningWatchWorkflow`, and their activity names to drain earlier executions.

## Local operation

Use `.venv/bin/python dining_stack.py start` to start dependencies in order; `status` reports readiness. The stack starts Temporal (7233, UI 8233), three Company services (55469–55471), and the two subagents (55472–55473). `manage.py start` also starts dependencies before Aster. Provider credentials enter subagents through a private pipe; Company services receive no model key.

Main startup checks subagent readiness. A failed subagent produces an availability error, never a direct Company fallback. Stopping main leaves companions running. After changing companion code, restart the stack explicitly with `dining_stack.py stop` then `start`; databases and pending Temporal histories are retained. Restart Aster with `manage.py stop` then `start`. Public tunnel and login behavior are unchanged.

Validation:

```sh
.venv/bin/python -m pytest -q
RUN_AVAILABILITY_TESTS=1 RUN_DINING_TESTS=1 .venv/bin/python -m pytest -q tests/test_availability_temporal.py tests/test_dining_temporal.py
.venv/bin/python -m validation.travel_matrix
```

The new integration test runs actual local MCP and HTTP services, DeepAgent harnesses, signed webhooks and Temporal workers against isolated databases. It verifies all three delays, main-worker downtime, duplicate delivery, native schedule configuration and execution, scoped APIs, cancellation and late-event suppression. Legacy dining integration remains separate to verify pending-work compatibility.

`validation.travel_matrix` uses actual GPT-5.4 mini main/subagent harnesses and live web searches, with isolated local Company/Temporal services and a temporary main database. It exercises Dubai room-count follow-up, Paris origin/cabin follow-up, Tokyo guest/room/date corrections, combined hotel/flight queries, a complete ten-day Dubai itinerary, unrelated conversation, and explicit monitoring/cancellation. It also checks both subagents' named-resource web searches. The detailed report is saved to `.runtime/travel-evaluation.json`; no real user's chats, browser or bookings are changed. Use `--itinerary` to repeat only the full trip, producing `.runtime/itinerary-evaluation.json`.

Generic discovery cannot be bypassed by a main-model shortlist: only user-named resources skip discovery. Flight extraction preserves connecting routes, rejects alternative hubs concatenated into one route, and rejects mixed-cabin evidence for a cabin-specific request. Recurring checks retain previously verified candidates while refreshing their Company inventory.

Hotel-anchored dining validation uses complete restaurant entries, including adjacent supporting sentences and paragraphs. A cited named-hotel introduction may resolve an explicit hotel reference inside a restaurant entry; it cannot replace that entry's proximity or placement evidence. Exact venue identity, source membership, any entry-level citation, the requested hotel relationship and nearby/on-site placement must agree. Unsupported, ambiguous or wrong-hotel candidates remain excluded. Validation repairs incomplete model excerpts from the captured research text without an extra model call. Returned dining sections retain exact supporting excerpts and `candidate_validation` acceptance/rejection diagnostics for dashboard inspection. The shared policy applies to every user and hotel.

`validation.travel_matrix --defaults` repeats the combined LA–Paris regression and omitted occupancy/date prompts through the real main/subagent models and local Company MCP. Its report is `.runtime/availability-defaults-evaluation.json`.
