# Applying retrieved memory to recommendations

Stored memory and successful retrieval do not establish that a recommendation used the user's preferences. The recommendation path must carry that evidence into research and then use source-supported fit when ordering the final options.

## Request routing

The existing research router returns `recommendation_domain`, `research_surface`, and a source-cited `preference_use` plan alongside its other decisions. Ordinary restaurant discovery is dining research over the web. A city name does not establish a trip, and a physical venue does not establish a browser task. A consistency check prevents a dining-only recommendation from starting travel planning. Explicit website work and requests that include actual trip, hotel or flight work retain those paths.

General restaurant recommendations stay in the main harness. The Dining specialist handles the existing availability/delegation path. Both paths receive relevant preferences for their research; recommendation and inventory verification remain distinct.

## Evidence handoff

The harness builds a bounded preference brief from the L1 records already delivered through the Memory & Knowledge Service and its context cache. It preserves note IDs, source messages, memory keys, supported L2 relationships and the L3 context internally. Historical feedback, pending candidates and observed request patterns are not silently promoted to enduring preferences.

The router can split a compound preference note into independently applicable verbatim excerpts. An override must cite both the original preference excerpt and an exact quote from the current request. Invalid or foreign references are rejected. The original notes remain available even if the facet plan is incomplete. Overriding one aspect does not waive unrelated aspects of the same note.

At the web-search boundary, the application appends relevant preference text, validated criterion dispositions and the fresh current request to the effective research input. This happens even when the model proposes a generic query. Internal user/note IDs, free-form routing explanations and the full L3 profile are not included in that external research payload. Both the requested and effective query are captured with the preference-source IDs in local evaluation evidence.

The research model and main harness are instructed to order sourced options by fit to current requirements and relevant preferences, identify unsupported attributes as unknown, and avoid deferring known preferences to another turn. Current explicit choices take precedence. There is no hard-coded cuisine, venue list or quota, and preferences do not establish unknown dates, occupancy or budgets.

The specialist research path uses the same preference policy. Its research-reuse identity includes the current request and relevant preference content so results from a different preference/request scope are not reused as if they were equivalent.

## L2 selection and context budget

NetworkX remains the traversal engine; SQLite remains the persisted L2 store. The directed multigraph preserves relationship meaning, while a bounded two-hop neighborhood lookup can follow incoming or outgoing links.

Graph results prioritize the caller's ranked/selected source notes rather than insertion order. Durable preferences are protected from repeated historical feedback in the selector's candidate sample. A crowded selector input retains a small supported graph representation. After the model selects notes, the composer enriches them with their validated L2 links, prioritizing model-selected edges and retaining citation checks. The Context Builder still enforces one combined token budget. L2 may legitimately be empty when no eligible relationship is supported or no space remains; the system does not fabricate relationships to fill a layer.

The retrieval policy is `cross_chat_relevance_v4`, which uses a new context-cache identity. Existing historical prompt snapshots and responses are preserved.

## Execution and validation

This change reuses the existing harness, router, research model, memory service and six-minute context cache. It adds no independent synchronous LLM judge. DeepEval and AgentEvals remain asynchronous.

Regression coverage includes incorrect dining/travel/browser routing, enrichment of generic research queries, source/reference validation, independent facets under an explicit override, specialist preference delivery, context budgets, forgetting/expiry and cited L2 enrichment after history-heavy selection.

Live verification executes the existing harness in an isolated fictional database, including the actual semantic context resolver and public research. It checks a general dining request, a cuisine override on a cache hit while retaining other preferences, and a separate user's different cuisine preferences. L1, L2 and L3 are checked in the context supplied to the harness. Production user prompts are not rerun for this verification.
