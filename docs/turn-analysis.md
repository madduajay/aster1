# Prompt analysis and LLM override

Failed analysis is recovered inside the native DeepAgent model node using `ProviderStrategy`, the existing field-repair schema and locked-field merge, and the same conversation checkpoint. Source ownership, exact entity spans and visibility are checked before accepting recovery. Only unresolved fields are repaired; GLiNER/Laya inference and acceptance thresholds are unchanged. Memory scope is hydrated after recovery, before the existing native tool node continues. A completed interpretation is internal state, never a customer answer or proof that a lookup occurred.

Native `ModelRetryMiddleware` permits one retry for transient model failures or invalid structured output. If recovery still fails or its source validation fails, the run reports failure without synthesizing inventory from memory. No prompt resubmission, duplicate L0 write or tool replay is performed. The analysis panel records recovery status and duration separately from the original failed analysis; recovery duration belongs to the main-model timing.

Every new chat prompt has an `analysis_mode`: `auto` (Auto GLiNER, default), `laya` (Auto Laya), or `llm` (LLM only).
The chat composer exposes this as **Routing: Auto · GLiNER + LLM / Auto · Laya + LLM / LLM only**.
The selected value is remembered for the signed-in user on that browser.
Registered bounded tasks can execute through System 1 without answer-generation inference. See [Tool task classifiers](tool-task-classifiers.md) for the current model-selected capability contract and attribution rules.

Auto first attempts the local `fastino/gliner2.5-base-v1` boundary model via
`gliner2==2.2.0`'s `AutoExtractor`. Bounded tasks verify a registry capability action and reuse grounded parameters. The general interpreter classifies topics, intents, complexity and dialogue; unresolved parameter spans can use local extraction. Memory scopes and execution routing derive from policy rather than independent classification heads.
Topics include the user's existing context families; unseen topics remain
eligible for open-vocabulary LLM resolution. No additional subagents are created.

The GLiNER confidence threshold is 0.80 (Laya remains 0.85), a configurable cutoff, not an
accuracy claim or calibrated probability. Selection is **per field and per
entity span**. Confident GLiNER values retain their original scores. A weak
memory or dialogue head does not replace a confident topic, intent, complexity,
subagent or city. When a specific topic is confident, the generic General/Unknown
fallback label is discarded rather than treated as an additional domain.

Auto asks the LLM for a strict structured patch containing only uncertain fields.
Locked classifications are excluded from that output schema. For a partially
confident list, the LLM can resolve uncertain additions but cannot remove retained
labels. Exact, confident entity spans are read-only; uncertain spans can be
added/reviewed independently. Negation can require LLM resolution of an entity's
condition while its type, text, offsets and model score remain GLiNER-sourced.
Contradictions and conversation references make only the affected fields uncertain,
even when a text-only model reported a high raw score. Open topics remain supported;
unknown domain entity coverage is reviewed without replacing confident common spans.

The dashboard records `field_sources`, `entity_sources`, `llm_requested_fields`,
local/LLM timings, discarded fallback labels and unresolved fields. A combined
result is labeled **GLiNER + LLM** (`backend=hybrid`). Each head/entity shows its
own source and score type. A failed patch retains confident GLiNER fields and
marks unresolved values unknown; it does not silently replace or invent them.
Model unavailability or an unusable local response still invokes full LLM analysis.

Complete validated standalone classifications, including assembled hybrid results,
can supply the existing context/research routing adapters. Complex task planning,
entity qualification, references and preference conflicts retain the full semantic
routers and validators. Stage diagnostics distinguish hybrid from purely local or
LLM routing. Memory retrieval, source citations, date/location checks, ownership,
watermarks and approval gates remain enforced. Suggested memory scopes do not
suppress short-term context, raw L0 capture or authorized long-term memory retrieval.

In `llm` mode GLiNER is bypassed for analysis and both semantic routing adapters.
Existing deterministic validators, structured APIs, memory lookup and approval
checks still run. Missing dates, locations, budgets, party sizes, room counts,
durations and other parameters remain absent; extraction supplies no defaults.

## API and reruns

`POST /api/runs` accepts `analysis_mode: "auto" | "laya" | "llm"` alongside its existing
`session_id`, `text`, `attachment_ids` and `pending_input_id` fields.

`POST /api/sessions/{sid}/prompts/{mid}/rerun` accepts
`{"analysis_mode":"llm"}` (default), `auto`, or `laya`. Each chat prompt has a
mode selector and **Rerun** button; the memory dashboard is inspection-only. This is a new live
execution in the same chat using its **current** conversation and memory. It is
not a frozen historical replay or an evaluation. The original prompt and answer
are preserved; the new prompt records `rerun_of_message_id`. Attached files can
only be reused from that exact owned source prompt. Reruns are rejected while
another user task is active. Commands and explicit approval replies cannot be
replayed. Normal external-action approvals still apply.

`GET /api/nlu/status` returns authenticated model readiness, revision, threshold,
schema version and default mode. This endpoint does not trigger inference.
The memory dashboard's per-prompt **Prompt analysis** section shows predictions,
confidence values, source-message spans, fallback reasons and routing backends.
Inspecting an older prompt never backfills analysis or reruns a prompt.

## Installation and configuration

Install `pip install '.[gliner]'` and run `python scripts/prepare_gliner.py`
once on the harness host. This downloads only pinned model/config/tokenizer
assets, not model repository Python code. The revision is pinned in the script;
assets live outside Git in `.runtime/models/gliner2.5-base-v1`.
Loading is local and asynchronous at startup; inference runs on a single
dedicated CPU worker. A timed-out job cannot cause an unbounded inference queue.

Configuration variables:

| Variable | Default | Effect |
|---|---|---|
| `ASTER_NLU_ENABLED` | `true` | Disable local GLiNER with `false`; Auto falls back to LLM |
| `ASTER_NLU_MODE` | `auto` | Default mode when no request/browser override exists |
| `ASTER_NLU_MODEL_PATH` | `.runtime/models/gliner2.5-base-v1` | Local prepared model directory |
| `ASTER_NLU_CONFIDENCE` | `.80` | GLiNER minimum accepted head/entity score; conflicting model outputs still require repair |
| `ASTER_NLU_TIMEOUT` | `8` | Local per-prompt inference deadline in seconds |

Results are stored per owned prompt in `prompt_analysis`, with source-content
hash, schema/model revision, requested mode, final backend and rerun lineage.
They are redacted before storage and hidden when their source prompt is cleared
or excluded. They are routing diagnostics, not saved personal preferences or
evidence that a booking occurred.

## Mode inheritance by specialists

New Dining and Travel task envelopes carry `analysis_mode` from the owned source
prompt. Tool arguments cannot select a different mode. Role splitting, hotel-to-
dining follow-up tasks and persisted monitoring rechecks retain that control.
A background recheck uses its initiating prompt's mode, not a later browser switch.
Legacy tasks without the field default to Auto; the gateway upgrades them from
saved source-prompt metadata when available and never downgrades an explicit
LLM-only task. The mode also participates in new task identities and research keys.

Specialists bind this policy for the duration of each query and echo the applied
mode, whether GLiNER was allowed, and whether local GLiNER was used. LLM-only calls
must confirm that GLiNER was disabled and unused. A mismatched or unconfirmed
LLM-only result is rejected. The memory and eval dashboards show sent/applied modes;
older captures remain Not recorded rather than being backfilled.

## Specialist extraction in Auto mode

Dining and Travel use the same pinned GLiNER2.5 Base model as main through an authenticated, user/task/role-scoped internal span endpoint. This shares the existing bounded inference worker instead of loading another model in each specialist. LLM-only tasks are rejected by the endpoint and bypass it in the specialist code. Busy, unavailable or timed-out local inference falls back to LLM extraction. No classification is repeated just to re-route a delegated task.

At task entry, a complete validated main-harness brief is checked before either extractor runs. With explicit empty gap/error lists, valid criteria for the requested operation, and provenance for every supplied parameter, Dining and Travel reuse the brief with zero GLiNER and zero additional LLM parsing calls. Research-only discovery does not require unknown booking dates or party sizes. Any missing completeness metadata, unproven parameter, validation error or required operation field keeps the extraction fallback. On that fallback, confident explicit entity spans are retained, while missing or disputed entity types go to a strict LLM field-repair schema. Travel extracts its brief once even when it has both hotel and flight queries. Extracted mentions supplement planning and research; original statements determine polarity and validated query parameters remain authoritative. They never supply defaults or authorize inventory/booking actions.

Dining and Travel now return domain-specific JSON records in the web research call itself. There is no post-research GLiNER pass or routine extraction/repair LLM call, in either mode. Dining returns restaurant records; Travel returns hotel and flight-route records. Each description is a single named, cited evidence paragraph, mapped directly to the evidence contract without a second generated paraphrase or quote. Hotel stars, flight connections and hotel-relative restaurant placement remain domain-specific fields. Only provider-returned citation/consulted-source URLs are eligible; a URL in generated JSON alone does not establish a source. Existing identity, exact-quote, citation, rating, route and proximity checks run locally on each record. Descriptions are the supporting evidence itself. Invalid records are dropped rather than regenerated wholesale. Blank, malformed or incomplete JSON has one bounded research retry, not a second extraction stage.

Unspecified hotel/flight list sizes have a stable presentation limit of up to five supported options for every user and mode. This does not supply customer criteria such as price, dates, occupancy or rating. Shorter valid lists do not trigger filler research. Additional candidate batches are reserved for explicit user counts or one targeted recovery when every pool candidate failed source verification; malformed response recovery remains bounded independently.

When a scoped hotel request requires a pool, direct research records include `pool_status` and a verbatim `pool_evidence` source excerpt. Local validation requires affirmative hotel-owned pool evidence and rejects absent, unknown, unavailable or public/nearby alternatives. Bounded parallel HTTPS reads check the excerpt against cited source text, with whitespace/punctuation normalization and property-identity binding. Nearby-attraction sections cannot establish the property's own amenities. Unreadable, mismatched or unsupported sources fail closed with diagnostics; there is no extra extraction LLM or filler search. Named-property checks and reused candidate inventories require the same source-verification metadata before Company checks. The candidate policy revision prevents reuse of older research without the new validation.

Travel draft source resolution removes presentation-only wrapping quotes from exact user-message excerpts before validation. It cannot promote paraphrases, foreign/ambiguous messages or unsupported values. Explicit hotel dates are saved without additionally confirming a duration computed from those dates. Star-rating values can be numeric or textual when explicitly present in the same user evidence.

If a model supplies grounded confirmed fields together with an unsupported field (for example budget=0 for an unspecified budget), the tool saves the grounded fields and returns/records the omitted field and reason. Unsupported values never reach the draft. Wholly ungrounded patches, unsupported selections and unverified candidate sources retain the strict failure path.

A proposed date window that exactly repeats the user's confirmed start/end dates is redundant and omitted locally when there is no window selection to resolve. It never triggers a request for trip duration or turns hotel nights into a separate confirmed preference. Empty pool results caused by citation or source-verification failures may recover once using different sources; a valid shorter list never takes that path.

## Completion after validated lookups

Every request enters the native DeepAgent graph. For a sufficiently grounded registered read in an Auto mode, System 1 emits a typed call into the native tool node and renders the actual result without a planning or final-answer LLM call. Analysis may still need an uncertain-field repair; Laya always uses LLM NER. Missing required inputs produce a clarification. Complex work and LLM-only requests retain the ordinary System 2 model/tool loop.

For a completed narrow lookup on an Auto System 2 path, canonical completion is allowed only after the expected domains, supported results, required plan persistence and steering/recovery conditions are satisfied. Canonical inventory renders once through the existing citation and inventory safeguards. Requested comparisons, rankings, explanations and independent sections retain native structured answer parts with actual tool references. LLM-only does not take the Auto completion shortcut.

The final answer uses native `ProviderStrategy`; no separate excerpt-selection LLM is invoked. Incomplete or uncertain outcomes retain their explicit gaps, necessary clarification and source checks. Canonical presentation and omitted generation calls are shared harness behavior, not classifier-only savings.

Each execution records the stage, domain, actual backend, model revision, retained/uncertain spans, per-field source, confidence type, fallback reason and timing. Memory and eval dashboards show the extraction table and expandable field details. GLiNER confidence is an uncalibrated model score; LLM confidence is self-reported. Older runs are not relabeled or replayed.


## Field repair and validated output boundaries

Negative instructions apply only to the clause containing a span; unrelated confident fields stay locked. Negated user constraints still receive semantic review. Control terms such as inventory, availability and research_only are excluded as task parameter values. The repair schema omits locked field types.

Specialist structured extraction budgets include reasoning tokens. Blank, incomplete, malformed or schema-incomplete output gets one bounded retry with a larger output budget, retaining the same locks and schema. Attempts, response status, incomplete reason and duration are captured on the dashboard. Repeated failures remain partial and retain validated inputs; a fabricated empty success is never substituted. LLM-only bypasses GLiNER on initial and retry paths.

Candidate citation fields are constrained to URLs returned by the search. Only accepted candidate records feed the research tool result, specialist sections, partial-result rendering and final response. Raw search prose remains in the execution audit as evidence, not recommendation text. Legacy raw-prose research caches are not reused. Independent requested outputs remain separate, and Company still exclusively establishes inventory.

Per-candidate citation checks also bind the chosen URLs to the named candidate's own research entry, and require an exact quote containing that candidate. An index/name mismatch is rejected rather than silently substituting another quote. Names appearing only in citation hostnames or URL targets are excluded from GLiNER's retained venue set. The validated output policy is versioned so older research records cannot bypass the new boundary through cache reuse.


## Avoiding redundant work

When every supplied query field already has main-harness validation/provenance and the brief declares no unresolved fields, both modes reuse that query before repeating task extraction with either GLiNER or an LLM. Original requirements stay in the task brief. This is explicitly attributed to main-query reuse, not GLiNER. Without that proof field-level fallback remains. LLM-only bypasses GLiNER entirely.

Memory and eval cards distinguish task interpretation from direct JSON research records. They identify complete-brief extraction skips explicitly and report actual research attempts and zero post-research extraction calls. Removing the old prose-to-record pipeline benefits both modes; it is not credited as a GLiNER saving. Older execution audits retain their historical pipeline labels. Compare actual stage durations separately from web/provider timing variance.

## Auto Laya

Install the `laya` extra and run `scripts/prepare_laya.py` once. The classic English `convaiinnovations/laya` checkpoint is pinned to reviewed revision `55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851` with `laya==0.6.0` and `vegaml==0.20.8`. The optional Vega reader is not loaded. Only safetensors, encoder configuration and tokenizer data are downloaded; manifest SHA-256 digests are checked when loading. Inference runs on a separate bounded CPU worker inside main; no Laya Studio request is made. New settings are `ASTER_LAYA_ENABLED`, `ASTER_LAYA_MODEL_PATH`, `ASTER_LAYA_CONFIDENCE` (0.85), and `ASTER_LAYA_TIMEOUT` (12 seconds).

All seven classification heads use the same Aster labels and field-repair contract. Question schema `aster_laya_v2` uses small contrastive choice groups (at most six labels plus None), replacing the previous 47 independent yes/no questions. The base vocabulary requires 14 questions rather than 50. Topic, intent and memory-scope groups nominate confident labels, then a field-scoped LLM patch checks additional labels, including multiple tasks within the same choice group. A single winner never silently reduces a multi-topic/multi-intent request to one label. Specialist selection includes explicit Dining, Travel, both and neither options. User-specific topics get additional bounded choice groups. Inputs exceeding the classic checkpoint’s state budget and languages outside its English checkpoint fall back to the LLM instead of silently truncating or substituting GLiNER. Busy/time-out workers do not queue unlimited jobs.

Auto Laya has no entity extractor: the LLM supplies exact source-checked entity spans and repairs uncertain classifications; confident Laya fields stay locked. Native per-option probabilities, `answer_confidence` and entropy-based `confidence` remain separately recorded in `laya_attempt`. The acceptance gate uses the chosen option probability, verifying consistency with native `answer_confidence` when supplied. Entropy measures distribution concentration and is never compared to the probability threshold. The cutoff remains 0.85, with provenance `option_probability_uncalibrated`: it is not calibrated on Aster and is not interchangeable with GLiNER or LLM confidence. The audit records the question schema, gate metric and threshold. Native calibration temperature clamps remain the library defaults. Uncertain alternatives cannot erase confident labels through the output-capacity guard; an uncertain additional topic does not erase a separately confident, corroborated specialist. References, contradictions, insufficient coverage and unsupported predictions retain field-scoped LLM review. A rejected/incomplete local attempt cannot authorize booking or invent parameters.

Mode selection is persisted per prompt, inherited by specialist/monitor tasks, and exposed on both dashboards. Laya tasks must confirm GLiNER was disabled/unused. Complete Dining/Travel briefs still skip both local extraction and extra LLM parsing. Auto Laya fallback briefs use LLM parsing only. LLM-only bypasses both local models. Previous audits retain their original labels. The SQLite mode constraint migrates transactionally while retaining existing rows.
# Tool-aware classifier direction

GLiNER semantic schema `aster_gliner_semantic_v4` uses native structured extraction for Travel's result count, star rating, traveler count and room count. Each field returns a list of verbatim spans with the model's own scores; disjoint NER candidates remain visible so conflicting counts still require review. A generic date is deduplicated only when its exact span has one confident specific date role. Unmatched dates and conflicting/uncertain roles retain fallback. Model-facing Travel action labels distinguish a dated hotel search from undated discovery and map back to the existing tool IDs; the full action vocabulary remains available. No city, date, count, rating, user or prompt pattern selects a tool or manufactures a value. GLiNER's cutoff stays 80%; Laya, LLM-only, shared repair prompts and their thresholds are unchanged.

The execution gate now decides whether to run a registered local tool, ask for a missing argument, or invoke System 2. The `subagents` prediction is a suggestion for compatibility and inspection; it is not permission to delegate. Memory access remains subject to the context resolver and ownership policy, not just the classifier's `memory_required` answer.

Laya question schema `aster_laya_v3` removes the duplicate memory-needed question. `memory_required` derives from the saved-information scope answer with the original confidence and recorded provenance. A confident no-scope choice no longer becomes confidence zero during conversion. Positive scope nominations still require multi-label completeness review.

Grouped topic and intent nominations retain their confident labels. A separate local completeness question can clear the mandatory additions review only when it is itself confident; additional or uncertain labels still go to field-scoped LLM repair. The old two-option unknown-versus-none intent question was removed: inability to identify a supported action remains an unresolved fallback rather than a meaningless coin flip.

Ambiguous low-complexity and standalone-request nominations can receive targeted local confirmation. Confirmation must agree with the nominated value and pass the same confidence threshold; it does not overwrite a conflicting class. Low scores, negated actions, unresolved references, invalid model responses and truncated evidence retain the existing checks. The dashboard records derivations and verification questions. Laya entity extraction still uses the LLM. Field repair receives only relevant label definitions and entity hints, with unmatched subjects/constraints preserved as `other_entity` or `other_parameter`.

The next schema should describe capabilities rather than implementation components: requested actions, qualified entity IDs, typed arguments and their conversation evidence, missing/uncertain fields, dependencies and requested output. Direct execution versus specialist/System 2, completeness against the capability's required arguments, and mutation approval are application decisions. GLiNER can supply confident spans; Laya can supply action classifications while entity repair remains separate. Both should use the same capability definitions, current corrections, conversation task state and uncertainty contract. Classification must never authorize a booking or manufacture a missing customer preference.

