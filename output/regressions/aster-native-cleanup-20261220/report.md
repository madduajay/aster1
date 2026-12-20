# Aster native harness cleanup

Completed the five requested cleanup items without changing GLiNER/Laya inference, schemas, thresholds, runtime retry/guard policies or checkpoint migration implementations. No live prompt replay or eval was run for this cleanup.

1. Moved the main instructions to `personal_agent/prompts.py`, supplied directly as the native DeepAgent system_prompt. Removed runtime tool-name replacements, unconditional old delegation wording and the incorrect random result-count instruction. Current named MCP tools and native isolated task are described directly. Five remains the existing unspecified presentation limit, not a booking default. Browser approvals, source rules, memory provenance, no customer defaults and uncertain-outcome protections remain.
2. Removed the unused 242-line `personal_agent/tool_tasks.py` parser, its unused raw-text count helpers and unused imports. Caller searches found no remaining production parser dependencies. Current model-selected contracts and source-checked parameter normalization remain.
3. Consolidated normal-entry/recovery route selection, compact-turn recording and native/legacy checkpoint-record reading inside the existing AgentMiddleware. No executor, external journal, new checkpoint table or orchestration layer was introduced.
4. Updated stale tests to supply explicit model classification/entity outputs, call named native tools and materialize compact checkpoint metadata with original native ToolMessages. History/restart, inspection and the retained legacy summary-queue test now use their intended native/compatibility interfaces.
5. Updated current architecture, classifier and specialist documentation and the v16 diagram links. Retained legacy research/workflow references are labelled; proposed cloud storage remains distinct from the running local configuration.

## Verification

- Focused regression batch: **512 passed, 1 skipped**, no failures or errors. Covers all three model modes, multiple users, zero-reasoning-LLM System 1, handoff/reuse, forced analysis failures, private state, memory ownership, cache/version behavior, APIs and retention.
- Real Redis JSON/Search migration batch: **4 passed**, using an isolated temporary server that was stopped afterward. Covers legacy Redis and SQLite import, parent chains, interrupt/resume, message deltas across restart and deletion without resurrection. Aster Redis data was not used.
- The focused-batch Redis-dependent skip was exercised separately on another temporary Redis server: **1 passed**. Together, the selected focused and dedicated-server checks recorded **517 passing checks**; no selected Redis check remains unexercised.
- Native prompt-policy checks: 2 passed after the final wording clarification.
- Compilation, whitespace checks, document links and hashes of protected classifier/guard/migration files verified. Function-body comparison also verified unchanged NLU and specialist logic; Engine changed only native graph prompt construction.

### Existing broad-suite failures

The bounded broad run was captured before changes and repeated afterward with --maxfail=12. Both runs produced the same 12 failure IDs, 44 passes and one skip; it is **not** a green full-suite result. The failures are older test_agent/test_agent_dining fixtures that do not supply the current structured-analysis contract (and include old serialized-context expectations). The live recovery guard was not weakened to make those fixtures pass. Additional failures beyond the configured stop were not assessed.

Failed baseline tests:

- `tests.test_agent::test_approval_survives_service_restart`
- `tests.test_agent::test_backlog_summary_keeps_current_message_verbatim`
- `tests.test_agent::test_real_deepagents_context_and_session_digest`
- `tests.test_agent::test_rejection_never_executes_browser_task`
- `tests.test_agent::test_search_uses_responses_and_keeps_sources`
- `tests.test_agent::test_spending_tool_uses_gateway_live_totals_and_not_chat_recall[False]`
- `tests.test_agent::test_spending_tool_uses_gateway_live_totals_and_not_chat_recall[True]`
- `tests.test_agent_dining::test_agent_calls_company_first_and_starts_no_workflow_for_available_venue`
- `tests.test_agent_dining::test_agent_lookup_precedes_unavailable_only_workflow_and_retry_reuses_request`
- `tests.test_agent_dining::test_failed_company_lookup_does_not_create_a_temporal_watch`
- `tests.test_agent_dining::test_missing_user_details_do_not_query_company_or_start_workflow`
- `tests.test_agent_dining::test_ordinary_agent_reply_does_not_call_company_or_temporal`

Focused-batch test rerun separately on dedicated Redis:

- `tests.test_versioned_memory::test_real_redis_graph_interrupt_survives_saver_restart`: Set a dedicated local Redis test URL

The first expanded run found the outdated legacy retention fixture. `initial-expanded-run.xml` retains that failure; its fixture and native context assertions were corrected, then the final complete focused batch passed.

Artifacts: `regressions.xml`, `redis-migration.xml`, `baseline.xml`, `broad-suite.xml`, `baseline-comparison.json`, `summary.json`, `cleanup-scope.json`, `regression-files.json`, `redis-legacy-restart.xml`, `health.json`.

Aster was restarted after the passing checks. Health confirms the application is ready, GLiNER and Laya are loaded, and the shared memory-cache backend is Redis. No commit or push was performed.
