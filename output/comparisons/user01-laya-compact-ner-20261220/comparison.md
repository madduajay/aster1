# Laya latency: compact structured NER, December 20, 2026

Changes are scoped to Laya. GLiNER inference, extraction, prompt, output schema and model settings remain unchanged. A before/after serialized prompt+schema digest is identical: `831efb22b1d313c7390e190e253c71f80d18bda6d78a4b86dcaa739247451cdc`. The model’s existing low reasoning setting is retained in the final implementation.

## Original 9.76-second request

There was one LLM API invocation, but it resolved uncertain classifications and extracted eight exact-source entities. Most time was in this combined inference, rather than the hotel tool. The original analysis did not capture token usage; no exact original reasoning-token count is claimed.

| Run | Local Laya | LLM classification/NER | Hotel tool | Other memory/checkpoint/orchestration | Total |
|---|---:|---:|---:|---:|---:|
| Before #10413 | 1.213s | 7.536s | 0.037s | 0.973s | **9.759s** |
| Validated #10423 | 1.040s | 5.904s | 0.057s | 0.962s | **7.964s** |

Other overhead is the residual after subtracting measured inference/tool spans; it is not a separately timed subsystem. The original memory context resolver itself took 16.34ms and made no LLM call. Both final and original successful runs used one foreground LLM call, no main-model generation and no memory-resolver LLM. Answer time is backend run creation to saved answer, excluding later summary/evaluation work and browser rendering.

## Retained changes

- Laya uses one native structured array of present Entity spans instead of 39 per-type output arrays, most of which would be empty. The complete 39-type vocabulary is still supplied once. Existing current-message IDs, exact text, offset, polarity, permitted-type and user ownership checks remain. Laya does not use GLiNER for NER.
- The repair prompt removes duplicate instructions, uncertain guess lists, empty collections and derived policy fields the LLM cannot change. It retains the current prompt, relevant historical facts, locked labels/entities, pending reasons and complete intent/action vocabulary. Minimal category-value boundaries avoid including determiners in filters while preserving proper names.
- When core classifications already require LLM repair, local coverage/action passes are omitted and those unresolved decisions share the mandatory NER call. Confident local core predictions still use local coverage/action. Confidence gates remain 0.85; no zero/low score is raised or ignored.
- Native LangChain include_raw records usage, request preparation, provider roundtrip and validation/merge time; raw generated content is not copied into the audit. No new executor, checkpoint or orchestration component.

On the matched profile, input text changed from 13,012 to 10,039 characters, and the output schema from 13,746 to 5,314: **42.6% smaller combined**. Character counts are not token counts.

The validated rerun was **1.796s faster (18.4%)** overall. Local inference changed from two native passes to one, and measured LLM time fell from 7.536s to 5.904s. Single samples include provider latency and output-length variation, so the entire timing delta cannot be attributed causally to prompt compaction.

## New inference trace

```json
{
  "fields": [
    "intents",
    "complexity",
    "dialogue_act",
    "action",
    "topics",
    "entities"
  ],
  "status": "success",
  "payload_profile": {
    "input_chars": 10039,
    "schema_chars": 5314,
    "entity_output": "present_spans_array",
    "entity_types": 39
  },
  "prepare_ms": 4.78,
  "provider_roundtrip_ms": 5898.95,
  "usage": {
    "input_tokens": 2797,
    "output_tokens": 1182,
    "total_tokens": 3979,
    "input_token_details": {
      "cache_creation": 0,
      "cache_read": 0
    },
    "output_token_details": {
      "reasoning": 492
    }
  },
  "output_chars": 1511,
  "validation_merge_ms": 0.62,
  "duration_ms": 5904.36
}
```

## Functional verification and trials

The validated final implementation is the code used for #10423. It preserved New York, five stars, swimming pool, two guests, one room, three results and both exact dates. All eight entities came from the LLM; all passed source validation. The native MCP call returned the same three record IDs/prices as #10413. One native Redis checkpoint holds the HumanMessage and original ToolMessage; one raw L0 write was recorded. All recorded functional assertions passed.

Two experiments are retained rather than discarded from the evidence:

- #10421: compact payload with low reasoning took 5.704s but extracted “a swimming pool”, producing the unmatched category a_swimming_pool. The minimal category-span instruction fixed that issue before validated #10423. Its faster time is not counted as a successful result.
- #10425: a supported none-reasoning trial took 3.937s but supplied an invalid ambiguous offset for quantity 3. Source validation rejected that span, and the tool returned its default five hotels. This failed count-preservation verification. The effort change was reverted; the final code retains low reasoning. No speedup from this trial is claimed. [Supported model settings](https://developers.openai.com/api/docs/models/gpt-5.4-mini).

107 focused classification, NER, mode-isolation and native follow-up checks passed. No manually triggered DeepEval/AgentEvals runs and no commit/push. Aster remains running with Auto GLiNER as the default.

Files: [validated runs](runs.json), [validation](validation.json), [payload comparison](payload-comparison.json), [checkpoint](checkpoint-proof.json), [initial boundary failure](initial-amenity-boundary-failure.json), [none-reasoning failure](non-reasoning-count-failure.json), [dashboard proof](laya-dashboard.png).
