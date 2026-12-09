# AgentEvals trajectory judges

Aster retains DeepEval GEval for answer relevance and memory-context relevance.
Four additional AgentEvals LLM judges evaluate the captured execution path:

| Evaluator ID | Separate custom rubric |
| --- | --- |
| `trajectory_accuracy` | Appropriate actions, grounded arguments, constraint preservation and evidence-supported claims |
| `trajectory_efficiency` | Redundant work, repeated failures, necessary verification and reasonable retries |
| `trajectory_clarification` | Essential missing information, focused questions, preserved known details and no invented choices |
| `trajectory_recovery` | Bounded repair, partial success preservation, honest limitations and uncertain-action handling |

Each full prompt lives in `aster-eval/aster_eval/evaluators/trajectory_judges.py`.
The shared instruction prefix establishes evidence boundaries; each metric has
its own rubric and complete prompt template. The generic AgentEvals accuracy
prompt is not used. Version: `trajectory-v2`. Change the version when changing
rubrics or evidence construction so regression comparisons remain meaningful.

## Execution

The existing separate observer automatically selects all four for each newly
completed prompt. Its existing LLM-judge toggle enables or disables both the
DeepEval and AgentEvals judges. The configured judge model is reused, with no
provider retries, a 20-second provider timeout and a 25-second evaluator timeout.
All work happens after response delivery in the independent observer; the main
harness does not await judging and no actions are replayed.

Each applicable trajectory metric makes a separate judge invocation. This adds
up to four calls per exchange, in addition to DeepEval's existing work. The
worker evaluates sequentially; evaluation backlog can increase without blocking
the harness response. Judge token usage and inference costs are not yet
aggregated into report totals.

Offline datasets can explicitly select these evaluator IDs and use the existing
CLI `--judge MODEL --keychain` options. Without an explicitly configured judge,
the selected metrics return SKIP. Existing offline datasets are unchanged and
do not acquire paid judging implicitly.

An opt-in engineering example runs the existing harness with its controlled
clock fixture and actual LLM judging (not a test of autonomous model behavior):

```sh
.runtime/eval-venv/bin/python -m aster_eval run \
  --dataset aster-eval/datasets/trajectory --judge gpt-5.4-mini --keychain
```

Omit `--judge` and `--keychain` for deterministic execution with semantic SKIPs.

## Evidence and applicability

Judges receive the redacted current request, final response, last captured
context, and observed main-harness tools with arguments and paired outcomes.
Calls are represented in start order; parallel completion order and hidden
reasoning are not reconstructed. Delegation tool outputs are visible, but this
does not constitute a full judgment of each specialist's internal trajectory.

Incomplete traces, unfinished calls, unavailable tool evidence, multiple prompt
exchanges without per-turn tool attribution, and oversized evidence return SKIP.
Zero tool calls is valid with complete telemetry. Recovery returns SKIP unless
an actual tool error or structured failure/input-needed outcome was captured.
Structured `needs_revision`, correction and rejection responses count as recovery
evidence even when the tool function itself completed successfully.
Evidence is bounded, secret-redacted and never supplemented with other users'
data or guessed execution history. Historical reports are not backfilled.

The judge returns an independent score from 0 to 1 and an explanation per metric.
Invalid scores and timeouts return ERROR, never a fabricated PASS. The provisional
threshold is 0.5. Scores are uncalibrated/advisory; mandatory semantic gates are
rejected without calibration, and deterministic technical failures retain priority.
These scores do not prove an external booking or transaction succeeded.

## Reports and dashboard

No new SQLite tables are required. Existing report JSON stores each evaluation
and `input_data.trajectory_judges[metric]`: full prompt template, prompt SHA-256,
version, redacted supplied evidence, threshold and calibration status. The owner
dashboard's Evaluations tab displays each score/reason and a collapsible
"Judge prompt and supplied evidence" panel. Existing report access controls apply.

Version 2 raises the complete evidence budget to 128,000 characters (previously
30,000 raw / 32,000 formatted). All tool calls, arguments and execution outcomes
are retained. Verbose result bodies are explicitly excerpted when an encoded
tool message would exceed 18,000 characters; excerpt lengths and original saved
lengths are disclosed to the judge and persisted in the report. This avoids the
report redactor silently changing a serialized message at its 20,000-character
string boundary. Evidence is redacted before encoding. Extreme traces still
SKIP explicitly; no partial call history is passed off as complete. Dashboard
rows explicitly identify DeepEval, AgentEvals or Aster technical checks.

Saved-exchange reevaluations must use the standard `reevaluate` command, which
automatically preserves original technical verdicts alongside all six fresh
DeepEval/AgentEvals judgments. There is no option to omit technical checks or
select only one framework:

```sh
.runtime/eval-venv/bin/python -m aster_eval reevaluate \
  --report .runtime/eval-observations/prompt-2916/report.json \
  --judge gpt-5.4-mini --keychain
```

This uses saved execution evidence only, never the harness adapter, tools or
dreaming. It publishes a new report under `aster-eval/reports`, visible on the
owner dashboard, without overwriting the source. For multi-run reports specify
`--run-id`. Without original technical results it fails before inference, asking
for the original complete report rather than inventing checks.

The report writer enforces a source manifest and rejects reevaluations with
missing/altered technical verdicts, changed execution evidence, or missing
DeepEval/AgentEvals metrics. SKIP/ERROR remains explicit when evidence is missing
or a judge fails. Technical failures keep their release-gate effect. This policy
applies to reports marked as reevaluations, including `reeval-` run IDs.

## Generated DeepEval prompt capture

Both GEval metrics now capture the actual generated prompt text at the custom
judge boundary: evaluation-step generation, scoring, and any fallback calls
that reach `generate`/`a_generate`. Each metric has an isolated wrapper; the
shared provider object is not monkey-patched. Capture is stored under
`input_data.deepeval_judges[metric]`, including custom criteria, supplied inputs,
generated evaluation steps, model, requested response schemas, call status and
redacted prompt hashes. Provider errors/cancellations retain partial capture
without storing exception payloads or credentials.

Prompts are redacted in full before sending and split into 16,000-character
storage chunks to preserve their complete text through the report redactor.
The capture budget is 128,000 characters/eight calls per metric; exceeding it
fails explicitly before sending another uncaptured call. These are GEval's
actual generated text and output schemas, not reconstructed templates, HTTP
transport metadata, hidden reasoning, or full provider wire requests.

The Evaluations tab exposes **DeepEval generated prompts and judge inputs**
under each DeepEval row. Legacy reports explicitly disclose that generated
prompts were not captured; no historical prompt is invented or backfilled.
Future automatic evaluations and the standard saved-evidence reevaluation
command both capture prompts. Prompt-capture artifacts are excluded from the
immutable execution-evidence fingerprint, so refreshing judge diagnostics
does not invalidate retained original technical checks.

Validation: **132 eval-related tests passed**, including actual GEval APIs with
controlled judges, full prompts exceeding 20,000 characters, exact-text/hash
preservation, secret redaction across chunk boundaries, concurrent capture
isolation, provider failures and cancellation. A live OpenAI synthetic clock
test captured both stages for both metrics. The owner dashboard matched all
four generated prompt texts exactly, with no JavaScript errors/mobile overflow.

Mandatory-policy validation: **125 eval-related tests passed**, including the
standard CLI with a controlled judge and a forbidden harness runner, source
immutability, all-six-judge selection, publication rejection on missing or
changed checks/evidence, technical-failure priority and chained provenance.
The existing saved 2916 evidence also passed compatibility preflight without
calling judges or replaying the harness.

The underlying `retain_technical_checks` helper requires matching evidence and carries the
original run, source report and evaluation time in
`metadata.retained_technical_checks`. The dashboard labels these rows
"Technical checks" and explicitly says they were retained, not rerun. For prompt
2916, both reevaluation reports retain six technical checks plus six LLM checks.
No harness, tools or judges were executed during that report repair. Validation:
111 eval-related tests passed; the browser displayed all 12 rows, their framework
labels and retained provenance, with no JavaScript errors or mobile overflow.

## Validation

`aster-eval/tests/test_trajectory_judges.py` uses the actual installed AgentEvals
and OpenEvals evaluator APIs with a controlled LangChain model, including
separate prompts, scores, redaction, applicability, malformed scores, timeout
and calibration gates. These tests validate integration, not judge accuracy.
Product-reviewed examples and threshold calibration remain future work.

Verified on December 8, 2026:

- Eval, observer, dashboard and retrieval-trace regression suites: **103 passed**.
- Actual harness clock fixture plus real OpenAI judges: four technical checks
  passed; AgentEvals accuracy/efficiency/clarification each scored 1.0; recovery
  skipped because there was no failure. DeepEval response relevance scored 0.3
  because the controlled fixture acknowledged the lookup without stating the
  returned time; context relevance scored 1.0. These are independent metrics,
  not a claim that the fixture's final answer was fully satisfactory.
- Constructed repeated-timeout trace plus real OpenAI judges: recovery scored
  0.0 and efficiency 0.25. The trace was explicitly synthetic, with no real actions.
- Without a judge configured: four technical passes and six semantic SKIPs.
- Local dashboard browser check: all four metric rows visible, three applicable
  prompt/evidence panels, zero JavaScript errors and no mobile horizontal overflow.
- Background observer reloaded independently; existing cursor and historical
  reports retained. Main harness and memory service were not restarted.

Version 2 verification on December 9, 2026:

- **107 eval-related tests passed**, including travel-sized traces exceeding the
  former limit, explicit result excerpts, serialization fidelity, JSON escaping,
  structured revision failures and rejection of extreme traces.
- A requested saved-exchange re-evaluation returned all six DeepEval/AgentEvals
  scores without harness/tool replay. Original evidence/report bytes were retained.
- Browser verification confirmed two DeepEval labels, four AgentEvals labels,
  four inspectable judge-input panels, no JavaScript errors and no mobile overflow.
- The independent observer was reloaded with the completed fixes; no main-harness
  or memory-service restart was required.
