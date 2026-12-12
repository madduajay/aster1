# Conversation memory snapshots

Open `/memory?view=conversations`, select a user and choose a conversation.
Normal users see their own conversations. Owner access allows selection of any
user; it does not combine different users' personal memory.

The default list shows conversations with activity in the past 30 minutes or a
run still running, resuming, awaiting approval or awaiting input. Turn off
**Active chats only** to inspect older conversations. Search, paging and full
session IDs distinguish separate chats, including chats with identical titles.

## Stored state now

Each conversation shows visible prompt/response turns, its saved summary,
ongoing travel draft and recent run states. Earlier turns can be loaded in pages.
Cache cards show the exact saved Context Builder L3 text, L1 notes, L2 links,
scope and provenance, creation/expiry timestamps, cache hits and validity at the
snapshot time. Session-specific entries are separated from user-wide entries.
Expired or invalidated rows are labeled if they remain pending cleanup; deleted
entries are not reconstructed.

## Original memory for a prompt

**Inspect memory supplied** reads the original recorded handoff for that prompt:

- The exact captured short-term summary and recent/uncovered/active-request turns.
- The L1/L2/L3 context supplied, legacy facts/profile and session-recall evidence.
- Whether context retrieval hit cache or fetched fresh memory; new captures also
  include the original cache key and creation/expiry times.
- Additional captured memory-tool arguments and results. These are labeled at run
  scope because one run can handle several merged prompt turns.

Merged follow-up handoffs explicitly identify reuse of the existing run context.
Prepared context on graph resume is marked **Prepared only**, not asserted to
have been injected into the resumed graph. Earlier captures are labeled partial;
missing fields are not inferred from today's database or cache contents.

This is evidence of what the harness received and what memory tools returned.
It cannot prove which facts influenced the model's internal reasoning.

## Capture, retention and read-only guarantees

Normal harness handoffs, merged-follow-up handoffs and memory-tool spans are
recorded through the existing asynchronous local capture queue, independently of
whether LLM evaluation is enabled. This does not invoke judges or add model calls.
The evidence store remains `.runtime/eval-context-capture.sqlite`; handoff capture
reuses its existing tables. The active-context resolver's two conversation-state
tables are documented in `active-context.md`. Secret redaction, bounded payload sizes,
a bounded queue and seven-day retention apply. Capture failures cannot fail the
chat; unavailable/incomplete evidence is shown honestly on the dashboard.

Inspection passes through the authenticated Memory & Knowledge Service:

| Main application endpoint | Service operation |
|---|---|
| `GET /api/memory/inspection/users/{user}/sessions` | `inspect_sessions` |
| `GET /api/memory/inspection/users/{user}/sessions/{session}` | `inspect_session` |
| `GET /api/memory/inspection/users/{user}/sessions/{session}/prompts/{message}` | `inspect_prompt_memory` |

The endpoints return `Cache-Control: no-store` and enforce user, conversation and
prompt ownership. Subagent credentials cannot use these inspection operations.
Reading snapshots does not retrieve context, generate embeddings, increment
cache hits, renew TTL, purge entries, trigger dreaming or regenerate responses.
The Reload button reloads stored state only; no background memory polling is added.

While the Conversations view is visible, a small read-only activity check runs
every ten seconds and when the page regains focus. It detects new conversations
and prompt/response turns and offers **Show latest conversation** or **Show latest
turns**. It preserves the currently selected evidence instead of replacing it
while it is being read. The check stops doing work when the page is hidden or a
different memory layer is selected. It does not retrieve long-term context,
renew cache entries, run dreaming or invoke a model.
