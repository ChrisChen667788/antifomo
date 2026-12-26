# Anti-FOMO

[Workbench 2.304](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/README.md) · [Classic 2.46.2](./docs/r5/team-quickstart.md) · [简体中文](./README.md)

[![Anti-FOMO · From first lead to final sign-off](./docs/media/workbench-2.304/cover-en.png)](./docs/media/workbench-2.304/cover-en.png)

**Keep the evidence with the deal.** Anti-FOMO is an open-source AI workspace for sales, presales, delivery and service. A teammate taking over can see what the customer asked for, what was signed, what is missing and who owns the next step.

[14 original screenshots](./docs/media/workbench-2.304/README.md) · [Run locally](#quick-start) · [Highlights](./CHANGELOG.md) · [Validation and limits](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r32/README.md)

You are on `main`, the classic edition. Switch branches for the screens below.

## What a new bid engineer could miss

The technical specification has 76 clauses. The acceptance spreadsheet adds three and a separate authorization file adds one. **Read just the specification and four requirements go unchecked.**

[![Filter three files, locate clause 74 and restore context](./docs/media/workbench-2.304/bid-review.gif)](./docs/media/workbench-2.304/bid-review.gif)

Reconcile all 80 clauses, filter to the three spreadsheet rows, then find `#74` in the specification. Clearing the filter keeps that clause in view. Read its neighbors and assign an owner to collect evidence. Finding a clause still leaves the review to the team.

[Static walkthrough](./docs/media/workbench-2.304/README.md) · [Bid checks](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/bids/README.md) · [Earlier 76-second film](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/frontline/film.mp4)

## What each teammate hands over

| Role | Decision | Handoff |
| --- | --- | --- |
| Sales | Is this notice worth pursuing? Who can introduce the budget owner? | Source notice, contact path, discovery questions and follow-up date |
| Presales | Which claims have evidence? Which need clarification? | Response, source location, owner and review result per clause |
| Delivery | Which version was signed? Is the site ready? | Accepted scope, return reasons and retest results |
| Service | Is support in scope? What could delay renewal? | Service terms, resolved tickets and open risks |

Coach a new rep by reviewing an introduction path. Ask a new delivery lead to explain a returned handoff using the signed scope. [Coaching](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/coaching/README.md) · [Service](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/service/README.md)

[![Approval and handoff in dark mode](./docs/media/workbench-2.304/english.png)](./docs/media/workbench-2.304/english.png)

Internal approval, customer signature, delivery acceptance and payment evidence have separate states. Approval does not send a quote. All examples use fictional projects, with source text preserved when changing languages.

## Where AI helps

- **Discovery.** Track authorized public sources by topic and exclusion terms. Verify notice amendments, deadlines and applicability before claiming a lead. Coverage depends on permissions and configuration.
- **Preparation.** Use project evidence and reviewed practices to draft questions, objection responses and requests for proof. People decide bid eligibility and sign off commitments.
- **Team knowledge.** The local library works independently. [MemOS](https://github.com/MemTensor/MemOS) for shared memory and Memmy for personal context are optional. Thanks to both open-source communities. [Offline and fallback tests](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/outage/README.md)

<a id="quick-start"></a>

## Run locally

For Workbench 2.304 use `commercial-workbench`, Node.js 22, npm and Python 3.11. Install in a fresh directory.

```sh
git clone --single-branch --branch commercial-workbench https://github.com/ChrisChen667788/antifomo.git antifomo
cd antifomo
python3.11 -m venv backend/.venv311
backend/.venv311/bin/python -m pip install -r backend/requirements.txt
npm ci
```

1. Use the [team setup commands](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r5/team-quickstart.md) to initialize an isolated database, create a workspace with separate role accounts and start the API.
2. In a second terminal at the repository root run `NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES='*' NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run dev`. Open [the workbench](http://127.0.0.1:3010/commercial). Use specific space IDs instead of `*` for a staged rollout.
3. New workspaces start empty. Register a permitted sample, claim a lead, plan a meeting and review as another role. [Configure model services](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/backend/README.md) separately.

[Classic 2.46.2](./docs/r5/team-quickstart.md) remains on `main` with visit cards, procurement corrections and delivery receipts. Use separate directories and databases.

## Architecture and evidence

Next.js serves desktop and mobile views. FastAPI enforces team and document access. LangGraph coordinates multi-step work and SQL records revisions. Check data permissions before enabling external providers. The walkthrough uses synthetic data and its duration is for presentation only.

[Validation](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r32/README.md) · [Controlled benchmark](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r17/capacity/README.md) · [Roadmap](./docs/public-roadmap.md) · [Contribute](./CONTRIBUTING.md) · [Security](./SECURITY.md) · [MIT](./LICENSE)
