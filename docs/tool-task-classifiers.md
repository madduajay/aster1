# Model classification and native tool contracts

Every prompt enters the main DeepAgent harness. `TurnAnalyzer` uses the selected model path to supply topics, intents, complexity, dialogue, capability action and exact current-turn entity spans. Auto GLiNER performs local classification and NER; Auto Laya performs local classification and LLM NER; LLM-only uses the LLM for both. No prompt parser proposes replacement classifications or entities. Models, thresholds and the Auto GLiNER startup default are unchanged.

`model_tasks.py` binds model-selected actions to the registered MCP capability schema. `task_parameters.py` validates ownership and source spans, normalizes already-extracted values and resolves relevant cited conversation facts. Numeric normalization distinguishes result count, occupancy, rooms and star rating by the supplied entity type. Catalog location normalization preserves qualified city/state/country evidence; ambiguous or conflicting locations remain unresolved. Normalization does not invent entities, missing inputs, defaults or authorization.

Uncertain classifications, coverage or entity conditions receive a constrained structured LLM patch. Confident fields and spans remain locked. Laya still uses the LLM for all current-turn entity extraction, and LLM-only bypasses local inference entirely. Memory scopes and specialist eligibility are derived policies, not extra model classification heads.

Native `System1Middleware` selects a registered read-only workflow only when its interpretation, inputs and constraints are sufficiently grounded. Missing required inputs produce a grouped clarification; complex, unsupported or uncertain work continues to the main DeepAgent model/tool loop. Native isolated `task` dispatches complex Dining/Travel specialist work. Source, citation, approval and uncertain-outcome guards apply independently of the model path.

The main checkpoint retains native Human/AI/Tool messages and compact `aster_turns` metadata. Relevant owned conversation parameters and completed tool records remain available on handoff; changed criteria or explicit refreshes still require new reads. Legacy checkpoint imports and persisted-run aliases remain supported, but the old `tool_tasks.py` parser is removed.

The memory dashboard shows model confidence and provenance per field/entity, pending fallback fields, selected tool, parameters, memory references and the native checkpoint. Confident simple Auto tasks can avoid all LLM calls; Laya's mandatory NER and uncertain-field repair calls remain visible. Zero-LLM System 1 execution means no planning/final-answer model call after analysis.

Latency comparisons must separate local inference, LLM analysis/repair, memory, native tools and main-model generation. Shared normalization, cache reuse and the Auto modes' deterministic completion path are not classifier-only savings. A single response-time comparison does not establish a causal classifier improvement.

See [System 1 inside DeepAgent](system1-local-mcp.md) and [analysis failure recovery](turn-analysis.md).
