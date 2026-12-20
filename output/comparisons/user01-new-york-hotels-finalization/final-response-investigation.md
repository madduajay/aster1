# Final-response latency investigation

The original 13.196-second GLiNER post-Travel phase comprised approximately 2.399 seconds preparing the plan arguments, 0.083 seconds saving the validated plan, 2.149 seconds final generation/harness work, and 8.565 seconds post-graph prose selection and composition. The corresponding LLM-only phase was 4.744 seconds, including roughly 1.141 seconds post-graph selection/composition. Saved trace events and Redis checkpoint timestamps establish these boundaries; this was extra LLM work and variable provider latency, not local GLiNER inference.

The implementation now finishes fully validated simple lookups directly after plan persistence and renders the existing authoritative tables/sections. This removes the final narrative LLM and excerpt-selection LLM calls. Requests with missing inputs, source/validation failures, comparisons, explanations, independent topics, itineraries, actions or uncertain coverage retain the full response path. Current-prompt and response-reset scopes prevent an old completion proof from suppressing new work.

## Latest three live executions

Exact prompt: `show me hotels in new york 5 star for 2 people with swimming pool, check in dec 21st and checkout dec 30th`. Each ran in a fresh user01 chat with warm local models. No production code changed between these three selected runs.

| Mode | Prompt | Total answer-ready | After Travel | Composition selection | Direct finish used | Verified hotels |
|---|---:|---:|---:|---:|---|---:|
| Auto Laya | 10178 | 54.422s | 4.910s | 1.207s | False | 0 |
| Auto GLiNER | 10180 | 51.296s | 4.603s | 1.456s | False | 0 |
| LLM only | 10182 | 62.042s | 6.586s | 1.619s | False | 0 |

All three latest executions returned source-verification gaps and zero accepted hotels. Accordingly none satisfied the successful-lookup completion gate: they correctly retained narrative/evidence-gap handling. The observed lower post-Travel durations versus the old GLiNER sample cannot be credited to the new direct-rendering path. This batch does not establish a successful-lookup latency improvement or comparative classifier benefit. Research and live memory vary between executions.

## Successful-path verification

An initial live Laya check, prompt #10174, did complete with a source-verified hotel and used direct rendering: 3.185 seconds after Travel, one plan save, zero plan revisions, no final narrative model call, and composition with llm_used=false taking 0.001124 seconds. This check predates the additional conservative request-coverage and response-phase guards; the core direct-rendering behavior is the same. Its full capture is preserved as laya-first-coverage-check.json. It is supplementary evidence, not substituted for the three latest executions.

The focused suite passed 125 cases with one stale assertion counting prompt-analysis calls as research-router calls. That assertion was corrected to count only tagged research-router decisions; all 6 steering cases then passed. The 15 targeted completion cases also passed, including multiple users, missing/failed domain protection, requested explanation preservation, direct model-call avoidance and prompt/reset proof isolation. Existing source, inventory, memory and plan checks remain active. No manual evaluation batch was run.

Availability/price data remains the application’s local Company inventory; it is not a live booking-provider confirmation.

Artifacts:
- [baseline-post-travel.json](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/baseline-post-travel.json)
- [timing-breakdown.json](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/timing-breakdown.json)
- [verification.json](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/verification.json)
- [comparison.md](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/comparison.md)
- [laya.json](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/laya.json)
- [auto.json](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/auto.json)
- [llm.json](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/llm.json)
- [laya-first-coverage-check.json](/Users/ajaybabum/Documents/Codex/aster1/output/comparisons/user01-new-york-hotels-finalization/laya-first-coverage-check.json)
