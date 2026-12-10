# Dialogue evidence, memory relevance and execution grounding

## Evaluation evidence

Production captures now retain a bounded snapshot of the visible dialogue before
the current user message, alongside the separate Context Builder output and
structured task state. Messages are deduplicated by ID, kept in chronological
order, and bounded to 16 messages / 16,000 content characters. The snapshot uses
the messages already supplied to the harness; it does not read another user's
chat, reconstruct hidden history, or add synchronous database I/O to evaluation
capture. Existing secret redaction and the independent asynchronous observer
remain in effect. Omitted history is explicitly marked.

DeepEval response relevance interprets the current request with this preceding dialogue.
Its memory metrics evaluate the memory object separately, so supplying
dialogue does not count as unrelated memory. AgentEvals `trajectory-v3` receives
the same task evidence and distinguishes user constraints from the assistant's
own tool-task wording. Neither framework infers external success from a response.
Inputs and generated judge prompts remain available on the dashboard.

`memory-context-v3` separates three judgments with fixed GEval evaluation steps:

| Metric | Scope | Empty/missing evidence |
| --- | --- | --- |
| `context_relevance` | Precision of supplied L1/L2/L3 facts | Empty memory is N/A, with no numeric score |
| `memory_coverage` | Omitted useful facts in the captured eligible memory pool | Relevant omitted facts can fail even when supplied memory is empty; missing pool evidence is SKIP |
| `session_context` | Active goal, dialogue and current constraints | Missing historical session capture is SKIP |

Runtime clocks and disclosed task assumptions are supplied as distinct judge
evidence. They are not presented as user-confirmed choices. Fixed steps remove
the per-run generation of judging instructions; LLM scores still require
calibration and are not guaranteed to be deterministic.

## Judge scoring anchors and factual consistency

The subsequent `memory-context-v4`, `trajectory-v4` and `relevance-v3` policies add
explicit score-band anchors and the `judge-grounding-v2` evidence contract.
GEval prompts use its raw 0–10 score scale; AgentEvals prompts use its native 0–1
continuous scale. Reported scores remain normalized to 0–1.

Memory coverage first classifies which captured available facts help the active
request. References are constrained by the provider schema and validated against
the captured pool; quoted task evidence must match the saved dialogue. When no
available fact is useful, coverage is N/A rather than an arbitrary middling score.
This does not mark empty memory successful when a relevant available fact was lost.
The GEval input holds the available reference pool; its actual output holds only
the recalled memory. Seeing a fact in the reference pool does not count as recall.

Judges receive a factual summary derived only from saved execution: proposed
fields, rejected attempts, accepted saved fields, attributed subagent outcomes,
and separately calculated hotel nights / inclusive calendar days. A rejected
proposal does not become a saved fact. Before-execution context and older
disclosed defaults are distinguished from the final accepted state.

A separate structured fact-checking pass may identify contradictions in the
judge's reason. It does not rescore performance. Each alleged contradiction must
quote the original judgment and cite an existing evidence JSON pointer. One
bounded correction is allowed; if no consistent judgment results, the evaluator
records ERROR with no reliable numeric score. Initial judgments, reviews and
corrections are retained for inspection. Review support must be explicitly
configured by the judge adapter. Each provider call remains bounded, and the
complete LLM evaluator has a 120-second asynchronous deadline to accommodate
applicability, scoring and one correction without a 30-second outer cancellation.
Explicit caller deadlines still take priority. Controlled contract-test models do not claim
to have performed an actual provider review.

`aster_eval.calibrate_judges` checks predeclared synthetic anchor cases and direct
factual-review counterexamples, without invoking the harness or real tools. The
output includes every case, expected bands, actual judgments and failures.
This small validation is not a held-out statistical calibration or Product golden
dataset. The existing `judge_calibrated=false` release-gate restriction remains.

Historical reports remain unchanged. Reports without captured dialogue display
an evidence warning; no current conversation is silently substituted into a saved
report or reevaluation. The retention contract for all original technical checks
on reevaluations is unchanged.

## Memory retrieval

Short follow-ups retain the most recent substantive user request and subsequent
short replies. A new substantive request starts a fresh retrieval focus. Older
topics remain visible conversation history, but are no longer automatically
appended to every memory search.
Date-only replies and date corrections also retain the active subject, including
month-name ranges longer than three words. Date recognition here binds the
conversation topic; date validation remains the responsibility of the date layer.

Spending-domain notes and the spending L3 summary are excluded from unrelated
queries. Explicit spending requests and broad memory-inspection requests can
still retrieve them. Ordinary retrieval requires a lexical, graph or semantic
relevance signal instead of filling eight slots regardless of relevance. The
semantic cosine floor is 0.35; this is a deterministic guard, not a calibrated
quality guarantee. Profile inclusion also requires a relevance signal or a broad
memory request. The trace records domain/relevance exclusions and the ranking
policy. A versioned cache identity prevents reuse of old-policy context entries.

## Spending follow-ups

An actual spending request and its short follow-ups carry an explicit task marker.
The harness requires the live aggregation tool before answering that exchange.
Clear relative periods and explicit ISO ranges are retained. A tool result for a
different range is rejected, rather than being exposed as the requested total.
Comparisons can use multiple ranges. Explicit external website/account requests
retain their browser path.

The authoritative amounts continue to come from read-only, user-scoped SQL in
the Memory & Knowledge Service. D2 summaries remain useful historical memory;
they do not replace live totals for a new spending response.

## Tool outcomes and recovery

`tool_outcomes` version 2 checks structured business outcomes in addition to
execution status. A returned payload containing `blocked`, `rejected`,
`needs_revision`, `requires_correction` or another failure state cannot pass merely
because the Python function returned normally. Dashboard tool cards show both
execution and business outcome, including for older saved payloads.

The runtime treats `needs_revision` as a bounded failure. Exact-quote formatting
can be repaired only when a quoted complete message matches a visible user
message unambiguously, or is bound to its correct visible message ID. Paraphrases,
foreign chats, assistant messages and ambiguous sources do not become confirmed
user facts. Value validation remains in place after source repair.

Browser tools are withheld before initial research for an ordinary text-only
recommendation when no site task, preview, shopping flow or booking action needs
them. Browsing remains available for explicit website work and source verification
after research.

## Validation status

The judge changes were checked against 11 predeclared synthetic cases using
`gpt-5.4-mini`: all 11 passed in the final validation. Earlier failing iterations
are preserved under `.runtime/eval-observations/judge-anchor-validation-v*-20261209`.
They exposed raw/normalized score-scale confusion, overly broad consistency
review and confusion between reference memory and recalled memory. An additional
anchor-selection judge was tried and removed after it worsened these checks.
No scores are selected from multiple reevaluations to inflate a report.

Fifty focused evaluator/reevaluation regression tests passed. This does not claim
coverage of the entire Aster application. The requested production reevaluation
uses only saved execution evidence and retains the original technical results;
no original harness, tools or user prompt is replayed.
