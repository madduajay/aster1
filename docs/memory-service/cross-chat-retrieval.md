# Cross-chat preference and summary retrieval

The memory service retrieves relevant preferences and validated summaries across
an individual user's chats. This applies to every user and topic; it does not
depend on restaurant-specific rules or a user's account name.

## Evidence and scope

- Retrieval candidates include durable L1 notes, the current session's notes,
  and historical `preference`/`profile` notes from the same user. Old session
  plans and events are not treated as current work in a new session.
- Returned L1 notes retain their source session and carry `scope`: `durable`,
  `this_conversation`, or `historical_conversation`. Historical statements are
  evidence about a previous chat, not newly promoted enduring preferences.
- L3 validation checks its exact cited notes across the user's owned chats.
  A validated `Observed:` summary can therefore use historical plan evidence
  without inserting those plans into current L1 context. Missing, withdrawn,
  superseded, expired, or pre-consent evidence cannot support a returned summary.
- Ranking continues to use lexical, semantic and graph signals. Conservative
  plural normalization covers matches such as `restaurants` / `restaurant`.
  Historical summary citations can provide semantic relevance even when they
  are not eligible as current L1 tasks. Unrelated records do not fill the context.
- User ownership, source-message visibility, consent boundaries and temporal
  validity are checked before records are returned. Current user instructions
  take precedence over historical statements.

## Cache and service boundary

The main harness and subagents still obtain context through the memory service.
The assembled L1/L2/L3 result is stored in `memory_context_cache` under the
existing user/session/agent/request/context key, with a fixed six-minute TTL.
Repeated matching requests reuse that result. Existing memory-change and
withdrawal invalidation still apply; no background polling is introduced.

The retrieval policy is `cross_chat_relevance_v3`, included in cache identity.
Entries built using the previous policy cannot satisfy a new retrieval, including
old cached empty results. Normal TTL cleanup removes those old entries.

This fix changes read eligibility and relevance, not stored preference durability
or historical content. No LLM re-extraction or blanket rewrite of users' memories
is required. Newly stated preferences remain available immediately in chat
context and enter long-term memory through the existing learning pipeline.

## Regression coverage

`tests/test_cross_chat_retrieval.py` verifies multiple topics and 25 isolated users,
cross-chat L3 patterns, semantic summary support, exclusion of old plans, consent
and expiry, service HTTP retrieval, six-minute cache reuse and cache-policy changes.
