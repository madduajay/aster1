# Laya fallback fix

Fix applied for all users and topics. No saved prompt or full assistant response was rerun for this repair. The before example is the previously captured live Laya prompt #10124; after values below are native local classifier checks, followed by the actual field-selection logic. Historical prompt audits remain unchanged.

## Causes and changes

- The original gate compared choice entropy (`confidence`) to the same cutoff as a selected-answer probability. It now gates on the chosen option probability, checks native `answer_confidence` consistency, and preserves both original scores for inspection. The threshold remains 0.85; no Aster calibration claim is made.
- Independent binary questions produced conflicting positive labels. Small contrastive choice groups with a None option replace them. The standard vocabulary uses 14 questions instead of 50, with at most seven options per question and additional bounded groups for custom topics.
- A pick-one group cannot establish complete coverage of a multi-task request. High-probability nominees remain locked while the existing strict LLM patch supplies uncertain additions and entities. Complex/reference-dependent cases retain review. The specialist question includes Dining, Travel, both and neither.
- Uncertain alternatives no longer count as accepted labels in the capacity guard. A partial topic result no longer erases an independently confident matching specialist. Unsupported additional routes and contradictions still require review.
- Existing exact-span/source checks, LLM-only bypass, Auto Laya GLiNER bypass and specialist complete-brief reuse remain covered by tests. Health/audit metadata records the new question schema and gate metric.

## Phoenix classifier check

Before, all seven classification groups were LLM-sourced. After, local retained values are Dining 0.9983, recommend 0.8852 and Dining subagent 0.9293. These are uncalibrated selected-option probabilities, not accuracy percentages. Complexity, memory fields, dialogue, multi-label coverage and entity spans still require LLM interpretation. This is intentional partial fallback.

| Local stage | Observed time |
|---|---:|
| Revised Phoenix classifier, including its first inference | 0.910 s |

This is not an end-to-end timing comparison or a controlled speed benchmark. The repair did not rerun Dining web research or final answer generation.

## Native checks

| Prompt | Retained local values |
|---|---|
| show me some dining venues in phoenix | {"intents": ["recommend"], "topics": ["Dining"], "subagents": ["dining"]} |
| Find hotels in Paris and restaurants nearby | {"topics": ["Travel"]} |
| What did I spend on dining last month? | None; LLM review required |
| Book Semma for 2 tonight | {"intents": ["request_booking"]} |
| Explain compound interest | {"intents": ["explain"]} |
| Find a five star hotel in Paris | {"topics": ["Travel"]} |
| Compare Italian restaurants in Boston | {"topics": ["Dining"]} |
| What are my Amex card benefits? | {"topics": ["Benefits"], "intents": ["benefit_lookup"]} |

102 focused classifier, field-repair, mode inheritance and specialist extraction/reuse checks passed. Native local inference on eight prompts checked dining, travel, combined tasks, spending, bookings, explanations and benefits. These small checks are regression evidence, not a calibrated accuracy evaluation.

No full chat reruns or manual DeepEval/AgentEvals batches were launched.

[Native captures](native-cases.json)
