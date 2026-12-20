# Live user01 System 1 → DeepAgent verification

Journal, handoff, checkpoint retention and L0 uniqueness passed; avoiding repeat discovery failed.

Mode: Auto GLiNER. Conversation: `ec1787def8b181ecb7509b157d2a3d53`. Two prompts were executed once each; no production code was changed during this verification.

| Step | Prompt | Recorded outcome | Server prompt → answer |
|---|---:|---|---:|
| Hotel lookup | #10237 | System 1; one travel_search_rooms; five hotel records; no DeepAgent/subagent | 0.860s |
| Complex comparison | #10239 | Main DeepAgent; one Travel delegation; one fresh travel_search_hotels | 28.478s |

## Prompts

1. show me hotels in new york 5 star for 2 people and 1 room, check in dec 21st and checkout dec 30th
2. Compare the first three hotels you just listed for a romantic stay with easy dining access. Rank them on the evidence already returned, explain the trade-offs in location, amenities and total stay cost, and recommend one. Keep the same dates, two guests and one room. Use my saved travel preferences if available. Reuse the existing hotel records; do not search again or recheck availability. Clearly state anything the saved records cannot establish.

## System 1 journal

- Prompt #10237: handled_by_system1, original prompt/response IDs 10237/10238, tool call `system1-10237-1`, full five-record tool result and source URLs retained.
- Resolved parameters: `{"check_in": "2026-12-21", "check_out": "2026-12-30", "destination": "new york", "guests": 2, "rooms": 1, "stars": 5}`.
- Cached Travel context C5 at V46 was a hit. Its L3 profile was available (1,028 characters); zero L1 notes and zero L2 edges were supplied. System 1 sent no saved-preference parameter to the room-search tool. Memory availability is distinct from confirmed use.
- Prompt #10239: requires_deepagent; System 1 did not execute an additional tool for this prompt.

## DeepAgent handoff and checkpoint

- Both journal entries (#10237 and #10239) were submitted to the graph and found in the actual outgoing main-model request.
- The handoff included completed call `system1-10237-1`, its resolved inputs, all five original room records, timestamps and response reference.
- Redis checkpoint thread: `79ff229a8667e517ed3c11372aca7f67:ec1787def8b181ecb7509b157d2a3d53:63740ebf475915e9257ea77fbbee057c`.
- Read-only checkpoint verification found both journal IDs in the retained parent-chain message writes: 9 checkpoints, 6 message writes. LangGraph stores messages as delta-channel writes; absence from one raw latest channel_values object is not absence from the retained thread.

## Reuse result — failed

- The reuse audit correctly shows zero completed-result reuse events.
- The main harness did receive the old results, but its research router assigned the hotel comparison to Travel.
- Main’s Travel brief explicitly said to use already-returned records and not search again. Travel’s local discovery path nevertheless called `travel_search_hotels` with the same stay criteria and limit=3.
- This was a fresh discovery call, not an availability recheck. It returned the same first three catalog hotel IDs, but that is not proof of reuse.
- The main MCP reuse guard did not intercept it: the lookup happened inside the separately running Travel subagent and used travel_search_hotels rather than the earlier travel_search_rooms.
- The final response also omitted the requested ranking/recommendation, retaining a hotel list and evidence limitations. The response composer used selected_excerpts. This is an additional observed output gap; it was not silently repaired or rerun.

## L0 uniqueness — passed

| Message | Role | L0 episode | Ingest sequence | Count |
|---:|---|---:|---:|---:|
| 10237 | user | 11157 | 2817 | 1 |
| 10238 | assistant | 11158 | 2818 | 1 |
| 10239 | user | 11159 | 2819 | 1 |
| 10240 | assistant | 11162 | 2822 | 1 |

The two original L0 episode IDs (11157 and 11158) did not change after handoff. There are exactly four unique L0 message records for these two prompts and two answers. Separate operational events may have their own L0 episodes; those are not duplicate prompt writes. This verifies persisted uniqueness, not a wire-level count of idempotent ingestion attempts.

## Where to inspect

Memory → Conversations → latest hotel conversation → System 1 journal & handoff on T1 (#10237) and T2 (#10239). T2 → Inspect subagent calls → Travel → recorded execution steps shows the fresh discovery call.

Raw redacted before/after inspection, original tool results, specialist trace and read-only checkpoint proof are saved beside this report. Timings end when the assistant response was persisted and exclude browser delivery and post-answer summaries/evaluations.
