# Anti-FOMO Public Roadmap

**18 December 2026 · Commercial Workbench 2.193.2** includes [2.164–2.193](r17/README.md). The next decisions depend on a fresh retrieval cohort with fewer spurious answers, measured cost per accepted outcome and target-environment tests. CRM production writes, cross-device copies and organizational memory require separate evidence. The two deferred endurance runs remain separate. The [current film](media/frontline/README.md) uses synthetic cases.

**16 December 2026 · Commercial Workbench 2.163.3** follows the [first three R16 phases](r16/README.md). The [presales, search and public discovery review](r16/2.163.3/README.md) separates simulated work, real notices and release checks. 2.164–2.166 remain pending. Keep the local workflow operational with organizational memory disabled.

**Local-first commercial workbench · 13 December 2026.** [R15 execution plan and admission criteria](r15/roadmap.md) supersede the previous memory targets for 2.134–2.156. Work starts with project evidence review (2.141.1) and authorized list queries (2.147.1). LangGraph and the local ledger remain independent of optional organizational memory. The [offline board](r15/plan/index.html) and [CSV](r15/plan/backlog.csv) cover 46 planned releases across 23 business milestones. [Field decisions and handoffs](r15/practice.md) give examples for planning a first visit, checking readiness for a pilot, and handling changes in scope. The board includes eight fictional practice scenarios. The [delivery guide](r15/start.md) and [release-by-release tasks](r15/plan/execution.md) cover implementation, handoffs and acceptance scenarios. [Experiment results](r15/README.md).

**Commercial workbench · 13 December 2026.** The [three-arm synthetic trial](r14/README.md) covers sales, presales, delivery and service. The [earlier R14 plan](r14/roadmap.md) brings source selection, readable approval and permission checks forward. MemOS-assisted ranking remains opt-in. The [earlier trial](r13/README.md) compares the commercial branch baseline with the local 2.127–2.133 work.

**Next business milestones · 2.57–2.62.** Discover public procurement opportunities by industry or topic, verify the original notice and deliver candidates to the commercial team. [Version tasks and acceptance](r10/iteration-plan.md) · [Live pilot and known gaps](r10/README.md)

The R9 commercial milestones, **2.47–2.56**, connect signal changes and customer roles to tender response, delivery and weekly coordination. [Tasks and dependencies](r9/iteration-plan.md) · [Local verification](r9/README.md)

The **2.46.3 visual update** comes between business milestone 2.46 and the next feature release. It adds a consistent workspace mark, project navigation icons and an illustrated empty queue. [Implementation and screenshots](r8/2.46.3/README.md)

> **R8 implementation · 2.37–2.46.** The seven themes below now have ten local business milestones and twenty testable increments in the authenticated workbench. [Scope and sequence](r8/iteration-plan.md) · [Engineering verification and field acceptance](r8/README.md)

> **2026-11-27 · Commercial workbench layouts** — The R8 milestones use the [2.36.1 stable layout](r7/2.36.1/implementation.md) and the [2.36.2 opt-in layout](r7/2.36.2/implementation.md). [Earlier R6 evidence](r6/README.md) · [Outstanding field acceptance](r6/20261124-backlog-closure.md).

This page is the stable, repository-local companion to the [public roadmap issue](https://github.com/ChrisChen667788/antifomo/issues/1). It explains product direction in contributor-sized themes without treating a local implementation, demo fixture, or documentation update as production release approval.

Updated 2026-11-28. The [R5 iteration plan](./r5/iteration-plan.md) covers `2.12`–`2.21`. The [task register](./r5/tasks.json) maps each R4 work package to its successor. The [legacy capability contract](./r4/legacy-capability-contract.md) defines preservation tests for the six action cards, newcomer preparation, bid strategy and two-week plan.

The [WorkBuddy plan](./workbuddy-integration-plan-2026-09-18.md), [WeChat work packages](./wechat-incremental-ingestion-and-card-evidence-plan-2026-10-03.md), [deep comparison](./workbuddy-deep-dive-2026-09-18.md) and [marketing overhaul](./marketing-overhaul-2026-09.md) are historical design/research context. The 2.22–2.26 allocation is in the [R6 iteration plan](r6/iteration-plan.md), with older package identifiers preserved for traceability. `WX` and `R01–R10` are work-package identifiers, not separate release series. Current implementation and evidence labels remain in [Current product status](./current-product-status.md).

For the already completed development line, see the [Competitive Capability Observatory](./competitive-capability-observatory-v2.10.0.md), [reviewable decision contexts](./reviewable-decision-context-packets-v2.10.1.md), [artifact acceptance boundary](./artifact-acceptance-and-revision-diff-v2.10.2.md), the [2.10.6–2.10.8 evidence closure](./2.10.6-2.10.8-evidence-closure.md), the [2.10.9–2.11.8 control-plane closure](./2.10.9-2.11.8-control-plane-closure.md), and the [2.10.3–2.11.8 Agent landscape and governed iteration train](./competitive-agent-landscape-and-iteration-program-2026-08-31.md).

## Operating boundary

The recorded release baseline is `baseline_hybrid`; R4 does not change or revalidate it. Release promotion requires the applicable independent retrieval, human review, Office, visual, security, performance, recovery, and customer-acceptance evidence. A roadmap card answers *what the product should make reviewable next*; it never grants a release or an automation permission on its own.

R3 supplies the foundation for the locally implemented [R5 2.12–2.21 work](./r5/development-status.md). The team workbench supports service follow-up, quality measurement and a four-role pilot. Live CRM activation and expansion each have a separate acceptance gate. New team research uses CommercialRun and SQL LangGraph checkpoints under TaskEnvelope. Legacy ResearchJob queues are retained without retroactive certification, and single-machine recovery does not establish distributed queue guarantees. External-write integrations require permission, idempotency and `unknown`/manual reconcile handling; exactly-once external effects are not promised. A real pilot is an external acceptance dependency, not an automatic outcome of `2.21`.

The historical WorkBuddy bridge is a local export/CLI compatibility path whose legacy webhook conditionally checks signatures and directly executes supported exports. R3 denies unported legacy execution entrypoints in team mode. R4 preserves that boundary until each adapter uses the same trusted identity, policy and receipt path; it does not declare the historical bridge a universal approval system. New envelopes use `/api/task-envelopes`, preserving the existing task API namespace. Feature-flag rollback must keep authorization and tenant isolation in force.

All future latency, error-rate, recovery and benchmark thresholds are acceptance targets, not achieved guarantees or production SLAs. Manual vendor-page rechecks do not renew the machine source-monitor registry or clear stale-source issues.

Historical WX documents record `WX-0`/`WX-A` foundations and planned later work; they are not fresh branch or provider verification. All WeChat/public-account and desktop-collector tests are **deferred** at the user's request from 2026-10-30. The desktop agent stays disabled, and deferred checks cannot be counted as passing. Current source work prioritizes authorized official/public materials and manual imports.

## Next commercial workbench milestone

**2.36.2 has entered implementation in the authenticated workspace.** An explicit workspace rollout setting enables the candidate. The stable layout remains the default. The redesign connects the opportunity queue to lot-specific evidence, first-visit assignments, changes by procurement obligation, contractual follow-up and role-level evidence behind outcome metrics. Local engineering and human trial results are tracked separately. The seven themes below retain their order. [Implementation and verification](r7/2.36.2/implementation.md) · [Product decisions](r7/2.36.2/README.md) · [Tasks and acceptance](r7/2.36.2/delivery.md).

## Near-term public themes

| Theme | User outcome | Publicly inspectable scope | Evidence needed before it is called complete |
| --- | --- | --- | --- |
| Opportunity and procurement radar | Find relevant changes with a readable source, date and next verification step. | R3 registered sources, revision/span records and bounded refresh; R5 implements attachment byte revisions and human merge/split decisions. Authorized material is covered by local replay. | Per-source authorized samples, field/failure evidence and human walkthrough; WeChat checks remain deferred. |
| Evidence-backed research | Turn collected material into a report whose claims, source revisions, retrieval state, and delivery status can be inspected. | Report persistence, source lineage, version comparison, clarification/recovery, watchlists, and retrieval assurance. | Fresh source records, fixed-cohort evaluation, independent review, and the existing release gates. |
| Newcomer enablement and six action cards | Prepare who to meet, what to ask, what to bring and how to advance over two weeks. | Legacy card logic retained; R5 2.14.x implements team-scoped playbook revisions, visit preparation, basic bid strategy and idempotent Focus assignments. | Legacy semantic parity, team ACL/source/revision checks, save/retry/readback and real sales/SA task acceptance. |
| Delivery and service continuity | Transfer approved commitments into measurable delivery, follow-up and reusable experience. | Existing architecture/delivery compilers and follow-up comparison retained; 2.18 adds locally tested handover, acceptance and service packages. 2.19 links service cases and renewal candidates to that frozen delivery scope. | Traceable commitment-to-acceptance mapping, actual owner review, service baseline/diff and controlled integration receipts. |
| Multi-format intake | Keep one research workflow across web links, files, RSS/newsletters, and transcript-style sources. | Connector admission, parser/source diagnostics, deduplication, source taxonomy, and provenance-preserving imports. | Source-specific accuracy and failure evidence; licensed or private inputs remain outside the public demo unless explicitly authorized. |
| Governed agent execution | Support evidence-based advisory and coaching with bounded tools, budget and human decisions. | R3 TaskEnvelope/CommercialRun retained; R5 adds role conflict review, connector governance and offline harness/memory comparison. | The per-version contract in the [R5 plan](./r5/iteration-plan.md): fixed comparisons, cancellation/recovery, permission negatives, cost/latency and attributable acceptance. |
| Product-strategy observability | Make competitor claims, non-goals, roadmap decisions, and delivery reviews inspectable rather than silently changing product direction. | Official-source snapshot ledger, reviewable decision contexts, and HOLD-only acceptance/revision records. | Fresh first-party sources plus an attributable human decision; a stored source or template is not external acceptance. |

## How the public surfaces connect

`radar -> opportunity -> six-card preparation -> solution/bid -> delivery -> service/review -> knowledge reuse`

The [product surface map](./product-surface-map.md) and [R4 capability map](./r4/legacy-capability-map.json) document historical surfaces. The [R5 commercial workspace](./r5/README.md) at `/commercial/preview/r5` demonstrates the revised workflow with synthetic data. The R3 preview remains at `/commercial/preview`.

## Contribution slices

1. Start with an observable user outcome and a small route, component, API, or script boundary.
2. State whether the change is documentation, UI, backend, collector, or an evidence-only workflow.
3. Add a reproducible verification step. For collector work, include the route/fallback path and an expected diagnostic; for research work, include provenance and test expectations.
4. For `2.12`–`2.21` work, link the relevant [R5 version section](./r5/iteration-plan.md) and task ID, including the retained capability, feature flag, migration, rollback and evidence level.
5. For deferred `WX-0`–`WX-E` work, retain the [historical WeChat plan](./wechat-incremental-ingestion-and-card-evidence-plan-2026-10-03.md) reference, keep work-package and product-version status separate, and do not run its tests while the user's exclusion remains active.
6. Do not weaken release, evidence, permission, or fallback disclosure gates to make a demo look complete.

Current contributor-friendly items are kept in the [open-source backlog](./open-source-backlog.md). The public GitHub issues remain the source of truth for discussion and assignment; this page is the durable orientation layer for new readers.

## Status language

| Label | Meaning |
| --- | --- |
| `planned` | Direction is documented but code and evidence are not yet delivered. |
| `implemented` | Code and/or documentation exists in this checkout. It is not automatically production-approved. |
| `in progress` | The direction is accepted, but the bounded implementation or verification is unfinished. |
| `evidence-gated` | Code may exist, but outside evidence or human review is still required. |
| `customer-acceptance` | A named external reviewer/customer accepted a scoped artifact with version and receipt. This cannot be inferred from a local demo. |
| `defer` | The capability is intentionally not being enabled until its permission, safety, or verification design is accepted. |
