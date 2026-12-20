# Hotel call reduction and classifier timing comparison

Same user01 prompt in separate new chats: `show me hotels in new york 5 star for 2 people, check in dec 21st and checkout dec 30th`.

Classification timing includes local inference plus uncertain-field LLM repair. Context timing is separate. Overall totals include research and memory. One run per mode; stage differences are observations, not stable causal estimates.

| Mode | Prompt | Answer time | LLM calls | Classification | Context resolution | Research |
|---|---:|---:|---:|---:|---:|---:|
| auto | 10194 | 33.18s | 5 | 3.15s | 0.012s | 19.36s |
| laya | 10200 | 37.22s | 5 | 7.46s | 0.012s | 18.76s |
| llm | 10192 | 32.00s | 6 | 5.24s | 2.154s | 15.78s |

The prescribed specialist pipeline and source-backed draft reuse are shared code improvements, not GLiNER/Laya savings. No extra source-validation provider calls ran for this ordinary hotel request. Company alone supplied inventory. All modes retained scoped memory, evidence and explicit travel constraints.

The JSON summary contains fallback fields, individual call counts, timing breakdowns and observed classifier-stage differences. Saved captures retain the complete audits.
