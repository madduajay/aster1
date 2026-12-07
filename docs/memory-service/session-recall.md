# Previous-chat recall

Explicit recap questions such as “what did I do in my last session?”, “what did I do in my last conversation?” and “summarize my previous chat” resolve to the most recent other owned chat with a user message before the current request. They do not resolve to the previous turn in the current chat.

Main Aster calls the authenticated memory service operation `session_recall` with the owned current session and request-message ID. The memory service selects the target; neither the model nor the client supplies an arbitrary target session. The response separates historical messages from current-chat context. Selection respects user ownership, cleared-history floors, memory consent floors and excluded messages. An inaccessible latest previous chat produces an unavailable result rather than silently falling back to a still older chat.

Up to 80 messages / 24,000 content characters are returned. Partial histories are marked, and the model is instructed to disclose that limitation. Pure recap requests run without action tools: historical requests are evidence to summarize, not commands to execute. Requests combining a recap with an explicit new action retain the normal action path. Follow-up request changes clear or refresh the history scope.

The `session_recalled` event records source IDs and scope, not a duplicate transcript. Active fact dependencies from the selected history join the existing response dependency tracking. Existing `messages` records are the source of chat history; no new SQL tables, historical memory promotion, embeddings or dreaming run is needed.

Validation includes authenticated endpoint/role checks, correct previous/current selection, absent history, foreign ownership, exclusion/clear/consent boundaries, bounded histories, follow-up scope changes and a full Service → memory lookup → DeepAgent → response test. Isolated replay of actual failed request messages 2496 and 2498 selected the tiger chat and excluded current-session messages, without external actions.

Deployment: waited for the active itinerary request to finish, backed up SQLite, and restarted only main Aster and the memory service. Live authenticated HTTPS replay of request 2498 returned the correct previous chat and excluded the current one. Account credentials and all 15 checked core tables were preserved. Existing historical replies were not rewritten.

Final validation: **106 focused tests passed; full regression 1,095 passed, 47 skipped**. Private deployment and live-check reports: `.runtime/session-recall-deployment.json` and `.runtime/session-recall-verification.json`.

## Reusable session-recall skill

The original previous-chat implementation was too narrow: a phrase matcher selected one fixed offset, and a short follow-up such as “last to last session?” was not recognized. It is now replaced by a shared reference-resolution protocol used by the packaged `personal_agent/skills/session-recall/SKILL.md` skill.

The memory service resolves an intent before selecting history:

- Current chat = offset 0; previous = 1; last-to-last / second-last / penultimate / two chats ago = 2. Explicit ordinals can select up to ten chats back.
- Short relative follow-ups use the last successfully resolved target. Unrelated intervening tasks expire that focus; acknowledgments do not. Withdrawn requests cannot anchor later references.
- An explicit topic can select a prior owned chat across available history when visible user evidence matches; multiple matching chats require clarification for a single-chat recap. Dated/topic message searches return matching original requests across all permitted chats. Only ordinal references retain the ten-chat bound.
- Clear reference forms use deterministic selection. Other potentially relevant wording uses one bounded structured LLM call, with a five-second timeout and at most two concurrent calls. The existing configured memory selector model is reused. No additional model is installed.
- Classifier output is restricted to mode, offset 0–10, topic term groups, bounded date selectors, read-only flag and confidence. It cannot return an owner, arbitrary session ID or executable SQL. Invalid output, low confidence and classifier failure produce clarification. Generic software/session terminology can return `none`.
- The memory service rechecks the request and current visibility after the classifier await. Cleared, excluded or foreign evidence cannot be returned. The selected reference label travels with the records, so the answering agent does not call every historical target “the previous chat.”

Main Aster loads the same skill into the answer path. Pure recaps have no action tools; the skill distinguishes historical requests, assistant reports and verified actions. Session-reference metadata is recorded using existing events. No new SQL table or historical memory extraction was introduced.

Live-model evaluation used only synthetic conversations: 8/8 cases passed. An isolated replay of actual request 2524 selected offset 2 and the correct second previous chat without external actions. Private reports: `.runtime/session-skill-model-evaluation.json` and `.runtime/session-skill-replay.json`.

Final skill validation: full regression **1,127 passed, 47 skipped**; final focused run **56 passed**, including additional active-focus and indirect-followup checks. Main Aster and the memory service restarted successfully after a backup, with all 15 checked core tables and account credentials preserved. Live authenticated checks verified offsets 0, 1 and 2 for actual requests 2520, 2522 and 2524; memory-service health reports the skill loaded and semantic resolution enabled. Private reports: `.runtime/session-skill-deployment.json` and `.runtime/session-skill-verification.json`.


## Dated/topic history tables

The same skill and authenticated `session_recall` operation now support date and topic filters across all permitted user-message history, not only the ten most recent chats. Original `messages.created` timestamps and the user's memory-settings IANA timezone (or Aster's configured timezone) define dates. The request timestamp anchors relative language; execution-host timezone and model knowledge never supply the clock.

Interpretations are explicit in every response:

- Last week/month/year and N weeks/months/years ago/back select the corresponding calendar period. Weeks begin Monday. On December 7, 2026, “two months back” searches October 1–31, 2026; “a year back” searches calendar 2025.
- N days ago selects that calendar day; “on this day a year ago” selects the corresponding prior-year day. Python clamps month/year shifts at month ends and leap years.
- Past/last N units selects a rolling window; the response displays exact local date/time bounds. Explicit ISO start/end dates are inclusive and SQL uses an exclusive end boundary. Reads never include records after the requesting message.
- Topic-only history searches have no date restriction. Keyword alternatives preserve synonyms, while separate concept groups must all match (e.g. Paris AND hotel/accommodation). Typed semantic classification handles less direct topics and date expressions. A follow-up can change the topic while retaining dates, or dates while retaining the topic.

Visibility predicates apply in SQL before ordering and bounding: owner, role=user, request cutoff, session context floor, global memory consent floor and context exclusions. Date/topic searches span all eligible chats; a bounded table contains at most 50 matching messages / 24,000 content characters. Partial results disclose the bound and invite a narrower date/topic. No match means no matching available record, not evidence that the user never asked anything. Secret-like content is omitted. Specific-chat topic selection also searches beyond the ten-chat ordinal window.

The memory service returns original records and local dates. Main Aster renders `Date | Topic | What you asked or shared` deterministically, escaping Markdown and HTML; the answering LLM cannot invent dates or paraphrase those questions. History handling runs before future-travel date validation, preventing a question about last month's travel requests from becoming a past-departure clarification. The existing skill still handles ordinal/session recaps and mixed authorized action requests.

No new SQL tables or views were added. Supporting indexes cover sessions by owner, messages by session/time and events by kind/run. No historical dreaming, graph rebuilding or external travel actions are needed.

Synthetic configured-model evaluation: 6/6 cases passed for older topics, explicit dates, year/day lookback and topic follow-up inheritance. An isolated copy of live user01 history returned October travel questions and last-week travel questions with every owner/date boundary checked; the 2025 search correctly returned no available records. Production history was not modified during rehearsal. Private reports: `.runtime/dated-history-model-evaluation.json`, `.runtime/dated-history-rehearsal.json`.

Short date-only follow-ups such as “a year back?” and “2 months back?” reuse the active history topic while changing the window. They are resolved by the same date grammar and reference state, rather than falling back to a current-chat answer.

Dated-history deployment and verification: full regression **1,152 passed, 47 skipped**; final focused history/session/travel checks **111 passed**; dated-history/authentication checks **28 passed**; configured live-model synthetic evaluation **6/6 passed**. Main Aster and the memory service restarted after a SQLite backup; all 15 checked core tables and account credentials were preserved. Live health confirms dated/topic search enabled and ordinal recall still works. No artificial test prompts were inserted into production history. Private deployment/verification reports: `.runtime/dated-history-deployment.json` and `.runtime/dated-history-verification.json`.
