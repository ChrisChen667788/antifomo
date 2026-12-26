# Anti-FOMO · An AI workbench for sales, presales, delivery and service

A new rep needs the budget owner. Presales needs to check a vendor letter against an amended tender. Delivery needs to know whether a rollout was included in the agreement. Anti-FOMO keeps the original clauses, customer replies, internal approvals and service records with the same deal so each person can see what to check next.

| Product line | Where to start |
| --- | --- |
| **[Commercial Workbench · redesigned edition 2.302.2](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/README.en.md)** | Choose the `commercial-workbench` branch for topic monitoring, per-lot bid responses, delivery evidence and renewal planning. |
| **Classic edition 2.46.2 · current default branch** | Start here for the original first-visit cards, procurement amendments and delivery handover. [Classic setup guide](./docs/r5/team-quickstart.md) |

[简体中文](./README.md) · [Redesigned edition and setup](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/README.en.md) · [MIT license](./LICENSE)

## Inside Commercial Workbench 2.302.2

[12 full-resolution screenshots](./docs/media/workbench-2.302.2/README.md) · [Team setup guide](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r5/team-quickstart.md) · [Engineering checks](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/release/README.md) · [Latest 50 milestones](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/release/versions.md)

The new screenshots come from a local production build of 2.302.2 with synthetic project data. Open an image for the original resolution.

**Is lot 02 ready to bid?** Just two of five requirements have passed review. The vendor letter on page 18 is missing, the references need another reviewer and the warranty start date is unclear. Presales can trace each gap to its source, owner and due date.

[![Which letter is missing?](./docs/media/workbench-2.302.2/04-bid.png)](./docs/media/workbench-2.302.2/04-bid.png)

**How does a manager coach the first follow-up?** The rep only contacted operations. The reviewer spotted a second signature requirement. The revised plan brings in IT and separates who confirms the signatories from who checks log access. Both versions and the follow-up date stay with the deal.

[![What changed in the rewrite?](./docs/media/workbench-2.302.2/10-rewrite.png)](./docs/media/workbench-2.302.2/10-rewrite.png)

## Earlier demos and public-source checks

**Archive · 2.156.2**  The film and GIFs follow an audit report through four roles in a fictional project. [Chapters, six GIFs and original screenshots](./docs/media/handoff-film/README.md)

[![How do we test what we promised in the bid? Watch the Anti-FOMO film.](./docs/media/handoff-film/poster.jpg)](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/handoff-film/film.mp4)

[Watch the 83-second film in Mandarin](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/handoff-film/film.mp4) · [Download MP4](https://raw.githubusercontent.com/ChrisChen667788/antifomo/main/docs/media/handoff-film/film.mp4) · [20s landscape](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/handoff-film/teaser.mp4) · [20s vertical](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/handoff-film/vertical.mp4) · [Chinese VTT](https://raw.githubusercontent.com/ChrisChen667788/antifomo/main/docs/media/handoff-film/zh-CN.vtt) · [English VTT](https://raw.githubusercontent.com/ChrisChen667788/antifomo/main/docs/media/handoff-film/en.vtt)

**Three decisions to practice on a first deal.**

- [Prepare for the first meeting](./docs/media/handoff-film/visit.gif) — Who can sign the authorization and when can we get it?
- [Check the evidence](./docs/media/handoff-film/proof.gif) — Does the evidence actually support the claim?
- [Retest the fix](./docs/media/handoff-film/verify.gif) · [Review commitments before renewal](./docs/media/handoff-film/review.gif) — Which access event was missed and what do we still owe the customer?

[![From the original notice to lead ownership and handoff](./docs/media/handoff-film/radar.gif)](./docs/media/handoff-film/radar.gif)

[Look up approved guidance and verify the source](./docs/media/handoff-film/learn.gif) · [Animated title](./docs/media/handoff-film/loop.gif)

**Public-source trial.** On December 2, 2026, two bounded rounds read four procurement notices published by the Shenzhen Healthcare Security Bureau. One digital-platform design consultancy inquiry entered the queue for sales review. The buyer stated a CNY 201,200 budget cap. Eleven links remained unscanned. [Original notice](https://hsa.sz.gov.cn/xwzx/zfcg/content/post_13092187.html) · [Evidence screenshot](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/evidence.png) · [Run details](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/commercial-team-r12/evidence.md)

[![Public procurement and engineering test report](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/evidence.png)](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/evidence.png)

```sh
git clone --branch commercial-workbench --single-branch https://github.com/ChrisChen667788/antifomo.git
```

## Classic edition · current default branch

[![Tour of the running Chinese-language workbench showing signal search, a first-visit agenda, a tender amendment and a delivery sign-off](./docs/media/commercial-team-workflow.gif)](./docs/media/commercial-team-workflow.mp4)

*Tour assembled from authenticated workbench screenshots using synthetic project data.* [Open the MP4 to pause or enlarge a screen](./docs/media/commercial-team-workflow.mp4)

### How a deal moves between roles

| Stage | What the team does | What the next person receives |
|---|---|---|
| Qualify a signal | Sales searches authorized procurement notices by buyer, region and industry terms, saves repeat searches and checks policy eligibility where relevant. | A sourced opportunity, the conditions already checked and questions worth taking to the buyer. |
| Plan the first meeting | Sales and presales choose topics from the project's action cards, prepare questions and record answers after the visit. | Buyer-confirmed facts and open items, each with an owner and a due date. |
| Respond to a tender | Presales compares requirements before and after an amendment for the affected lot. Each claim in the brief can cite a particular source revision and passage. A colleague reviews it. | A brief with retrievable citations, a list of missing documents and a disposition for each change. |
| Hand over to implementation | Presales picks an item in the frozen scope and lists the supporting materials and outstanding conditions. Delivery can accept or return it with a reason. | The accepted handoff revision, the correction history and any conditions that still need the buyer's confirmation. |
| Prepare for renewal | Service checks the contract, follow-up date and customer feedback against a case. Service and sales record their own actions. Product owners can drill into repeated gaps by customer and opportunity. | A sales follow-up with service context and an evidence trail for decisions to schedule, validate or defer a product request. |

[Lot amendment](./docs/r8/acceptance/screens/lot-impact.png) · [Delivery handoff](./docs/r8/acceptance/screens/delivery-manifest.png) · [Renewal readiness](./docs/r8/acceptance/screens/renewal-readiness.png)

### A first deal for a new team member

Give a new account executive, solution architect and delivery engineer separate logins to the same training project. In the synthetic procurement example, lot 01 has been terminated and lot 02 still needs the proposed product's authorization letter. Each person has a concrete standard to meet.

1. **Sales can run a focused first meeting.** Read the lot 02 clause and decide which buyer role can clarify the authorization requirement. Six action cards cover buyer engagement, solution differentiation, timing, visit sequence, partner coordination and a two-week plan. Choose what matters for this visit. Afterwards, ask the solution architect to find the recorded answer, owner and date from their own account. [Visit agenda](./docs/r8/acceptance/screens/visit-agenda.png)
2. **Presales can defend a claim.** Cite the clause for the exact lot, identify the material already available and leave any gap open. A competitor objection can stay pending until there is supporting evidence. A second person should be able to trace each supported claim in the brief and identify what to ask the buyer. [Lot and first-visit example](./docs/r7/2.36.2/implementation.md) · [Competitor objection](./docs/r7/screens/competitor-objection.png)
3. **Delivery can tell whether a handoff is ready.** Check the frozen scope, materials and outstanding conditions. If something is missing, return the item with a specific reason. After correction, accept the revised handoff. A colleague can then reconstruct which commitment was handed over and who accepted it. [Handoff workflow](./docs/r8/revenue.md)

The newcomer exercise records questions missed during a first-visit rehearsal. The trainee or coach can choose a missed question, write how they would ask it, identify who can answer it, and assign an owner and deadline. The owner sees the follow-up in their own action list. [Newcomer exercise and coaching workflow](./docs/r7/2.30-2.32-sales.md)

In a team pilot, compare time to independent completion for similar tasks by role, reasons for rework and missed items. Keep cases where assisted work took longer. [Role-level measurement method](./docs/r7/README.md)

### Where AI and automation help

- **Prepare research for a customer conversation.** With a research model configured, the team can draft research and solution materials around authorized evidence, candidate approaches and questions to validate. A formal report that meets the evidence requirements can supply the action cards for a visit. When evidence is thin, the next job is to gather it. [Research and commercial capabilities](./docs/current-product-status.md)
- **Find the next clause to check.** Within an opportunity, the role-advice tool shows the steps taken, the passage found and the proposed follow-up. The current executor uses one or two fixed local tool steps to read the opportunity and find a role-relevant clause. The assignee can cancel or adopt the suggestion. Adoption creates one dated follow-up. [Execution and evidence rules](./docs/r8/materials.md)
- **Carry judgments across a team.** The brief keeps supported claims and open questions distinct. A colleague can approve, return or export the reviewed version. In an isolated run, sales approved only the first of two email passages, presales retrieved that signal, sales opened the opportunity and drafted the brief, and presales reviewed it. The downloaded file retained the source URL and revision and omitted the unselected passage. [Read the exported sample brief in Chinese](./docs/r8/acceptance/brief-example.txt)

### Quick start

Use Node.js 22, Python 3.11 and npm. Install the dependencies in a separate checkout.

```sh
git clone https://github.com/ChrisChen667788/antifomo.git
cd antifomo
python3.11 -m venv backend/.venv311
backend/.venv311/bin/python -m pip install -r backend/requirements.txt
npm ci
```

Follow the team setup guide to provision a trial database, migrate the schema, create a workspace and role accounts, and start both services. Open `http://127.0.0.1:3010/commercial`. A fresh workspace starts empty. Register an authorized synthetic notice, open an opportunity and pass one follow-up between roles. The walkthrough and exported sample are available without installation. [Team setup commands](./docs/r5/team-quickstart.md) · [Research providers and optional services](./backend/README.md)

### Engineering and verification

The frontend uses Next.js and TypeScript, with FastAPI on the backend. Research workflows support LangGraph orchestration. The team workspace persists opportunities, source revisions, decisions and action receipts in SQL. It rechecks source permissions when accessing original evidence, exporting a brief or reading historical records. Optional MemOS and Memmy adapters support private recall and reviewed sharing. [Code and surface map](./docs/product-surface-map.md) · [Implementation scope](./docs/current-product-status.md)

This repository includes ten commercial milestones from 2.37 to 2.46, with twenty increments. Both the default and opt-in interfaces completed all twenty authenticated workflows in isolated browser runs. The commercial regression passed 954 backend tests, 194 frontend tests and nine tests across two Node test groups. The examples use synthetic projects. Time to proficiency, staff time saved and win-rate impact still require real-team trials. [Milestones and screenshots](./docs/r8/README.md) · [Authenticated browser results](./docs/r8/acceptance/stable-r8.json) · [Regression results](./docs/r8/acceptance/commercial-regression.json)

[Public roadmap](./docs/public-roadmap.md) · [R5 opportunities and delivery](./docs/r5/README.md) · [R6 role collaboration](./docs/r6/README.md) · [R7 coaching and fulfilment](./docs/r7/README.md) · [Contributing](./CONTRIBUTING.md) · [Security](./SECURITY.md)

Source mirrors · [GitHub](https://github.com/ChrisChen667788/antifomo) · [ModelScope](https://modelscope.cn/models/haozi667788/antifomo)
