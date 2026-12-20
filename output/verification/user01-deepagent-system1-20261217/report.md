# Main DeepAgent System 1 verification

System 1 runs inside the open-source DeepAgent graph for all users and analysis modes. GLiNER/Laya classification and uncertain-field LLM fallback remain. Known reads are scheduled as native AI tool calls and executed by the graph tool node; deterministic formatting skips generative inference.

The former external executor and journal writer were removed. New installations do not create `system1_turns`. Existing rows are historical inspection only. Runtime evidence comes from `aster_records` and native messages in the shared conversation checkpoint. Ordinary execution audit events, shared chat messages and L0 ingestion remain.

## Live user01 run

| Prompt | Time to saved answer | Main reasoning calls | Catalog lookups |
|---|---:|---:|---:|
| #10247: NYC five-star hotels, two guests, one room, Dec 21–30 | 0.785 s | 0 | 1 |
| #10249: rank first three, explain tradeoffs, recommend using saved records | 16.370 s | 1 | 0 |

The complex prompt also used one uncertain-field classification fallback for topics, dialogue act and entities. This is separate from the one main reasoning call. The hotel prompt used GLiNER with no classification LLM. No specialist was invoked.

Both turns share Redis thread `79ff229a8667e517ed3c11372aca7f67:b92bfc0a8b98f1a8fe1edcedf0832244`. The retained checkpoint chain contains the original typed tool call and its five returned records. The comparison reused that original result and preserved its prices, ranking, tradeoffs and recommendation without a second lookup. See `checkpoint.json`, `summary.json` and the original captured executions.

The old journal count remained five before and after both prompts. Four shared chat messages produced four distinct L0 source IDs, each exactly once.

## Validation

Focused integration suites covered all three modes, multiple users, persistent checkpoint reopening, native tool execution, source visibility and ownership, explicit refreshes, historical result reuse, specialist reuse, approvals, in-flight follow-ups, date clarification and L0 uniqueness. The same source-backed memory and citation paths remain. These live inventory records are local demonstrations; dining proximity and real supplier availability are not established by them. No timing claim isolates a GLiNER speedup from this single live pair.
