# Travel date clarification — 2026-12-07

The reported request specified December 3–21 without a year. Aster inferred 2027; a subsequent question about the date being in the past was incorrectly routed into another availability lookup.

## Behavior

- Main Aster checks owned, visible user date evidence against the authoritative runtime clock before planning or searching.
- If the requested departure has already passed and no year was supplied, ask for the year or different future dates. An explicit past date also requires clarification instead of being rolled forward.
- A contextual question challenging a date or assumed year is answered directly. The clarification explains the current date and, when supported by prior query metadata, the unconfirmed year that was used. It does not dispatch another availability search.
- A direct answer such as `2027`, `next year`, `use 2028`, or a replacement date range can resolve the scoped question. The original request and the date clarification are supplied together to the planner, preserving compatible origin/destination, passenger and cabin requirements.
- A bare `yes` does not establish an unknown travel year. The clarification is scoped to the immediately preceding question and visible conversation context; it does not carry into a new chat, cleared/excluded context or an unrelated intervening exchange.
- The travel gateway independently refuses unresolved date questions and mismatched tool years, including after criteria inheritance. The existing past-date criteria checks remain in place.
- Mid-run date challenges are applied before further planning; their followup markers are consumed to avoid repeating the clarification in a task loop.

The fix is implemented in `personal_agent/travel_dates.py`, integrated into main Service, the existing research-routing context and the availability gateway. It does not alter memory layers, booking state or historical trip results. No new model or external dependency was introduced.

## Validation

- 37 focused date tests cover year inference, past/explicit future dates, year-boundary ranges, challenges, year-only/natural confirmations, request preservation, user/context scope, gateway validation and merged followup behavior.
- 143 focused date/travel integration tests passed.
- An isolated backup replay of the actual latest prompt produced: “Yes—December 3, 2026 is in the past; today is December 7, 2026. I used 2027 without confirming the year. Which year did you mean, or would you like different future travel dates?” A subsequent `2027` produced December 3–21, 2027 criteria with two passengers and business cabin. No external actions were run.
- Three existing test fixtures were made explicit/consistent about their 2099 inventory dates; they previously omitted the year or used a contradictory year in the user text. Their original hotel-name, default-count and watch-policy assertions remain intact.
- SQLite was backed up and main Aster restarted. Account credentials and stored-data counts were preserved. Existing flight/hotel searches were not replayed, and historical messages/results were not rewritten.

Private replay/deployment reports: `.runtime/travel-date-replay.json` and `.runtime/travel-date-deployment.json`.

Final full regression run: **1,052 passed, 47 skipped** (189 seconds). `git diff --check` passed.

## Follow-up repair: retain the full user range

A subsequent three-message exchange exposed a gap: `December 3rd to 21st` → `December 4th` → `2027`. The partial departure correction discarded the return date, and the router failed to treat the multi-message resolution as grounded. Its undated-request fallback then proposed November 30–December 6.

- Partial corrections preserve the unchanged endpoint. Every correction message is passed to planning alongside the original request. The exchange above resolves to December 4–21, 2027.
- Resolved user dates satisfy the router's date evidence check. Seasonal proposals apply only when the user supplied no dates.
- The gateway validates exact departure/return dates after inheritance, before sending availability work. Hotel arrival can fall within the trip; checkout retains the resolved endpoint. A same-year but different proposed window is refused.
- Validated date scopes supersede stale assumed scopes without turning an availability request into a full itinerary request. Disclosures label user-resolved dates as **Travel dates**, rather than **Proposed dates**.
- 155 focused travel/date tests passed. An isolated replay of the three actual user messages preserved December 21 and blocked the incorrect window, with zero external actions. Aggregate report: `.runtime/travel-range-replay.json`.

Follow-up validation: full regression completed with 1,060 passing and 47 skipped; its one failure was an inconsistent alias-test fixture requesting December 5 while submitting December 3. After aligning the fixture, the failed-test rerun passed, as did all 30 availability tests. There are no remaining failures. Main Aster restarted successfully on port 55468 with SQLite backup and account/data preservation checks passing; the memory service remains on 55474. Private deployment report: `.runtime/travel-range-deployment.json`.
