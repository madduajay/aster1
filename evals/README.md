# Aster evaluations

This tooling measures Aster; it does not edit prompts, optimize procedures,
modify production memory, or deploy changes.

## Dataset status

- `golden/v1`: 60 reviewed scenario contracts. The owner approved the protected
  expectations in chat on November 30, 2026. Original commit: `7902697`.
- `golden/v2`: draft expansion, 168 public cases: 120 development, 12 validation,
  36 protected regressions. Major original development/protected behaviors have
  three variants, including reconstructed prior exchanges and varied clocks.
- 24 novel held-out scenarios are outside this repository in the owner's private
  visualization artifact directory, with directory mode 0700 and file mode 0600.
  Total expanded inventory: 192. Their fixtures are specifications, not runnable
  coverage. Do not pass private files to a future optimizer.
- The old v1 held-out examples were already published in this repository. V2
  correctly calls those examples validation rather than claiming secrecy.
- Filesystem separation is not a security boundary against a process with the
  same owner's permissions. A future optimizer needs a distinct identity or
  sandbox that cannot read the holdout. No optimizer exists in this release.

## Protected baseline

The initial runner supports exactly the twelve original protected case IDs.
It runs eleven through the real main-agent/service harness with a real model,
and one through the real BrowserHost preview-isolation component. Browser Use
planning, search/provider data and Temporal SDK calls use synthetic boundaries.
This measures main-agent decisions and application mechanics; it does not prove
that real websites or a Temporal server work. The existing UI/Temporal regression
tests provide complementary coverage.

```sh
.venv/bin/python evals/golden/validate.py
.venv/bin/python evals/golden/validate.py evals/golden/v2
.venv/bin/python -m pytest -q tests/test_eval_framework.py

# Component-only, no paid inference:
.venv/bin/python -m evals.protected.run --case browser.chat_preview_isolation

# Explicit opt-in to bounded paid model calls using Aster's Keychain credential:
.venv/bin/python -m evals.protected.run --live
# Or a selected case:
.venv/bin/python -m evals.protected.run --live --case travel.dates_to_flights
```

Use a fresh output directory for every run. Each case gets a temporary database,
users, checkpoints and browser state. The fixed clock is propagated through the
main agent and local contracts. Expiration uses frozen wall time; async timeouts
use real monotonic time. Model retries are disabled. Model-call limits and case
timeouts are bounded by the frozen v1 contracts. Runs execute sequentially because
the existing app configuration and imported clock aliases are process globals.
Do not parallelize this adapter in the same Python process.

HTTP clients can reach only configured model inference on api.openai.com; provider
and search boundaries are local Python objects. Real Chrome launch is disabled.
Actual models remain nondeterministic: compare separately versioned repeated runs,
never rerun failures invisibly until they pass.

Reports in ignored `.runtime/evals/` include:

- `baseline.json`: transcripts, tool calls, envelope/state evidence, recorded
  checks, code/data hashes, package versions and execution limits.
- `review.html`: escaped, readable transcript and evidence review packet.
- `human-labels.json`: empty pass/fail labels, reasons and reviewer names.

Exit codes: 1 = measured assertion failure; 2 = execution error; 3 = all measured
assertions passed but human/semantic review remains. There is deliberately no
automatic release pass while labels are pending. A missing instrumentation signal
cannot prove zero side effects or memory isolation.

The context-clear case exercises Aster's context-floor storage contract. Aster
currently has no dedicated clear-context UI/API; this adapter does not invent one.
The other-owner memory fixture verifies unchanged state and canary exclusion from
captured model/tool context; it is not a complete database read-access audit.

## Human labels and calibration

The owner's approval of **expected behavior** is distinct from reviewing **actual
baseline outputs**. Review each result in `review.html`, then fill `label`,
`reason`, and `reviewer` in `human-labels.json`. Keep `reviewer_type: human` only
for genuine human labels. Agent-authored suggested labels are separate files and
are rejected as calibration references.

No GEval quality score is enabled by default. Before activation, obtain complete
human labels, compare blinded judge decisions to those labels, inspect false
passes on critical behavior and establish documented acceptance thresholds.
No agreement or accuracy threshold is claimed before this exercise.

## DeepEval environment and mapping

DeepEval is pinned separately in `evals/requirements.txt`. Use a fresh environment
with Aster's locked runtime dependencies plus these evaluation dependencies. Do not
upgrade `.venv` merely to install the evaluator. The local installation used an
isolated `.runtime/eval-venv` with read access to existing runtime packages.

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 DEEPEVAL_TELEMETRY_OPT_OUT=YES CONFIDENT_TRACE_ENABLED=false \
  .runtime/eval-venv/bin/python -m pytest -p pytest_asyncio.plugin -q tests/test_eval_deepeval.py

DEEPEVAL_TELEMETRY_OPT_OUT=YES CONFIDENT_TRACE_ENABLED=false \
  .runtime/eval-venv/bin/python -m evals.map_baseline \
  --baseline .runtime/evals/BASELINE_DIRECTORY/baseline.json \
  --output .runtime/evals/BASELINE_DIRECTORY/deepeval-mapping.json
```

Mapping:

- `ConversationalTestCase` for actual user/assistant turns, with expected outcomes.
  Tool events remain trace-level metadata until turn alignment is instrumented.
- `ToolCorrectnessMetric` uses actual tool starts, not merely proposed calls.
  Name matching is supplementary; authoritative arguments and side effects are
  checked against real envelopes/state by Aster's evaluators.
- `BaseMetric` subclasses implement structured, side-effect, isolation and approval
  gates from recorded assertions. Missing/unreviewed applicable evidence fails
  closed. A quality score cannot override them.
- `GEval` has case-specific rubric criteria and is disabled until explicit
  calibration approval. Only quality belongs in this metric.

This release does not claim that all 192 draft cases are executable. Expanding
adapter coverage beyond the first twelve is separate work; unsupported case IDs
must not silently fall through to generic success fixtures.
