# Response finalization transport regression — 2026-12-07

The two latest user01 runs generated and saved their answers, then failed while recording memory provenance. `Service.execute` collected dependency note IDs in a Python set and passed that set to the remote memory facade. HTTPX's JSON encoder raised `TypeError: Object of type set is not JSON serializable`. The generic exception handler then saved a second assistant message reporting failure and marked the run failed.

This was introduced by the local-to-HTTP memory migration. The optional LLM evidence selector was not the cause. Existing embedded-engine tests accepted native Python sets; the previous remote tests covered retrieval/inspection but did not run a complete main-agent reply through HTTP response finalization.

## Fix

- The main service sends response note IDs as a sorted list.
- Both synchronous and asynchronous memory clients normalize allowed Python/Pydantic values using FastAPI's JSON encoder before HTTPX serialization, preserving compatibility with iterable references.
- The new `tests/test_memory_response_transport.py` runs complete DeepAgent/Service replies through the authenticated memory HTTP contract, verifies exactly one saved assistant answer and a completed run, and checks both note and fact provenance. It covers empty and populated memory, plus synchronous/asynchronous iterable serialization.

Before the fix, both complete-reply regression cases reproduced the same failed/TypeError state. After the fix, all four new tests and the focused agent/memory suite passed (88 tests).

## Live repair

SQLite was backed up and main Aster restarted. The memory service and evidence selector remained enabled. The real HTTPS API successfully restored 34 missing note-reference links on each of the two previously saved answers, with their available fact dependencies. Answer text and historical run/error messages were retained; no travel or browser actions were retried. Account credentials were unchanged. The private aggregate repair report is `.runtime/response-transport-fix.json`.

Final regression run after deployment: **1,015 passed, 47 skipped** (168 seconds). `git diff --check` passed.
