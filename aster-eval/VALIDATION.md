# Validation and phased acceptance record

Date: 07 December 2026. Inspected production baseline: `697ef87`.
Specification copied unchanged to `docs/ASTER_EVAL_DESIGN.md` and read in full.
No existing Aster production code was changed. Private runtime data was not loaded.

## Actual executions

| Check | Actual result |
|---|---|
| New application + existing protected evaluator regression tests | **71 passed** in 3.46 seconds |
| Existing Aster suite in production `.venv` | **1,178 passed, 47 skipped, 1 warning** in 261.73 seconds |
| Engineering bootstrap, scripted model, 5 cases x 3 repetitions | **15 PASS runs; 54 technical PASS checks**; 3 reference-free SKIP checks because no judge was configured |
| Same engineering dataset/configuration baseline comparison | 15 PASS runs; no regressions; exit 0 |
| Real-model harness + actual DeepEval reference-free relevance | One PASS run, 3 technical PASS checks and 1 semantic PASS; observed score 1.0; exit 0 |
| Real-model current_time + actual AgentEvals trajectory | One PASS run, 5 technical PASS checks; actual current_time tool completion; exit 0 |
| Deliberate response assertion failure | FAIL; exit 1; cleanup verified |
| Unconnected workflow capability | Execution ERROR plus workflow evaluator SKIP; mandatory gate blocks; exit 2; cleanup verified |
| Injected memory-tool outage | Actual Aster run failed with ConnectionError; tool-failure observation PASS; execution ERROR; exit 2; cleanup verified |
| MCP SDK compatibility | Real Aster Company tools over SDK in-process streams: discovery, successful search, persisted result and tool error; included in the passing tests |
| Dependency consistency | `pip check`: No broken requirements found in isolated eval environment |

The first implementation tests exposed missing tool callbacks and fixture script consumption by summarization; both eval-adapter issues were corrected. The adapter now attaches callbacks to the actual graph and supplies a clearly synthetic digest response for offline scripted runs. This is not a change to production summarization.

The tool-outage case does **not** demonstrate recovery: Aster ends the run as failed. It is retained as a negative contract under `datasets/contract/fault-injection.json`, not counted as a successful engineering behavioral case. Existing model behavior is preserved.

## Evidence files (local, ignored reports)

- `reports/final-baseline/report.json`, `junit.xml`, `report.md`: repeated engineering execution.
- `reports/final-comparison/`: baseline comparison.
- `reports/live-harness-judge/`: actual model and DeepEval execution.
- `reports/live-tool/`: actual model-selected tool and AgentEvals execution.
- `reports/intentional-failure/`, `reports/unavailable/`, `reports/fault-injection/`: deliberate nonzero CLI demonstrations.

Every execution in these reports verified removal of its temporary runtime. Raw/synthetic traces stay in ignored, privately permissioned report directories. Tests of evaluator pass/fail/error wiring use a synthetic judge and are separately labeled; the real-model DeepEval smoke is the evidence for actual provider integration. No human judge calibration, answer-quality benchmark or Product acceptance threshold is claimed.

## Phase and MVP acceptance status

| Acceptance item | Status / evidence |
|---|---|
| Versioned schema, loader, fixture resolution and actionable preflight rejection | Implemented; invalid contracts, duplicate IDs, missing fixtures/evaluators and absent prerequisites tested |
| Independent application executing existing harness | Implemented CLI and adapter; actual Service/Engine used with temporary storage; no recreated graph/harness |
| Multi-turn / new-session execution | Implemented and tested with immediate declared-name persistence and retrieval in a second session |
| Deterministic evaluation | Implemented explicit tool policy, actual outcomes, authorization, context, facts, isolation snapshot and budgets |
| Trajectory evaluation | Actual AgentEvals 0.0.9 integration; argument-sensitive regression tests and real-model tool smoke |
| Reference-free semantic evaluation | Actual DeepEval 4.3.6 GEval integration and provider smoke; optional and uncalibrated, mandatory use blocked |
| Correlated execution evidence | OTel SDK 1.45.2; scenario/step/harness/model/tool/context/embedded-memory spans share trace ID; unit tests verify correlation |
| Reports and regressions | JSON, JUnit, Markdown; split metric groups, repeated-run variability, fixed-config baseline comparison and nonzero gates |
| Failure/skip/error truthfulness | Explicit PASS/FAIL/SKIP/ERROR tests and negative CLI demonstrations; no unavailable integration is passed |
| Preserve existing behavior | No production code edits; existing suite passes |
| Phase 1 exit condition | Met |
| Phase 2 exit condition | Partial: available in-process instrumentation and evaluator integrations implemented; distributed propagation/subagent traces remain |

## Remaining work and architectural deviations

1. **Storage boundary:** isolated SQLite and embedded production MemoryGateway replace diagram targets Redis/GKE/Bigtable for the current local adapter. Remote memory HTTPS/service deployment is not exercised by the harness adapter. No production evaluation hooks were exposed.
2. **Model modes:** default scripted mode is an offline component/contract test of the real graph, not behavioral model evidence. `--model live` is explicit and still uses controlled non-model boundaries. Model call/routing/summarization behavior remains Aster's own code in live runs.
3. **Phase 2 traces:** remote REST/MCP propagation, correlated subagent completion/consolidation, production-service spans and OTLP exporters are not connected. MCP SDK compatibility testing is narrower than end-to-end MCP/subagent coverage.
4. **Phase 3:** general D1/D2 job invocation, bounded completion waits, full L0-L3 graph/embedding/provenance, supersession, deduplication and retry assertions remain. Seed/name recall is not presented as dreaming coverage. Scheduler cadence is not tested here.
5. **Phase 4:** Temporal testing environment/time skipping, browser outcomes, world events, proactive suppression, worker recovery, remote integration/restricted-live adapters and CI/nightly wiring remain. Selecting unavailable steps or modes errors explicitly.
6. **Phase 5:** Product dataset import for supported checks requires only files; novel business assertions need plugins. Human-reviewed judge calibration and business thresholds are still required. Existing protected eval policy is unchanged.
7. **Contract extensions:** per-step assertions/session selection, mixed argument predicates, CSV import and custom outcome rubrics beyond the current semantic rubric remain. Unsupported fields are rejected rather than ignored.
8. **Performance/cost:** latency budgets, model/tool counts and reported token usage are available. P95 requires at least 20 samples. No calibrated latency regression threshold or validated cost-price table exists; cost is null. Judge tokens/cost are not aggregated into harness usage.
9. **Isolation:** the adapter is sequential within one process because production configuration and boundary guards are process-global. Reports use synthetic data and redaction. This is not an execution sandbox for untrusted arbitrary code.

## Primary integration references

- AgentEvals trajectory contract: https://github.com/langchain-ai/agentevals
- DeepEval GEval: https://deepeval.com/docs/metrics-llm-evals
- OpenTelemetry Python instrumentation: https://opentelemetry.io/docs/languages/python/instrumentation/
- Pytest: https://docs.pytest.org/
- MCP SDK APIs verified against the installed Aster runtime (`mcp.shared.memory`, FastMCP, actual Company add_tools/Stock).
