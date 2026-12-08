# Implementation plan and repository inspection

Specification: ../docs/ASTER_EVAL_DESIGN.md (copied verbatim from the supplied file).
Baseline inspected: commit 697ef87. Production code is reused, not reimplemented.

## Existing boundaries

- `personal_agent.service.Service.submit/execute/new_session`: supported in-process application interface; constructs context, invokes graph, persists responses and statuses.
- `personal_agent.agent.Engine.graph`: actual `create_deep_agent` harness, tool middleware, SQLite checkpointer; general-purpose nested subagent disabled.
- `availability` gateway delegates dining/travel through authenticated services; their harness is in `availability/harness.py`. MCP uses the MCP SDK and company tools, not a generic fake tool registry.
- `personal_agent.memory_client.MemoryGateway`: authenticated service transport, explicit embedded transport for isolated tests. Seven `knowledge` modules own retrieval, FAISS/NumPy, NetworkX graph, ontology, writer, repository and Context Builder.
- SQLite is authoritative today, with L0-L3 and the 600-second context cache. Redis and Bigtable primary persistence in the target diagram are not deployed.
- `dreaming_agents.py` implements D1/D2; `memory_temporal.py` owns the Temporal worker. Existing `evals/protected` has real-model isolated fixtures but twelve hardcoded cases. Preserve it.

## Phase 1

Separate installable Python application; strict versioned dataset/fixture models; preflight validation; sequential isolated Service/Engine adapter; bounded steps; normalized evidence; evaluator registry; JSON/JUnit/Markdown; mandatory gates; regression comparison. Do not depend on Product data.

## Phase 2 available scope

Opt-in evaluation-local LangChain callbacks record actual model/tool execution and OpenTelemetry spans. Instrument the actual Engine context input and embedded memory gateway locally in the adapter. AgentEvals receives normalized executed tool trajectories. DeepEval GEval provides optional, reference-free relevance scoring using an explicitly configured judge; calibration remains unapproved and scores are advisory.

## Deliberate limits and deviations

- Dataset `mode=mock` means controlled external boundaries. `--model scripted` is a component/contract test, not real-model behavioral evidence. `--model live` runs the actual harness/model with network limited to OpenAI inference; no real booking/payment/browser systems.
- Use isolated temporary SQLite and embedded production MemoryGateway, not the running memory HTTPS service. No production evaluation endpoint or production behavior change.
- Explicit unavailable capabilities for integration/restricted_live, remote memory traces, dreaming execution, workflows, browser actuation and world events. Do not invent state evidence for them.
- Tracing is correlated in-process (harness/model/tool/memory/context). Distributed REST/MCP/Temporal propagation is remaining Phase 2/3/4 work.
- Start with a small executable subset, not 45 fabricated successes. Seeded cross-session recall checks retrieval wiring; it does not prove D1/D2 lifecycle.
- Existing human-label calibration requirements remain intact. New judge scores are experimental/advisory; no Product quality gate is claimed.

## Recorded outcome

Phase 1 and the available in-process portion of Phase 2 are implemented. See VALIDATION.md for actual test/provider results and explicit unimplemented capabilities. The successful engineering bootstrap has five cases; the fault-injection scenario lives in the negative contract dataset and correctly reports an execution error. A real Company MCP SDK compatibility test supplements the harness tests without claiming remote MCP or subagent coverage.
