# Travel date headings

The reported Paris → warm-weather destinations → Aruba/January sequence produced two global date headings: the model's January proposal and a server-prepended December range inherited from earlier Paris availability.

Final response assembly now uses `render_planning_response`:

- Exploration/comparison without checked inventory retains the researched response and does not prepend dates from old scopes or drafts.
- Completed availability results remain authoritative for an automatic heading. Their single heading replaces standalone model-generated “Travel dates” / “Proposed travel dates” lines, including Markdown list/heading variants.
- Dates in option tables, hotel arrival details, alternatives and prose remain intact. Multiple checked windows do not receive one misleading global heading.
- Non-discovery followups reject an inherited scope when its destination conflicts with the current draft, removing matching provisional date assumptions from the local rendering copy. Confirmed user dates and the persisted draft are not rewritten.
- Explicitly resolved user ranges keep the “Travel dates” label, rather than being relabeled as proposed.

Tests include source-selection and Markdown cases, the real Service/DeepAgent response pipeline with an earlier Paris scope, and isolated replay of saved responses 2513 and 2515. No historical replies, booking records or memory data are rewritten. No availability searches or external actions are replayed.

Validation: **184 travel/date/availability tests passed**, including the new response-pipeline regression. Two isolated historical response replays removed the stale December prefix and retained exactly one January proposal heading where present. Main Aster was restarted after a SQLite backup, with account hashes and stored-data counts verified unchanged. Private reports: `.runtime/travel-heading-replay.json` and `.runtime/travel-heading-deployment.json`.
