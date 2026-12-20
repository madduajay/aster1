# Architecture

The browser UI sends authenticated requests to FastAPI. Every prompt enters the main native DeepAgent graph. [System 1 and System 2](system1-local-mcp.md) share one conversation checkpoint, short-term history and user/context long-term memory cache. Auto GLiNER and Auto Laya analyze the turn with uncertain-field LLM fallback; sufficiently grounded simple reads execute through native middleware/tool nodes without a reasoning-model call. LLM-only uses LLM analysis and the ordinary System 2 loop.

[Current system architecture and deployment target](diagrams/aster-system1-system2-shared-memory-6000x3520-v16.svg) · [PNG](diagrams/aster-system1-system2-shared-memory-6000x3520-v16.png). The GCP BigQuery/Dataproc/Bigtable plane is the proposed cloud deployment target; it is distinct from the running local storage configuration.

While a same-chat run is running/resuming, additional messages and draft attachments are saved to `run_followups` and return the existing run ID. A model-boundary yield lets the service append a combined request to the same LangGraph checkpoint, preserving completed tools. The router receives original messages, additions and tool outcomes and classifies outstanding work. Latest corrections take precedence. A finalizer also drains updates arriving during summary persistence. The UI handles `response_reset` when a partial answer is superseded. Stop/New Chat and browser input/approval controls retain their separate behavior; new instructions cannot authorize an older pending action.

Travel requests distinguish exploration, comparison, concrete availability, preparation and execution. The main harness uses named local Dining/Travel MCP tools for straightforward discovery and native isolated `task` for complex specialist work; web search is not used for these catalog domains. `personal_agent/travel_planning.py` owns typed, versioned chat drafts in the application database, separating confirmed user constraints from provisional assumptions and sourced options. The service loads that draft each turn; routing decides whether the current message concerns it. Drafts respect account ownership, context floors and source exclusions and never write long-term facts. Preparation reuses existing research, shopping and guarded browser tools.

Travel comparisons enforce `watch_policy=observe_only` through the gateway and task envelope. Workflow starts, schedules and watch registration reject that policy; ordinary concrete availability and explicit monitoring retain their existing behavior. Run events record travel intent, draft updates/errors and response metrics. Clarification-only detection is a heuristic; time to first options measures a saved candidate update rather than browser rendering latency.

Dining and travel use the independent services described in [Dining and Travel Subagents](availability-subagents.md), including the current sequence diagram, ports, webhook contracts, shared-state ownership and user-configured Temporal Schedules (five-minute default, one-minute minimum). The dining-only flow below describes retained compatibility workers for earlier executions; new specialist requests use native isolated `task`, scoped HTTP adapters and local MCP tools. Legacy `delegate_dining`/`delegate_travel` aliases remain registered only to resume persisted executions.

| Component | Responsibility |
| --- | --- |
| `manage.py` | Manual HTTPS startup, shutdown, TLS fingerprint checks and Keychain loading |
| `personal_agent/app.py` | Authentication, API routes, attachment upload and live browser controls |
| `service.py` | User locks, task lifecycle, context, streaming, cancellation, and memory scheduling |
| `agent.py` / `prompts.py` | Native DeepAgent graph and its directly authored system prompt; named MCP tools, native task delegation and model/tool limits |
| `system1_middleware.py` | Shared native entry, zero-reasoning-LLM System 1 tool execution, recovery hooks and private checkpoint metadata |
| `redis_checkpoints.py` / `legacy_checkpoints.py` | Native Redis saver and read-only imports of retained Redis/SQLite checkpoints |
| `db.py` / `memory.py` | SQLite persistence, summaries, preferences, correction and forgetting |
| `background.py` | Idle memory worker, leased Temporal dispatch jobs and account-scoped alert status |
| `availability/` | Main delegation gateway, dining/travel DeepAgents, shared scoped state, signed webhook inboxes, Company inventories and Temporal schedules/workflows |
| `dining.py` / `dining_workflow.py` | Compatibility worker and activities for previously started dining workflows |
| `dining_company/` | Independent Company MCP server, its own inventory database and durable event outbox |
| `dining_stack.py` | Lifecycle for three Company services, two subagents and persistent local Temporal |
| `layered_memory.py` / `memory_schema.sql` | Shared per-user SQLite L0–L3, retrieval, lineage and versioned ontology |
| `dreaming_agents.py` / `memory_temporal.py` / `memory_workflows.py` | D1/D2 DeepAgents, scoped proposal tools and durable idle/daily scheduling |
| `memory_profile.py` | Evidence-based idle consolidation, independent grounding check and version-checked derived profiles |
| `attachments.py` | Owned file metadata and bounded image input for model calls |
| `illustrations.py` | Main-agent image generation/editing, independent visual verification, bounded correction and private scene/image storage |
| `browser_tasks.py` | Worker supervision, approval receipts, duplicate protection and independent verification |
| `browser_policy.py` | Shared PoC/strict profiles for target-aware actuation, prompts, provider transitions and execution/recovery bounds |
| `browser_verification.py` | Deterministic evidence for explicit page-opening goals before independent model verification |
| `browser_use_worker.py` | Isolated Browser Use perception/planning and guarded action execution |
| `browser_host.py` / `browser_control.py` | Per-user Headless/Visible selection, separate saved profiles, native networking without request interception, and shared streaming/manual control; Visible follows native window dimensions without viewport emulation |
| `chrome_runtime.py` | Minimal installed-Chrome startup for Visible mode, loopback connection readiness and owned-process shutdown; preserves normal Chrome storage handling |
| `sources.py` | Source policy, domain constraints, provenance labels and safe link handling |
| `static/` | Chat rendering, composer attachments, streaming and takeover UI |
| `tunnel.py` | Optional ngrok lifecycle; public tunnel settings were not changed in maintenance |

The current layered memory flow is documented in [SQLite memory and dreaming agents](memory-architecture.md). The idle-memory path below is retained as a fallback when the new dreaming worker is disabled.

## Retained dining workflow compatibility

```mermaid
flowchart TD
  UI[Chat and Alerts UI] --> API[Authenticated FastAPI]
  API --> Service[Per-user foreground coordination]
  Service --> Agent[DeepAgent harness]
  Agent -->|Booking request: browser_task| Browser[Browser Use and final approval]
  Agent -->|Tool: MCP search_dining| Company[Company: independent process]
  Company --> Availability{Slots available?}
  Availability -->|Yes: return slots, no workflow| Agent
  Availability -->|No: queue follow-up watch| Jobs[(SQLite dispatch outbox)]
  Jobs --> Temporal[Temporal follow-up workflow]
  Temporal -->|Activity: MCP watch_dining| Company
  Company --> Inventory[(Company inventory and event outbox)]
  Inventory -->|Carbone: 10-second opening event| Signal[Temporal availability_opened signal]
  Signal -->|Resume waiting workflow| Temporal
  Temporal -->|Activity: deliver once| Notices[(Account-scoped notifications)]
  Notices --> UI
  Worker[Shared background worker] --> Jobs
  Worker -->|Idle memory job| Evidence[Active facts and original user evidence]
  Evidence --> Review[Compact summary and grounding model checks]
  Review --> Version{Memory version still current?}
  Version -->|Yes| Profile[(Disposable user profile)]
  Profile --> Agent
```

In this retained compatibility flow, ordinary chat requests still enter DeepAgent; persisted tasks can resume the earlier Company lookup and watch protocol. The initial Company lookup runs as an agent tool, not a Temporal activity. Missing details return to the agent for clarification. Company errors do not create watches or imply unavailability. Only an accepted unavailable result queues Temporal, using a durable SQLite outbox and stable workflow ID. Its registration activity starts Company's event subscription; the workflow then waits for a signal. Available results never start a workflow. Form submissions also enter the same agent path.

Booking execution is a separate intent, including short follow-ups after an opening. These runs use Browser Use; the Company availability tool is hidden and also rejects invocation if attempted. This prevents a booking follow-up from rechecking Company and generating a second watch. Browser execution retains its approval and outcome-verification boundaries.

Temporal records registration and delivery activity results and waits durably for a Company signal; it does not run Aster-side availability timers. Company owns inventory behavior and retains undelivered events in its separate database. Legacy signals can arrive while Aster's worker is stopped; replay resumes the workflow when it returns. New events use subagent webhooks and the `SubagentWatch` / `MainAvailability` workflows. Criteria correlation, watch ownership, status and delivery deduplication guard notification delivery. Cancelling a watch prevents a late notification. Legacy workflow/activity names remain registered to drain existing executions without breaking replay.

Company and Temporal have independent lifecycles and remain running when Aster stops. Memory maintenance stays inside Aster, yields to foreground activity, and discards results if source memories change during model calls. No per-user resident model session is required.

Research never authorizes a transaction. Independent-source mode is read-only context, not permission to change browser scope or act on an account. The browser worker's approval, ownership, and uncertain-outcome protections apply independently of model reasoning and retries.

SDK retries are confined to model inference requests. They do not rerun service tasks, tool handlers, browser clicks or submissions. A stream failure after output has started remains explicit.

All accounts, chats, files, Keychain credentials, certificates, browser profiles and logins remain local/private. `.runtime/` is not source code. Saved browser profiles and the optional public tunnel need separate operational access controls.
