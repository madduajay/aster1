# Active context resolution and context-based memory caching

Every normal prompt enters `resolve_retrieve` on the Memory & Knowledge Service.
The service resolves a conversation-scoped context before looking in the memory
cache. Topic routing is unrestricted; it does not depend on a fixed domain list.
This extends the existing seven-component service and uses its existing
retrieval, evidence validation, context building and cache invalidation.

## Resolution

`ActiveContextResolver` uses LangChain structured output with `gpt-5.4-mini`
(the existing small structured-call model), Pydantic validation and SQLite state.
It receives the current prompt, at most eight recent dialogue messages and a
bounded shortlist of compact existing context records. It does not summarize
the entire conversation on every turn. The input is capped at 24,000 characters;
candidate selection includes recent contexts and lexical matches to older ones.

Each context stores a broad topic family, a `topic` or `specific` scope, current
intent, source-cited entities/constraints and requested memory coverage. General
Dining requests use one Dining context; general Travel requests use one Travel
context. Families remain unrestricted. Changing cuisine, city or a current task
budget updates working state without creating another broad preference cache.
A venue-specific or explicitly historical/date-filtered question uses a separate
specific context. Policy `active_context_v3` gives each specific context a kind
(`entity`, `history` or `task`). An entity context identifies its subjects through
`focus_entities`, whose exact names must match quoted entity attribute values.
The service derives display keys from those validated values. The service selects the
existing record matching family, scope and focused entity values; it does not
allow a model-selected reference to rename a broad topic or another entity.
General family requests are similarly mapped to the existing broad record even
when the model unnecessarily proposes a new reference. These rules are generic:
no venue-name or topic-specific routing branches are used. Assistant text may anchor an explicitly referenced entity, such
as a restaurant from a shortlist, but cannot establish a user constraint or a
permanent preference. Attribute values must be quoted, owned, visible and
non-secret. Returns cannot import constraints from intervening contexts.
An entity may link a current attribute from its explicitly selected broad parent
in the same family, provided both value and source match that parent's validated
state. This permits a personalization question to use an already stated constraint
without allowing arbitrary older or unrelated-topic constraints to leak in.

Transitions are `new`, `continue`, `refine` and `return`. A return restores the
selected context's own state. Exact acknowledgements continue the active context;
an eligible exact repeat of the active standalone request avoids another model
call. Resolution of the same message is idempotent. Novel, referential and
ambiguous prompts use the structured model path. Redundant supporting refs are
deduplicated and self-support is removed. Duplicate non-focus attribute keys,
such as two cited cuisines, get unique metadata keys while both evidence values
are retained. Unsupported entity focus/evidence and unknown refs
remain validation errors.
For a general topic, optional task attributes that fail evidence validation are
omitted with recorded diagnostics; they cannot invalidate an otherwise sound
topic identity. Fresh prompt/dialogue still carries the complete task to the
harness. Entity identity itself always requires grounded subject evidence.
Search-vocabulary blanks or oversized phrases are normalized independently of
routing. A new scope can use its topic as minimal vocabulary; a later richer
vocabulary upgrades retrieval under the same context ID and rebuilds its cache.

Routing uses its own model configuration, independent of evidence selection:
`gpt-5.4-mini`, low reasoning effort, 1,800 output-token limit and no SDK retries.
There are at most two model attempts per resolution, each with a ten-second
deadline. An invalid structured decision permits one correction; a timeout,
connection failure, HTTP 429 or HTTP 5xx permits one retry. Both recovery paths
share that two-attempt limit. Authentication and other permanent provider failures
are not retried. Only controlled validation codes enter the correction request;
raw provider exceptions are not persisted. `llm_repaired` and `llm_retried`
distinguish validation repair and transient recovery from a first-pass decision.
Queue wait has a separate five-second limit, so it does not consume the model's
response budget. A resolution can spend at most five seconds waiting for one of
four inference slots and twenty seconds in model attempts, plus local validation
and persistence. Retrying can increase the latency of a turn experiencing a
provider failure; it does not rerun the main harness or create a context per attempt.

Exhausted recovery, low confidence or unrepaired invalid output creates a fresh
isolated lookup, with its fallback recorded. Exhausted queue wait is recorded as
`queue_timeout`, distinct from a model `timeout`.
New fallbacks use `F<message_id>` labels and negative registry numbers. They do
not consume normal C1/C2 numbering and are never supplied as reusable routing
candidates. Historical records originally created as fallbacks are also excluded,
including v2 records that were subsequently renamed. Historical prompt handoffs
and context labels are preserved; existing conversations can therefore have
numbering gaps, while a fresh successful conversation follows C1 → C1 → C2.

Per-attempt status/duration, queue duration and total resolution duration are
recorded in each new resolution and exposed in the memory dashboard under
**Context resolver timing & attempts**. Missing timings on older turns are not
invented. State is rechecked after inference and under the publishing transaction. Visibility
changes discard the decision and allow one fresh retry. The main response still
receives fresh short-term conversation state every turn. Messages merged into
an ongoing run are resolved in order before the next harness phase.
Deterministic history-table answers and date-clarification responses also resolve
their topic. They record **No LTM lookup** when direct conversation evidence is
sufficient, rather than claiming a cache miss or invoking an unnecessary fetch.

## Cache identity

Normal-prompt context cache identity includes user, conversation, agent, context
ID, canonical memory-coverage signature, budget and retrieval/model policies.
Wording and prompt message IDs are not the cache identity. The signature covers
the stable topic family for broad scopes; current task intent and attributes are
kept separately. Specific scopes include focused entities, constraints and memory
needs, without changing identity for a reworded task intent. Legacy narrow scopes
retain their conservative identity. A server-built retrieval query includes the
topic and memory scope; generic coverage boilerplate does not match every
`preference.*` record.

Broad cache builds run evidence selection against the general topic query, not
only the first prompt's city or cuisine. The harness receives the actual current
prompt and updated intent/attributes every turn. General memory is bounded by
the existing token budget and note selection limits; it never contains a year's
raw transcript. Absence from this selection does not prove absence from long-term
memory. Historical questions and explicit additional tool lookups can retrieve
focused evidence. User-level preferences are shared across chats through L1–L3;
working context IDs and cache entries remain isolated by user and conversation.

Unchanged context coverage reuses the cache. A refinement with different memory
needs uses a separate entry; returning to an earlier unchanged context or prior
constraint variant can reuse its unexpired entry. The six-minute TTL is fixed,
not extended on hits. Existing long-term-memory, source and ontology invalidation
still apply. Context IDs can remain stable when memory changes require a fresh
fetch. Explicit additional memory-tool queries retain separate query-specific
cache identity, so a tool cannot accidentally reuse an unrelated main-context
entry.

## Combining relevant contexts

A prompt may select one primary context and up to three existing supporting
contexts. For example, after general Dining (C1) and a specific restaurant (C2),
"would that restaurant suit my preferences?" can select C2 plus C1. Venue opening
hours alone can select C2 alone. The resolver decides from the current question,
not simply from recency. All references must belong to the same user and visible
conversation, and supporting references cannot repeat the primary or each other.
For personalized entity planning, availability or purchase/booking tasks, the
semantic decision's `use_topic_memory` flag requests the matching general topic
as support. The service adds that parent when present, rather than relying only
on the model to repeat its reference. Pure entity facts may use the entity alone.
Live inventory/availability still comes from the relevant tool, never the memory
cache.

### Entity-only memory retrieval

The general topic and focused entity have separate evidence boundaries. A Dining
topic context (C1) can retrieve the user's cuisine, budget and atmosphere
preferences. A restaurant context (C2) can retrieve only eligible memory grounded
in the actual restaurant identity. An explicit entity phrase, alias or direct L2
relationship generates candidates, but is no longer enough to admit them. Matching
generic words such as "dining" or a preferred time does not establish identity. NetworkX
traversal applies the entity boundary before its result limit and does not expand
through the User node into unrelated preferences.

`active_context_v4` records `entity_identities` for each focused entity. Each
qualifier has a kind (`location`, `organization`, `variant`, or `identifier`),
canonical key, value, source message and verbatim citation. These fields express
entity identity, not user preferences. A location from the current broad request
may qualify its selected venue; a user's home location or an unrelated old task
must not supply a default. Same-name entities with different qualified identities
use different context IDs and cache signatures. Follow-ups copy the selected
entity's identity; returning to it can reuse its existing context. Legacy
unqualified contexts are not silently promoted to qualified identities.

Before hybrid ranking, a separate evidence extraction call checks name candidates
against the target qualifiers. This uses `gpt-5.4-mini`, low reasoning effort,
2,500 output tokens, no SDK retries and an eight-second bound including its own
concurrency wait. It receives only eligible owned candidate notes, their own
cited user messages, and candidate L3 insights after secret redaction. Candidate
input is bounded to 24 notes, eight insights and 20,000 serialized characters;
omitted records remain excluded and are recorded in the retrieval trace.

The model must establish an explicit association between the entity and **every**
target qualifier. Same-name records, uncertain branches, conflicting locations,
different employers or different product editions must abstain. The service
independently checks target names, qualifier equality, source ownership, exact
quotes, duplicate decisions and record-local evidence. One record cannot borrow
another record's identity proof. L1 qualification requires a quote from its
original cited user message; a location introduced only in a generated note
summary is insufficient. Unsupported optional identity metadata is discarded
with diagnostics while a separately grounded entity subject can remain C2;
its memory stays empty until identity is established. Missing target qualifiers, missing evidence,
conflicts, provider failure or invalid output return empty entity memory; there
is no lexical/semantic/name-only fallback. The semantic extraction is model-based,
not a registry lookup or a claim of globally verified entity identity. The hard
evidence checks bound what it may accept; incomplete evidence reduces recall.

L2 links require all their citations to be verified for the target. An existing
same-name node with mixed identity evidence cannot bypass that rule. L3 requires
both a separately verified whole insight and verified supporting notes. Source
fingerprints are checked again before use, so edits or exclusions during model
inference cannot reuse the earlier proof. Named historical questions use the same
identity gate. Unresolved routing fallbacks abstain from long-term retrieval
instead of performing a potentially ambiguous name search.

Entity retrieval can include eligible records from past conversations. These
retain their `historical_conversation` scope; past requests and user-reported
events do not establish a current reservation or a completed provider action.
Entity L3 content must be a whole entity-specific insight with entity-bound
citations. The general topic profile and shared agent patterns are excluded from
the entity component.

If no entity-specific evidence exists, C2 returns and caches an empty result
under the normal six-minute TTL and invalidation rules. It remains a valid
short-term task context. C1 can still be selected independently and combined
with C2 and fresh conversation turns for a personalized answer. The per-context
lookup metadata reports `content_status` as `empty` or `available`, separately
from cache hit/miss. Older snapshots without this field show `not captured`.
Verified empty/ambiguous results use the normal TTL. A failed/unavailable identity
checker is reported explicitly and its empty result is **not** cached as verified
absence; a later request can retry. The memory dashboard shows **Entity identity
& disambiguation**, with target qualifiers and verification status. Retrieval
traces record candidate/matched/excluded IDs and match outcomes.
Retrieval policy `cross_chat_relevance_v6` ensures previously built cache entries
are not reused under this stricter evidence policy; historical turn snapshots
remain unchanged.

Each selected context checks its own cache. Valid entries are reused; expired,
invalidated or missing entries are independently rebuilt. `hit` means all selected
entries hit, `partial_hit` means some hit and some required retrieval, and `miss`
means none hit. There is no additional combined cache with its own TTL. The final
context builder merges profiles, interleaves notes, deduplicates records and
retains only graphs with supplied supporting notes under **one** token budget.
Source rankings remain independent; no global fused ranking is invented. A
generation change during multi-context retrieval triggers a fresh resolution and
one retry rather than mixing generations.

The captured final handoff contains the combined memory, selected contexts and
per-context cache/trace references. The combined retrieval trace records the
actual final builder output and links original component traces. Report readers
validate owner/session scope for each component and expose their eligible
candidates and independent ranking contributions. Missing component evidence is
reported as incomplete rather than a successful full trace.

For example:

| Turns | Resolved context | Expected lookup with unchanged coverage and live cache |
|---|---|---|
| 0, 1, 2 | C1 | Miss, hit, hit |
| 3, 4 | C2 | Miss, hit |
| 5, 6 | C1 | Hit, hit |
| 7 | C2 | Hit |
| 8 | C3 | Miss |

## Persistence and inspection

Migration 8 adds `memory_session_contexts` and `memory_session_context_turns` as
short-term conversation/agent state. It does not rewrite existing L0/L1/L2/L3 or
transactions and does not retrofit decisions onto historical prompts. The
existing `memory_context_cache` schema and six-minute TTL remain unchanged.
Context records survive cache expiry and process restart; session/user deletion
cascades through the new records. Excluded or cleared source messages cannot
reactivate a context. Unrelated users and conversations have independent IDs.

The memory dashboard shows the resolved context and original first lookup result
on every new prompt card. Its detail view shows transition, revision, validated
attributes, memory needs, retrieval query, source IDs, model/fallback method and
cache key/hit/miss/expiry. It also shows general versus specific scope, supporting
contexts and each component's cache result, with the entity focus,
validation/repair diagnostics and any server identity adjustment. Captured harness handoffs retain the resolution along
with the actual supplied memory. Repeated execution may make another lookup;
the captured handoff records that execution while the turn card preserves the
first lookup. Older prompts are labeled as not having a recorded resolution.
Dashboard inspection never invokes the resolver or rebuilds context.

## Verification

Offline regression tests cover the nine-turn switch/return pattern, all 25
isolated users, separate sessions, scoped nonempty memories, refinements, old
constraint variants, TTL expiry, memory invalidation, restarts, source withdrawal
during inference, merged prompts, acknowledgements, invalid citations and HTTP
authorization. A real-model verification uses synthetic prompts in an isolated
temporary database and checks both context mapping and cache results. It does
not rerun actual user prompts or alter their conversations.

Laya was reviewed as a possible future routing backend. This implementation uses
the GPT-based structured resolver; it does not install or invoke Laya or Laya
Studio. Routing is separated from the context registry and cache so alternative
decision backends can be benchmarked later.
