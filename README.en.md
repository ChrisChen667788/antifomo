# Anti-FOMO · An AI workbench for sales, presales and delivery

Anti-FOMO helps teams selling enterprise AI, software and digital transformation projects follow an opportunity from the first procurement notice through a bid, delivery and renewal. A new rep can see why a notice matters and whom to speak to. A solution architect can trace a claim to the tender and its supporting evidence. Delivery and service can see exactly what the team promised.

[简体中文](./README.md) · [Team setup guide (Chinese)](./docs/r5/team-quickstart.md) · [Test evidence](./docs/media/commercial-team-r12/evidence.md) · [MIT license](./LICENSE)

[![Watch the narrated Anti-FOMO commercial workbench walkthrough](./docs/media/commercial-team-r12/poster.jpg)](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4)

[Play the 80-second HD walkthrough in Mandarin](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4) · [Download MP4](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4) · [Chinese captions](./docs/media/commercial-team-r12/subtitles.vtt) · [Full-resolution UI gallery](./docs/media/commercial-team-r12/gallery.md)

**Commercial Workbench · independent product line 2.126.** Clone the `commercial-workbench` branch to run the features in the film. The role walkthrough uses an isolated team and synthetic data. The public procurement trial has separate collection receipts. [Milestones and acceptance records](./docs/r12/README.md) · [Classic 2.46.2 homepage](https://github.com/ChrisChen667788/antifomo)

## What each teammate hands over

| Role | What the teammate does | What the next person receives |
| --- | --- | --- |
| Sales and sales operations | Subscribe to public sources using industry terms, synonyms and exclusions. Check the buyer, deadline and original notice. Separate policy eligibility from questions for the buyer. | An owned lead with its source and a concrete first-visit agenda. |
| Presales and solution architects | Break down eligibility, scoring and technical requirements by lot. Check competitor objections against reviewed material, record gaps and route the bid draft for independent review. | A response with source clauses, supporting materials and outstanding questions. |
| Delivery | Accept or return items against the frozen scope. Record sampling, remediation and retesting against the same revision. | A record of accepted commitments, unresolved conditions and who owns them. |
| Service and customer success | Check service commitments against tickets and adoption observations. Review outstanding risks with sales before the contractual notice window closes. | A renewal recommendation with evidence, dates and residual risk. |

A manager can run a deal review around a specific overdue item or missing proof. A product lead can follow a recurring request back to the individual accounts and projects that raised it.

## Teach a new teammate using one deal

- **Sales.** Pick an objective from six first-visit action cards, identify the buyer role, then record the actual reply and owner. A coach can flag a missed question and assign the next follow-up. [First-visit action cards in motion](./docs/media/commercial-team-r12/sales-visit.gif) · [First-visit screen](./docs/media/commercial-team-r12/sales-visit.png) · [Coaching workflow](./docs/r7/2.30-2.32-sales.md)
- **Presales.** A tender clause requiring a permission audit report establishes what the buyer wants. The bidder needs separate evidence to claim compliance. The author can mark partial coverage, request proof and ask a second member to review before signing off. [Response editor](./docs/media/commercial-team-r12/presales-response.png) · [Competitor objection with evidence](./docs/r7/screens/competitor-objection.png)
- **Delivery.** Compare an incoming item with the frozen commitment. If a prerequisite is missing, return the item with a reason and an owner. The service team can read the resolution at handover. [Delivery acceptance](./docs/media/commercial-team-r12/delivery-acceptance.png) · [Customer success](./docs/media/commercial-team-r12/customer-success.png)

[![Full-resolution first-visit screen from the sales workspace](./docs/media/commercial-team-r12/sales-visit.png)](./docs/media/commercial-team-r12/sales-visit.png)

*The sales view for a first visit. Open the image at full size or use the gallery for the presales, delivery and service views.*

## Two workflows on screen

**Pick up a procurement lead.** Inspect the search result and its source, claim the lead and hand the qualification question to presales. The recording uses an isolated team and synthetic project data.

[![Commercial radar, lead ownership and handoff to presales](./docs/media/commercial-team-r12/radar-to-handoff.gif)](./docs/media/commercial-team-r12/radar-to-handoff.gif)

**Turn a tender clause into an acceptance item.** Open the lot, add an item, save it and read the result back in the workbench.

[![Lot selection, response checklist and persisted result](./docs/media/commercial-team-r12/bid-response.gif)](./docs/media/commercial-team-r12/bid-response.gif)

## How it works

A monitoring worker collects from registered sources within a topic, time and page budget. It retains source revisions and collection progress. A research model can be configured for LangGraph-based research and drafting. A separate local role-advice workflow uses fixed tools to find relevant source passages. People decide whether to adopt a suggestion and whether a bid is ready to sign off.

Next.js presents role-specific views. FastAPI and SQL persist the opportunity, source revisions, decisions and handoffs. Reading evidence, signing off and exporting recheck access. MemOS and Memmy adapters are optional for private recall and reviewed shared experience. [Architecture and implementation boundaries](./docs/current-product-status.md) · [Role-advice workflow](./docs/r8/materials.md)

## What was measured

On December 2, 2026, a bounded scan of the Shenzhen Healthcare Security Bureau procurement column read two notices, then an independently started worker resumed the cursor and read two more. One digital-platform design consultancy inquiry entered the review queue. A supervision inquiry was filtered by its title. Eleven links remained unscanned. Opening the buyer’s notice reveals a CNY 201,200 budget cap for the design consultancy and a December 9, 23:59 quotation deadline (China Standard Time). Site-wide recall, conversion and time saved by new hires require separately labelled business samples. [Buyer's notice](https://hsa.sz.gov.cn/xwzx/zfcg/content/post_13092187.html) · [Evidence and methodology](./docs/media/commercial-team-r12/evidence.md)

[![Recorded two-round collection results and engineering regression results](./docs/media/commercial-team-r12/evidence.png)](./docs/media/commercial-team-r12/evidence.png)

The recorded backend regression passed **1,094 checks**. The final standalone frontend run passed **236**. Six workflows also ran on PostgreSQL 16.15. Both browser layouts completed four current-milestone scenarios, each reporting zero page errors. Browser checks used synthetic accounts. Live team outcomes, a continuous 24-hour run and desktop WeChat collection remain outside this evidence. [Detailed results and provenance](./docs/media/commercial-team-r12/evidence.md)

## Run locally

Install Node.js 22, Python 3.11 and npm, then run from a fresh directory.

```sh
git clone --branch commercial-workbench --single-branch https://github.com/ChrisChen667788/antifomo.git
cd antifomo
python3.11 -m venv backend/.venv311
backend/.venv311/bin/python -m pip install -r backend/requirements.txt
npm ci
```

Follow the team setup guide to migrate the database, create a workspace and role-specific accounts, and start both services. Open `http://127.0.0.1:3010/commercial`. For a first exercise, have sales register a synthetic notice, presales cite a clause and delivery accept a handover from its own account. [Full setup commands](./docs/r5/team-quickstart.md) · [Backend and optional model configuration](./backend/README.md)

[Deal coaching](./docs/r7/README.md) · [Topic monitoring and handoff](./docs/r10/releases/README.md) · [Pursuit and delivery acceptance](./docs/r11/README.md) · [Monitoring worker](./docs/r10/track-worker.md) · [Bid response workflow](./docs/r12/bid.md) · [Signed sample](./docs/r12/acceptance/response-example.md) · [Customer success and renewals](./docs/r12/success.md)

[Contributing](./CONTRIBUTING.md) · [Security](./SECURITY.md) · [GitHub](https://github.com/ChrisChen667788/antifomo) · [ModelScope](https://modelscope.cn/models/haozi667788/antifomo)
