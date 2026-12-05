# Verification history — October 27–28, 2026

## December 4, 2026 — L3 synthesis across chats

- Full regression: 960 passed, 47 optional skips. Final focused profile, backfill,
  API and inspector checks: 45 passed; the explicit sensitivity regression passed
  separately. A daily-scheduler integration check verifies D2 produces observations
  after D1 evidence coverage, without a manual profile write.
- Real-model synthetic acceptance passed for observed request patterns, compact
  alias-to-source citation mapping, confidence/label requirements, no durable-fact
  promotion, and cross-user isolation. Chromium acceptance passed for insight
  cards with source links, confidence and expiry, plus graph and owner scope flows.
- The normal runtime was restarted with the final D2 synthesis tool and independent
  per-insight grounding/sensitivity checks. Rejected claims and omitted unsupported
  graph citations are audited; supported insights can still be saved.
- Owner-approved regeneration completed for user01–user05. User01 has three explicit
  facts and four observations; user02 has four observations; user03 has one explicit
  fact; user04 has one observation; user05 has three observations. Every profile
  remains current after normal retrieval. All observation citations satisfy three
  source messages across two chats, and all five users retain zero pending source
  and graph reviews. Sparse evidence did not force additional observations.
- SQLite integrity/foreign keys, live HTTPS and owner/anonymous scope checks passed.
  Automatic dreaming is enabled and unpaused. Private backups and the final report
  `.runtime/l3-synthesis-final-verification.json` remain outside source control.

## December 4, 2026 — Memory Explorer

- 41 authentication, inspection, memory/API and background API tests passed.
  Coverage includes cross-user denial, owner-only ontology, bounded/searchable
  snapshots, complete graph endpoints, read-only inspection, forged/expired owner
  sessions, rate limiting, and separation from normal chat/account permissions.
- Real Chromium acceptance passed against isolated synthetic users: L0 records,
  L1 search, L2 nodes and labeled relationships, node dragging, zoom/reset,
  relationship confidence/source evidence, L3 profiles, owner unlock, ontology
  graph, user switching, mobile layout and owner logout. No page errors occurred.
  Screenshots: `.runtime/memory-inspector-preview/`.
- Inspected desktop graph/ontology and mobile screenshots. A pointer-capture issue
  found by the relationship-selection test was corrected and the browser flow
  rerun successfully.
- Deployed smoke checks passed: `/memory`, all four layers, owner selection of
  25 accounts, ontology, owner logout, and denial of normal account access with an
  owner-only session. The owner key file has mode 0600. No private memory values
  or access keys were printed by the smoke check.

## December 3, 2026 — Itinerary recovery

- Full regression suite: 938 passed, 47 optional skips. Final targeted progress
  and search-budget checks: 20 passed.
- Added the packaged `itinerary-recovery` skill and verified activation on a
  known-date retry without a date-selection marker. Skill metadata validation
  passed.
- 132 focused planner, itinerary, travel and agent tests passed. Regression cases
  cover repeated Day 1 prefixes, recovery through validated structured evidence,
  missing meals/attractions, preserved partial results at planning limits, and
  schema-valid forced tool choices.
- An isolated synthetic “yes pls” → failure → “ok try again” conversation passed
  with the real planner and sightseeing search: all seven dates completed in
  7 model calls and one search, with skill activation and no planner limit.
  Flights, hotels and meals used fixture inventory; no real booking or live
  availability claim was tested. Report: `.runtime/itinerary-recovery-acceptance.json`.
- Restarted the idle local Aster application with the fix; HTTPS health returned
  200 and the recovery skill loaded. Existing domain agents and Temporal remained
  running.

## December 3, 2026 — SQLite memory and dreaming agents

- Full regression suite passed: 933 tests, with 47 optional tests skipped.
- Real-model isolated acceptance passed: D1 extracted two explicit user preferences
  into L1, created embeddings and L2 graph links; D2 produced a grounded L3 profile.
  Cross-user retrieval returned no notes. The synthetic report is saved locally in
  `.runtime/memory-dreaming-acceptance.json`.
- The real local Temporal integration passed (2 tests): a sweep dispatched a child
  dreaming workflow, executed a checkpointed DeepAgent, persisted its note, and
  recovered the existing schedule across worker restart.
- Final focused memory/API tests passed (24 tests), including message/episode ID
  mapping, forgotten candidates, ontology versions, inheritance, ownership,
  settings, stale writes and dependent-memory invalidation.
- Local rollout used a consistent SQLite backup before migration. Integrity and
  foreign-key checks passed; the original 25 users, 257 chats, 2,373 messages,
  4 facts and 51 login records were preserved. Main, Dining and Travel health
  checks, the scoped HTTPS memory API and the installed Temporal schedule passed.
  Both automatic D1 and D2 jobs subsequently completed on the local runtime.
- These checks do not establish compatibility with live booking websites, which
  were not exercised by this memory change.

The sections below record successive versions. The latest Browser Use migration section describes the current implementation; earlier custom-executor checks are historical.

The application was built fresh in `aster1`. The previous Aster listener was stopped with SIGTERM after its working directory and ownership of port 55468 were verified. Its source and historical databases were preserved.

## Controlled checks

**23 tests passed**, including real Chromium tests. Machine-readable results: `.runtime/tests.xml`.

- Ten unique Argon2id-protected accounts; all can log in, change temporary passwords, and log out.
- User ownership enforced for conversations, memory, runs, approvals, and downloads.
- Origin protection, host validation, login throttling, and safe text/link rendering.
- Session summary coverage, raw-message fallback after summary failure, long backlogs, restart persistence, and preservation of the current message verbatim.
- Fact provenance, secret exclusion, FTS5 retrieval, forgetting, and stale-context invalidation.
- Real DeepAgents/LangGraph execution with controlled model responses; approvals survive service/checkpointer restart and rejection performs no action.
- Real Chromium navigation, filling, selection, screenshots, HTTP downloads, saved cookie persistence, and invalidation of approvals when a page changes.
- Action receipts prevent repeated submissions, and `/stop` is retained in the session journal.

## Live provider check

**Passed**, using the existing Keychain credential and GPT‑4.1 mini. Results: `.runtime/live-acceptance.json`.

Verified OpenAI Responses `web_search`, real browser navigation, the actual loaded page title, model-generated session summaries, durable fact extraction, and same-session follow-up recall. Test storage was isolated from application user data. The acceptance script limits the two turns to six main model calls and one web search, plus bounded summary calls.

Initial acceptance attempts exposed a tool-argument mismatch and an outdated heading assertion; these were corrected before the successful run. Controlled results are not represented as live model evidence.

## Browser-to-server check

**Passed**, in real Chromium with HTTPS certificate validation enabled. Results: `.runtime/ui-acceptance.json`.

Verified the actual login form, first-login password change, streamed response rendering, summary persistence, long-term memory recalled in a new conversation, reopening an earlier conversation, and logout. There were no JavaScript page errors. The only chat buttons were New Chat and Logout.

The bootstrap test used pristine user10, then removed its test conversations, facts, logins, and graph checkpoints and restored its original temporary password and first-login requirement. After testing, all ten accounts remained ready for first login and the production conversation/fact stores were empty.

## Local operation

- Canonical address: `https://aster.localhost:55468`.
- Listener bound only to `127.0.0.1`, with HTTPS provided by Uvicorn.
- Certificate and private-key copies match the existing Aster files byte-for-byte.
- Initial account credentials have filesystem mode `0600`.
- No automatic startup service was installed.
- No vector retrieval, hosted tracing, unrestricted shell tool, or host filesystem tool is enabled.

The app uses a manual launcher. Websites can still require manual login/CAPTCHA completion or reject automation. Model-generated summaries and fact extraction remain probabilistic; inspect, correct, and forget controls are available through chat commands.

## Official-source policy update

Chat, official-domain selection, and memory use **GPT‑4.1 mini**. Web search uses **GPT‑5.4 mini** with native `filters.allowed_domains` and low reasoning effort. There is no unfiltered fallback or brand/domain lookup table.

**43 controlled tests passed**, including model separation, dynamic native domain filters, and real Chromium checks. Latest results: `.runtime/tests.xml`.

Source domains are chosen for each request rather than through a brand/domain mapping. Source-policy tests cover multiple unrelated domains, hostname lookalikes, credentials in URLs, mixed-source provider output, missing citations, stale citations, browser links, old tabs, redirects, and HTTP error pages. Rejected search text is withheld from the agent; only matching official URL leads remain for direct reading. Unverified research ends with an evidence-gap response instead of uncited model claims.

The bounded live check passed for both Amex and NASA. The main agent dynamically selected americanexpress.com and nasa.gov respectively; accepted citations were restricted to those domains. Search used GPT‑5.4 mini while the conversational agent and summary model remained GPT‑4.1 mini. Results: `.runtime/official-acceptance.json`.

Official-site identity remains a judgment by the main agent; API filtering and runtime URL checks enforce the selected domain scope and exact accepted citation URLs. Native filtering does not independently prove website ownership.

## Citation false-rejection fix

The latest non-browser regression run passed **44 tests**, with four optional Chromium tests skipped. Evidence: `.runtime/tests.xml`.

Production replay identified two causes of false rejection: the answer omitted an `utm_source=openai` parameter from a verified source, or it added detail-page URLs when only an official catalog URL had been verified. Citation matching now ignores UTM attribution only and restores the actual evidence URL. Functional query parameters, page paths, and fragments remain significant. Unverified detail links can use a strict verified ancestor page, explicitly labeled “official overview.” Other unsupported citation lines are removed without suppressing valid results. Streaming no longer inserts the old rejection message for each unsupported line.

All three recorded failed answers were replayed without provider calls and retained useful content with verified links; the Amex card result used four clearly labeled overview links. Replay metadata: `.runtime/link-validation-replay.json`. Saved historical messages were not rewritten.

Fresh bounded live checks passed for Amex, NASA, and Amazon, including usable delivered answers and clickable verified source links, not just accepted source metadata. Results: `.runtime/official-acceptance.json`. Native official-domain filters and the GPT‑4.1 mini chat/memory plus GPT‑5.4 mini search configuration remain active.

## Memory scope and recency update

**63 controlled tests passed**, including all four real Chromium tests. Results: `.runtime/tests.xml`.

- Ordinary questions, temporary tasks, bare confirmations, and assistant assumptions cannot become permanent facts through importance scores alone. Promotion requires explicit user remember intent, a valid user source, supporting evidence, and a stable fact key; `/remember TEXT` provides a deterministic save command.
- Permanent storage stays separate from session messages/summaries. Active facts carry timestamps, provenance, status, and correction links. FTS5 retrieval ignores generic stopwords and combines relevance, freshness, and importance.
- Context uses an older summary snapshot plus recent exact exchanges and uncovered messages, without duplicate coverage. Original user statements ground older summaries separately from the generated synopsis. Current requests and recent corrections take precedence over permanent defaults.
- Tests cover same-user session isolation, cross-user isolation, summary failure/restart/backlog recovery, fact recency, correction/reconfirmation, forget dependency invalidation, concurrent forget versus an in-flight digest, legacy quarantine, and quarantine correction/review.
- No chat buttons were added. `/remember` and `/memory review` are text commands alongside existing controls.

The final **live HTTPS browser check passed** with GPT-4.1 mini: nine chat calls and fifteen summary calls, zero searches, isolated temporary accounts/storage. It verified the original broad-profile → “what about other states?” replay asks for clarification; an unrelated session's Resy task is absent; a genuine dining follow-up retains its same-session constraints; permanent recall, correction precedence, forgetting, natural explicit saves, streaming, login/logout, certificate trust, and the two button types work. No browser page errors. Results: `.runtime/memory-acceptance.json`; screenshot: `.runtime/memory-acceptance-ui.png`.

Migration first made a mode-0600 SQLite backup, quarantined 38 legacy automatic facts, and rebuilt nine summaries using nine live summary calls. Audit found an attribution error in one regenerated synopsis; summary grounding was strengthened with server-selected original user statements and the original scenario was replayed successfully. The owner then requested a full memory reset for user01/user02: 35 + 3 permanent/quarantined facts removed, eight + one session contexts reset, and old graph checkpoints removed. All 78 + 4 visible historical messages were preserved. Reset context was verified empty for every affected session, and SQLite integrity/foreign-key checks passed. Evidence: `.runtime/memory-clear.json` and `.runtime/memory-upgrade.json` (the latter describes the earlier migration before the reset).

Memory clearing prevents use as agent context; visible chat history and protected owner backups remain. Model-generated wording remains probabilistic, so the implementation keeps original user evidence and uses clarification for ambiguous intent.

## Browser actuation and runtime clock upgrade

**88 controlled tests passed**, including real Chromium execution and exact public-origin/host isolation. Evidence: `.runtime/tests.xml`.

Coverage includes controls beyond 400 navigation links, hidden-radio labels, native lists with 250 options, custom controls, contenteditable/date fields, frames, open shadow DOM, stable/stale targets, overlays, hover/drag, popups/native dialogs, owned uploads, screenshot-bound visual targets, explicit provider-scope approval, rejection/cancellation, duplicate prevention, and independent receipt reconciliation. Invalid/missing or already-satisfied transaction criteria are rejected before dispatch. Clock tests cover UTC/local date boundaries and timezone handling.

The final capped **live GPT-4.1 mini HTTPS UI acceptance passed**: 17 main model calls and 3 summary calls, no searches or real purchases. Synthetic cart flow selected size 10, requested meaningful approval, submitted once, verified item/size/quantity/price, and never checked out. A separate canvas flow delivered actual screenshot pixels to the model, resolved an observed visual target, requested approval, and verified the result. File drop, login/password change/logout, certificate trust, two-button UI, and Phoenix runtime date/time passed with no browser JavaScript errors. Read-only discovery on the actual shoe page found size 10 and Add to Cart beyond site navigation; no real site mutation was dispatched. Evidence: `.runtime/actuation-acceptance.json` and `.runtime/actuation-acceptance-ui.png`.

Live acceptance used isolated temporary accounts/storage. Earlier failed acceptance attempts drove fixes for incomplete action planning, expected-state validation, typography normalization, actual screenshot delivery, and stale model permission questions. Production conversations and passwords were retained. External sites can still require manual login/human verification or deny automation; fixture success is not a guarantee for every website.

Deployment retained 10 users, 10 sessions, 120 messages, and zero current durable facts; SQLite integrity passed, original TLS hashes matched, and the app remains bound only to `127.0.0.1:55468`. The final targeted checks passed 27 tests after adding the duplicate receipt ID to recovery responses.

The requested ngrok tunnel is connected and forwards to the existing HTTPS listener with upstream certificate verification and local HTTP inspection disabled. Exact public host/origin configuration is stored in owner-only `.runtime/public-origin.json`. Public HTTPS health, login-page delivery, anonymous data rejection, and foreign-origin mutation rejection passed. Evidence: `.runtime/public-acceptance.json`. Automatic approval review initially rejected a password-bearing public login test. The owner explicitly approved one temporary-account public login/logout test, which then passed through the public HTTPS address: secure cookie flags, required password-change gate, logout/session invalidation, and cross-origin rejection were verified. No password was changed and no test chat was created. The owner chose to retain the assigned free ngrok address. The imported ngrok token was moved to owner-only configuration and its import file removed.

## Cart validation recovery fix

The latest production shoe attempt exposed a control-flow gap: `buy PRODUCT` and a follow-up `yes` did not retain actionable task intent. After a cart tool call omitted `expected`, the backend correctly rejected it before dispatch, but the agent performed an irrelevant verify-only call and ended with an unsupported stock explanation.

The agent now recognizes direct buy/purchase requests and resolves short confirmations only from the immediately preceding user task in the same session. A rejected validation request retains its operation/target/purpose and explicit no-dispatch evidence. The model must correct that request and invoke the action to obtain its real approval; a subsequent standalone verification cannot clear the outstanding repair. Submission receipts, approvals, and duplicate blocking remain enforced.

**91 regression tests passed**, including real Chromium reproduction of missing expected → failed verify → corrected request → approval → one verified cart click. A capped live GPT-4.1 mini reproduction with isolated storage and a synthetic shop passed in 8 model calls, 8 browser steps, zero searches and zero real-site mutations. It recovered from an injected missing-check rejection, requested approval, added once, independently verified the result, and made no out-of-stock claim. The first acceptance run reached its 10-call test cap during verification; the final run used a 14-call cap and completed within 8. Evidence: `.runtime/cart-repair-acceptance.json`. This verifies the specific recovery path, not compatibility with every website or live stock availability for the user's selected shoe.


## Browser Use migration — October 28, 2026 (current)

Deployed local open-source Browser Use 0.13.14 in an isolated Python environment, with GPT‑5.4 mini for browser planning. GPT‑5.4 mini remains the Responses web-search model with native official-domain filtering; GPT‑4.1 mini remains the chat/memory and independent verification model. DeepAgents/LangGraph delegates complete browser goals through one `browser_task` tool.

Removed the active custom `browser.py` and `browser_dom.js`, old `browser_action` tool, expected-state schema, target-handle executor, and intent/repair gates. Their previous tests/scripts and implementation snapshots are archived privately under `.runtime`; old action tables remain as historical audit data. The new host only manages per-user profiles, network scope, dialogs and downloads. Actual browser perception and execution use Browser Use, including its Actor API for labels absent from the indexed DOM, hover and drag. Main application dependencies remain separate from the pinned Browser Use environment.

**76 regression tests passed**, including real Chromium profile/cookie persistence and isolation, authentication, ownership, memory, clock, citations, and LangGraph approval replay. New boundary tests cover fresh separate checkout approval, once-only decisions, rejection, unknown-duplicate blocking, restart invalidation, cancellation, provider scopes separated from research citations, HTTP error evidence rejection, and invalid verifier evidence IDs. Latest regression report: `.runtime/tests.xml`.

The no-paid-call real-library checks passed: hidden-radio label selection, nonunique-selector rejection, stable target binding, selection changes altering that binding, disabled-control detection, native confirmation auto-accept disabled, separate explicit native approval/rejection, worker hard cancellation and preserved profile. A separate actual worker/IPC test changed the price after the proposal; approval was invalidated and no cart or purchase click executed. Reports: `.runtime/browser-use-controls.json` and `.runtime/browser-use-boundary.json`.

The capped **live Browser Use cart acceptance passed** with GPT‑5.4 mini: 11 browser model calls, synthetic size-10 shoes, meaningful inline approval, one cart addition, grounded independent verification, zero purchases and zero real-site mutations. Report: `.runtime/browser-use-acceptance.json`.

The final **live trusted-HTTPS UI acceptance passed**: login and first-password change in isolated storage, streamed chat, real Browser Use delegation, inline text approval before mutation, exactly one cart addition, verified result, persisted summary, and logout. It used 2 GPT‑4.1 mini chat calls, 13 GPT‑5.4 mini browser calls, 1 summary call, and a separate independent verification call; zero searches, zero real-site changes, no browser JavaScript errors. Only New Chat and Logout buttons were present. Report: `.runtime/browser-use-ui-acceptance.json`; screenshot: `.runtime/browser-use-ui.png`.

Failed acceptance attempts exposed integration issues that were corrected before deployment: query-result positions were confused with actionable indices, hidden labels were absent from the library's indexed DOM, brief library memory hid actual DOM query results, transport-session IDs were mistaken for stable node identity, and free-form evidence quotations caused false verification rejection. The worker now supplies actual post-action state and preserves Browser Use's read-state results. The verifier references numbered excerpts supplied by the server, which resolves IDs to exact observed text.

The key travels to the isolated worker only through its input pipe; telemetry, cloud sync, default extensions, CAPTCHA solving, permission auto-grants and arbitrary code/file/shell tools are disabled. Consequential actions and native confirmations require durable, user-owned proposals; after approval the current target, options and price are checked again before a persisted dispatch receipt permits execution. Cancellation kills the worker process group and closes only that user's browser. Restart invalidates pending browser approvals and retains uncertain dispatches without replay. Selected public-provider transitions require approval and cannot broaden research citations.

Deployment made protected SQLite backups, verified zero active production runs, gracefully stopped the verified old listener, and launched the replacement on `127.0.0.1:55468`. All **10 accounts, 14 sessions, 154 messages and 0 current durable facts** were retained. SQLite integrity and foreign-key checks passed; original TLS file hashes are unchanged. Trusted local and public-ngrok HTTPS health checks passed; no login credentials were sent during these deployment checks. Server logs contained no provider-key pattern. Deployment report: `.runtime/browser-use-deployment.json`.

Synthetic success does not establish universal website compatibility or current stock on the user's real shoe page. Real websites may still require visible manual login/human verification or reject automation. No real cart addition, purchase, booking or message was made during this migration's acceptance tests.

## Readable approval cards — October 28, 2026 (current UI)

Pending actions now show a plain-language summary, website, user request, selected options and displayed price, with **Approve** and **Cancel** buttons. Typing `approve` or `cancel` while that card is visible uses the same exact-action endpoint. IDs remain internal and no JSON or approval code is displayed. Button responses are recorded as ordinary user messages, preserving session-summary coverage. Older approval messages and coded responses are presented readably without rewriting saved historical records.

**79 regression tests passed**, including a real trusted-HTTPS Chromium UI test with isolated accounts and deterministic models: approve/cancel buttons, both text shortcuts, reload persistence, stale-action rejection, unbound API-text rejection, once-only decisions, login/password change/logout, and zero browser JavaScript errors. No paid API calls or real website mutations were used for this change. Screenshot: `.runtime/approval-ui.png`; current suite: `.runtime/tests.xml`.

The app was gracefully restarted after verifying zero active runs. All account/chat counts and TLS file hashes remained unchanged; SQLite integrity and foreign-key checks passed. Local and public-ngrok HTTPS health checks passed. Deployment report: `.runtime/approval-ui-deployment.json`.

## Search receipt correction and in-app browser view — October 28, 2026 (historical; takeover added below)

The production Nike Streakfly attempt stopped on the homepage: catalog search/open/dismiss controls were treated as transactions, and `send_keys(ENTER)` did not observe keyboard focus. A prior search receipt therefore blocked later unrelated searches; the final verifier then described absent cart/checkout evidence rather than the actual policy block. No cart action was recorded for that failed task.

Search classification now uses live HTML search/searchbox and GET-form semantics, independent of brands. Keyboard actions observe and bind the actual focused node, safe field value, and form. Search navigation is preparation; account, payment, POST and unknown submissions retain approvals. Duplicate detection includes transaction context and preserves both legacy target-specific and unobserved-keyboard receipts. Historical receipts were not deleted. Terminal blocks retain and report the actual cause.

Chromium now runs headlessly by default. The app displays a small read-only browser panel with current URL and authenticated JPEG updates about every 1.5 seconds. Desktop places it beside chat; mobile places it above messages and allows collapse. Frames follow the Browser Use tab target, are cached in memory with bounded recent-run retention, freeze at completion, never switch an old run to a newer task's page, and clear on logout/restart. Both metadata and frame APIs enforce server-derived ownership. No model calls are used for preview updates. Interactive takeover is not implemented; manual login/human verification requires the documented local headed mode.

**82 regression tests passed**, including real trusted-HTTPS UI with the actual headless browser host, desktop/mobile layout, readable buttons/text approval, focus/search versus checkout classification, legacy receipt protection, correct preview tab selection, frozen-run isolation, cross-user rejection, and existing auth/memory/clock/source checks. No extra dependencies were needed. Preview screenshots: `.runtime/browser-view-ui.png` and `.runtime/browser-view-mobile.png`; suite report: `.runtime/tests.xml`.

`validation/search_boundary.py` passed through the actual guarded Browser Use worker with deterministic planning: two different catalog queries completed despite an old coarse Enter receipt, no transaction approval was requested, the focused query was bound, the old receipt remained intact, and final preview images remained available. Zero paid calls and zero real-site mutations. `.runtime/search-boundary.json` records the result. Actual library controls/native dialogs/cancellation were rechecked successfully, including observed keyboard focus and loopback CDP, without paid calls.

The capped **live read-only Nike check passed** using GPT‑5.4 mini in a fresh headless profile: **7 browser calls**, one independent GPT‑4.1 mini verification, actual Streakfly 2 catalog results, and a usable preview. No cart, checkout, login, account change or purchase was approved. Report: `.runtime/nike-search-acceptance.json`; observed public-page frame: `.runtime/nike-search-preview.jpg`. This establishes that the catalog-search blockage is fixed; it does not claim that a real cart addition or checkout completed.

Deployment verified zero active runs, made owner-only SQLite backups, gracefully restarted the verified listener, and retained **10 accounts, 19 sessions, 184 messages, and 0 current durable facts**. SQLite integrity and foreign-key checks passed; original TLS hashes are unchanged. Trusted local/public-ngrok health checks passed, and Uvicorn remains loopback-only on port 55468. No account credentials were sent through ngrok for these deployment checks. Report: `.runtime/browser-view-deployment.json`.

## Completion scroll stability — October 28, 2026 (current UI)

The completion handler previously reopened and rebuilt the entire message list. Every recreated message issued a smooth scroll to the bottom, the composer was refocused, and the browser panel was hidden/restored. Completion now reconciles saved message IDs against existing DOM nodes, reuses the streamed answer, preserves focus/drafts, and retains the same browser panel. Initial navigation scrolls once; streamed output follows only when the reader is already at the bottom. User scroll gestures cancel a queued follow.

A real trusted-HTTPS UI regression uses a long conversation and real headless preview: scroll into earlier messages, keep a draft and non-composer focus, stream/deliver/complete a response, and assert unchanged reading position, stable message nodes, retained browser layout and draft/focus. A separate phase verifies normal bottom-following still works. Approval buttons and text/reload behavior remain covered. The running server serves the new static JavaScript without a restart or interruption to browser tasks. No paid API calls or production account/data changes were required.


## Generic browser recovery and input handoff — October 28, 2026

The Resy/Kid Sister run reached `widgets.resy.com/#/login?next=/book`; it did not attempt phone entry. The worker reported missing phone verification, but the parent verified only the surrounding restaurant text and the final formatter replaced the useful blocker with a background availability error. Input pauses and interactive takeover were absent; multiple ordinary action errors also terminated the worker immediately.

Implemented a generic input interrupt alongside approval interrupts, persisted under the user/run/task with exact-ID replies and one active task per user. Non-secret answers use the existing composer and session transcript. Private steps use an authenticated interactive preview and direct scoped browser input, never conversation messages or model tool parameters. Input pauses survive graph/service restart; replacement workers receive previous answers/action receipts and inspect first. Transient website widgets may expire and need manual completion again. Cancellation/logout revoke control. Password/code prompts are routed to manual takeover; validation responses exclude input values.

Observations now collect visible same-origin and cross-origin frames and prioritize active forms/dialogs over background content. Final verification excludes background text. Ordinary failures return recovery feedback instead of immediate termination, capped at six failures and two identical failed approaches, with progress and a final attempt journal. CDP reconnect inspects only. Changed approvals are invalidated and renewed. An uncertain dispatched submission permits inspection, never automatic repetition; actual confirmation can resolve the unknown outcome. Risk classification examines URL paths/actions rather than words in hostnames. No website-name mappings or Resy-specific execution rules were added.

Verified actual Browser Use/Chromium observations and private takeover with `validation/recovery_controls.py`: cross-origin phone form, manual OTP step, current-frame evidence, ownership/stale-ID rejection, revocation after pause, and no private code in persisted messages/events/action journal. Zero paid calls and zero real website mutations. Report: `.runtime/recovery-controls.json`.

Verified actual guarded worker recovery with `validation/recovery_boundary.py`: a stale selector recovered; a changed price required a second approval before one submission; a simulated connection failure after the real synthetic click allowed observation and verification without repeating the click; repeated identical failures stopped after three attempted lookups with zero submissions. Zero model calls and zero real website mutations. Report: `.runtime/recovery-boundary.json`.

The capped live GPT-5.4 mini acceptance completed phone information → approved synthetic SMS action → private OTP takeover → approved final booking → independent confirmation, with **7 browser model calls and 1 GPT-4.1 mini verifier call**, and exactly **1 synthetic booking**. The limit was 18 browser calls. An earlier setup attempt stopped on an unexpected navigation approval and led to the hostname-classification correction; it sent no SMS and made no booking. No real reservation, SMS, payment or account change was performed. Report: `.runtime/recovery-acceptance.json`.

The trusted-HTTPS UI test covers reload during both input stages, premature Continue rejection, rejection of code entry in chat, direct private field entry, final approval, exactly-one booking, no frontend errors, and no automatic durable memory. The regression suite also covers graph restart, worker replacement context, scope, per-user isolation, cancellation, validation redaction and observation reconnection.


A final regression exposed an intermittent approval/checkpoint race: returning from the graph stream at an interrupt could leave its saver finalizer unfinished, so a fast resume could present the same approval again. The service now explicitly closes/awaits the stream and settles the preceding paused execution before accepting a bound reply; an ownership check precedes that wait. A deterministic delayed-finalizer test reproduces the race and verifies a single approval. **95 regression tests passed**, including all real Chromium/HTTPS tests (`.runtime/tests-recovery.xml`).

Deployed to the existing HTTPS listener on port 55468 (PID 26494) after confirming zero active runs and making owner-only SQLite backups (`application.sqlite.before-recovery` and `checkpoints.sqlite.before-recovery`). Preserved **10 accounts, 23 sessions, 246 messages, and 0 current durable facts** exactly. SQLite integrity and foreign keys passed; TLS certificate/private-key hashes are unchanged; the listener remains `127.0.0.1:55468`. Local and existing public-ngrok HTTPS health checks passed. No provider-key pattern appeared in server logs. Deployment report: `.runtime/recovery-deployment.json`. No existing production booking was retried or submitted as part of deployment.


## Visible browser exceptions — October 28, 2026

The subsequent Nike Pegasus 42 run reached product search results, then recorded one click and three wait failures under a generic "stale target before dispatch" label. The wrapper discarded the underlying exception, location and failed target. Read-only inspection of the same live tab later resolved a valid, visible product link and read the page successfully; this did not reconstruct the historical exception or prove that the failed attempt chose the same element. No purchase or cart action was performed during diagnosis.

The worker now records sanitized exception types/messages, named observation stages, action stages, source locations, short stack frames, requested target and dispatch state before returning recovery feedback. Separate observation stages include browser connection, page snapshot, frame snapshot, combining observations, target resolution and target metadata. A task-owned SQLite diagnostics table retains failures even when they precede an action row. Realtime diagnostic events show human-readable text; unverified final responses append details. `/debug` retrieves diagnostics scoped to the current user/session, and an owned run API returns structured details. Raw locals, credential/header assignments, known typed values, tokens, email/numeric codes and URL credentials/query/fragment are excluded.

Unit checks cover actual exception preservation and stage tagging, source and target capture, secret redaction, persistence before action registration, final-response and command formatting, and cross-user API rejection. A trusted-HTTPS Chromium test verifies visible error details, reload persistence, `/debug`, no raw JSON display and no frontend errors. Screenshot: `.runtime/exception-debug-ui.png`. The actual guarded worker boundary check also injects a snapshot `TypeError` before a wait operation, verifies the original type/stage/message and no dispatch, then successfully executes a wait. Zero paid API calls and no real site mutations. Historical exceptions remain unavailable; a fresh failing attempt is needed to diagnose the original transient Nike failure precisely.


**100 regression tests passed**, including the real HTTPS exception-display test (`.runtime/tests-diagnostics.xml`). Deployed after confirming zero active runs and taking owner-only database backups (`*.before-diagnostics`). Existing account/session/message/fact counts, SQLite integrity, foreign keys and original TLS hashes were preserved. Local and existing public-ngrok HTTPS checks passed, the served frontend includes diagnostic events, and port 55468 remains loopback-only. No provider-key pattern appeared in server logs. Report: `.runtime/diagnostics-deployment.json`. Deployment performed no shopping or booking actions.

## Serialized browser connection recovery — October 28, 2026

The latest Vomero 18 run successfully opened the product page, then lost its CDP control connection before the next click. Recovery reported uninitialized clients, missing focus, and a final-inspection timeout. The original cause of socket loss remains unproven. Code inspection found that the application's direct reconnect could overlap Browser Use's automatic reconnect, while a connection-stage `ValueError` skipped recovery entirely.

The pinned-runtime adapter in `browser_connection.py` now serializes both callers, coalesces queued healthy reconnects, shares a two-attempt failure budget, restores the previously observed tab, probes the live page attachment, and invalidates cached DOM references. Reconnect plus fresh observation is bounded to 35 seconds in the observer. Stale selectors do not trigger connection replacement. A pre-dispatch failure returns to planning with new page state and does not replay old controls; an interruption during revalidation invalidates the previous approval. Recovery never navigates or substitutes a different tab when the original observed tab has closed. Each model step checks page connectivity before capturing state. Final inspection failures preserve diagnostics and return unverified without crashing or verifying from old page evidence.

The disconnect tests also exposed missing action-category metadata in approval replies. Those replies now identify consequential actions so an uncertain post-dispatch submission immediately restricts the worker to inspection; the parent's duplicate-receipt protection remains in place.

**110 regression tests passed**, including real Chromium and trusted-HTTPS UI checks (`.runtime/tests-connection-recovery.xml`). `validation/connection_recovery.py` passed seven scenarios through the actual Browser Use guarded worker: real socket disconnect with concurrent recovery callers, pre-dispatch disconnect, lost focus, disconnect after approval requiring fresh approval, post-submission disconnect without duplicate execution, rejection after recovery, and unavailable final inspection. Successful synthetic orders occurred exactly once, rejected/final-inspection-only cases made zero orders. The existing changed-price/uncertain-submission/recovery-limit boundary suite also passed. These checks used deterministic planning, isolated profiles and databases, **zero paid API calls**, and **zero real-site transactions**. Reports: `.runtime/connection-recovery.json` and `.runtime/recovery-boundary.json`. No real Nike cart or purchase was completed by these checks.

Gracefully restarted after confirming zero active runs and making owner-only SQLite backups (`*.before-connection-recovery`). The running backend is PID 29637. Preserved **10 accounts, 25 sessions, 254 messages, and 0 current durable facts** exactly. Local and existing public-ngrok HTTPS health passed, SQLite integrity/foreign keys passed, TLS hashes are unchanged, and the listener remains `127.0.0.1:55468`. No provider-key pattern appeared in server logs. Deployment report: `.runtime/connection-recovery-deployment.json`.

## Website information entry in the side panel — October 28, 2026

The existing browser preview allowed control only during a manual login/verification pause, and text entry required the separate masked field. Information prompts such as a phone number required a chat reply. Both information and manual pauses now automatically open/expand the same website panel for user control. Clicking a website field allows direct typing/paste, keyboard navigation, editing and scrolling; the masked entry field remains available for mobile keyboards and composed text. Continue drains accepted input in order before returning control to the agent. Non-secret chat replies still work. Desktop keeps the browser beside chat; smaller screens place it above messages.

The completion API explicitly distinguishes website completion from a chat answer. Directly entered values are not copied into the completion message, graph answer, or action receipt; the worker receives a request to inspect the current entered state instead. Missing phone/required fields or remaining private login challenges prevent premature Continue. Manual operations remain scoped to the authenticated user/run/pending input ID. A queued operation rechecks that binding after acquiring its execution lock, preventing an operation that was waiting during cancellation from executing later. The model stays paused while the user controls the page; model-initiated consequential actions retain normal approval controls.

**113 regression tests passed** including two actual Chromium/trusted-HTTPS flows: chat-based phone reply and direct side-panel phone input via typing/paste, then private cross-origin OTP entry, explicit SMS/final-booking approvals and exactly one synthetic confirmation. Tests cover reload during both input stages, automatically expanded control, premature Continue rejection, OTP exclusion from chat/events/action receipts, no copying of directly entered phone text into chat/action receipts, and cancellation/ownership checks. Zero paid model calls and zero real reservations, messages or purchases. Screenshot: `.runtime/website-panel-input-ui.png`; suite: `.runtime/tests-website-panel.xml`.

The user explicitly chose immediate restart while user02 had a manual input pause. Protected SQLite backups were made (`*.before-website-panel`), the app was gracefully restarted, and the exact pending run status, input ID and approval payload hash were preserved. Website login widgets may still require reopening after browser restart. The running backend is PID 31375. Preserved **10 accounts, 31 sessions, 314 messages, and 0 current durable facts** exactly. Local/public-ngrok HTTPS, updated frontend delivery, loopback-only binding, unchanged TLS hashes, SQLite integrity/foreign keys and absence of provider-key patterns in server logs all passed. Report: `.runtime/website-panel-deployment.json`.

## Live Chromium entry surface and GPT-6.1 Terra — October 28, 2026

The user clarified that interactive browsing is needed only when information must be entered, the ordinary small visual preview should remain, and no separate visible entry textbox is wanted. The normal preview remains unchanged. During an owned information/manual pause, the panel now opens a live Chromium screencast over authenticated WSS, receives clicks/keyboard input directly in the website's fields, and closes that connection on Continue/Cancel/logout. The former visible Website entry form is removed. An invisible, immediately cleared keyboard bridge supports paste, composed text/IME, and mobile keyboards; it is not an additional visible form field or stored chat input. Printable single-character entry preserves native keyboard events; pasted/composed strings use text insertion without a shared host clipboard.

The live controller enforces exact Origin/Host, current login ownership and password-change status, owned run/pending input ID, bounded operations and payloads, one controller per user, monotonically increasing input IDs, and ongoing revocation checks. It never exposes CDP or arbitrary code/navigation/file operations. Frames are ephemeral and the queue retains only the latest frame; pacing does not discard the final keystroke's visual update. Input acknowledgments return keyboard hints without field values. The model remains paused during direct user control, and normal agent approval controls remain in place afterward.

The requested browser model is now **`gpt-6.1-terra`**. Official model/migration documentation and the existing API credential were checked. Browser Use 0.13.14's reasoning-model defaults predate GPT-6, so the adapter explicitly sets low reasoning effort and omits sampling parameters. Its planner uses structured JSON outputs rather than native OpenAI function calling; the existing Chat Completions integration passed a live compatibility probe. Chat/memory/outcome verification remain `gpt-4.1-mini`; official-source web search remains `gpt-5.4-mini`. References: https://developers.openai.com/api/docs/models/gpt-6.1-terra and https://developers.openai.com/api/docs/guides/latest-model .

**119 regression tests passed**, including actual Chromium/WSS/trusted-HTTPS phone-to-private-login flows, direct typing/paste/IME, no separate entry field, automatic expansion only for input, and return to the 350px preview during approval/agent work. Tests also cover unauthenticated/cross-origin/cross-user/stale/completed-run control rejection, repeated-command rejection, revocation and secret-free validation errors. The first composed-text test exposed suppression of an unrelated following character; deduplication now applies only to the composition's own matching final input. Suite: `.runtime/tests-live-browser-control.xml`; screenshot: `.runtime/website-panel-input-ui.png`.

Live model validation used **one capped Terra compatibility call**, then **seven Terra browser-planning calls plus one GPT-4.1 mini independent verifier** against an isolated synthetic shop (ten-browser-call cap). The model selected the requested variant, obtained the expected cart approval, added exactly one synthetic item, and made zero purchases. No real website transaction was attempted. Reports: `.runtime/terra-probe.json` and `.runtime/terra-acceptance.json`.

Deployed after owner-only SQLite backups (`*.before-live-browser`). The pending input status, ID and payload hash were preserved exactly. Preserved **10 accounts, 33 sessions, 324 messages, and 0 current durable facts**. Local/public HTTPS, served live browser client, removal of the separate entry form, WSS/blob CSP, SQLite integrity/foreign keys, unchanged TLS and loopback-only port binding all passed. Both local and public WSS rejected unauthenticated control; no account password was sent for those deployment checks. The running backend is PID 32468. Report: `.runtime/live-browser-deployment.json`.

## Normal-size website fields in the side panel — October 28, 2026

The screenshot showed a live 1280×850 desktop page reduced to the panel width. Its controls were minified and click mapping assumed that fixed size. During an information/manual pause, the app now expands the panel before connecting and sends its actual CSS dimensions to Chromium. The remote viewport follows panel resizing without navigation or replacing the page. The stream uses those dimensions, click coordinates account for the displayed image, and clicks carrying stale viewport dimensions are rejected without execution. Resize requests remain bounded and subject to the existing login, ownership and pending-input checks. Horizontal scrolling is supported alongside vertical scrolling.

The desktop entry panel stays fixed below the header, and the chat composer occupies only the chat column so it cannot cover the website. Continue drains accepted input, revokes interactive control and waits for the original agent viewport to be restored before planning resumes. Failed readiness checks keep the interactive page available. Normal agent work still uses the existing small preview. No additional visible entry textbox was added; this remains a remote Chromium tab rather than an iframe embedding a third-party site.

**121 regression tests passed**, including real Chromium/WSS/trusted-HTTPS flows. The tests assert that screenshot dimensions match panel CSS pixels and Chromium's viewport; 16px website text remains approximately 16px on screen. They exercise direct typing, paste and composed input, resize through 1400px/1200px/390px layouts without losing entered values, iframe scrolling, reload and verification-code entry, approvals, one synthetic confirmation, and viewport restoration before resuming. Hit testing verifies that the bottom of the website is not covered by the composer. Unit tests cover stale-size click rejection and waiting for control release. Screenshots were visually inspected. Suite: `.runtime/tests-native-panel-full.xml`; screenshot: `.runtime/browser-panel-native-size.png`. **Zero paid API calls and zero real website submissions**; the Amex application was not submitted or used as a live transaction test.

Gracefully restarted after confirming zero active runs and creating protected SQLite backups (`*.before-native-panel`). Preserved **10 accounts, 36 sessions, 342 messages, and 0 current durable facts**, with identical hashes of account, session, message and fact rows. SQLite integrity/foreign keys, unchanged TLS hashes, local/public HTTPS, updated client delivery, WSS authentication rejection and loopback-only binding passed. The final CSS overlap correction is served on both origins without another restart. The running backend is PID 33243. Report: `.runtime/native-panel-deployment.json`.

## Actual American Express sidebar entry — October 28, 2026

Reproduced the user's typing failure through the existing signed-in Chrome app tab. Clicking the Amex first-name field left the app image focused; typing one disposable character returned the generic browser-input error. Read-only inspection of the app's headless Amex page identified the original exception: `Page.evaluate: Error: eval is disabled`, originating from the site's `monkeypatchedEval` in its application script. The previous sizing change did not fix this separate DOM-inspection failure.

`browser_dom.py` now performs trusted read-only inspection in isolated DevTools worlds, without replacing the site's eval or disabling CSP. Focus, frame-scope and readiness inspection share it. Out-of-process frames attach by their CDP frame identity, and unapproved frame contents are not read. Checks and attachments have time bounds and detach after use. Inspection errors are distinguished from missing fields. Recognized browser-input errors have specific messages, without field values. The frontend drains a settled input queue so Continue does not rethrow an earlier failed key before contacting the backend. Successful input clears stale errors. Native/ARIA required fields and invalid fields block Continue in manual pauses too. The active pause explains that Continue hands control back and Cancel stops the task, including pauses created by the earlier version.

**124 regression tests passed** (`.runtime/tests-amex-input-full.xml`). New real Chromium/HTTPS scenarios disable eval in the main page and cross-origin iframe, then verify direct typing/paste/IME, resize, scroll, Continue after a rejected key, private verification, approvals and exactly one synthetic confirmation. Additional main-page tests cover native and ARIA-only required fields, secret-free inspection metadata, and preservation of the site's disabled eval. After the final wording-only frontend edit, all three complete HTTPS UI scenarios passed again (`.runtime/tests-amex-final-ui.xml`).

Live acceptance used the **actual existing Amex Platinum application page in user01's sidebar**, controlled through the user's Chrome app tab. Entered `sidebarTest` with a native key plus direct text entry, independently verified the exact test text reached `#firstName` while every other field stayed empty, captured `.runtime/amex-live-field-entry.png`, and cleared it with Select All/Backspace through the sidebar. All visible fields were then verified empty. Clicking the **app's** Continue button returned the required-fields validation message and left the exact run/input ID paused; it did not advance the Amex application. No Amex next/submit/exit button was clicked. No application was submitted, no personal information was entered, and no paid model call was made. The final current page and clarified handoff prompt were checked in Chrome; existing login was retained. Test text is absent from chat storage.

Deployment first confirmed the live form was empty and created protected SQLite backups (`*.before-amex-input`). Preserved the exact pause/input ID/payload hash, **10 accounts, 36 sessions, 348 messages and 0 current facts**, with unchanged account/session/message/fact row hashes. Local/public HTTPS, unchanged TLS, SQLite integrity/foreign keys and loopback-only binding passed. Current backend PID: **34178**. Acceptance and deployment report: `.runtime/amex-input-deployment.json`; cleared-page screenshot: `.runtime/amex-live-cleared.png`.

## Generic browser routing and manual held input — October 28, 2026

Code inspection confirms no Amex, Target or other website branches in DOM inspection, manual control, viewport handling, or the new intent router. The Amex mention in `sources.py` remains the explicitly requested illustrative first-party-source example, not an executable hostname mapping. Current official domains continue to come from model tool arguments and observed approved transitions.

The latest polite homepage requests used web search or answered directly, without creating a Browser Use task. A conservative guard now recognizes explicit page-opening requests in the current user message and requires the first actual `browser_task` call via named tool choice. It does not trigger from older conversation summaries. Link-only questions, explanations and ordinary research retain normal routing. The guard stops forcing after the first attempt, allowing error handling or a request for the exact website when domain validation fails. Tests cover the user's exact homepage wording, unrelated domains, negative requests, link-only requests, ordinary shopping research, a real DeepAgents call sequence, and unknown-destination clarification without repeated forced calls.

Live isolated HTTPS UI acceptance used GPT-4.1 mini for conversation and GPT-6.1 Terra for Browser Use. The Target request made **1 chat call and 2 browser calls**, navigated to the actual Target site and opened the panel, then paused on its observed "Press & hold to confirm you're a human" challenge. This is a manual-verification outcome, **not verified access to Target's normal homepage**. Python.org made **2 chat calls and 2 browser calls**, actually opened the site, completed independent verification and rendered the browser preview. Both used zero web searches, isolated accounts/databases/profiles, and no approved real-site mutations. Caps were six chat calls and eight browser calls per request. The initial Target-only check also made one chat and two browser calls before the acceptance assertion was corrected to distinguish a valid manual handoff from a verified homepage. Report: `.runtime/navigation-acceptance.json`; screenshots: `.runtime/navigation-target-live.png`, `.runtime/navigation-python-live.png`.

The controlled shop acceptance independently passed again with **7 Terra browser calls**, one GPT-4.1 mini verifier call, correct variant selection, explicit cart approval, exactly **1 synthetic cart addition and 0 purchases** (ten-browser-call cap). It changed no real website. Report: `.runtime/terra-acceptance.json`.

The current production Target handoff exposed another generic limitation: the manual panel previously forwarded only a finished click, so it could not deliver a user's sustained press. The panel now sends pause-bound, ordered pointer-down and pointer-up events, checks viewport geometry for both, prevents duplicate held presses, and releases held input off-page on disconnect/cancel/resize. Recognition of human-verification wording includes press-and-hold/confirm-you're-human variants. Continue remains paused while the challenge is visible instead of recording completion and looping into another handoff. No actual CAPTCHA was performed by the agent. Real held input was tested on a synthetic main-page and cross-origin-frame control: remote down observed before release, at least 300ms elapsed, exactly one click, then ordinary text entry, private verification, approval and one synthetic confirmation still passed. Cleanup of held input after cancellation is tested separately.

**146 regression tests passed**, including actual Chromium/WSS/trusted-HTTPS tests (`.runtime/tests-navigation-full.xml`). No paid calls were used by that suite. A held-input test initially attempted to serialize `DOMStringMap` directly; the assertion was corrected to read explicit primitive data attributes, then all main/iframe held-input tests and the complete suite passed.

Deployment checked that pending form fields were empty before restart and created owner-only database backups (`*.before-browser-routing`). Preserved **10 accounts, 37 sessions, 370 messages, 0 current facts**, all account/session/message/fact row hashes and the exact pending Target run/input ID/payload hash. Local/public HTTPS, updated client delivery, SQLite integrity/foreign keys, unchanged TLS and loopback-only binding passed. The current Chrome app was refreshed and shows the actual Target verification page. Clicking only the app's Continue button returned a validation message and retained the same input pause, without operating or solving the website challenge. The user can now perform the held gesture manually in the sidebar. Backend PID: **37025**. Report: `.runtime/browser-routing-deployment.json`.


## Automatic task replacement and consequential approvals — October 28, 2026

Sending a new request now cancels the user's active run before creating the replacement. New Chat performs the same cancellation before creating a clean session. Per-user mutation locks serialize submit, new-chat, cancel, approval and input-resume operations, so late cleanup cannot close the next task's browser profile. Ownership is validated before cancelling anything. Cancellation also retires runs cancelled before their coroutine started, clears graph and pending IDs, invalidates proposed actions, stops workers and live control, and preserves uncertain dispatched actions as unknown. Automatic replacement records an assistant status, never a fabricated user “Cancel”. Existing communication and durable user memory are retained.

The composer binds short information answers and explicit Continue to the displayed input ID. A new instruction/question replaces that task instead of being treated as private form input. Private codes typed into a manual handoff remain rejected and are not saved. The previous SSE connection is detached before replacement; stale completion events cannot reload the old task over the new stream. The UI rehydrates the current session from persisted state after acceptance or validation failure. Exact-ID Approve/Cancel shortcuts and buttons retain their behavior. Unbound approval words cannot authorize or replace a pending action.

Generic observed roles, field types, forms, URL paths and control labels distinguish routine preparation from consequential actions. Navigation (including opening applications/checkout pages), searches, field focus, non-sensitive inputs, options, known navigation controls and requested cart additions proceed automatically. Ambiguous controls, non-search form submissions, final applications/orders/bookings/messages, deletions/account changes, uploads and new provider scopes retain approval. No website-name exceptions were added. Reversible cart additions use a distinct mutation receipt category with the same dispatch, unknown-outcome, duplicate and restart safeguards as approved transactions. Browser/outer-agent instructions reflect this policy.

**187 regression tests passed**, including real Chromium, authenticated WSS and trusted HTTPS UI tests (`.runtime/tests-task-replacement-full.xml`). Checks cover replacement in every active state, concurrent submissions/cleanup serialization, new-chat history and permanent-memory preservation, ownership rejection, cancellation before execution starts, stale approval/input rejection, private-code non-storage, real graph context isolation, manual-pause new prompts, New Chat, and original approval/input flows. JavaScript syntax passed.

`validation/automatic_actions.py` exercised the actual isolated Browser Use worker and parent IPC with deterministic planning: automatic size selection, **one** synthetic cart addition, exactly **one** approval at Place order, rejection, and **zero** orders. The cart click retained its executed mutation receipt. Initial report assertions matched read/size receipts through the shared task description; the query was corrected to the exact click/control name. Final report: `.runtime/automatic-actions.json`. These checks used **zero paid model/search calls and zero real-site mutations**.

Protected SQLite backups were created (`*.before-task-replacement`). Restart preserved all account/session/message/fact row hashes: **10 accounts, 40 sessions, 436 messages, 0 facts**. No active run was present at deployment. SQLite integrity/foreign keys, unchanged TLS certificate/key hashes, local/public HTTPS, updated JavaScript delivery and loopback-only access passed. Backend PID: **39159**. Report: `.runtime/task-replacement-deployment.json`. Refresh an already-open app tab to load the new composer behavior; logout is unnecessary.


## Navigation semantics and historical duplicate receipts — October 28, 2026

The repeated homepage failures came from a navigation button recorded as an approved/executed submission. A later click matched that durable receipt, triggered the transaction duplicate guard, and put the worker into inspection-only mode. Fresh controls now carry observed navigation-landmark, popup-menu, expanded/controlled-panel, tab and native-details semantics. `navigation_action` classifies safe link destinations and these proven navigation controls as reading before the transaction guard. It contains no website names, brand mappings or per-site selectors. Keyboard activation uses the same semantics. Form-submitting controls, sensitive forms, risky labels/URLs, cart changes and ambiguous buttons do not receive the navigation exemption.

Historical action records are left intact. A fresh read classification bypasses transaction duplication without changing old receipts or resetting user memory. Genuine transaction and cart receipts still enforce ownership, approval, exact action binding, dispatch journaling, uncertain-outcome protection and cross-task duplicate blocking. The worker now freshly inspects targets before its uncertainty check, allowing only proven navigation (plus existing read operations) while unsafe edits/submissions remain restricted. Explicit inspection tasks use the same navigation predicate.

**249 regression tests passed** with real Chromium/WSS/HTTPS UI tests (`.runtime/tests-navigation-guard-full.xml`). New regressions cover mouse/selector/keyboard navigation; navigation landmarks, popup menus, controlled link panels, tabs, details and links; legacy executed/dispatching/unknown/verified receipts; unchanged historical records; risky controls with misleading navigation hints; sensitive/POST forms; and the actual worker DOM metadata function. The complete earlier cancellation, memory, user isolation and approval suites also pass.

`validation/navigation_guard.py` passed through the real isolated Browser Use worker and parent IPC: a legacy menu receipt did not stop three menu activations; an unknown booking receipt blocked its repeat; menu/link/direct navigation still worked afterward; a fresh observed input could not be edited while uncertain; original receipts remained unchanged; **zero synthetic submissions** occurred. Existing `validation/recovery_boundary.py` also passed stale-target recovery, changed-price reapproval, post-dispatch failure without duplicate booking, recovery bounds and sanitized exception handling.

A separate live check on the American Express homepage read the real Cards control as `navigation_context=true`, `aria-haspopup=listbox`, and `aria-expanded=false`. It classified as read, opened the actual menu and exposed the Platinum Card link. **No application data was entered or submitted.** The first live probe encountered the site's disabled main-world eval; the successful check used the existing isolated DOM reader without changing site JavaScript or security. This is an example acceptance check, not a production website exception. Reports: `.runtime/navigation-guard.json`, `.runtime/recovery-boundary.json`, `.runtime/live-navigation-check.json`. All checks used **zero paid model/search calls**. Screenshot: `.runtime/live-navigation-menu.png`.

Deployment created owner-only backups (`*.before-navigation-guard`), verified port ownership, and restarted the app. Preserved **10 accounts, 44 sessions, 488 messages, 0 facts**, identical core-table row hashes and all **40 executed/unknown/verified receipts** with unchanged row hash. No active run was present. SQLite integrity/foreign keys, unchanged TLS, local/public HTTPS and loopback-only binding passed. Backend PID: **41819**. Deployment report: `.runtime/navigation-guard-deployment.json`.
## Name persistence across chats — October 29, 2026

Standalone self-introductions now save `profile.name` independently of generated summaries. Controlled tests cover the actual Service → DeepAgents context flow, new chat, process-state reconstruction, summary failure, newer-name replacement, user isolation, source provenance, prior-clear boundaries, and forgetting without historical re-promotion. The name is included even when many newer unrelated memories exist. Session-only task details remain separate.

`tests-name-memory-full.xml`: **261 passed, 13 optional real-Chromium tests skipped**. The focused memory/agent suite passed 54 tests. These checks used no live model calls. Deployment preserved existing accounts, login sessions, messages, session summaries, pending browser input IDs, consequential-action receipts, and TLS bytes. The reported self-introduction was saved with original message provenance; local HTTPS health and fresh-session memory context were verified. Private reports and recovery backups are under `.runtime` and excluded from source control.

## General semantic retention — October 29, 2026

The structured GPT-4.1 mini digest now distinguishes enduring, non-sensitive, self-reported profile facts/preferences from questions, tasks, temporary choices, third-party claims and assistant inference. Each automatic candidate requires a high-confidence semantic decision, subject=user, ordinary sensitivity, a durability explanation, exact user evidence and provenance. Independent server checks reject unsupported evidence, secrets, temporary/hypothetical statements and opt-outs. Explicit remember commands remain available. New facts use semantic keys, recency, correction and forgetting mechanisms shared with all other permanent memory; no topic-specific favorite-color/pet logic was added.

Completed exchanges with failed/interrupted extraction have a persistent, user-owned retry queue. Subsequent turns retry only the recorded completed range, including after a process restart or moving to another session. The fresh chat receives eligible saved facts; it does not receive the old chat's summary, tasks or raw messages. Failed retries retain their queue and source communication. Forgetting exclusions and memory versions continue to prevent withdrawn facts from being restored.

`tests-memory-retention-full.xml`: **278 passed, 13 optional real-Chromium tests skipped**. An additional Service → retry → new DeepAgents context integration test passed after that suite, verifying that a failed preference extraction is retried before the first answer in a new chat without importing old conversation content. The isolated live acceptance check used **two capped GPT-4.1 mini calls**: four stable disclosures, including a misspelling and unrelated preference topics, were retained; nine unsupported sources (tasks, questions, third-party claims, roleplay, contact information, opt-out and assistant inference) were rejected; restart/new-chat recall succeeded. No search or browser actions occurred. Report: `.runtime/memory-retention-live.json`.

One further capped GPT-4.1 mini call prepared a repair of the two reported recent preference statements in an isolated database copy. Deployment applied their validated facts with original source-message evidence and rebuilt only that chat's summary. It preserved accounts, login sessions, raw messages, other chat summaries, pending browser input IDs, prior facts, consequential-action receipts and TLS bytes. Local HTTPS, SQLite integrity and fresh-chat fact retrieval passed. Reports and owner-only backups remain under `.runtime` and are excluded from source control.

## Memory review accountability and ontology navigation — December 4, 2026

Per-source D1 decisions and per-note D2 decisions now gate completion; durable
profile evidence is selected independently of recent temporary notes. Legacy
watermarks cannot hide unreviewed sources. Explicit backfill selections are
bounded, disjoint and ownership checked. Focused checks passed: 25 layered-memory
tests and 11 API/inspector tests (one optional Temporal skip). Earlier full
regression: 948 passed, 47 skipped; isolated real Temporal acceptance: two passed.
Real-model synthetic extraction, graph, profile, embedding and isolation checks
passed. Chromium acceptance verified owner-only top Global Ontology navigation,
graph interaction, identities, scope isolation and mobile layout.

The idle local server was restarted with these fixes. Live HTTPS health and owner
inspection returned 200; anonymous inspection returned 401. The owner explicitly
approved historical-conversation processing with OpenAI. Backfill and consolidation
completed for user01–user05: respectively 759, 115, 30, 39 and 43 eligible sources
reviewed, with zero pending source or graph reviews for every user. L1 counts are
527, 75, 11, 16 and 19; graph-edge counts are 28, 5, 3, 5 and 7. User01 and user03
have L3 profiles; the others have no eligible durable profile notes. L0 records
remain preserved, and consent/context/forget exclusions remain enforced.

Final bounded-batch and inspector checks: 36 passed; ontology-routing regression:
one passed. D2 may select ontology evolution while graph evidence is pending;
tool selection no longer forces it past that opportunity. Disjoint graph batches
validate pending status and ownership. Failed step-limited jobs retained their
completed decisions, and all outstanding notes were subsequently reviewed.
SQLite integrity and foreign-key checks passed. Automatic dreaming was explicitly
restored and confirmed unpaused. Owner-only backups and final coverage report
(`.runtime/memory-repair-final-verification.json`) remain outside source control.

