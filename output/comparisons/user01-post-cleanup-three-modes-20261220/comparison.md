# user01 hotel comparison after fixture cleanup

Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2026-12-21 and check out 2026-12-30.

Three fresh conversations; one sequential first attempt per mode. No implementation or classifier changes were made for this comparison. No commit or push was performed.

| Mode | Prompt | Response (s) | Analysis (s) | Local (s) | Analysis LLM (s) | Main model (s) | Foreground LLM calls |
|---|---|---:|---:|---:|---:|---:|---:|
| Auto GLiNER | #10447 | 4.015 | 3.038 | 1.433 | 1.596 | 0.000 | 1 |
| Auto Laya | #10449 | 8.125 | 7.310 | 1.138 | 6.160 | 0.000 | 1 |
| LLM only | #10451 | 10.287 | 7.302 | 0.000 | 7.292 | 2.276 | 3 |

Response time runs from backend run creation until the assistant response was saved. Later session summaries and evaluations, browser painting and network delivery are excluded. Analysis includes local classification/NER plus uncertain-field LLM work. Foreground calls include analysis, main model and memory context resolution.

## Results and checks

All modes performed one fresh travel_search_rooms lookup with the same requested city, dates, 2 guests, 1 room, 5 stars, swimming pool and limit of 3. They returned and cited the same three local demonstration records: St. Regis, Aman and Park Hyatt. No real hotel inventory was queried. No analysis recovery, memory resolver failure or duplicate raw prompt L0 write occurred. Each run used the C5 Travel cache payload version 56 / user head 57 and its own conversation checkpoint thread. Auto modes used the native DeepAgent System 1 path; explicit LLM-only used System 2.

## Observed savings and attribution

GLiNER response was 6.271s faster overall. Its analysis stage was 4.264s faster, including 1.433s local work. Four classifications (topic, intent, complexity, dialogue act) and six entity spans were retained from GLiNER; one LLM call resolved action and uncertain entity fields (count and star rating).

Laya response was 2.162s faster overall, but its analysis stage was 0.009s slower. Thus this run shows no classifier-stage latency saving for Laya. It retained a Travel topic candidate but all routing heads still required LLM review; entities came from the LLM. Its 1.138s local pass did not remove the analysis LLM call.

Both Auto modes avoided the two main-model calls measured at 2.276s in explicit System 2. This is the shared System 1 execution-path benefit, not a standalone classifier saving. Each mode still made one analysis LLM call. Single-run stage differences are observations, not controlled causal estimates; provider latency and prompt/schema differences also contribute.

## LLM fields

- **Auto GLiNER**: action, entities
- **Auto Laya**: intents, complexity, dialogue_act, action, topics, entities
- **LLM only**: topics, intents, complexity, dialogue_act, action, entities

Thresholds remain GLiNER 80%, Laya 85%, LLM-only 85%. UI routing was restored to Auto GLiNER.

Artifacts: runs.json, validation.json, start.json and hotel-comparison-proof.png.
