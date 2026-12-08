# Aster Evaluation Studio

Open `https://aster.localhost:55468/evals`, or `/evals` on the configured ngrok domain. Owner access uses the same local key as Memory Explorer; it does not expose a cross-user dashboard to normal chat users.

## What happens for a prompt

1. Aster retrieves/builds memory context and runs the existing harness normally.
2. Best-effort capture hands the actual context and tool events to a bounded local queue. A capture thread writes separate eval evidence; no judge or evaluation database write is awaited by the harness.
3. Aster delivers and stores its answer. Sign-in/approval pauses remain pending, rather than becoming completed-task claims.
4. The independent observer notices the completed exchange, reads its stored evidence and queues local technical checks and optional DeepEval LLM judgments. The observer has read-only access to Aster's primary SQLite database.
5. Technical checks assess the recorded response/run status, context budget and available tool outcomes. LLM checks assess answer relevance and captured-memory relevance. Missing evidence is SKIP, evaluator failure is ERROR, and a poor score does not rewrite the response.
6. Evaluation Studio displays the original input, actual response, captured Context Builder object, available executed tools/subagent/browser records, and each evaluator's status, score and explanation.

## Dreaming

Light/deep dreaming remain scheduled separately. New completed/failed D1/D2 jobs receive separate observation reports with their actual job ID, input batch record IDs, stored proposals/statuses and captured before/after memory counts/profile snapshots. Jobs are not attributed to an individual prompt without supporting source references. This displays what was recorded; it is not a full semantic audit of every memory change.

## Async guarantees and limits

Judging has its own process/event loop and never replays a user's actions. An unavailable or slow provider creates queued/error evaluations, not a slower main-harness response. A bounded evidence handoff has small local CPU/queue overhead; it does not claim zero shared-machine resource consumption. If capture fails or overflows, incomplete evidence is not presented as complete.

LLM judging sends redacted prompt/response/context data to OpenAI and incurs additional inference cost. Production activation requires explicit authorization for that data/destination. Scores are experimental, not calibrated Product acceptance. The independent test runner and old protected evals remain available unchanged.

## Verification

- 86 existing engineering run records were discoverable in the deployed dashboard at verification time, including prior failures and skips.
- Desktop and mobile views were exercised in isolated Chrome: owner unlock, run selection, input/evaluator tabs, no JavaScript errors and no horizontal mobile overflow.
- Dashboard owner-boundary/capture tests: 10 passed (including existing Memory Explorer regressions).
- Evaluation/framework checks: 78 passed, including slow-judge source-writability, actual context/tool capture and stored dreaming-job observation tests.
- Existing Aster suite with added dashboard tests: 1,182 passed, 47 skipped.
- Production observation and every-prompt OpenAI judging were enabled after explicit user approval of the redacted payload, destination and ongoing costs. The separate process heartbeat was verified. An isolated synthetic component test also exercised actual OpenAI answer/context judgments successfully (about 7.5 seconds after the response was already stored); its report is labeled as a component fixture, not a harness result. The offline watcher is enabled and its first scripted-only baseline passed.

## Offline regression after code changes

A separate `aster_eval.watch` process monitors the harness, memory/service modules, UI, evaluation code, engineering datasets/fixtures and tests. It waits ten seconds for edits to settle, runs one isolated scripted-model suite at a time, and publishes reports under `.runtime/eval-offline/`. It ignores generated reports/runtime files, so evaluation output cannot trigger an evaluation loop. A new baseline is produced on first activation; subsequent comparable runs are checked against the preceding report. Changed dataset/fixture/evaluator configuration is explicitly marked as not comparable.

Offline results appear as a separate **Offline regression** source in the same owner dashboard, with actual source/fixture/scenario hashes, input data, responses and check results. No paid models or live tools are called by these offline runs. This is local development watching, not a replacement for CI gating or the separate real-model/staging suites.

## Complete retrieval / Context Builder trace

The **Retrieval trace** tab records the eligible L1 pool, eligible L2 graph pool, L3 profile candidate, query, per-arm ranks and raw scores (SQLite BM25 or term overlap, semantic cosine, graph evidence ranks), reciprocal-rank contributions and final fused ordering. Query-free recency and tie-breaking are explicit. Graph signals are not labeled as invented similarity scores.

The next stages show the actual LLM selection payload/reference mapping/structured result (or its disabled/not-needed/fallback status), the selected IDs, notes excluded before the builder, exact Context Builder arguments, each token-budget/deduplication/support decision, and the final context object. The trace does not capture hidden model reasoning or invent a semantic reason for an ID the LLM did not select.

Diagnostics are collected alongside the existing algorithm, redacted and persisted through the existing asynchronous evidence queue in chunks. No embedding vectors are logged. The memory response body and its token budget remain unchanged; private HTTP headers correlate a trace reference. Cached contexts retain a reference to their original build trace. A cache hit does not rerun retrieval/ranking/selection merely to produce a new-looking trace.

The observer attaches the complete trace to report input data, separately from the model-supplied context. The existing context judge still receives the final context, not the entire candidate pool. Offline engineering runs now also capture their real retrieval traces. Older runs remain explicitly unavailable rather than reconstructed from current memory. Captures are bounded; missing parts, expiry and scope mismatch are surfaced explicitly. Traces use the existing separate eval evidence database; no new main-memory tables were introduced.

Trace verification: the full Aster suite passed 1,187 tests with 47 skips; ten focused trace tests passed, covering RRF contributions, actual cosine values, graph signals/traversal, LLM reordering/fallback/candidate-limit exclusions, token-budget exclusions, private HTTP trace references and cache reuse after restart. The evaluator suite passed 78 checks. Browser verification found no JavaScript errors or mobile overflow in the ranking view. A live empty-query retrieval verified three candidate/ranking rows, unchanged 421-token model context and reuse of the original trace on a cache hit, without any embedding or LLM call.

Only scores actually returned by an arm are recorded. A missing semantic score is not treated as zero or invented; the semantic arm retains the existing bounded KNN behavior. Candidate capture covers the normal eligible retrieval pool, not every historical record in the user's database.

## User filtering

The owner dashboard includes an evaluation-user selector with usernames, user IDs and run counts. Aster accounts and synthetic test users are grouped separately; unspecified legacy users have their own option. The selected user is filtered server-side before pagination and summary counts, and can be combined with source, status and text search. Changing filters clears the previous run detail to avoid displaying a different user's run under the new selection. The user list and filtering API retain owner-only authorization.
