# Run a Singapore project in English

**2.251 project desk · Singapore bilingual rehearsal**
[Screen walkthrough](../showcase.html) · [Original screenshots and checkpoints](report.json) · [中文操作指南](../README.md)

Use an isolated team workspace with a registered source. Choose **English** on the team sign-in screen. If already signed in, choose **项目协同** in the Chinese workspace, then **English**. Your team’s original project names, meeting notes, excerpts and prices stay in their original language and currency. Sign-in lasts only for the current page. Save before refreshing or leaving.

## A first opportunity

1. Choose **New opportunity**. Choose a source, then an existing account or enter a new account name. Record the reason for pursuing the work and the next action. If account creation succeeds but opportunity creation fails, reuse the saved account.
2. In **Evidence & bids**, expand the original text and **Assess needs and evidence**. Describe the problem and the current process. Record a baseline you can measure. Cite a source passage for each positive or negative finding. Leave an uncertain finding unconfirmed. Confirming capability fit requires a current independent capability approval and a separate excerpt from the one used to establish the customer's readiness.
3. Save the assessment. The opportunity owner selects a source and reason to move one stage forward. To close the project, verify the outcome and tick the explicit confirmation. The coverage figure measures evidence completeness. It does not estimate the probability of winning.
4. For an existing bid lot, compare each eligibility row to the original. Check the deadline and any amendments. A recommendation on this screen does not submit a bid.
5. In **Staffing → First visit and discovery**, keep customer-confirmed facts separate from open questions. Record the next action and owner. Select exact, contiguous wording from a saved visit for the business impact and either the success measure or a constraint. Verify each excerpt before confirming. Replacing a confirmed fact can invalidate a previous booking.
6. Open **Check availability**. Set a time, duration, skill and language. Check individual reasons for unavailability. Specify the deliverable, then offer the work to one person or to the pool. Confirm that the intended specialist accepts. If nobody accepts, refresh the duty queue and have the fallback owner check availability again before reassigning. This action creates no customer invitation.

## Who can commit to what

The workspace owner sets up departments, roles, cover periods, working hours and fallback responsibility in **Organisation & roles**. Project-specific grants and blocks appear in **Staffing**. If the review page refuses access, check the active project roles and source permissions. Being a workspace administrator alone does not confer commercial signing authority.

- **Reviews & delivery** records an exception against the selected source revision. Include the original quote, currency, payment trigger, schedule, exclusions, acceptance, customer obligations, risk, authorised scope and expiry. The submitter, finance, legal, delivery and manager must be distinct people. Updating payment requires another finance review. Changing the quote identity or the source requires all three reviews again. A manager can issue only after all required approvals are current.
- Delivery may review or return the handoff before a win. Returning it requires a reason and a field to repair. The sender stays responsible until someone accepts. After a win, record the customer signature and payment separately. One does not imply the other.
- For the internal service handoff, use the matching contract revision. Check the clock and who owns the case. The current person owns the work until the next person accepts. Transferring or reopening does not reset elapsed service time. Existing service cases with the same contract and revision appear for reference. The internal transition case has its own owner and does not update a separate service system.
- In **Lessons**, select an active job and check the role guidance. A reviewed local procedure for this project can be attached to an observation. After a return or handoff, choose an outcome. A different manager must approve it before another authorised project can count the observation. The other project sees role totals only. Revoking the source procedure invalidates its contribution.

## Regions and dates

| Field | Interpretation |
| --- | --- |
| Display time zone | Select Singapore or London for the queue and project display. This choice does not move a deadline. |
| Visit, coverage and booking forms | Use the browser’s local time where indicated. Check the date and time zone of the specialist’s shift. Local public holidays are not inferred. |
| Contract | A 24×7 schedule or weekday working hours can be registered in the desk. Existing business calendars use Asia/Shanghai. Review holiday exceptions in the original service module. |
| Offer expiry | Use UTC in the review form. Always confirm both the date and the offset before signing. |
| Markets & partners | Choose Singapore or the UK separately from the language. Verify the invitation’s offset for its date. A change of language never converts prices. |
| Handoff | Select internal follow-up or a specific lot. Check the destination zone and the bilingual text. Unknown or closed deadlines must not be treated as submission times. For an internal email, enable the template and use **Verify & copy** or **Verify & download text**. No messages are sent. |

For UK public procurement, enter a public Find a Tender process identifier in **Markets & partners**. Preview the amendments and lot list before confirming. Refreshing the saved status does not fetch a new public record. Repeat the preview and confirm it to update. Refer unusual lot identifiers, missing time zones, incomplete amendments and source errors to a human reviewer. Do not infer a bid deadline from an internal reminder.

For a partner referral, record a short partner code and invitation reference. The receiving team member takes ownership. A separate legal reviewer checks the contracting party. Only an authorised channel user can check internal registration readiness for a deal contracted by your team. No external registration, contract or sharing occurs. Use the original procurement or partner portal for the formal action.

## What was exercised

[Headless browser checks](report.json) used Next.js and the team backend with a temporary database. The browser could only call the two local servers. It used a page-local clipboard double. The flow checked 18 screens, including an English sign-in, a Chinese language switch with an unsaved draft, denial for a product-only owner, a project sales grant and access after the grant, two market configurations, a new opportunity, source-linked assessment, movement to Discovery and verified meeting excerpts. A 390 px viewport simulated a small screen. The UK screen in this run demonstrates configuration only.

[37 handoff cases](sg.json) produced 111 Chinese, English and bilingual views. The checks included 57 two-zone timestamps, 54 suppressed or unverifiable timestamps and two additional invalid selections. The [separate API scenario](../promises/contract.json) used simulated staff, a signed review, two native service cases, an internal handoff and a locally approved procedure. No change was reported for the simulated impact. These tests do not establish human adoption or business returns.

The project desk covers the new project workflow. Earlier setup, source onboarding, authoring and approval of capability materials, specialist workspaces and some administration still use Chinese. This candidate does not include a Singapore procurement crawler, jurisdiction-specific legal advice or an automatic public holiday service. No live Singapore customer or partner participated.

### Reproduce locally

Run from the repository root with Node 22, the project dependencies, Chrome and the backend Python 3.11 environment installed.

```sh
node docs/r21/global/check-sg.mjs
WECHAT_AGENT_AUTO_START=false NEXT_TELEMETRY_DISABLED=1 node scripts/r16_pipeline_ui.mjs --regional-team
```

The browser check writes new screenshots under `output/r21/ui`. It uses synthetic data and no OS mouse control. The [isolated API rehearsal](../promises/README.md) is a separate test. For a real pilot, invite consenting sales, presales, delivery and service users with independent reviewers. Track time to first complete request, rejected handoffs, wrong dates, inappropriate access and corrections after approval. Pause if a user can see an unauthorised document, bypass review or misread the actual deadline.
