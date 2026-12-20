# Location normalization and grounded responses

> show me some restaurants in phoenix az

One sequential run per mode in a fresh user01 chat, same C1/V46 Redis memory cache hit and local demonstration catalog. Answer latency is run creation to saved assistant answer, excluding browser/network rendering and background session-summary, evaluation and dreaming work. LLM counts are logical foreground calls, excluding embeddings and transport retries.

| Mode / prompt | Answer | Whole analysis | Classifier inference | MCP | Foreground LLM calls |
|---|---:|---:|---:|---:|---:|
| Auto GLiNER / #10265 | 0.684 s | 0.245 s | 0.148 s | 0.063 s | 0 |
| Auto Laya / #10267 | 0.723 s | 0.342 s | 0.342 s | 0.066 s | 0 |
| LLM only / #10269 | 0.974 s | 0.656 s | 0.656 s | 0.054 s | 1 |

All three ran through the native main DeepAgent graph and stayed on System 1. Each made exactly one `dining_search_venues` call with `location: "Phoenix"`. Neither Auto mode needed LLM fallback. LLM-only bypassed both local classifiers and used one action-classification call. No subagent, main reasoning, delegation-brief or final-generation LLM calls ran.

## Actual classifier savings

| Difference against LLM-only | GLiNER | Laya |
|---|---:|---:|
| Classifier inference | 0.508 s | 0.314 s |
| Whole analysis stage | 0.411 s | 0.314 s |
| Observed answer latency | 0.290 s | 0.251 s |
| Classification LLM calls avoided | 1 | 1 |

GLiNER used 0.148 seconds of local action inference versus 0.656 seconds for the LLM, saving 0.508 seconds at that operation. Laya used 0.342 seconds, saving 0.314 seconds. Including shared parser/orchestration time, analysis savings were 0.411 and 0.314 seconds. The first GLiNER request incurred about 0.096 seconds of shared parser initialization; subsequent parser calls were below 0.001 seconds.

Observed whole-answer savings were 0.290 seconds for GLiNER and 0.251 seconds for Laya. These differ from the classifier-stage savings because other execution overhead varied. This is one observed run per mode, not a statistical performance guarantee. Shared location normalization, direct native tool execution, memory reuse and response rendering are not classifier-attributed savings.

## Parameters, memory and response provenance

The shared parser retained `city="phoenix az"` with exact source offsets. The execution parameter resolver produced `location="Phoenix"`; it did not classify AZ as a country or discard a conflicting qualifier. GLiNER/Laya verified the proposed dining-search capability. Dining/recommend/low complexity/user-context memory/no specialist are registry-derived fields, not seven separate model calls.

Every mode hit Dining memory C1 at V46. Saved preferences were available for ranking; party size two came from an existing reservation preference. This prompt requested no count, cuisine or hard dietary filter, so the catalog returned its normal five-record discovery list ranked using preferences.

The final links, record names and displayed prices were checked against the current tool result. All five records and links matched; no earlier memory-only restaurant was added. All modes returned the same records:

- Cedar Keralan Kitchen 102 — Phoenix; Keralan; 85 USD.
- Glai Baan — Phoenix; South Indian; 37 USD.
- The Gladly — Phoenix; Keralan; 85 USD.
- INDIBAR — Phoenix; Indian; 25 USD.
- Juniper South Indian Table 66 — Phoenix; South Indian; 85 USD.

These are generated local demonstration records, not verified real-world restaurant descriptions.

## Fixes and limits

- One catalog-aware resolver is used for source spans, canonical input parameters and MCP catalog lookups. It handles case, accents, punctuation, established city aliases, city/country qualifiers, all catalog US state names/codes and registered Canadian/Australian regions.
- Unknown or contradictory qualifiers are not stripped. Phoenix TX stays unresolved; Portland ME and Portland OR are distinct. Bare ambiguous city/metro-airport forms retain ambiguity rather than selecting an arbitrary match.
- Failed or empty local lookups cannot be supplemented with restaurant/hotel lists from model drafts or historical memory. The final response uses canonical tool outcomes and skips the selection LLM when no usable records exist. Failed research sections cannot publish leftover candidates.
- Supplemental catalog links must belong to records actually returned by the tool. Valid partial results remain renderable.

Regression suites passed, covering all 354 catalog city/country forms, every catalog US city with both state forms, native DeepAgent execution across three users and all three modes, provider normalization, ambiguous/conflicting locations, failed lookups with stale restaurant drafts, failed sections with leftover candidates and partial-success grounding. The live runs above used the actual local GLiNER and Laya models and the LLM provider. Changes were activated; no commit/push was performed.

Before this fix, prompt #10263 took 14.806 seconds, escalated to System 2, made seven foreground LLM calls and two failed Dining delegations. Those failures are resolved for the repeated prompt. The large before/after improvement comes primarily from fixing location parsing/routing and avoiding the unnecessary reasoning/retry path, not solely from classifier speed.
