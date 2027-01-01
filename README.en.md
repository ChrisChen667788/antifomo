# Anti-FOMO

**An open-source AI workspace for bids and delivery** · `3.0.0-rc.12` · [简体中文](./README.md) · [Release checks](./docs/releases/3.0.0-rc.12.md)

Sales finds a tender. A sales engineer checks eligibility. Delivery needs to know exactly what was promised. Anti-FOMO keeps **source clauses, owners and acceptance evidence** in one project record so the next person can pick up the work.

<!-- logic24:start -->

[**Watch the 39-second demo**](./docs/media/logic-24/review.mp4) · [46 browser captures](./docs/media/logic-24/gallery.md) · [Try the isolated console](./docs/structured-wave/README.md#复现) · [Measured results](./docs/logic-wave/README.md)

**The customer signed for 80 units. How many actually passed acceptance?** A delivery lead checks two acceptance records. Only 75 + 3 units are accounted for. The team now knows which gap to investigate before asking for final sign-off.

[![A delivery lead checks two records against an order for 80. The evidence covers 78.](./docs/media/logic-24/acceptance.gif)](./docs/media/logic-24/review.mp4)

The new **evidence review console** (`24.49.0-alpha.5`, `/console`) runs separately from the main workspace (`3.0.0-rc.12`, `/commercial`). The film uses real Chromium captures, synthetic data and edited timing. Source records and approval stay with your team.

| Team question | What the console helps you check |
| --- | --- |
| Can sales count the second payment? | [Ask for the missing amount](./docs/media/logic-24/bank.png) before drawing a conclusion. |
| Who owns access, extra training and retesting? | [Review the three roles](./docs/media/logic-24/owners.png) against the original note and [filter the remaining check](./docs/media/logic-24/remaining.png). |
| The total matches. Did both stages stay on budget? | [See the offsetting differences](./docs/media/logic-24/chromium-ledger.png) and verify each stage separately. |

### Explore the main workspace

<!-- logic24:end -->

[Run locally](#quick-start) · [18 screenshots](./docs/media/rc11/gallery.md) · [76-second film](#film) · [Sample deliverables](#outputs) · [Benchmarks](#performance)

[![Search Lot 02, inspect the training clause and export a citation](./docs/media/rc11/source-en.gif)](./docs/media/rc11/evidence.png)

**“We ran the training. Can the customer sign off?”** A new sales engineer searches Lot 02 for `training`. The only match, on page 1 of volume 1, requires a signed record. Exporting the citation gives delivery a concrete follow-up. Who signs the sheet, and where will the team file it?

This recording uses a synthetic tender in the current release candidate. [Full screen](./docs/media/rc11/evidence.png) · [Source review guide](./docs/next-wave/native-evidence.md)

> **Self-hosted, with a local playbook by default.** Project review works without Ollama or MemOS. AI can help gather evidence and draft questions. People approve quotes, issue bids and accept deliveries.

[Find opportunities](#ted) · [Sales](#sales) · [Presales](#bids) · [Delivery](#delivery) · [Service](#service) · [Coaching](#coaching) · [Partners](#partner) · [Architecture](#architecture)

## What does the next person get?

| Role | Starts with | Hands over |
| --- | --- | --- |
| Sales | Notice, purchasing constraints and relationships | A sourced reason to pursue, meeting agenda and follow-up date |
| Presales | Customer wording, tender files and amendments | Responses, evidence gaps, open questions and review decisions |
| Delivery | Signed scope, exclusions and acceptance tests | Receipt or return reasons, corrections and retests |
| Service | Contract terms, ticket history and shift coverage | Service evidence, outstanding risks and a renewal recommendation |
| Managers and product leads | Rework, repeated needs and pilot results | Coaching notes, validation tasks and a review date |

**First visit**　Sign in at `/commercial`, open a project and use the tool finder in 商机档案. Try contact history, source review or acceptance checks. A new workspace starts empty. Add an approved test sample first.

<details>
<summary>Four workflow screenshots · decision makers, clauses, access and commitments</summary>

<table>
<tr>
<td width="50%" valign="top"><a href="./docs/media/field-notes/chromium-decisions.png"><img src="./docs/media/field-notes/chromium-decisions.png" width="100%" alt="Map the decision path"></a><br><b>Map the decision path</b><br>Separate users, sponsors and decision makers before scheduling the next meeting.</td>
<td width="50%" valign="top"><a href="./docs/media/field-notes/chromium-reader.png"><img src="./docs/media/field-notes/chromium-reader.png" width="100%" alt="Check the exact wording"></a><br><b>Check the exact wording</b><br>Return to a source excerpt and review other items that depend on it.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="./docs/media/field-notes/chromium-lot-access.png"><img src="./docs/media/field-notes/chromium-lot-access.png" width="100%" alt="Limit lot access"></a><br><b>Limit lot access</b><br>Choose who can see each lot and when the assignment expires.</td>
<td width="50%" valign="top"><a href="./docs/media/field-notes/chromium-terms.png"><img src="./docs/media/field-notes/chromium-terms.png" width="100%" alt="Check a commitment"></a><br><b>Check a commitment</b><br>Compare a quote with submitted terms before a commitment moves to delivery.</td>
</tr>
</table>

</details>

[Full-size desktop and dark mobile views](./docs/media/field-notes/README.md)

<a id="ted"></a>

## Field example · Which French procurement merits a presales review?

We queried TED for `FRA`, CPV `72000000`, published 21–24 December 2026. The API reported **47 matches**. We read the first three. One concerned websites, one a secure collaboration environment, and one mixed software and services.

[![Live TED results for France with source links](./docs/media/field-notes/chromium-ted.png)](./docs/media/field-notes/chromium-ted.png)

**For an enterprise collaboration team, start with [885249-2026](https://ted.europa.eu/en/notice/-/detail/885249-2026).** A separate TED lookup by notice number gave a lot estimate of **€2,233,000** and an original tender deadline of **21 January 2027 at 11:30 UTC+1**. Sales checks amendments and eligibility first. Presales verifies hosting, security evidence and local delivery. Keep the estimate out of the revenue forecast.

[See the handoff](./docs/acceptance/ted.md) · [Check the fields](./docs/acceptance/evidence/ted-public.json) · [Repeat the public query](./scripts/acceptance/ted_case.py)

**Keep a search resumable.** The current notice review tool saves a personal batch by country, category and date. This separate France–Germany exercise pauses a four-page plan before contacting TED. Confirm each page when resuming so the team can distinguish reviewed notices from the remaining scope.

[![Paused France–Germany search plan before the first live request](./docs/media/rc11/radar.png)](./docs/media/rc11/radar.png)

[Search batches and amendment checks](./docs/next-wave/native-radar.md) · [Narrow screen](./docs/media/rc11/radar-mobile.png)

<a id="radar"></a>

## Sales operations · Which two notices should we read first?

Subscribe to permitted public sources by industry, region, synonyms and exclusions. Separate purchase plans, amendments, awards and policy changes. For a policy, check eligibility and deadlines. For a tender, check the buyer, the lot and the original wording.

<details>
<summary>See why 11 matches led to two priority reads</summary>

[![2.193.2 demonstration of overlapping searches and a combined hardware and software lot](./docs/media/frontline/radar.gif)](./docs/media/frontline/radar.gif)

**Eleven matches become eight unique notices. Two need priority review.** One software opportunity also requires a server supplier. Sales checks channel coverage before asking an engineer to prepare a bid. [Review queue](./docs/r17/radar/README.md) · [Current inbox](./docs/media/workbench-2.304/radar.png) · [Opportunity filters](./docs/media/workbench-2.304/opportunities.png)

</details>

<details>
<summary>Chinese procurement replay and limits</summary>

### How useful were the leads from public sources?

[![Two independent counts, 21 shortlisted from a 249-notice replay and three from 40 new notices](./docs/media/product-tour/radar-en.png)](./docs/media/product-tour/radar-en.png)

- [Historical replay](./docs/r16/2.163.3-radar/README.md) · Two subscriptions shortlisted 21 of 249 distinct notices. Eighteen merited follow-up, two were false positives and one required an attachment. Previously missed cases informed the second keyword set.
- [Fresh sample with rules frozen](./docs/r19/radar/next.md) · Of 40 unseen notices from the China Government Procurement Network, **two software projects and one server-only false positive** made the priority list. Another 33 were unrelated and four needed attachments. One AI reviewer labeled this sample. Long-term precision and sales conversion remain unmeasured.

</details>

<a id="sales"></a>

## Sales · Who can introduce us to the budget owner?

**Covering a colleague? Check what the customer last confirmed.** Review the topic, channel, date and source. If no contact has been verified, ask your teammate before calling the buyer again. Temporary coverage leaves approval rights unchanged.

[![Contact history and temporary coverage by topic](./docs/media/rc11/followup.png)](./docs/media/rc11/followup.png)

**Business sponsorship and budget approval are separate decisions.** Open the two referral paths and distinguish direct contacts, introductions and unresolved objections. Use them to plan a technical discussion and substantiate the forecast.

[![2.304 deal plan showing referral paths, positions and six stakeholder roles](./docs/media/workbench-2.304/contacts.png)](./docs/media/workbench-2.304/contacts.png)

<details>
<summary>See how a team prioritizes seven deals</summary>

**Start with the filing due in 24 hours.** Then check who controls the warehouse project's budget. A manager can open each deal from the worklist to see who owes a reply. This morning review shows 2.302.2. [View the 2.304 worklist](./docs/media/workbench-2.304/today.png)

[![Seven opportunities with due dates, next steps and follow-ups](./docs/media/workbench-2.302.2/01-priorities.png)](./docs/media/workbench-2.302.2/01-priorities.png)

</details>

<details>
<summary>Discovery, objections and presales staffing</summary>

**Prepare a first meeting.** A new rep chooses topics from six action cards. Who can issue the authorization letter? When can we confirm that? Leave the customer's words, an owner and a date for presales. The agenda below is from 2.126.

[![First-visit agenda, discussion topics and preparation notes](./docs/media/commercial-team-r12/sales-visit.png)](./docs/media/commercial-team-r12/sales-visit.png)

[Sales questions](./docs/r7/2.36.2/acceptance/screens/first-visit-sales.png) · [What presales checks](./docs/r7/2.36.2/acceptance/screens/first-visit-sa.png) · [Deal plan](./docs/r22/deals/README.md) · [Sample integration brief with sources](./docs/r8/acceptance/brief-example.txt)

### “Will search still work offline?”

Classic links an objection to an approved response, its scope and the supporting revision. The answer here covers **documents already synchronized to the local index**. If the source becomes invalid or inaccessible, the old answer is hidden until the evidence can be checked again.

[![Classic objection handling with scope, source revision and unresolved questions](./docs/r7/2.36.1/acceptance/screens/objection-supported.png)](./docs/r7/2.36.1/acceptance/screens/objection-supported.png)

[What happens when the source changes](./docs/r7/2.36.1/acceptance/screens/objection-withdrawn-dark.png) · [Objection handling and deal reviews](./docs/r7/2.30-2.32-sales.md)

### The meeting is on Friday. Who can join?

Sales checks skills, language, time zone and availability. A scheduling conflict can go to the duty pool and a backup can take a request that times out. Temporary coverage has an expiry date. [Staffing and delegation](./docs/r21/people/README.md)

[![2.251 Singapore exercise with project members, roles and presales booking](./docs/r21/global/staffing.png)](./docs/r21/global/staffing.png)

</details>

### What decision should the next presentation lead to?

**Sales needs the right questions. Presales needs a pilot scope. Delivery needs an acceptance test.** Open an opportunity and search for `PPTX`. Start from approved material or import a deck, lock agreed slides, and compare changes before applying them. Text and shapes remain editable in PowerPoint.

[![Side-by-side review in the presentation studio, Chinese example](./docs/slide-studio/compare.png)](./docs/slide-studio/README.md)

Included in this source tree. Local Ollama is optional. Rule-based drafting works without a model. Imports reflow supported content and do not preserve complex masters or animations. The sample decks contain fictional cases and speaker notes.

[Guide and five editable examples in Chinese](./docs/slide-studio/README.md) · [Pilot deck](./docs/slide-studio/samples/02-reviewed.pptx) · [Bid review deck](./docs/slide-studio/samples/04-bid.pptx)

<a id="bids"></a>

## Presales · Does the authorization letter cover this lot?

**A delay can invalidate a certificate.** Enter the revised submission, opening and performance dates to see which documents need renewing. The two-page lot below is shown before the schedule check.

[![Source volume and three date fields for Lot 02](./docs/media/rc11/tender.png)](./docs/media/rc11/tender.png)

**The manager sends a reminder. The assigned reviewer acknowledges the exact page.** Two accounts in the separate candidate console show how the manager checks receipt. The team still needs to replace and verify the certificate.

[![Separate candidate console showing a rescheduled deadline, acknowledgment and readback](./docs/media/rc11/proof-handoff.gif)](./docs/media/rc11/proof-handoff.gif)

[Bid review](./docs/next-wave/native-bid.md) · [Run the separate console](./docs/next-wave/candidate-console.md) · [Receipt screenshot](./docs/media/rc11/proof-inbox.png)

<details>
<summary>Four requirements missing from the Word file</summary>

## A new bid engineer opens a tender. Which four requirements are easy to miss?

The Word document contains 76 technical requirements. The spreadsheet adds **three acceptance tests** and the PDF adds **one vendor authorization requirement**. Keeping the source attached to each item makes it easier to ask the right person for evidence.

[![Workbench 2.304 filters three files, finds clause 74 and restores its context](./docs/media/workbench-2.304/bid-review.gif)](./docs/media/workbench-2.304/bid-review.gif)

Search for `#74`. Clear the filter and the same clause stays in view. Check its neighbors for conditions or exceptions before assigning a follow-up. [Source files](./docs/media/workbench-2.304/tender.png) · [Acceptance sheet](./docs/media/workbench-2.304/schedule.png) · [Find the clause](./docs/media/workbench-2.304/clause.png) · [Restore context](./docs/media/workbench-2.304/context.png)

</details>

<details>
<summary>Lot coverage, missing proof and written clarification</summary>

**Check the lot before accepting the document.** In this 2.302.2 example, only two of five requirements for lot 02 have passed review. Page 18, line 1 requires a specific authorization. A reference project still needs review and the warranty period needs clarification.

[![Lot 02 and its authorization requirement alongside the original excerpt](./docs/media/workbench-2.302.2/04-bid.png)](./docs/media/workbench-2.302.2/04-bid.png)

**Give a colleague a precise request.** The letter omits the lot number and its validity period is unclear. Attach a question to the original clause, name an owner, set a deadline and have another person verify the reply. This clip is from 2.193.2.

[![Checking the authorization scope and drafting a written clarification](./docs/media/frontline/proof.gif)](./docs/media/frontline/proof.gif)

</details>

<details>
<summary>Amendments and response changes</summary>

**Same-task comparison.** Recording a missing authorization page and assigning the follow-up took **5 control actions, down from 10**, with one business write instead of two. Both paths saved the owner, deadline and gap, and blocked issuance. Login, scrolling and individual keystrokes were excluded. [Assignment screen](./docs/r16/2.163.3-presales/candidate/dispatch.png) · [Comparison](./docs/r16/2.163.3-presales/README.md)

### An amendment arrives. Which sentence changes?

In this [issued response](./docs/reviews/2026-12-11/field/outputs/signed-response.md), the buyer required an access audit report and later accepted an electronic copy. The delivery clause specifies an electronic report and cites both notices. A reviewer can check the exact wording.

[![2.302.2 dark view of the second amendment, source page and internal review](./docs/media/workbench-2.302.2/05-review.png)](./docs/media/workbench-2.302.2/05-review.png)

[Bid review](./docs/r22/bids/README.md) supports preparation and internal decisions. The [formal response workbook](./docs/r17/presales/README.md) handles evidence, issuance and receipts separately. Attachments and approvals do not sync automatically. Registration and external submission stay with the team.

</details>

<a id="delivery"></a>

## Commercial review · How many stores does CNY 360,000 cover?

**The first 80 stores.** In quote revision 9, finance checks payment terms, legal reviews exclusions and delivery verifies rollout and acceptance criteria. A second rollout needs separate confirmation. Internal approval, handover, customer signature and payment evidence each have their own record.

<details>
<summary>Read the quote, review decisions and handoff checklist</summary>

[![2.304 quote revision 9, three departmental reviews and separate receipts](./docs/media/workbench-2.304/review.png)](./docs/media/workbench-2.304/review.png)

Payment changes go back to finance and schedule changes to delivery. Other valid opinions can stand. [Review rules](./docs/r21/promises/README.md) · [Full terms](./docs/media/workbench-2.302.2/06-terms.png) · [Handover manifest](./docs/r8/acceptance/screens/delivery-manifest.png) · [Trace a receipt back to the promise](./docs/media/frontline/review.gif)

</details>

**The deal is won. Who accepts the work?** A separate demo project has no proposed acceptance reviewer and one item still awaiting testing or retesting. Delivery can bring both gaps to kickoff, then compare the conditions, environment and results for this revision.

[![A missing acceptance reviewer and an outstanding test](./docs/media/rc11/delivery.png)](./docs/media/rc11/delivery.png)

[Delivery and service guide](./docs/next-wave/native-delivery.md) · [Dark mobile layout](./docs/media/rc11/delivery-mobile.png)

<details>
<summary>Pilot scope, acceptance gaps and retesting</summary>

**Is a faster pilot enough to roll out?** In a separate 200-case simulation, the team averaged 12 minutes against 19 for the comparison group. Night shifts were underrepresented. The owner requests another test before changing the forecast. These 2.302.2 readings are illustrative.

[![Pilot results and the decision to retest the night shift](./docs/media/workbench-2.302.2/03-pilot.png)](./docs/media/workbench-2.302.2/03-pilot.png)

**Two tests short.** On the same 50 checks, the pass count rose from 41 to 46 against a threshold of 48. Before agreeing to another integration round, delivery estimates effort, cost and schedule impact. Clip from 2.193.2.

[![Comparing acceptance runs and costing a change request](./docs/media/frontline/verify.gif)](./docs/media/frontline/verify.gif)

**Who verified the fix?** Another project's first run scored 9/10 because it omitted a rejection reason. After a fix, presales and service each verified 10/10. Delivery can review all three runs before sealing the record.

[![2.156.2 delivery log showing the defect, two retests and pending closure](./docs/media/handoff-film/screens/delivery-pass.png)](./docs/media/handoff-film/screens/delivery-pass.png)

[Scope change estimate](./docs/r17/delivery/change.png) · [Handover checks](./docs/r17/delivery/README.md)

</details>

<!-- logic24:start -->

### Has the second payment cleared?

[![CNY 8,000 due, 6,000 received, one amount unconfirmed. Open the evidence panel.](./docs/media/logic-24/payment.gif)](./docs/media/logic-24/payment.mp4)

**Sales review · isolated console.** The second amount is unknown, so a final shortfall would be premature. In [a separate example](./docs/media/logic-24/chromium-receipt.png), two confirmed payments total CNY 85,000. A CNY 3,000 refund brings net receipts to CNY 82,000. Both examples use typed information. Check the actual bank statement before updating your forecast.

<!-- logic24:end -->

<a id="outputs"></a>

## Open the actual deliverables

These four Chinese documents come from one fictional port operations handover, baseline 9 and handover package 2. Select a thumbnail for the PDF or download the Word version. Follow the missed-dispatch risk from the design to acceptance.

| Solution | Pilot report | Acceptance | Operations |
| --- | --- | --- | --- |
| [![Solution PDF](./docs/r15/runs/2.139.1-pdf/solution.png)](./docs/r15/runs/2.139.1-pdf/solution.pdf) | [![Pilot PDF](./docs/r15/runs/2.139.1-pdf/poc.png)](./docs/r15/runs/2.139.1-pdf/poc.pdf) | [![Acceptance PDF](./docs/r15/runs/2.139.1-pdf/acceptance.png)](./docs/r15/runs/2.139.1-pdf/acceptance.pdf) | [![Operations PDF](./docs/r15/runs/2.139.1-pdf/operations.png)](./docs/r15/runs/2.139.1-pdf/operations.pdf) |
| [PDF](./docs/r15/runs/2.139.1-pdf/solution.pdf) · [Word](./docs/reviews/2026-12-11/field/outputs/solution.docx) | [PDF](./docs/r15/runs/2.139.1-pdf/poc.pdf) · [Word](./docs/reviews/2026-12-11/field/outputs/poc.docx) | [PDF](./docs/r15/runs/2.139.1-pdf/acceptance.pdf) · [Word](./docs/reviews/2026-12-11/field/outputs/acceptance.docx) | [PDF](./docs/r15/runs/2.139.1-pdf/operations.pdf) · [Word](./docs/reviews/2026-12-11/field/outputs/operations.docx) |

The design flags unowned exceptions. The pilot targets zero missed dispatches and marks the result **unmeasured**. The acceptance report lists outstanding tests and customer sign-off. Operations can revert to a paper shift roster. The next person can tell what remains open.

[Compare document digests](./docs/r15/runs/2.139.1-pdf/match.json) · [Separate line-by-line bid sample in PDF](./docs/r16/2.163.3-presales/artifacts/bid_technical.pdf) · [Word](./docs/r16/2.163.3-presales/artifacts/bid_technical.docx)

<a id="service"></a>

## Service · Can sales cite a closed ticket at renewal?

Open the ticket to recover the original acceptance test. The sample contract sets a P95 search limit of 300 ms under 50 concurrent requests. The shift owner checks the conditions, retest evidence and follow-up owner.

[![2.304 service ticket with contract criteria, deadlines and reopening controls](./docs/media/workbench-2.304/service.png)](./docs/media/workbench-2.304/service.png)

**Both duty contacts are offline. Who takes over?** In the separate console, a manual check can flag both expired sessions and place a task in the lead’s queue. The lead still needs to claim it. [Queue screenshot](./docs/media/rc11/service-escalation.png) · [Escalation rules](./docs/next-wave/escalate-team.md)

<details>
<summary>Retesting and renewal handoff</summary>

**Follow one renewal handoff.** A reviewer checks the measurement method and sales confirms receipt. Reopening the ticket invalidates the old evidence until the new result is checked. The latency values in this 2.302.2 screenshot belong to a fictional customer system.

[![The retest, independent review and receipt by sales on a single timeline](./docs/media/workbench-2.302.2/08-renewal.png)](./docs/media/workbench-2.302.2/08-renewal.png)

[Acceptance and reopening rules](./docs/r22/service/README.md) · [Shift handover and customer health](./docs/media/frontline/service.gif)

</details>

<a id="coaching"></a>

## Coaching · What changed between the first and second draft?

“The business sponsor is enthusiastic. Who owns the budget, and who can approve the purchase?” A new rep separates interest from funding and approval authority. A mentor can ask for missing evidence, then check the owner, question and date in the revised plan.

[![Guided practice for identifying budget and approval authority](./docs/media/rc11/coach.png)](./docs/media/rc11/coach.png)

[Mobile layout](./docs/media/rc11/coach-mobile.png) · [Local coaching](./docs/next-wave/native-coach.md) · [Earlier coaching view](./docs/media/workbench-2.304/discovery.png)

<details>
<summary>Coaching, feedback and task adoption</summary>

**Replace “contact the customer” with a plan.** The first draft only involved operations. The reviewer flags the IT team's signature. In the second draft, sales confirms both signatories and presales checks permission to use logs. The team later records whether the advice was used. Shown in 2.302.2.

[![The first submission, manager feedback and revised plan for two signatures](./docs/media/workbench-2.302.2/10-rewrite.png)](./docs/media/workbench-2.302.2/10-rewrite.png)

**Bring past experience into the next deal.** In this 2.156.2 example, a local, reviewed lesson recommends written clarification when the issuer for lot 02 is unclear. The lesson suggests a question. The current project's sources must support the answer.

[![A local lesson, applicable conditions, original clause and external-service status](./docs/media/handoff-film/screens/mem-proof.png)](./docs/media/handoff-film/screens/mem-proof.png)

[Manager review and follow-up](./docs/r22/coaching/README.md) · [Writing a clarification](./docs/media/handoff-film/screens/coaching-filled.png) · [Portfolio review](./docs/r8/acceptance/screens/project-portfolio-dark-1280.png)

### From deal reviews to product decisions

When several accounts ask for the same capability, product managers can trace the requests back to the deals and evidence. In Classic, they record a decision, rationale and review date.

[![Classic product review with affected accounts, opportunities and validation decisions](./docs/r8/acceptance/screens/product-demand-dark-1280.png)](./docs/r8/acceptance/screens/product-demand-dark-1280.png)

### How does a suggestion become a task?

In Classic, a local tool reads the opportunity revision and another finds clauses in permitted material. Inspect the source and either dismiss the suggestion or accept it with a deadline. Acceptance records a follow-up for that user. [Evidence and actions](./docs/r8/materials.md)

[![Classic role-specific suggestion, tools, evidence and follow-up after acceptance](./docs/r8/acceptance/screens/advice-adopted.png)](./docs/r8/acceptance/screens/advice-adopted.png)

</details>

<!-- logic24:start -->

### How does a new hire pick up the handoff?

[![Check the presales and sales items. Filter the list to see the outstanding delivery check.](./docs/media/logic-24/handoff.gif)](./docs/media/logic-24/handoff.mp4)

**Isolated console.** Presales follows up with the vendor, sales checks the requested training against the contract, and delivery confirms the retest criteria. Checking two items narrows the list to one. These are reading marks only. No one gets reassigned and no ticket closes.

<!-- logic24:end -->

<a id="partner"></a>

## Partners · Can two lots share the same files?

Access depends on the invitation, company, project and lot. The workbench shows a shared text attachment. A separate pilot console checks the invitation and lot for PDFs and requires a fresh receipt after replacement.

[![Recheck partner access before reading an attachment](./docs/media/rc11/partner.png)](./docs/media/rc11/partner.png)

[PDF receipt](./docs/media/rc11/partner-ack.png) · [Retention conflict](./docs/media/rc11/retention.png) · [Partner pilot limits](./docs/next-wave/native-partner.md)

<a id="architecture"></a>

## How AI and human review work together

| Stage | What the workspace does | What the team decides |
| --- | --- | --- |
| Monitoring | Background jobs read permitted sources and preserve matched text and amendments | Check the buyer, policy scope, supply channel and eligibility |
| Research | LangGraph coordinates research against accessible material to prepare questions, responses and evidence gaps | Verify sources and approve customer-facing language |
| Team knowledge | Local lessons are on by default, with reviewed practices scoped to project access | Record outcomes and update applicability |
| Commitments | Next.js presents the deal, FastAPI checks roles and access, SQL stores revisions and receipts | Review issuance, signatures, handoff and service outcomes separately |

The local playbook is on by default. Thanks to [MemOS](https://github.com/MemTensor/MemOS) and the Memmy community for optional organizational memory and personal context. The core workflows work independently.

**Did memory improve recommendations?** On 72 synthetic role tasks, local lookup scored 47, hybrid retrieval 48 and the optional MemOS local plugin 47. Rules handled 44 tasks before retrieval and 28 reached the plugin. We observed no accuracy gain from the plugin in this sample. After removal, 124 local retrieval checks returned the same results.

[Model and memory trials](./docs/native-wave/experiments.md) · [Earlier retrieval trial](./docs/r17/memory/README.md) · [Offline fallback](./docs/r15/outage/README.md)

<a id="performance"></a>

## Performance and reliability · What has been measured?

<!-- logic24:start -->

### Isolated console · quality and cost

| What was measured | V20.13 | V24 candidate |
| --- | ---: | ---: |
| Strict matches on 492 historical questions | 412 | **463** |
| Unnecessary questions on 168 explicit cases | 40 | **17** |
| All active handoff labels correct on 160 historical cases | 140 | **160** |
| Third fresh batch, first attempt | 54/96 | **54/96** (α4) |
| Local search latency, median / P95 | 6.44 / 28.59 ms | **9.37 / 43.75 ms** (α5) |

Historical replay improved. The third independent batch was flat on first exposure. After the team saw the questions, α5 scored 56/96 on replay. **Local search took longer in all four rounds.** An Apple M1 Max ran 828 synthetic questions per round, one request at a time, with a warm process and an empty project. The timings exclude HTTP, database, browser and human work.

[Quality and limits](./docs/logic-wave/README.md) · [Benchmark receipt](./docs/logic-wave/finder24.json) · [Raw timings](./docs/logic-wave/timings.json) · [How to reproduce](./scripts/benchmark_finder24.py)

### Main workspace · earlier application snapshot

<!-- logic24:end -->

**3.0.0-rc.11**　1,079 frontend and 2,348 backend tests passed. Four additional tests passed in their required environments. The WebKit desktop radar timed out once after a clean restore. All 28 scenarios passed on rerun, followed by five successful repetitions. The first timeout remains unexplained.

[Application test summary](./docs/native-wave/rc11-checks.json) · [Reproduction notes](./docs/native-wave/verification.md) · [Isolated services](./docs/native-wave/profiles.md)

**Earlier benchmarks**　The following results come from local tests, synthetic projects or disposable databases. They do not establish production capacity, win rates or time savings.

| Team question | Local result | Scope |
|---|---|---|
| Can we save 600 responses and 600 independent reviews? | [1,200 consecutive SQLite commits](./docs/acceptance/evidence/volume.json), zero failures, P95 1.086 s | Serial writer, two accounts. Reassigning page 301 preserved 599 reviews |
| Do reviews survive a restart with lot permissions enabled? | [PostgreSQL 16.15](./docs/acceptance/evidence/volume-pg-restricted.json) recorded 1,200 commits without failure. All 1,212 revisions and 600 page approvals survived a cold restore | Single local writer. P95 was 1.986 s and P99 about 5 s. Slow requests and multi-user capacity need further work |
| Can another process resume a migration? | [PostgreSQL](./docs/acceptance/evidence/history-pg.json) verified all 256 revisions across seven families after cold restore | Two spaces of 256 revisions each, two processes on one Mac |
| Can a page limit prevent an incorrect release? | [LibreOffice](./docs/acceptance/evidence/office.json) rendered three volumes in five pages. A four-page cap failed, five passed, revocation blocked download | Synthetic long text. Other office suites still need independent review |
| Does retrieval help new hires find a precedent? | [Top-five hits](./docs/acceptance/evidence/v4-retrieval.json) rose from 6 to 12 on 12 positive queries. One of three unrelated queries still returned an answer | Small synthetic benchmark. MemOS remains optional pending evidence of an incremental benefit |
| Could simultaneous checks credit a receipt twice? | [Eight rounds of eight requests](./docs/acceptance/evidence/v5-postgres.json) left two verified receipts totalling SGD 1,500.00 after a cold restore | Synthetic payments, no bank connection. Stale writes failed after revocation. Reads already under way could still see the earlier state |

[Read the protocols, results and production gaps](./docs/acceptance/README.md)

<details>
<summary>Previous download metrics, regressions and device views</summary>

**Issued ZIP downloads.** In 2.166.1, four overlapping accounts downloaded an existing ~64 KB file on local PostgreSQL 16.15. Across three rounds of 20 requests, P95 fell from **642–1,278 ms to 89–93 ms**. The test excludes document generation, issuance and internet transit.

[![P95 for three matched rounds of issued ZIP downloads and separate serial query counts](./docs/media/product-tour/download-en.png)](./docs/media/product-tour/download-en.png)

Within one request, the service reuses reads for the same project revision and rechecks access and evidence before sending the file. In a separate serial test, SELECTs fell from 282 to 40 per download, an 85.8% reduction in query count. [Raw results, SQLite comparison and setup](./docs/r17/capacity/README.md)

**Cross-team checks.** [Seven roles on one synthetic deal](./docs/r22/release/trial.json) exercised 17 checkpoints, including blocking self-review and invalidating the previous receipt after a ticket reopened.

**Workbench 2.304 regression.** Eight roles, two tasks each, two simulated layouts and two rounds produced 64/64 expected scripted outcomes. The team also checked 102 page states. Nine macOS Safari cases had no page-wide horizontal overflow. The suite passed 690 frontend and 1,848 backend checks including database follow-ups. Human learning time and physical touchscreens still need testing. [Validation and limits](./docs/r32/README.md)

[![English dark mode in 2.304 preserves source records in their original language](./docs/media/workbench-2.304/english.png)](./docs/media/workbench-2.304/english.png)

[390 px view](./docs/media/workbench-2.304/phone.png) · [Member permissions](./docs/media/workbench-2.304/member.png) · [English workflow and regional settings](./docs/r21/global/README.md)

**Earlier collection record.** In 2.126 the workspace and a separate worker resumed the same public procurement feed across two runs. They added four notices and one lead for review. The regression counts in this image belong to that build. [Original receipts](./docs/media/commercial-team-r12/evidence.md)

[![2.126 procurement feed capture and historical engineering test report](./docs/media/commercial-team-r12/evidence.png)](./docs/media/commercial-team-r12/evidence.png)

</details>

## What can I try in this release?

The [workbench](./docs/native-wave/README.md) exposes 59 of the current development targets. Another 23 use candidate APIs, 10 use standalone tools and 8 are isolated rehearsals. V3, V4 and V5 group engineering goals. Partner PDFs, issuance snapshots and parts of permission migration use separate services. Enterprise identity, cross-site recovery and team productivity still need field validation.

[Highlights](./CHANGELOG.md) · [All 100 targets and gaps](./docs/native-wave/matrix.md) · [30 guided scenarios](./docs/next-wave/hub.md) · [Tools](./docs/next-wave/tools.md) · [Roadmap](./docs/next-wave/README.md)

<a id="quick-start"></a>

## Run locally

Use Node.js 22 and Python 3.11 with a new directory and an isolated database. For existing deployments, see [upgrade and rollback](./PUBLISHING.md).

```sh
git clone --single-branch https://github.com/ChrisChen667788/antifomo.git antifomo
cd antifomo
npm run version:check
python3.11 -m venv backend/.venv311
backend/.venv311/bin/python -m pip install -r backend/requirements.txt
npm ci
```

1. Use the [team setup commands](./docs/r5/team-quickstart.md) to initialize an isolated database, create a workspace with separate role accounts and start the API.
2. In a second terminal at the repository root run `NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES='*' NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run dev`. Open [the workbench](http://127.0.0.1:3010/commercial). Use specific space IDs instead of `*` for a staged rollout.
3. New workspaces start empty. Register a permitted sample, claim a lead, plan a meeting and review as another role. [Configure model services](./backend/README.md) separately.

Check `GET /healthz` for the running backend version. It should match `npm run version:check`. The [release history](./PUBLISHING.md) pins earlier snapshots and separates trial results from production sign-off.

## Architecture and evidence

Next.js serves desktop and mobile views. FastAPI enforces team and document access. LangGraph coordinates multi-step work and SQL records revisions. Check data permissions before enabling external providers. The walkthrough uses synthetic data and its duration is for presentation only.

[Validation](./docs/r32/README.md) · [Controlled benchmark](./docs/r17/capacity/README.md) · [Roadmap](./docs/public-roadmap.md) · [Contribute](./CONTRIBUTING.md) · [Security](./SECURITY.md) · [MIT](./LICENSE)

<a id="film"></a>

## Film and original galleries

[![Watch From first lead to final acceptance](./docs/media/frontline/poster.jpg)](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/film.mp4)

[76-second film](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/film.mp4) · [24-second landscape cut](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/teaser.mp4) · [Vertical cut](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/vertical.mp4) · [Chinese captions](https://raw.githubusercontent.com/ChrisChen667788/antifomo/bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/zh-CN.vtt) · [English VTT](https://raw.githubusercontent.com/ChrisChen667788/antifomo/bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/en.vtt) · [Scenes and sources](./docs/media/frontline/README.md)

The 2.193.2 film combines two Seedance dramatizations with product captures using fictional records. Short clips are downloadable. Explore [12 screens from 2.302.2](./docs/media/workbench-2.302.2/README.md), the [2.156.2 handover film](./docs/media/handoff-film/README.md) and the [2.126 role gallery](./docs/media/commercial-team-r12/gallery.md).

<details>
<summary>Classic workflow</summary>

**Classic 2.46.2** covers lead triage, first-visit actions, competitive objections, tender changes and delivery receipts. [Amendment example](./docs/r8/acceptance/screens/lot-impact.png) · [Classic workflow guide](./docs/r7/README.md)

[![Classic walkthrough of sales triage, meeting preparation, bid changes and delivery handover](./docs/media/commercial-team-workflow.gif)](./docs/media/commercial-team-workflow.gif)

</details>

[2.304 cover and gallery](./docs/media/workbench-2.304/README.md) · [Workbench verification](./docs/acceptance/README.md)
