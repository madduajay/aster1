# Aster native-harness regression refresh

Final complete-suite result: **2,209 passed, 47 skipped, 0 failed, 0 errors** in **618.50 seconds**.

Command: `.venv/bin/python -m pytest -q -ra --tb=short --junitxml=output/regressions/aster-full-suite-20261220/full-final.xml`, with dedicated test Redis URLs configured. A temporary pytest reporting plugin only recorded failures; none occurred.

Detailed results are in `full-final.log`, `full-final.xml` and `validation-summary.json`. The 47 default skips comprise 46 opt-in browser/Temporal integrations and one module skipped because the optional DeepEval package is unavailable in this interpreter.

## Changes

Updated test doubles and expectations for native DeepAgent runtime context, task delegation, shared conversation checkpoint IDs, scoped system messages, structured analysis, explicit research/inventory tool calls, and local MCP approval interrupts. The planner fake now has a separate structured-analysis stream, so auxiliary structured calls cannot consume its planned responses. Each test retains an independent database and unique user IDs; real password hashes are seeded once to avoid repeated fixture setup work.

The assertions continue to cover user/session isolation, exact current-turn text, historical context, citation and proximity checks, missing-field handling, ownership and privacy, approval before mutation, rejection behavior, tool-result reuse, grounded counts/dates/dietary filters, and one canonical response. Obsolete assertions for removed router calls and forced legacy tool names were replaced with checks of actual native tool execution and outcomes. An implicit next-year expectation was replaced with an explicit-year fixture and an additional ambiguous-date abstention case.

## Runtime defects fixed

- Initial history imports now order old messages before the current prompt, preserving that prompt through native summarization. Owned availability notifications arriving between invocations enter the same checkpoint once.
- Booking, dining-availability, monitoring and shopping guards consume accepted analysis on the native planner path in every mode, without another router or classification call.
- Legacy delegation retains cited date evidence unless a bounded, resolved interpretation actually owns that domain's parameters.
- Malformed search scopes return a structured error recognized by the existing recovery ledger. Identical successful web reads in one run reuse their validated result; incomplete shopping discovery remains eligible for refinement. Category pages are not accepted as named-product evidence.
- Discovery tools receive relevant domain preferences/facts; raw profiles, internal context identifiers and conversation excerpts stay in the specialist's scoped checkpoint.
- Presentation removes duplicate canonical inventory/dining sections while preserving requested comparison tables and conditional recommendations.

## Validation environment

The complete suite uses a dedicated temporary Redis JSON/Search instance, with no access to the application's live Redis data. Native adapter schema unit tests use fake tensor-runtime boundaries for their fake models, avoiding a macOS OpenMP collision with FAISS without changing production model code or dependencies. Default opt-in browser/Temporal integrations remain gated. The DeepEval test module is skipped because `deepeval` is absent from this interpreter.

GLiNER, Laya and configuration/threshold files are unchanged from the start of this task. Before/after SHA-256 evidence is in `protected-files.json`. No live user prompts or evaluations were rerun. No commit or push was requested.

## Runtime readiness

After confirming there was no active or paused chat work, the main application and managed Dining/Travel agent processes were gracefully restarted. Persistent Temporal, memory, MCP and Company services were retained. Aster's `/api/health` reports `ok: true`, both local classifiers ready and Redis memory enabled. All managed service readiness checks passed; see `runtime-health.json`. No user prompts or evaluations were executed for this check.
