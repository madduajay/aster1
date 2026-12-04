---
name: website-research
description: Read and summarize information from a requested website, following overview pages into relevant item details, tabs, and account views. Use for comparisons, benefits by card, specifications by model, policies, and account-information lookups; not for navigation-only requests or executing transactions.
---

# Website research

Treat the user's requested information as the completion condition. Opening the right page is only the first step when the user also asks for a summary, comparison, or account value.

For a breakdown by item, identify the relevant items on the overview and collect the requested facts separately for each. An overview listing names and general categories does not establish each item's benefits or specifications. Follow the observed detail links, card tiles, tabs, expandable sections, or account selectors. Use find_controls or find_elements when a visible item is absent from the clickable index. A missing URL hint does not mean there is no way forward.

Keep a compact coverage record: item, requested facts, supporting observed page, and remaining gaps. Reuse evidence already collected during this request. Do not re-open the homepage or repeat login just to continue. Do not interpret missing information on an overview as evidence that details do not exist.

Present comparisons in a concise Markdown table using the same requested criteria for each item, unless the user requests another format. Keep verified source links with the supported details and label any missing information.

Before reporting done, check that the collected content can answer the original request. If details are missing, inspect the relevant controls and try a different observed route. For account values, use the signed-in tracker or activity for the selected account; public benefit limits cannot establish a user's remaining credit.

Routine viewing proceeds automatically. Necessary controls with uncertain effects go through the application's inline approval; private login and verification use request_user. This skill does not authorize purchases, enrollment, account changes, or repetition of a possibly completed submission.

The runtime permits a bounded continuation when verification identifies missing facts, even without URL hints. Use that continuation to fill those gaps. Stop on rejection, uncertain submission, exhausted recovery, or a genuine access blocker. Do not loop over unchanged pages. If requested facts remain unavailable, return the supported partial findings, the specific missing facts, and the observed blocker. Distinguish information not retrieved from a failed transaction. Cite only pages actually read, and distinguish public terms from personal account data.
