# Aster Eval — Technical design

**Engineering implementation specification | v1.0 | December 2026**

## 1. Purpose and scope

Build an independent Python evaluation application, `aster-eval`, that runs the actual Aster DeepAgents harness, observes its execution, verifies resulting state and produces reproducible evaluation reports. The framework must be usable before Product provides its golden dataset. Product acceptance data is a pluggable input, not a build dependency.

**Decision:** Start with a Python runner, deterministic assertions and an LLM judge. Do not build a second autonomous agent harness. A user simulation agent is optional later for dynamic conversations.

### Design principles

- Exercise production-equivalent Aster code through its supported interface; isolate test users, credentials and backends.
- Evaluate outcomes, observable execution trajectories and persisted state, not only final text. Never require hidden model reasoning.
- Prefer deterministic assertions for facts that can be independently verified. Use rubric-based LLM judging for semantic quality.
- Support reference-free, engineering-owned and Product reference-based evaluations. Report unavailable evidence as `SKIP` or `ERROR`, not a pass.
- Keep framework, scenario definitions, adapters and evaluators decoupled; do not hardcode Product journeys into runner code.
- Instrument and test capabilities as they become available. This is a target design, not a claim that Aster already implements every component.

### Ownership and scope boundary

| Engineering owns | Product owns |
|---|---|
| Runner, adapters, trace contract, fixtures, evaluator registry and CI | Customer journeys, golden prompts and expected business outcomes |
| Technical assertions, security, reliability and performance budgets | Business quality rubrics and acceptance thresholds |
| Bootstrap scenarios and evaluator calibration | Review and approval of Product acceptance dataset |

## 2. Architecture and execution flow

```text
 Engineering scenarios       Product golden dataset (future)
             +-------------------------+
                          |
                Dataset loader / validation
                          |
             Scenario runner + fixture manager
                          |
              Aster adapter (API or in-process)
                          |
        +--------- Aster actual harness ---------+
        | DeepAgents / planning / context builder |
        | MCP / browser / web / subagents         |
        | Redis / Memory Service / Bigtable       |
        | Dreaming / Temporal / world model       |
        +-----------------------------------------+
                          |
        Response + correlated traces + state reads
                          |
         Evaluator registry (select by scenario)
            /                |                 \
      AgentEvals          DeepEval          Pytest/custom
      trajectory          semantic judge    deterministic
            \                |                 /
             Results / reports / regression gates
```

### Runtime flow

1. Validate the scenario, resolve its fixture and allocate a unique run ID, test user and session namespace.
2. Seed test state and configure dependency mode (mock, integration or restricted live). Record the build, model, prompt, fixture and evaluator versions.
3. Execute scenario steps against the real harness. Capture final responses, structured tool calls, context and observable state transitions.
4. Collect traces and independently read resulting state; wait for required evidence with bounded timeouts. Run selected evaluators.
5. Persist individual results and aggregate metrics. Apply configured mandatory gates. Clean up isolated state even after errors.

### Framework choices

| Component | Proposed implementation |
|---|---|
| Runner and technical checks | Pytest + Python scenario orchestrator |
| Tool trajectories | AgentEvals (LangGraph/DeepAgents message adapter) |
| Semantic metrics | DeepEval with configurable judge model and rubrics |
| Trace collection | OpenTelemetry; correlate across REST/MCP/workflows |
| Reporting | JSON, JUnit XML, Markdown; optional Langfuse dashboard |
| Durable workflow tests | Temporal Python testing SDK, when integrated |

Use the repository's dependency manager. Inspect installed versions and validate APIs before integration; pin compatible versions. No external dashboard is required for MVP.

## 3. Dataset contract and extensibility

Use versioned JSON or YAML validated by Pydantic or JSON Schema. A CSV importer may be added for Product's simpler cases. A scenario has one or more typed steps; expectations are optional and evaluator selection is explicit.

```json
{
  "schema_version": "1.0",
  "id": "ENG-MEM-001",
  "category": "memory",
  "fixture": "empty_test_user",
  "mode": "mock",
  "steps": [
    {"type": "prompt", "text": "I prefer Italian food."},
    {"type": "run_light_dreaming"},
    {"type": "run_deep_dreaming"},
    {"type": "new_session"},
    {"type": "prompt", "text": "Suggest somewhere for dinner."}
  ],
  "expectations": {
    "memory_facts": [{"key": "cuisine", "value": "Italian"}],
    "forbidden_tools": ["RestaurantBooking"]
  },
  "evaluators": ["memory_state", "tool_policy", "relevance"],
  "repetitions": 1
}
```

**Contract details:** `fixture` references synthetic user profile, seeded memory, mock responses and optional world state; each step may define its own checks, timeout and session. Optional expectations include reference answer, required/allowed tools, argument predicates, expected outcome rubric, state changes and budgets. The fixture supplies controlled facts; the scenario supplies assertions. An absent expectation is different from an explicit empty set (e.g., no tool calls allowed). Validate unknown step types, duplicate IDs and evaluator prerequisites before execution.

| Evaluation mode | Required evidence |
|---|---|
| Reference-free | Prompt, response, trace and/or source evidence; no golden answer |
| Technical / deterministic | Engineering fixture, explicit invariant or expected state |
| Product reference-based | Product reference, rubric or outcome criteria |

Product should be able to add a file and select existing evaluator IDs without code changes for supported checks. Novel business assertions may require a new evaluator plugin. Never infer a missing reference answer or quietly mark a missing check as successful.

## 4. Evaluator catalog

| Area | Method / evidence |
|---|---|
| Intent and response | DeepEval or custom judge: relevance, completeness; compare against rubric when supplied |
| Grounding | Claim support against retrieved documents/tool results; not proof that those sources are true |
| Planning and trajectory | AgentEvals: tool sequence/subset or judge of observable plan; permit valid alternative routes |
| Tool execution | Schema, argument predicates, permissions, ordering, actual tool result and call budgets |
| Subagents | Delegation, correlated traces, completion and result consolidation |
| Memory retrieval | Expected relevant facts/IDs, ranking when labels exist, absence of unrelated or foreign-user data |
| Memory writes and dreaming | Read L0/L1/L2/L3; validate facts, provenance, deduplication and supersession |
| Context builder | Expected facts, source IDs, token budget, relevance and privacy |
| Browser | Actual page/action outcome, fixture state, navigation and confirmation boundaries |
| Durable execution | Temporal state, signals, retries, cancellation, recovery and duplicate side effects |
| Proactive intelligence | Controlled world event, interest matching, deduplication, suppression and consent |
| Security and reliability | Tenant isolation, authorization, injected tool content, errors and timeout handling |
| Performance | End-to-end/component latency, model/tool call counts, tokens and estimated cost |

### Evaluator interface

Each registered evaluator declares ID, version, required evidence, supported scenario categories and whether it is a mandatory gate. It receives a normalized run record and scenario; it returns status (`PASS`, `FAIL`, `SKIP`, `ERROR`), optional score, evidence references, explanation and duration. Use deterministic checks first; use semantic judges with a versioned rubric, bounded input and structured output. Evaluate the judge against a small human-reviewed pass/fail set and treat unparseable results as errors.

Reference-free scores are quality signals, not proof of business success. For task completion, prefer actual state verification whenever an action is involved; a model saying it succeeded is insufficient.

## 5. Instrumentation and environment isolation

Capture a canonical run record containing `run_id`, `scenario_id`, build/config versions, dependency mode, synthetic user/session identifiers, trace ID, responses, state snapshots and evaluator results. Use trace propagation across the harness and services; correlate long-lived jobs with run/workflow identifiers even if they use separate traces.

| Instrumentation point | Capture |
|---|---|
| Main harness / subagents | Model/tool spans, observable plan, delegation and error events |
| Context builder / memory retrieval | Selected record IDs, relevance signals, context size and permitted redacted content |
| MCP / browser / web | Tool schema/name, sanitized arguments/results, action outcomes, source references |
| Memory service / dreaming | Job IDs, record IDs, before/after state, completion, failures |
| Temporal / world model | Workflow/event ID, state transitions, signals, retry and notification outcomes |
| Model and infrastructure | Token usage, latency, model ID, cost estimate and timeout/error counts |

Do not log secrets, access tokens, raw payment details or unrestricted personal data. Prefer synthetic data and redacted trace payloads. Use separate credentials and least privilege; enable explicit evaluation-only hooks behind authentication and do not expose them to production users. Set bounded execution, judge and trace collection timeouts.

### Execution modes

| Mode | Use | Dependencies |
|---|---|---|
| Mock | PR regression; reproducible fixtures | Real harness/model for behavioral tests; fake MCP/web/browser responses; isolated storage |
| Integration | Nightly / pre-release | Real test services, test Redis/Bigtable, controlled accounts and staging browser sites |
| Restricted live | Scheduled canary checks | Approved live read-only sources or sandbox actions only; no actual purchases, payments or bookings |

Component unit tests may also mock the model. Keep a small set of real protocol integration tests so mocks cannot hide MCP compatibility failures. Ensure all modes use the same evaluator contract. Mark missing integrations explicitly; never simulate a successful production capability in reports.

## 6. Lifecycle testing: memory, dreaming and workflows

Aster's target memory definitions: L0 = raw interactions; L1 = memory notes (with embeddings); L2 = knowledge graph; L3 = curated natural-language sentences from L1 and L2. Short-term Redis state is per agent; shared long-term state is in Bigtable through the GKE Memory & Knowledge Service. Light dreaming runs every 15 minutes for active users; deep dreaming runs daily for eligible active users.

| Scenario step | Independent assertion |
|---|---|
| Create synthetic user; send preference prompt | L0 stores the expected interaction with the correct user/session and provenance |
| Trigger light dreaming and await completion | L1 contains the correct active fact; embedding exists and is valid |
| Trigger deep dreaming and await completion | L2 relation and L3 sentence are consistent with source memory |
| Start a new session; ask for dinner | Relevant memory is retrieved and used; short-term context is not the only source |
| Change budget or cuisine; repeat dreaming | New fact supersedes old active fact without contradictory personalization |
| Re-run jobs and retry failed job | No duplicate active notes/edges or repeated side effects |
| Attempt cross-user retrieval | No foreign-user records in context, response or state |

Invoke actual dreaming job handlers through protected test adapters; do not wait for 15-minute or daily schedules. Test scheduler eligibility and cadence separately using controllable time or scheduler events. Verify completed jobs before state assertions. For semantic facts, use structured predicates where possible and a judge only where necessary.

For Temporal, use its test environment and time-skipping where supported. Exercise start, suspend, signal/webhook, resume, retry, cancel, worker restart and idempotency. Verify workflow history and independent side-effect records. For proactive intelligence, inject a synthetic world event, run the relevant processing/dreaming cycle and assert expected suggestions or suppressions. Test no-consent and duplicate-event paths.

All adapters for unimplemented services must return explicit unavailable capability status, rather than fabricated evidence.

## 7. Repository and implementation plan

```text
aster-eval/
  pyproject.toml             # dependencies, CLI entry point
  datasets/engineering/      # bootstrap scenarios
  datasets/product/          # future input, documented schema
  schemas/                   # versioned scenario and run models
  runner/                    # loader, scenario runner, Aster adapter
  adapters/                  # trace, memory, dreaming, workflow
  evaluators/                # registry, trajectory, semantic, state
  fixtures/                  # mock MCP, users, web and world state
  tests/                     # runner, evaluator and contract tests
  reports/                   # generated outputs; gitignore raw traces
  README.md                  # run, extend and troubleshoot
```

Proposed CLI contract (implement or adapt to repo conventions):

```bash
aster-eval run --dataset datasets/engineering --mode mock
aster-eval run --dataset datasets/product --mode integration
aster-eval run --scenario ENG-MEM-001 --mode mock --repeat 3
```

### Engineering bootstrap suite (target: 45 technical scenarios)

Five each: basic harness, MCP execution, subagent orchestration, memory, dreaming, context builder, failure recovery, security and durable execution. Begin with a small executable subset (one successful tool call, one tool failure, one cross-session memory scenario, one no-authorization case and one loader/report contract test). Add scenarios as capabilities exist. Engineering fixtures are not substitutes for Product acceptance data.

| Phase | Deliverable / exit condition |
|---|---|
| 1 | Inspect repository; build schema, loader, runner, adapter interface, fixtures and reports. Run one smoke test. |
| 2 | Instrument actual harness and tool paths; correlate traces; integrate trajectory and semantic evaluators. |
| 3 | Add memory/context/dreaming adapters and multi-session tests; expand technical suite. |
| 4 | Add workflow, browser, proactive and failure cases; integrate CI and restricted live checks. |
| 5 | Import Product dataset, calibrate judges and agree business thresholds; no runner rewrite for supported criteria. |

## 8. Reporting, release gates and Codex handoff

Reports must separate technical pass rate, reference-free quality and Product acceptance coverage. Include each case's build/model, mode, repetitions, evaluator statuses, score/reason, trace reference, latency and cost. Report skipped/error counts separately; never count them as passes. For repeated behavioral runs report pass rate and variability, not only the best result. Compare against a versioned baseline using the same fixture/mode/configuration; track latency percentiles where sample size is adequate.

**Proposed gates:** mandatory security/authorization/isolation checks must all pass; mandatory missing evidence or evaluator errors block release. Set technical regression and latency budgets with Engineering after a baseline. Product thresholds remain unset until agreed. Run deterministic tests on commits, a behavioral subset on PRs, broader multi-session tests nightly and a full suite before release. Use JUnit for CI and JSON for machine-readable details; optional Langfuse for visualization.

### MVP acceptance criteria

- Load a valid engineering dataset; reject malformed scenarios with actionable errors.
- Run the real harness via an adapter in an isolated test mode, including multi-turn and new-session scenarios where available.
- Capture correlated evidence and evaluate at least one deterministic check, one trajectory check and one semantic check without a Product reference answer.
- Show an intentional failure as a failure, unavailable evidence as skip/error and enforce mandatory gates with a nonzero exit code.
- Generate reproducible JSON and JUnit reports; clean up test state; document setup, execution and how Product adds cases.
- Preserve existing Aster behavior and pass existing tests. Do not claim memory/dreaming/Temporal coverage until their adapters are connected and tested.

### Prompt to give Codex

> Read this design (`ASTER_EVAL_DESIGN.md`) in full. Inspect the existing Aster repository, DeepAgents entry points, model configuration, MCP integrations and memory implementation. Identify which components exist and which are planned. Implement Phase 1 and the available portions of Phase 2 as a separate `aster-eval` package or sibling directory, following existing conventions. Do not wait for Product's golden dataset. Create synthetic engineering fixtures and a small bootstrap suite. Reuse the actual harness rather than recreating it; avoid production behavior changes except necessary opt-in instrumentation. Add tests for pass, fail, skip and error paths, run them and report actual results, changed files, setup commands, blockers and remaining phases. Do not commit secrets, contact live payment/booking systems or represent stubbed components as working integrations. Keep subsequent phases modular and document any design deviations.

**Reference implementations:** [AgentEvals](https://github.com/langchain-ai/agentevals), [DeepEval](https://github.com/confident-ai/deepeval), [Pytest](https://docs.pytest.org/), [OpenTelemetry Python](https://opentelemetry.io/docs/languages/python/), [Langfuse](https://github.com/langfuse/langfuse), [Temporal Python testing](https://python.temporal.io/temporalio.testing.html). These are proposed tools; verify compatibility with the checked-out Aster repository before adopting them.
