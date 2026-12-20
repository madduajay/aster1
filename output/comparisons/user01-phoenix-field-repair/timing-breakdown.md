# Full response-time breakdown

Runs: Auto #10084 and LLM only #10086. Derived from saved main traces, context resolver timing and Dining execution traces. No prompt was rerun.

| Stage | Auto | LLM only |
|---|---:|---:|
| Analysis | 1.79 s | 2.44 s |
| Memory/context setup (residual) | 0.20 s | 0.18 s |
| Context routing | 0.01 s | 1.44 s |
| Research routing and preferences | 0.09 s | 4.10 s |
| Main planning/tool selection | 1.72 s | 1.39 s |
| Task brief and dispatch | 3.59 s | 2.45 s |
| Dining subagent | 20.32 s | 22.53 s |
| Final answer generation/checks/formatting including return | 4.32 s | 4.11 s |
| **Final answer ready** | **32.04 s** | **38.64 s** |

Memory/context setup is a residual: trace_begin minus analysis time minus the measured context-resolver time. It includes cache lookup, uncovered-turn assembly, guards, initial service setup and transport overhead. There was no isolated Redis lookup timer. Both runs hit C1/V23. Research-routing and final-answer rows are intervals between saved trace boundaries, not isolated provider-call timers. The final-answer row includes the return from Dining, main-harness processing, citation validation, formatting and persistence; the trace cannot separate pure final text generation from those checks.

## Inside Dining (already included above)

| Substage | Auto | LLM only |
|---|---:|---:|
| Initial subagent planning | 1.39 s | 1.24 s |
| Web research including sourced answer | 11.80 s | 14.50 s |
| Candidate extraction | 5.01 s | 4.10 s |
| Subagent completion model | 2.07 s | 2.65 s |
| Other subagent overhead | 0.05 s | 0.04 s |

The nested web_search wrapper is not added again: it contains the web-research and candidate-extraction child steps. Web research includes search/provider time and production of the sourced recommendation prose; candidate extraction is a separate structured model call.

After the answer, summary/wrap-up added 2.18 s (Auto) and 2.02 s (LLM only). Full trace-end totals were 34.23 s and 40.66 s. These are excluded from the earlier answer-ready totals.

The main costs are Dining research/extraction and serial LLM planning/briefing/completion steps. The saved evidence does not support attributing this latency to long-term cache retrieval.
