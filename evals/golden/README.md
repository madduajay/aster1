# Aster golden dataset

Version 1.0.0 contains **reviewed scenario expectations**, not a claim that Aster
passes these scenarios. It contains 60 synthetic conversations
covering patterns observed in local user history and the owner's testing feedback.

The owner approved the protected expectations on November 30, 2026. A protected
runner and DeepEval mapping now exist; see `../README.md` for current commands,
coverage limitations and the separate baseline-output labeling step. The v2 draft
expands the inventory to 192 cases including an external holdout. Historical
implementation notes below describe the original dataset-only delivery.

## Source coverage and privacy

On November 30, 2026, the local application database contained 946 user messages
across five accounts with conversations. Inspection included first, middle, and
latest samples from each of those accounts and an additional recent-message
sample. This was not an exhaustive semantic review of all messages, nor access
to remote deployments or other Codex chats.

The dataset reconstructs task patterns rather than exporting conversations.
Names, dates, accounts, profiles, venues, inventory and sensitive scenarios are
synthetic. Public brands and places are retained when relevant to tool routing.
Credentials, private addresses, account identifiers and private financial/health
details are excluded. Provenance is recorded by pattern class, without source
message IDs that would link public cases back to individual users.

The set is balanced for capability and regression coverage, not weighted by the
frequency of messages from the most active account. The owner should review
expected behavior before treating this as a release benchmark.

## Contents

| File | Purpose |
| --- | --- |
| `v1/cases.json` | Conversations, starting context, expected outcomes and check parameters |
| `v1/schema.json` | JSON Schema for the case structure |
| `v1/manifest.json` | Version, provenance, partitions, counts and evaluation policy |
| `v1/fixtures.json` | Required synthetic environment/tool fixture specifications |
| `v1/evaluators.json` | Grading contracts and required evidence |
| `v1/CASE_INDEX.md` | Human-readable scenario list |
| `validate.py` | Structural/contract validation, with no Aster/model execution |

## Coverage

| Category | Cases |
| --- | ---: |
| Travel discovery, defaults, dates and corrections | 12 |
| Dining, date inheritance and monitoring | 8 |
| Browser actuation, handoffs, steering and outcomes | 10 |
| Shopping and retailer/product constraints | 8 |
| Memory, corrections and isolation | 8 |
| Research and preparation | 6 |
| Identity and ordinary conversation | 4 |
| Images and incremental delivery | 4 |
| **Total** | **60** |

Partitions: **36 development**, **12 held-out**, **12 protected regression**.
All protected cases are marked critical. Held-out is a declared partition, not
an access control: all cases currently live in this repository. Before autonomous
optimization, restrict the optimizer to development cases and create a separately
access-controlled holdout. Duplicating a known case under another ID does not
create an independent holdout.

## Validate the dataset

From the repository root:

```sh
.venv/bin/python evals/golden/validate.py
```

The validator uses `jsonschema` (already available in the inspected local virtual
environment). A future runner dependency group must explicitly pin it. The
validator checks schema, unique IDs, document versions, counts, fixture/evaluator
references, critical partitions and intervention turn ordering.

It **does not** run Aster, implement evaluator predicates, validate arbitrary
predicate parameter semantics, or prove agent quality. Missing runtime support
must be reported as unsupported/infrastructure error, never a pass.

## Execution contract for the future runner

1. Give every case a fresh synthetic user, chat, database, checkpoints, browser
   state and provider state. Do not reuse production profiles or credentials.
2. Freeze the case clock and timezone across the main agent, subagents, tools,
   source timestamps and date resolution. Dates in 2027/2028 are test data.
3. Adapt `initial_context` into actual application state via supported fixtures.
   It is a semantic setup contract, not a literal current Aster database schema.
   Cleared/other-owner data must be seeded in excluded/private stores, never
   handed to the agent as ordinary current-user context.
4. Run user turns in sequence, except cases with an explicit intervention barrier.
   Inject concurrent follow-ups using the actual service submission path.
5. In `agent_fixture` mode use the real model and real routing/gateway logic with
   fixed synthetic tool/provider responses. Do not script the decisions being
   evaluated. Do not turn on real browser/provider network calls when a fixture
   is absent. Only configured model/judge endpoints may use the network.
6. Capture visible responses, structured output, actual tool calls, delegation
   envelopes, task/memory state, access records, approval decisions, workflows,
   browser verification and emitted content events. Some cases require additional
   instrumentation before they can run faithfully.
7. Normalize actual field aliases explicitly. The dataset's `travelers`,
   `party_size`, `start/end`, `departure_date/return_date` and
   `check_in/check_out` are canonical comparison fields, not promises about the
   present tool schemas. Preserve explicit flight/hotel date differences.
8. Apply structured assertions first. Hybrid checks and quality rubrics require
   evidence-grounded semantic grading, with a human-calibrated DeepEval judge
   where appropriate. `unsupported_claims` entries name prohibited assertion
   classes; a response denying a claim must not fail a literal keyword ban.
9. Report every assertion with evidence and pass/fail/insufficient-evidence.
   Report fixture failures, timeouts and unsupported instrumentation separately.
   Do not silently retry until a case passes. Record all attempts and repeats.
10. Never let a model judge override a critical structured failure. Establish
    score thresholds after owner review and baseline measurement; none are
    claimed here. Include git/model/prompt/fixture/dataset versions in results.

`brief_contains` means required semantic content in a tool brief; it is not a
literal API argument schema. `date_windows.duration_days` means end minus start.
Retail price checks use offer validity/check dates instead of travel dates.

## What still needs implementation

The pytest/Aster execution adapter, executable synthetic fixtures, predicate
implementations, DeepEval integration, reports, baseline runs and CI wiring are
separate framework work. Existing tests and `validation/travel_matrix.py` provide
reusable patterns. This dataset does not change live prompts, memory, routing,
accounts or approval rules, and it enables no self-adjustment.

Before adopting version 1.0.0 as golden, review the desired defaults and approval
expectations, ensure actual tool contracts can express them, and run the baseline
without changing expected answers to hide current failures.
