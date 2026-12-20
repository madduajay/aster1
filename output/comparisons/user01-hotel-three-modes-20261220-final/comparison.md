# user01 hotel prompt: three-mode rerun, December 20, 2026

Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

One fresh chat per mode, run sequentially with the existing warm service. No harness/classifier code, settings, models or thresholds changed. GLiNER was left unchanged. No manually triggered test suites or DeepEval/AgentEvals runs. Local catalog inventory and prices are demonstration data.

## Results

| Mode | Prompt | Response time | Foreground LLM calls | Faster than LLM-only |
|---|---:|---:|---:|---:|
| Auto GLiNER | #10427 | 4.795s | 1 | 4.503s (48.4%) |
| Auto Laya | #10429 | 6.043s | 1 | 3.255s (35.0%) |
| LLM only | #10431 | 9.299s | 3 | Baseline |

Response time is backend run creation to saved assistant answer, including foreground analysis, memory, tool and checkpoint work. Browser/network rendering and later background summaries/judging are excluded. Submit-to-answer times are also retained in runs.json.

## Calls by purpose

| Mode | Classification / NER / repair | Memory resolver | Main harness model | Total |
|---|---:|---:|---:|---:|
| Auto GLiNER | 1 | 0 | 0 | 1 |
| Auto Laya | 1 | 0 | 0 | 1 |
| LLM only | 1 | 0 | 2 | 3 |

Both Auto modes used native DeepAgent System 1: the selected tool executed in the native tool node and the result rendered without main-model generation. LLM-only explicitly selects System 2, which used one model call to select the required hotel tool and another after its result. Thus two avoided calls are a System 1 execution-path saving, not two eliminated classification calls. Every mode still used one classification/NER LLM invocation.

## Where the measured time difference occurred

| Stage | Auto GLiNER | Auto Laya | LLM only |
|---|---:|---:|---:|
| Local inference | 0.973s | 1.120s | 0.000s |
| LLM interpretation/NER roundtrip | 2.945s | 4.103s | 6.042s |
| Complete analysis stage (local + LLM + validation) | 3.926s | 5.233s | 6.051s |
| Main model roundtrips | 0.000s | 0.000s | 2.443s |
| Hotel tool | 0.037s | 0.041s | 0.044s |

The complete analysis row contains the local and LLM rows; do not add it again. Model timings include provider/network roundtrip, not just GPU computation. Remaining overhead is memory/checkpoint/orchestration and small scheduling/merge spans.

- **Auto GLiNER:** analysis phase was 2.125s faster than LLM-only; skipping the two main calls avoided 2.443s of measured roundtrips. Other overhead changed the net by -0.065s. Observed total improvement: **4.503s**.
- **Auto Laya:** analysis phase was 0.818s faster than LLM-only; skipping the two main calls avoided 2.443s of measured roundtrips. Other overhead changed the net by -0.006s. Observed total improvement: **3.255s**.

These are measured phase differences from single samples, not isolated causal classifier timings. Input/output length and provider latency differ. Laya also uses its compact NER repair payload, whereas GLiNER and LLM-only retain their existing grouped output schemas; that difference cannot be attributed solely to Laya classification. No classification LLM call was eliminated in either Auto run.

## What each local model actually handled

- GLiNER retained the Travel topic and recommend intent, and supplied five validated entity spans locally: New York, check-in date, checkout date, room count and swimming pool. The LLM resolved uncertain fields and supplied result count, traveler count and star rating. Confident local fields/spans remained locked.
- Laya retained the Travel topic. Its LLM call supplied all eight entity spans and resolved uncertain intent, complexity, dialogue, action and topic coverage. Laya did no NER.
- LLM-only used the LLM for the classifications and all eight entities, then ran the two main System 2 calls.

All three selected travel_search_rooms with destination New York, 5 stars, 2 guests, 1 room, limit 3, swimming_pool, check_in 2026-12-21 and check_out 2026-12-30. Each returned the same three catalog record IDs with stay totals 2835, 3033 and 3231 USD. All hit the same Redis C5 Travel memory payload version 56 (user head 57); no memory-resolver LLM was needed. Each prompt wrote one L0 record and invoked one local hotel tool, with no specialist needed.

## Verification

All live checks in validation.json passed. Before/after NLU/Laya code diff SHA256 is identical; see code-state.json. No code edits, restart, commit or push were performed for this comparison. Auto GLiNER remains the default selection.

Artifacts: [runs.json](runs.json), [validation.json](validation.json), [code-state.json](code-state.json), [final chat screenshot](comparison-chat.png).
