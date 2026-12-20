# GLiNER semantic schema and 80% threshold — December 20, 2026

Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

## Changes

GLiNER uses native semantic label descriptions, task prompts and few-shot examples for every configured subject. Workflow labels map to the existing low/medium/high vocabulary. Native guest/passenger field names map to canonical entity types, preserving source text, offsets and model scores. This is zero-shot schema adaptation, not a weight update or fine-tune. No new user-text regex/keyword parser, default filler or separate executor was added. The shared schema applies to every user and configured topic and to optional specialist GLiNER span extraction. Native API reference: [Fastino classification tutorial](https://github.com/fastino-ai/GLiNER2/blob/main/tutorial/1-classification.md).

Topics/intents/complexity classify only the current request; relational dialogue receives relevant history. GLiNER’s default acceptance gate is 0.80 in field selection, main System 1 eligibility and memory-context reuse. Laya and LLM-only remain at 0.85. The main, memory and specialist services were reloaded with the updated policy, retaining persisted memory/checkpoints. Conflicting scalar count outputs and overlapping incompatible roles remain uncertain even above the gate. Checks inspect model-produced types/spans rather than parsing user words. Scores remain uncalibrated; 80% is an acceptance setting, not a claim of 80% accuracy.

## Fresh three-mode hotel comparison

| Mode | Prompt | Response time | Foreground LLM calls | Difference from valid LLM-only |
|---|---:|---:|---:|---|
| Auto GLiNER | #10433 | 3.948s | 1 | 2.355s faster |
| Auto Laya | #10435 | 6.454s | 1 | 0.151s slower |
| LLM only | #10439 | 6.304s | 3 | Baseline |

Latency is backend run creation to saved answer, including foreground analysis, memory, tool and checkpoint work, excluding browser rendering and later background summary/judge work. Counts include standalone analysis/NER, memory-context resolver and main-model calls. Each mode used a fresh chat. All valid runs preserved the same eight filters and returned the same three local demonstration records/prices.

## What GLiNER improved on this request

| Item | Before #10427 | After #10433 |
|---|---|---|
| Response | 4.795s | 3.948s |
| Complete analysis stage | 3.926s | 2.961s |
| Fields sent to LLM | topics, intents, complexity, dialogue_act, action, entities | action, entities |
| Locally retained entities | 5 | 6 |
| Foreground LLM calls | 1 | 1 |

- topics: ['Travel'] resolved locally at 95.82%.
- intents: ['recommend'] resolved locally at 97.30%.
- complexity: low resolved locally at 99.89%.
- dialogue_act: standalone_request resolved locally at 96.60%.

Local entities are New York, check-in date, checkout date, two people, one room and swimming pool. The LLM supplied result count 3 and five-star quality, and resolved the exact travel_search_rooms action. Its call took 1.710s. No main-model generation or memory-resolver LLM was needed for Auto GLiNER.

The successful GLiNER run was 0.847s faster than the previous GLiNER run (17.7%). Local inference grew from 0.973s to 1.242s, while LLM repair fell from 2.945s to 1.710s. These are single samples; the entire latency difference cannot be attributed solely to the schema/threshold change.

## Phase timings and attribution

| Mode | Complete analysis | Main-model roundtrips | Hotel tool | Analysis/NER + memory resolver + main calls |
|---|---:|---:|---:|---|
| Auto GLiNER | 2.961s | 0.000s | 0.041s | 1 + 0 + 0 |
| Auto Laya | 5.764s | 0.000s | 0.045s | 1 + 0 + 0 |
| LLM only | 3.641s | 1.894s | 0.043s | 1 + 0 + 2 |

Both Auto modes skipped two main System 2 calls; their measured roundtrip total in the valid LLM-only run was 1.894s. That is a System 1 execution saving, not two eliminated classification calls. Every mode still made one analysis/NER call. GLiNER’s analysis stage was 0.680s faster than LLM-only in this set; Laya’s analysis was 2.123s slower, offset by avoiding the main calls. Net Laya was 0.151s slower overall. These phase differences include provider/output variability and do not isolate pure classifier causal time savings.

## Failed LLM-only attempt retained

The first LLM-only attempt, #10437, took 16.815s and recorded three foreground calls, but its structured analysis failed. Main then reproduced remembered hotel records without a fresh hotel-tool result. This fails functional verification and is excluded from the successful timing table. It is retained in llm-only-failed-attempt.json. One fresh retry, #10439, succeeded with accepted analysis and an actual travel_search_rooms result. Across the failed attempt and valid retry, LLM-only consumed six recorded foreground calls. This fallback weakness was observed, not fixed or attributed to the GLiNER changes.

## Verification and limits

222 focused checks passed, covering mode isolation, source validation, 80% acceptance, below-threshold repair, count conflicts, native checkpoints/tool execution, context continuation and specialist mode propagation. Eight local before/after schema smoke cases (hotel, dining, flights, shopping, spending, benefits, custom topic and reasoning) are saved. They show remaining weak predictions, notably shopping and some count roles; fallback remains active. They are a small development smoke set, not a representative accuracy/calibration evaluation.

Native Redis checkpoints for all three successful runs contain one HumanMessage, one original ToolMessage, compact turn metadata and no legacy record channel. All three successful live runs passed the saved checks: accepted analysis, one fresh local search, all filters, eight final entities, identical three record IDs/prices, correct per-mode threshold, Redis memory, one raw L0 write and no unnecessary specialist. No manual DeepEval/AgentEvals run, commit or push. Auto GLiNER remains the default.

Artifacts: [runs.json](runs.json), [validation.json](validation.json), [local schema smoke checks](local-schema-smoke-check.json), [failed LLM-only attempt](llm-only-failed-attempt.json), [native checkpoint proof](checkpoint-proof.json), [dashboard proof](gliner-dashboard.png).
