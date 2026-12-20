# Laya uncertainty repair with local MCP tools

The same explicit New York hotel request was sent in a fresh user01 chat after activation. Both runs returned the same five local catalog records through System 1, with cached Travel preferences, no specialist and no DeepAgent graph.

| Stage | Before #10212 | After #10214 |
|---|---:|---:|
| Local Laya | 1.016s | 1.281s |
| LLM repair | 7.732s | 5.396s |
| Total analysis | 8.748s | 6.678s |
| Answer persisted | 8.997s | 6.987s |
| Fields sent for repair | 7 | 3 |
| Analysis LLM calls | 1 | 1 |

The remaining fields are uncertain intent additions, topic completeness and entity spans. The primary Travel label stays locked locally; its completeness check did not reach the unchanged 0.85 threshold. Entity extraction still uses the LLM in Auto Laya. There was no inference-call reduction in this rerun. The 2.070s analysis-stage improvement is an observed sequential-run difference, not a controlled causal latency estimate.

Changes: derive memory need from the original scope result; preserve confident no-scope confidence; remove the redundant unknown/none action question; use agreeing, thresholded local checks for bounded tasks and standalone dialogue; condition multi-label review on explicit local completeness checks; scope field-repair hints to relevant domains while preserving unmatched constraints. Ambiguity, extra tasks, negation, conversation references and invalid/truncated model outputs still retain fallback. Dashboard provenance exposes derivation and verification.

Validation: 103 focused context/classification/gate checks passed, followed by 46 classifier checks after the final question cleanup. Full chat was then verified in the UI. Post-answer session summarization and asynchronous evaluation are excluded from answer timings.

Architecture direction: use the tool capability registry for action labels and typed arguments; share source-grounded conversation/parameter resolution; derive execution route, missing required arguments and transaction approval in code; keep classifiers for ambiguous interpretation. This broader schema migration has not been implemented as part of this bounded fallback fix.
