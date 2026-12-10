# Aster Eval

An independent Python application for evaluating the **existing** Aster `Service` and DeepAgents `Engine`. This implements Phase 1 and a measured subset of Phase 2 of [the supplied specification](../docs/ASTER_EVAL_DESIGN.md). It preserves the older `evals/` application and does not change production code or add production endpoints.

## Setup

Run from the Aster repository. Use a separate environment; do not install evaluator packages into Aster's production `.venv`.

```sh
# Aster dependencies must already be installed in .venv.
.venv/bin/python -m venv --system-site-packages .runtime/eval-venv
# A venv created from another venv does not inherit its site-packages automatically.
.venv/bin/python - <<'PY'
from pathlib import Path
import sysconfig
runtime_packages = sysconfig.get_paths()['purelib']
eval_packages = Path('.runtime/eval-venv/lib/python3.12/site-packages')
(eval_packages / 'aster-runtime.pth').write_text(runtime_packages + '\n')
PY
.runtime/eval-venv/bin/python -m pip install -e ./aster-eval
.runtime/eval-venv/bin/python -m pip check
```

Pinned and tested: AgentEvals 0.0.9, OpenEvals 0.0.20, DeepEval 4.3.6, OTel API/SDK 1.45.2. OpenEvals is pinned because its latest version requires a newer LangChain Core. Core/protocol are kept at Aster's 1.7.0/0.0.20; eval-only tenacity 9.1.4 satisfies DeepEval's Google GenAI dependency. The inspected eval environment uses Pydantic 2.14.4; production uses 2.14.1. Runtime versions are recorded, not assumed identical.

The editable adapter resolves the adjacent Aster checkout; a wheel deployed elsewhere needs that checkout/runtime available. This is an independent application, not a self-contained redistribution of Aster.

## Execute

```sh
# No paid inference or external services. Actual Service/Engine, scripted model.
.runtime/eval-venv/bin/aster-eval run --mode mock --repeat 3

# Explicit real-model behavioral smoke; synthetic data only.
# Set ASTER_EVAL_OPENAI_API_KEY, or opt in to Aster's existing credential with --keychain.
.runtime/eval-venv/bin/aster-eval run --scenario ENG-TOOL-001 \
  --model live --model-name gpt-5.4-mini --keychain

# Actual reference-free DeepEval judgment, explicitly experimental/uncalibrated.
.runtime/eval-venv/bin/aster-eval run --scenario ENG-HARNESS-001 \
  --model live --model-name gpt-5.4-mini --judge gpt-5.4-mini --keychain

# Regression comparison, same fixture, scenario, versions, model/judge and repeat count.
.runtime/eval-venv/bin/aster-eval run --repeat 3 --output aster-eval/reports/baseline
.runtime/eval-venv/bin/aster-eval run --repeat 3 \
  --baseline aster-eval/reports/baseline/report.json --output aster-eval/reports/comparison

# Framework must demonstrate failure and missing evidence, not an all-green facade.
.runtime/eval-venv/bin/aster-eval run --dataset aster-eval/datasets/contract/intentional-failure.json # exit 1
.runtime/eval-venv/bin/aster-eval run --dataset aster-eval/datasets/contract/unavailable.json # exit 2
.runtime/eval-venv/bin/aster-eval run --dataset aster-eval/datasets/contract/fault-injection.json # exit 2
```

Saved-execution reevaluation must use the dedicated command below. It refreshes
the DeepEval response/memory/session metrics and all four AgentEvals judges while mandatorily retaining
every original technical check, verdict and provenance. It does not replay the
harness or tools, and writes a new dashboard-visible report. Missing original
technical evidence is an error; checks cannot be silently dropped.

Memory metrics use fixed, versioned GEval steps. `context_relevance` judges only
the usefulness of supplied L1/L2/L3 facts and is N/A (stored as SKIP with no numeric
score) when no memory content is supplied. `memory_coverage` separately checks
whether useful facts from the captured eligible candidate pool were omitted;
missing or oversized candidate evidence is explicitly SKIP, never a claimed pass.
`session_context` checks the active request and dialogue independently of permanent
memory. Captured clocks and disclosed defaults are included in judge inputs.
These are uncalibrated reference-free signals, not Product acceptance criteria.
Older saved reports without dialogue or candidate evidence retain that limitation.

```sh
.runtime/eval-venv/bin/aster-eval reevaluate \
  --report .runtime/eval-observations/prompt-2916/report.json \
  --judge gpt-5.4-mini --keychain
```

For multi-run source reports add `--run-id`. An explicit judge is required;
normal applicability/evidence SKIPs and provider errors remain visible.

Every output directory must be new. Defaults allocate a unique directory under ignored `reports/`. Exit 0 means selected measured checks passed and mandatory evidence is available; it does **not** mean Product acceptance. Exit 1 means a technical assertion/regression failed. Uncalibrated semantic scores are advisory; making one mandatory returns ERROR until a reviewed calibration path is implemented. Exit 2 means execution/evaluation error, missing mandatory evidence, or no measured cases. Optional disabled judges are SKIP, not PASS. A high quality score cannot erase a technical failure.

Five engineering cases currently run: basic harness, actual current_time tool, cross-session declared-name recall, unauthenticated memory endpoint and foreign-user context exclusion. The injected memory-tool failure is separate: the observed Aster run fails, so the runner correctly returns ERROR, rather than inventing successful recovery. These synthetic engineering cases are not Product's golden dataset or coverage of all 45 target scenarios.

## Tests

```sh
DEEPEVAL_TELEMETRY_OPT_OUT=YES CONFIDENT_TRACE_ENABLED=false \
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .runtime/eval-venv/bin/python -m pytest \
  -p pytest_asyncio.plugin -q aster-eval/tests tests/test_eval_framework.py tests/test_eval_deepeval.py
# Existing Aster production environment / regressions remain separate:
.venv/bin/pytest -q
```

Actual MCP SDK client/server tests use Aster's `availability.company.add_tools` and real `Stock` persistence over in-process streams. They cover schema discovery, a successful call and a protocol error. They do not prove REST authentication, remote MCP transport or subagent orchestration.

## Add a dataset or evaluator

A JSON/YAML file contains one scenario, or an object with a `scenarios` array. Directories load matching files non-recursively and reject duplicate IDs. Unknown fields/step types/evaluators/fixtures and missing evaluator prerequisites are rejected before execution. JSON schemas are under `schemas/`; authoritative models are `aster_eval/schemas/models.py`.

```json
{
  "schema_version": "1.0",
  "id": "MY-HARNESS-001",
  "category": "harness",
  "fixture": "empty_test_user",
  "mode": "mock",
  "steps": [{"type": "prompt", "text": "Hello. Please greet me briefly."}],
  "expectations": {"allowed_tools": []},
  "evaluators": ["response", "tool_policy", "relevance"],
  "mandatory": ["tool_policy"],
  "repetitions": 1
}
```

`allowed_tools: []` means zero tool calls; omission means that restriction was not requested. A trajectory is a list of names and optional exact argument objects; modes are strict/unordered/subset/superset. Mixed specified/unspecified trajectory arguments use name-only matching; use deterministic argument predicates in a future evaluator if mixed matching is needed. The current contract rejects per-step checks, arbitrary session references and argument predicates; those optional spec extensions remain work, rather than being silently ignored.

Fixtures supply controlled script messages, seeded facts (self/other), versions and optional fault injection. They never supply inferred expected outcomes. Add Product files under `datasets/product/` and select supported evaluator IDs; no runner rewrite is needed. Custom assertions require a registered evaluator with evidence requirements, version, category support and mandatory policy. A protected Product reference is never invented from a missing expected answer.

## Evidence, reports and isolation

- `report.json`: normalized runs, source/build hashes (including uncommitted source), fixture/scenario/evaluator versions, mode, real vs scripted model, tokens, latency, independent state, correlated spans and results.
- `junit.xml`: separate failures, errors and skips. Mandatory SKIP becomes a JUnit error.
- `report.md`: readable results, grouped technical/reference-free/Product metrics, repeat pass rate/latency variability and regressions. P95 is omitted below 20 samples.
- Cost remains null: no validated provider price table. Judge usage/cost is not currently aggregated into harness model usage. Product acceptance thresholds and judge calibration remain unset.

Each repetition gets unique synthetic users/sessions and a temporary runtime with SQLite/checkpoints/availability store. Cleanup is checked after normal execution, timeouts and failures. No existing user history or production database is loaded. Run sequentially: runtime config and HTTP boundary guards are process-global. Parallel workers must use separate processes.

External HTTPX calls are blocked in scripted mode. Live mode permits only HTTPS OpenAI inference, with no model retries and bounded calls/timeouts. Browser contexts cannot launch. Do not broaden this into a security sandbox for arbitrary untrusted code. Dataset fixtures are trusted engineering inputs. Secret-shaped fields/strings are redacted; full model prompts or hidden reasoning are not traced. Reports use private filesystem permissions and are ignored by Git.

OpenTelemetry uses a local provider and in-memory exporter, not a global collector. Run/scenario, harness, model, actual tool execution, context and embedded memory operations correlate to one trace. Distributed REST/MCP/Temporal propagation, remote memory service spans, subagent completion/result consolidation and external dashboards are not implemented. Missing integration mode/lifecycle capabilities return explicit unavailable errors.

## Phase status

Phase 1 is implemented and exercised. Phase 2 includes in-process tracing, AgentEvals trajectory checks, actual DeepEval reference-free relevance, report/regression contracts and a real MCP SDK compatibility test. The default scripted digest is a fixture response from a model double, not evidence of real summarization quality. Real-model tests are separate.

Phase 3: general D1/D2 job adapters, full L0-L3 lifecycle/provenance/embedding assertions, supersession and retries. Current name recall verifies immediate declared-fact persistence and cross-session retrieval only.

Phase 4: remote browser/workflow/world-event adapters, distributed trace propagation, Temporal testing/time-skipping, CI/nightly scheduling and restricted live canaries. No CI deployment is installed in this phase.

Phase 5: Product acceptance data and human-reviewed judge calibration. Existing reviewed scenarios in `evals/golden` remain separate; they are not relabeled as newly approved Product data.

See `IMPLEMENTATION.md` and `VALIDATION.md` for scope, actual evidence and remaining acceptance work.

## Evaluation Studio and asynchronous production observation

Open `/evals` on the main Aster origin (including the configured ngrok origin).
The page is an owner-only report explorer; unlock with the existing Memory Explorer owner key. Normal user login does not grant access to other users' evaluation data. Report access has its own secure, HTTP-only, one-hour cookie.

The studio lists saved engineering runs and new observed conversations, with search, source/status filters, repetitions, actual input/fixture provenance, responses, evaluator reasons, captured context, tool records, browser/subagent state and available traces. New runner reports store scenario/fixture snapshots. Older fixtures are reconstructed only when their hash exactly matches; otherwise they are explicitly unavailable.

Live evaluation is a **separate process** (`aster_eval.observe`) with its own event loop. It reads Aster's `application.sqlite` read-only and never replays the harness or executes tools. All technical checks and OpenAI/DeepEval judge calls happen after a response is stored. A slow or failed judge cannot block or change the delivered answer. A bounded, best-effort evidence queue adds a small local capture handoff on the harness path; it performs no inference or SQLite writes there. Capture storage writes happen on a dedicated thread. Missing/truncated capture is explicit rather than a successful check.

Owner controls independently enable observation and LLM judging. LLM judging sends redacted prompts, responses and captured context to OpenAI using the configured `gpt-5.4-mini` judge, with additional inference costs. Scores remain uncalibrated/advisory. The worker queues each new prompt, including merged follow-ups; it waits for terminal run status rather than treating approvals or sign-in pauses as completed actions. Commands without graph runs are observed when their response exists. Existing conversation history is not automatically backfilled when the worker is first enabled.

### Evidence captured

- Actual Context Builder output: L3 profile, selected L1 notes, evidence-backed L2 edges, dependency IDs, ontology version and token count. Exact user/session/run/message scope is preserved; unavailable snapshots are skipped.
- Actual main-harness and D1/D2 tool starts, arguments, results and errors. Requests are distinguished from executed/completed calls. A complete main-tool trace requires start/end capture markers without known gaps.
- Matching persisted Travel/Dining task envelopes/results and browser task/action records. These are scoped by source prompt/user/session/run; they are not a fabricated distributed trace or proof of external success.
- D1/D2 reports are separate actual-job observations, not one dreaming run per user prompt. They show stage, job status/watermarks, captured input batch record IDs, accepted/rejected proposals and available before/after aggregate memory counts/profile snapshots. They do not claim comprehensive semantic memory-quality evaluation or trigger dreaming.

### Separate storage

| Database | Tables | Role |
|---|---|---|
| `.runtime/eval-observer.sqlite` | `settings`, `jobs`, `dreams` | Persistent cursor, heartbeat, per-prompt queue and dreaming jobs already observed |
| `.runtime/eval-context-capture.sqlite` | `contexts`, `trace_events` | Captured context and tool/dreaming evidence; pruned after seven days during writes |

Results/scores are JSON reports in `.runtime/eval-observations/`, with Markdown/JUnit exports. Existing Aster memory tables are not repurposed. Reports and captures are private local files and remain excluded from Git. Startup uses a fixed cursor to avoid missing prompts during worker initialization; published reports prevent repeated judging after a normal process restart. A crash during an in-flight provider call can lead to a repeated bounded judge call on recovery. Stop/disable the observer from the studio when desired.
