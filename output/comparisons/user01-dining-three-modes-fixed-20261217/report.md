# User01 dining parser/routing verification

> Show me 3 vegetarian-friendly Indian restaurants in Phoenix for dinner.

One sequential run per mode in a fresh user01 conversation. Same V46/C1 long-term memory cache hit and identical local demonstration catalog records. Answer latency is run creation to saved response; browser network/render time is excluded. Foreground logical LLM invocation counts exclude embeddings, background session summaries, evaluations, dreaming and SDK transport retries.

| Mode / prompt | Answer | Whole analysis | Action inference | MCP | Foreground LLM calls |
|---|---:|---:|---:|---:|---:|
| Auto GLiNER / #10257 | 0.824 s | 0.168 s | 0.072 s | 0.046 s | 0 |
| Auto Laya / #10259 | 0.711 s | 0.349 s | 0.348 s | 0.054 s | 0 |
| LLM only / #10261 | 1.166 s | 0.830 s | 0.829 s | 0.052 s | 1 |

All three stayed on System 1 inside the native DeepAgent graph. Each performed one native tool call to `dining_search_venues`, no specialist delegation and no reasoning or final-response LLM invocation. LLM-only bypassed both local classifiers and used one action-classification LLM invocation. Neither Auto mode required fallback.

## Actual classifier contribution

| Comparison against LLM-only | GLiNER | Laya |
|---|---:|---:|
| Action inference time avoided | 0.757 s | 0.481 s |
| Whole analysis time avoided | 0.662 s | 0.481 s |
| Observed answer latency difference | 0.342 s | 0.454 s |
| Classification LLM calls avoided | 1 | 1 |

GLiNER replaced the 0.829-second LLM action classification with 0.072-second local inference; Laya used 0.348 seconds. Whole analysis also includes source parsing and orchestration. The first GLiNER run paid 0.094 seconds of parser/catalog initialization, compared with about 0.001 seconds for later runs. This is not GLiNER model cost. Whole-analysis savings were 0.662 and 0.481 seconds respectively.

The observed answer differences (0.342 seconds for GLiNER and 0.454 seconds for Laya) are smaller/different because non-classifier overhead varied. One sequential observation per mode does not establish a repeatable latency guarantee. No local classifier receives credit for the shared deterministic parser, direct execution, context adapter, MCP result rendering, or eliminated specialist/generation steps.

## Extraction, constraints and routing

Every mode preserved the exact source spans: quantity `3`, dietary requirement `vegetarian-friendly`, cuisine `Indian`, city `Phoenix`, meal `dinner`. These five entities were source-grounded by the shared parser, not extracted anew by GLiNER/Laya or the LLM. Local classifiers verified the capability action; Dining/recommend/low complexity/user-context memory/no specialist/standalone-request followed registry policy.

The actual MCP parameters included `limit: 3`, `dietary_requirements: ["vegetarian"]`, `cuisine: "Indian"`, `location: "Phoenix"` and `meal: "dinner"`. Saved user preferences remained available for ranking; explicit filters were hard constraints. A party size of two came from the saved reservation preference, not a new default. All modes used Dining C1 at V46 and returned the same three cited demonstration records, each tagged vegetarian:

- Glai Baan — South Indian; vegan, vegetarian
- INDIBAR — Indian; vegetarian
- Juniper South Indian Table 66 — South Indian; vegetarian

GLiNER action score: 0.9999823570251465; Laya: 0.9604. Scores are model/option scores, not calibrated probabilities of correctness. No uncertain fields were sent to the LLM in Auto. LLM-only requested only `action` by design.

## LLM call accounting

| Operation | GLiNER | Laya | LLM only |
|---|---:|---:|---:|
| action classification | 0 | 0 | 1 |
| context resolution | 0 | 0 | 0 |
| research routing | 0 | 0 | 0 |
| main reasoning | 0 | 0 | 0 |
| delegation brief | 0 | 0 | 0 |
| specialist reasoning | 0 | 0 | 0 |
| final response generation | 0 | 0 | 0 |

Before the fix, these same requests escalated and used 5 / 5 / 7 foreground LLM calls with 11.041 / 13.820 / 19.239 seconds to answer, while returning ten venues without a hard dietary filter. The parser/routing fixes benefit every mode, including LLM-only. Those large before/after gains cannot be attributed solely to GLiNER or Laya.

## Implementation and validation

Shared count parsing now accepts supported modifiers and written counts without confusing star ratings, room counts or occupancy. Known hyphenated dietary variants retain full source spans and normalize to tool filters. Counts and discovery filters survive specialist delegation if uncertain action classification requires escalation. Unknown modifiers, contradictory quantities, unsupported constraints and complex requests retain fallback; confidence thresholds are unchanged.

201 focused regression tests passed, including real native DeepAgent integration with fixture classifiers across three user accounts and all three modes, plus specialist/provider count and dietary preservation. Live runs above used the actual local GLiNER and Laya models and the LLM-only classification provider. All three live runs completed and were visually verified in the user01 UI. No commit/push was performed.
