# Anti-FOMO · An AI workbench for sales, presales, delivery and service

**Commercial Workbench 2.302.2**  Get the full source on `commercial-workbench`. Classic 2.46.2 remains a separate product line.

A new rep needs the budget owner. Presales needs to check a vendor letter against an amended tender. Delivery needs to know whether a rollout was included in the agreement. Anti-FOMO keeps the original clauses, customer replies, internal approvals and service records with the same deal so each person can see what to check next.

[简体中文](./README.md) · [Team setup guide](./docs/r5/team-quickstart.md) · [12 full-resolution screenshots](./docs/media/workbench-2.302.2/README.md) · [Engineering checks](./docs/r22/release/README.md) · [MIT license](./LICENSE)

## How the team hands work over

The new screenshots come from a local production build of 2.302.2 with synthetic project data. Open an image for the original resolution.

**Is lot 02 ready to bid?** Just two of five requirements have passed review. The vendor letter on page 18 is missing, the references need another reviewer and the warranty start date is unclear. Presales can trace each gap to its source, owner and due date.

[![Which letter is missing?](./docs/media/workbench-2.302.2/04-bid.png)](./docs/media/workbench-2.302.2/04-bid.png)

**Start the sales meeting with risk.** A filing due today, a pilot with only one customer contact and a bid missing evidence each have their own next step. Open the deal plan to see who supports the pilot and what to ask next.

[![Seven deals, one worklist](./docs/media/workbench-2.302.2/01-priorities.png)](./docs/media/workbench-2.302.2/01-priorities.png)

**How does a manager coach the first follow-up?** The rep only contacted operations. The reviewer spotted a second signature requirement. The revised plan brings in IT and separates who confirms the signatories from who checks log access. Both versions and the follow-up date stay with the deal.

[![What changed in the rewrite?](./docs/media/workbench-2.302.2/10-rewrite.png)](./docs/media/workbench-2.302.2/10-rewrite.png)

**What can sales take to a renewal meeting?** Service retests against the agreed threshold. A reviewer checks the measurements before sales accepts the evidence. Reopening the case invalidates the old receipt. The latency figures are fictional.

[![What did sales receive for renewal?](./docs/media/workbench-2.302.2/08-renewal.png)](./docs/media/workbench-2.302.2/08-renewal.png)

[12 full-resolution screenshots](./docs/media/workbench-2.302.2/README.md) · [English workflow](./docs/r21/global/README.md) · [Latest 50 milestones](./docs/r22/release/versions.md)

## What each teammate hands over

| Role | What the teammate does | What the next person receives |
| --- | --- | --- |
| Sales and sales operations | Subscribe to public sources using industry terms, synonyms and exclusions. Check the buyer, deadline and original notice. Separate policy eligibility from questions for the buyer. | An owned lead with its source and a concrete first-visit agenda. |
| Presales and solution architects | Break down eligibility, scoring and technical requirements by lot. Check competitor objections against reviewed material, record gaps and route the bid draft for independent review. | A response with source clauses, supporting materials and outstanding questions. |
| Delivery | Accept or return items against the frozen scope. Record sampling, remediation and retesting against the same revision. | A record of accepted commitments, unresolved conditions and who owns them. |
| Service and customer success | Check service commitments against tickets and adoption observations. Review outstanding risks with sales before the contractual notice window closes. | A renewal recommendation with evidence, dates and residual risk. |

A manager can run a deal review around a specific overdue item or missing proof. A product lead can follow a recurring request back to the individual accounts and projects that raised it.

## Teach a new teammate using one deal

- **Sales.** Pick an objective from six first-visit action cards, identify the buyer role, then record the actual reply and owner. A coach can flag a missed question and assign the next follow-up. [2.126 first-visit action cards](./docs/media/commercial-team-r12/sales-visit.gif) · [First-visit screen](./docs/media/commercial-team-r12/sales-visit.png) · [Coaching workflow](./docs/r7/2.30-2.32-sales.md)
- **Presales.** A tender clause requiring a permission audit report establishes what the buyer wants. The bidder needs separate evidence to claim compliance. The author can mark partial coverage, request proof and ask a second member to review before signing off. [Response editor](./docs/media/commercial-team-r12/presales-response.png) · [Competitor objection with evidence](./docs/r7/screens/competitor-objection.png)
- **Delivery.** Compare an incoming item with the frozen commitment. If a prerequisite is missing, return the item with a reason and an owner. The service team can read the resolution at handover. [Delivery acceptance](./docs/media/commercial-team-r12/delivery-acceptance.png) · [Customer success](./docs/media/commercial-team-r12/customer-success.png)

[![Full-resolution first-visit screen from the sales workspace](./docs/media/commercial-team-r12/sales-visit.png)](./docs/media/commercial-team-r12/sales-visit.png)

*The sales view for a first visit. Open the image at full size or use the gallery for the presales, delivery and service views.*

## Earlier product film and GIFs · 2.193.2

The film uses a synthetic project in 2.193.2. Seedance generated the opening and delivery dialogue. Hours, prices and test counts are illustrative. [Chapters, screenshots and GIFs](./docs/media/frontline/README.md)

[![From first lead to final acceptance · Play the film](./docs/media/frontline/poster.jpg)](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/film.mp4)

[76-second film](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/film.mp4) · [HD download](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/frontline/film.mp4) · [24s landscape](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/teaser.mp4) · [24s portrait](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/vertical.mp4) · [中文字幕](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/frontline/zh-CN.vtt) · [English VTT](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/frontline/en.vtt)

## Which two of eight leads deserve a closer look?

**Sales checks the source.** Two subscriptions produce 11 matches. Removing three duplicates leaves eight leads. Two deserve attention first. Another notice requires both software and hardware. Read the original clause before committing presales time.

[![Deduplication and bundled requirements](./docs/media/frontline/radar.gif)](./docs/r17/radar/README.md)

**Presales asks a specific question.** A vendor letter omits the lot number and expiration date. Attach a clarification to the clause, assign the missing evidence and check the signed wording before delivery starts.

[![Verify the letter and ask a clarification](./docs/media/frontline/proof.gif)](./docs/r17/presales/README.md)

**Delivery compares like with like.** In the same 50 checks, passes increase from 41 to 46. The target is 48. The team can identify the remaining gap and estimate the effort of an extra integration round.

[![Retest and scope estimate](./docs/media/frontline/verify.gif)](./docs/r17/delivery/README.md)

[Signed handoff](./docs/media/frontline/review.gif) · [Service shifts and account health](./docs/media/frontline/service.gif) · [24s loop](./docs/media/frontline/loop.gif) · [2.156.2 archive](./docs/media/handoff-film/README.md)

**Public 2.126 archive**　[Play the 80-second HD walkthrough in Mandarin](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4) · [Download MP4](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4) · [Chinese captions](./docs/media/commercial-team-r12/subtitles.vtt) · [Full-resolution UI gallery](./docs/media/commercial-team-r12/gallery.md)

## How it works

A monitoring worker collects from registered sources within a topic, time and page budget. It retains source revisions and collection progress. A research model can be configured for LangGraph-based research and drafting. A separate local role-advice workflow uses fixed tools to find relevant source passages. People decide whether to adopt a suggestion and whether a bid is ready to sign off.

Next.js presents role-specific views. FastAPI and SQL persist the opportunity, source revisions, decisions and handoffs. Reading evidence, signing off and exporting recheck access. Teams can optionally publish reviewed project experience to self-hosted MemOS. Memmy provides a separate optional path for personal context. [Architecture and implementation boundaries](./docs/current-product-status.md) · [Role-advice workflow](./docs/r8/materials.md)

## What was measured

**2.302.2 engineering evidence**  The recorded regression covers 1,787 backend, 540 frontend and 9 Node checks. Seven simulated roles exercised 17 checkpoints on one deal, including self-review rejection and invalidating a receipt after a case reopens. The 12 PostgreSQL repeats overlap with the suite. These checks do not measure staff time saved or win rate.

[Engineering checks](./docs/r22/release/README.md) · [Latest 50 milestones](./docs/r22/release/versions.md) · [Seven-role trial](./docs/r22/release/trial.json)

[2.218.2 Evidence](./docs/r18/README.md) · [2.243.2 Amendments](./docs/r19/README.md) · [2.246.2 Navigation](./docs/r20/README.md) · [2.252.2 Staffing](./docs/r21/README.md) · [2.302.2 Bids and coaching](./docs/r22/README.md)

**2.193.2.** [Isolated load tests](./docs/r17/capacity/README.md) reduced queries per signed download from 282 to 40. With four accounts on a local PostgreSQL instance, download P95 measured 89–93 ms over three runs. In [72 synthetic questions](./docs/r17/memory/README.md), plain hybrid retrieval found more procedures but suggested more irrelevant answers. Local search remains the default.

**2.163.3** · A [headless trial](./docs/r16/2.163.3-presales/README.md) took five control actions to record and assign a missing document, down from ten. [Search evaluation](./docs/r16/2.163.3-search/field.md) separates unseen questions from regression cases. [Public procurement replay](./docs/r16/2.163.3-radar/README.md) found 18 relevant and two irrelevant notices among 20 classified hits across two subscriptions and 249 distinct documents. One additional hit needs an attachment. The cost estimate uses assumed review times. No conversion or human productivity gains were measured.

### Historical 2.126 results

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

## Acknowledgements

**Local by default.** The commercial workbench runs without MemOS. New teammates can look up approved procedures for the current project and verify sources before acting. External recall requires explicit opt-in. [Offline and failure tests](./docs/r15/outage/README.md) · [Organization memory evaluation](./docs/r15/README.md) · [2.134–2.156 implementation plan](./docs/r15/roadmap.md) · [Offline board](./docs/r15/plan/index.html) · [46 tasks (CSV)](./docs/r15/plan/backlog.csv)

Thank you to the **MemTensor/MemOS** maintainers and open-source contributors. Anti-FOMO’s optional project-memory adapter uses the self-hosted MemOS Product API to write approved experience and retrieve matching IDs. Its local plugin also informed our evaluation of reusable sales, presales, delivery and service skills. In Anti-FOMO, a skill card keeps the steps, when to stop and what to hand over alongside the source revision the team reviewed. [MemOS on GitHub](https://github.com/MemTensor/MemOS) · [Integration and evaluation](./docs/r13/memos/README.md)

[Contributing](./CONTRIBUTING.md) · [Security](./SECURITY.md) · [GitHub](https://github.com/ChrisChen667788/antifomo) · [ModelScope](https://modelscope.cn/models/haozi667788/antifomo)
