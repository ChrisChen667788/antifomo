# Changelog

## Commercial Workbench 2.193.2 · 2026-12-18

- [30 business milestones](docs/r17/README.md) cover monitored opportunities, lot-specific clarifications, reviewed handoffs, repeated acceptance checks and service shifts.
- Owners can filter weekly work across pages and export a count-only meeting summary after the visible scope is checked again. Sandbox CRM receipts stay separate from production review.
- [Search comparisons](docs/r17/memory/README.md) keep local methods as the default. The three requests for customer originals that initially returned unrelated method cards now stop before retrieval.
- [Capacity](docs/r17/capacity/README.md) records initial failures and the subsequent scoped download optimization. The [new film](docs/media/frontline/README.md) uses actual UI captures with synthetic data and two original scenes with native audio.

## Commercial Workbench 2.163.3 · 2026-12-16

- Presales can record missing evidence and assign a follow-up in one transaction. Lot checks, blocking items and signing review share the same evidence context. Long references are checked across both export templates.
- Local search distinguishes requests for methods from record lookups and operational instructions. [Unseen questions and regression](docs/r16/2.163.3-search/field.md).
- Added bounded procurement pagination, a new opt-in AI and software topic preset and screening cost estimates. [Public sample and denominators](docs/r16/2.163.3-radar/README.md).
- [R16 milestones through 2.163.2](docs/r16/README.md) and [2.163.3 verification](docs/r16/2.163.3/README.md) document the scope of this branch. Classic releases are independent.

## Earlier commercial development

### Commercial workbench R15 · local project experience

Assessments default to approved local project procedures. Source and review checks run in batches and repeat after provider calls. Added exact-source review, single-use external search, feedback retry deduplication and optional Product add/search modes. [Synthetic results](docs/r15/README.md) and [milestones](docs/r15/roadmap.md) distinguish tested components from release approval.

### Commercial workbench R13 (2.127–2.133)

The commercial branch adds scoped bid clarification lookup, recoverable review forms, opportunity first visits, radar triage, signed commitments for delivery and Chinese PDF validation. The ten-account synthetic pilot, reproducible measurements and revised business milestones are documented in [the R13 evaluation](docs/r13/README.md) and [the iteration plan](docs/r13/roadmap.md).

Project experience now accepts role-specific procedures with a source revision, stop conditions and handoff instructions. Narrowing a source to an approved URL path also removes access to memories that cite material outside that path. See the [four-role evaluation and MemOS comparison](docs/r13/memos/README.md).

### R3-M1 commercial workbench (2.12–2.14 development milestones)

- Added trusted team identity/ACL, versioned organization configuration, source-bound draft review, and durable LangGraph stages with SQL checkpoints, lease fencing, budgets and unknown-outcome reconciliation. Legacy execution routes are denied in team mode.
- Added scoped source registration, bounded collection, original/revision/span evidence, static procurement/policy templates, watchlists, source feedback and visible failure health.
- Added stable customer accounts, controlled merge/undo, human-owned opportunity stages/actions, evidence-linked rule diagnosis, replayable priority intervals, procurement corrections and the today queue.
- Added optional Memmy personal recall and MemOS reviewed shared-experience adapters. Explicit private configuration, source/actor scope, revocation and approved export apply; adapters stay disabled by default. Real-provider effectiveness is unmeasured.
- Added 0042–0045 expand-only migrations, isolated SQLite/PostgreSQL checks and synthetic browser/API loops. Detailed results and limits are in `docs/r3/acceptance-2.14.md`; package version and release state are unchanged.
- Added `check:commercial`, which excludes WeChat-related tests per the user's 2026-10-30 instruction and keeps desktop automation off.

### 2.12.0 PR-A Task Envelope schema/state subset

- Added an expand-only Task Envelope schema with append-only approval records, digest-chained receipts, versioned model profiles, explicit budget/scope digest binding, global idempotency protection, revocation epochs, and guarded state transitions.
- Added `POST /api/task-envelopes`, configured single-user-owner reads, approval, cancellation, and reconciliation endpoints. PR-A records proposals and caller-supplied approval assertions but has no identity/permission policy, exposes no execution endpoint, creates no legacy `WorkTask`, and sends no callback.
- Added Alembic revision `20261001_0040`; its no-op downgrade retains envelope, approval, receipt, and model-profile evidence. The reserved execution flag defaults off but does not gate the current proposal/control API.
- Added replay, cross-user, digest-change, expiry, scope, budget, revocation, append-only, API, and stamp/schema-drift migration tests, including 100 concurrent submissions of one idempotency key.
- Kept `ANTI_FOMO_TASK_ENVELOPE=0` by default. The existing WorkBuddy webhook, `/api/tasks` write path, and Focus Assistant action path remain legacy direct-execution callers until PR-B/PR-C compatibility work is complete; this subset is local implementation evidence, not a completed 2.12.0 release, trusted human authorization, or production authorization.

### 2.10.5 Office evidence receipts

- Added immutable receipts binding a 2.10.2 artifact revision to DOCX/PPTX SHA-256, OpenXML validation, Office-exported PDF SHA-256, and page-level render hashes.
- Added optional Microsoft Word/PowerPoint exported-PDF evidence ingestion; the server independently validates and renders the PDF while retaining `rendered_unreviewed` rather than human acceptance.
- Added the Office evidence API and workspace panel with strict file limits, path/media validation, digest-based idempotency, and local-only storage references.
- Kept artifact acceptance and release status at `HOLD`/`blocked`; local Office opening and rendering do not establish reviewer identity, customer acceptance, or production authorization.

### 2.10.0-2.10.2 product-strategy evidence and HOLD-only artifact-review line

- Added a first-party-source Competitive Capability Observatory that keeps vendor claims, local implementation state, proposed roadmap decisions, and blocked release evidence separate.
- Added explicit, idempotent Reviewable Decision Context Packets for the four `build` / `integrate` / `defer` cards, while retaining TRAE autonomous IDE execution and QClaw instant-message device execution as explicit non-goals.
- Added 2.10.2 delivery-artifact acceptance drafts bound to context-packet/source digests, immutable initial revision snapshots, and field-level before/after diffs.
- Kept every 2.10.2 artifact in `HOLD`/`blocked`: Office openability, visual render/layout, and attributable human-acceptance evidence are intentionally not synthesized, read, or claimed by the new control plane.
- Preserved the current production and release boundary: no auto acceptance, execution, or release approval; no change to `baseline_hybrid`; existing release readiness remains blocked.

### 2.8.1-2.9.5 retrieval evidence-operations line

- Added 15 fail-closed evidence-operations rounds after retrieval assurance: immutable evidence envelopes, artifact inventory and lineage, freshness and chronology, role separation, full-review coverage, actual reranker preflight, shadow/drift operations, incident closure, revocation acknowledgement, evidence-package digest, independent audit handoff, and release-readiness bridging.
- Added a read-only Research Center/API control plane for the operations chain plus non-destructive pending templates for incident registers, revocation records, and audit handoff. Existing human-authored artifacts are never overwritten.
- Added a second release-readiness gate that reads the operations snapshot. It cannot promote a retrieval candidate or change the `baseline_hybrid` production default.
- Kept release promotion blocked: fixture coverage proves the contract only. Real independent review, approval, shadow/drift runtime evidence, incident closure, revocation confirmation, audit handoff, Office/visual proof, and inherited external gates remain outstanding.

### 2.6.6-2.8.0 retrieval assurance and controlled-promotion line

- Added a fixed-evidence digest for local industry-knowledge retrieval A/B. Persisted snapshots, complete-report reviews, approvals, shadow runs, and drift checks must bind the same dataset, knowledge-base generation, and retrieval result; tampered or old review evidence is rejected.
- Added 15 fail-closed assurance rounds for cohort coverage, per-case failure localization, paired complete-report review and significance, latency/cost limits, actual Cross Encoder provenance, candidate governance, separated human approval, controlled shadow, drift, rollback, audit chain, and release-readiness aggregation.
- Added Research Center/API/CLI visibility and non-destructive templates for approval, shadow, and drift evidence. A `promote` recommendation never changes `baseline_hybrid`, and human-authored evidence is never overwritten.
- Kept release promotion blocked: the current local 12-case run is partial, real Cross Encoder proof, independent complete-report review, approval, shadow, drift, Office, visual, and existing external acceptance evidence remain outstanding.

### 2.5.1-2.6.5 assurance command center line

- Added a read-only Research Assurance snapshot and Research Center panel that evaluate historical payload compatibility, source topology, entity roles, claim coverage, delivery truth, low-quality remediation, clarification recovery, model fallback truth, cost coverage, reranker adoption, cross-industry samples, independent review, calibration, visual/Office evidence, and durable job state.
- Connected the 15-round program to release readiness as `assurance_program`. It reads persisted reports and artifact files but never writes reviewer decisions, calibration results, customer acceptance, or visual approval.
- Kept release promotion blocked whenever real review, calibration, customer acceptance, current-version screenshots, Office baselines, or sufficient cross-industry samples are absent.

### 2.3.2-2.5.0 field-test quality recovery line

- Added role-bearing entity truth and source-topology admission before ranking: external benchmarks, historical context, unsafe URLs, and tender boilerplate cannot become local target-account proof.
- Added a single delivery-truth contract that drives readiness, formal export eligibility, commercial-section confidence, clarification, and the result-first UI.
- Added verified account-pursuit cards, buyer/bid engineering, and customer architecture traceability that separates facts, assumptions, benchmarks, and recommendations.
- Added 2.5.0 calibration artifacts for 100 quality audits, topology-qrel digests, fixed-evidence model/prompt A/B, and three customer-side acceptance samples. The release remains blocked until real independent evidence is supplied.

### 2.2.1-2.3.1 clarification and research-experience line

- Added stable user interaction states, bounded recovery, near-threshold evidence-bounded drafts, structured clarification packets, and fail-closed formal export rules.
- Added typed clarification answers, URL/text/file supplementation, accepted-source snapshot reuse, parent/child job lineage, idempotent continuation, and bounded delta retrieval.
- Reworked the Inbox research result around a plain-language recovery card, progressive disclosure, retained-work messaging, provenance labels, and collapsed operator diagnostics.
- Added feedback capture plus clarification conversion, stale recovery, replay, provenance, formal-bypass, cross-industry, and time-to-result metrics.
- Added `/api/research/experience/readiness` to aggregate the human-in-the-loop acceptance contract into global release readiness.
- Preserved release truth: the engineering paths are implemented and tested locally, while the required real cross-industry tasks, human feedback, independent expert review, customer acceptance, and final Office/visual/security evidence remain blocked.

### 2.0.1-2.0.6 release-program development line

- Added idempotent, preview-first activation of existing knowledge entries and completed research jobs into provenance-bound Decision Notebooks.
- Added server-owned calculators for 13 retrieval, parser, formal-document, Claim compiler, report quality, entity authenticity, permission, Skill security, cross-artifact, Office/visual, performance/cost, and recovery/audit suites.
- Added append-only `DecisionValidationRun` evidence records and reversible Alembic revision `20260716_0027`; external suites require reviewer separation, attestations, reviewed time, and raw artifact URIs.
- Added SHA-256 chained audit export, latest-run milestone aggregation, a non-destructive reliability probe, CI-oriented CLI commands, and a `2.0.6-development` release-readiness gate.
- Aligned the concurrency runner with the 2.0.6 `20/500`, P95 `2.5s`, and error-rate `1%` contract, added Decision Studio endpoints and validation-input export, and made local load/recovery smoke ineligible for production release evidence.
- Removed the knowledge-commercial dashboard cache stampede by sharing one content-signature build across concurrent requests and caching the assembled dashboard; the real local `20/500` rerun improved from 491 successes and 10.583s P95 to 500 successes and 690ms P95.
- Hardened the historical Alembic chain for SQLite recovery: JSONB now degrades to JSON, default removal is dialect-aware, foreign-key changes use batch mode, and a fresh database can upgrade through `20260716_0027`, downgrade to `0026`, and upgrade again.
- Extended `/studio` with existing-data activation and a six-version release console that separates locally implemented capability from acceptance status.
- Kept commercial promotion blocked: automated fixtures do not replace 300 human qrels, 100/100 independent review, expert calibration, security review, Office/visual approval, production load/recovery evidence, or customer acceptance.

### 2.0.0 Decision Studio development line

- Provisioned the real `BAAI/bge-m3` SentenceTransformer runtime with configurable Hugging Face Hub/Xet cache roots, external-volume mount validation, MPS device selection, conservative batching, and model-control-plane visibility; model files remain outside the repository and Python virtual environment.
- Added a source-scoped Notebook with native text/HTML/OOXML parsing, structured `pypdf` extraction, optional Docling adaptation, immutable source revisions, passage locators, real SentenceTransformer embeddings, strict semantic mode, and explicitly labeled lexical degradation.
- Added versioned Chinese government/enterprise feasibility, project-proposal, and solution-document policy packs; every formal-document field now has an explicit state, and assumptions plus deterministic calculations retain complete input lineage.
- Added a Claim dependency graph with current-revision/trusted-source validation, cycle rejection, cross-claim fact conflict detection, bounded section compilation, dependency hashes, and incremental section rebuild.
- Added Knowledge Spaces, owner/editor/reviewer/viewer ACL, source owner/expiry trust, review threads, connector fingerprints, allowlist dry-runs, and controlled MCP action/permission sandboxing with network disabled by default.
- Added an immutable governed Skill registry with HMAC signatures, license and permission admission, quarantine, benchmark evidence, approval, dry-run, built-in execution, and blocked unsigned or over-privileged packages.
- Added evidence-bound executive briefs, mind maps, data tables, slide outlines, infographic specs, and audio scripts with shared Claim/source-revision lineage, stale propagation, and cross-artifact consistency checks.
- Added `/api/decision-studio`, the `/studio` operational workspace, a reversible `20260716_0026` migration, Decision Studio model-control-plane visibility, and aggregate `2.0.0-development` readiness that inherits the existing blocked human/customer/Office/visual gates.
- Kept commercial promotion blocked: 300-query human qrels, real expert calibration, three-industry blind evaluation, customer acceptance, production Skill signing/benchmarks, and final visual/Office/security evidence remain external gates.

## 1.9.1+20260713 - 2026-07-13

- Added a machine-readable proof-of-architecture checklist for API/data contracts, representative flows, capacity and cost, threat modeling, access boundaries, failure recovery, observability, rollback, and customer confirmation.
- Added an executable minimum vertical simulator and digest-verified artifact covering medical, financial-services, and tourism reference scenarios with eight checks per scenario.
- Split customer-facing confirmed evidence from internal assumptions, limitations, disputes, and pending validation; reference fixtures are explicitly excluded from customer acceptance claims.
- Connected architecture failures, machine execution evidence, human conclusions, correction rounds, artifacts, and operator commands to release readiness.
- Kept promotion blocked because real three-industry blind review and customer acceptance artifacts remain pending even though the deterministic engineering suite passes.

## 1.9.0+20260713 - 2026-07-13

- Added measurable QAW quality-attribute scenarios, ATAM utility-tree findings, and three-option baseline/pilot/target ADRs with owners, due dates, rollback conditions, evidence, and validation actions.
- Added C4 context, container, component, dynamic, and deployment views plus cloud-neutral Well-Architected and NIST AI risk checks.
- Added complete requirement-to-capability/component/data/interface/deployment/risk/test traceability and a zero-orphan-component gate.
- Degraded evidence-light solutions to workshop questions and validation plans instead of presenting unverified architecture choices as confirmed facts.

## 1.8.4+20260713 - 2026-07-13

- Centralized topic-mismatch, minimum-evidence, and unsupported-critical-claim score caps at 20, 40, and 59 across quality, evaluation, readiness, and solution delivery.
- Added a 100-case primary expert-review workflow with a stratified 30-case second blind review, reviewer separation, disagreement arbitration, attestations, and content digests.
- Added expert five-dimension scoring, inter-reviewer agreement, automatic-judge bias, hard-cap violations, and human-undeliverable recall calibration with a 95% release threshold.
- Exported the honest pending `100+30` calibration artifact; no reviewer identity, score, decision, arbitration, or approval was synthesized.

## 1.8.3+20260713 - 2026-07-13

- Replaced one-shot report drafting with an auditable question-tree flow that assigns accepted evidence to six first-level research questions and triggers bounded, question-specific corrective retrieval for coverage gaps.
- Added an atomic claim/evidence ledger and enforced citation gate with 100% critical-claim coverage, 90% overall completeness, 95% support, conflict detection, and traceable claim/source IDs.
- Made solution delivery fail closed when either the evidence gate or citation gate fails; blocked work now returns only evidence gaps and remediation actions instead of a formal blueprint, feasibility report, proposal, or client deck.
- Added evidence-governance diagnostics to report APIs, Markdown exports, the research UI, quality/readiness scoring, and the aggregate release-readiness gate.
- Kept release promotion blocked because the checked-in 100-case independent-review artifact is still pending; automated evidence tests do not replace an independent reviewer.

## 1.8.2+20260713 - 2026-07-13

- Added a structured research scope contract for industry, region, time, subjects, task type, exclusions, and methodology routing.
- Added per-source accepted/ambiguous/rejected admissions with stable reasons, question bindings, source-tier/domain accounting, and deep-mode minimums of 8 accepted sources, 3 official sources, 5 independent domains, and 80% question coverage.
- Added medical and financial methodology routing, scope-namespaced runtime retrieval, persistent-index and archive isolation, and cross-industry source rejection.
- Added an evidence-gap report path that stops before model generation and rejects the known Shanghai medical-AI/Codex hard negative while preserving a positive eight-source medical fixture.
- Added hard quality/readiness caps for topic mismatch, minimum-evidence failure, and citation failure so aggregate scores cannot promote an invalid report.

## 1.8.1+20260713 - 2026-07-13

- Added the aggregate release-readiness API and research-center panel for system health, research diagnostics, low-quality audit, independent review, visual/Office evidence, operator commands, and release artifacts.
- Added deterministic stability smoke checks, safe low-quality repair with SQLite backup, and visual-baseline/Office roundtrip manifest aggregation.
- Reduced the live unresolved low-quality queue to 6/68 (8.8%) with zero invalid payloads; stability and machine visual/Office gates pass.
- Preserved an honest blocked release state for the pending 0/100 independent review instead of synthesizing reviewer metadata, attestations, or approval decisions.

## 1.8.0+20260622 - 2026-06-22

- Started the `1.8.0` professional-report quality line and inserted it ahead of later generic delivery-export work.
- Split delivery scoring into structural and semantic dimensions, adding deterministic content-hygiene and claim-to-evidence traceability metrics.
- Added semantic hard caps so webpage/navigation contamination fails delivery review and structure-only documents without concrete evidence anchors cannot receive pass status.
- Added regression coverage for the previous false-high-score failure mode, contaminated delivery content, and traceable strong claims.
- Added a versioned claim/evidence ledger with stable claim, evidence, and issue IDs; typed support/conflict/background/validation relationships; and high-confidence evidence coverage gates.
- Added entity-role consistency checks and normalized numeric comparison across CNY units, periods, and percentages; conflicting non-scenario values now block delivery pass status.
- Exposed the ledger in solution-pack APIs, Markdown exports, formal feasibility/proposal appendices, and the research delivery summary UI.
- Added the P0.3 semantic challenger with stable `sch_*` issue IDs for scope drift, cross-section entity/numeric conflicts, source contamination, unsupported high-confidence claims, template placeholders, and golden-sample alignment gaps.
- Added versioned, de-identified real-project-style delivery golden samples for government AI service-center, tourism AIGC guide, and smart-manufacturing quality-platform scenarios, plus regression tests for scope drift, cross-section conflicts, and unsupported strong claims.
- Exposed semantic-challenger status, scores, blocking issues, and golden-sample alignment in solution-pack APIs, Markdown exports, formal feasibility/proposal appendices, and the delivery summary UI.
- Added P1.1 dedicated document compilers for solution design, consulting reports, project proposals, and feasibility studies, each with distinct section logic, assumptions, validation actions, quality gates, and Markdown output.
- Routed solution-pack outlines and formal feasibility/proposal Word/PDF exports through the dedicated compiler outputs while preserving legacy outline/API compatibility and supplemental evidence sections.
- Added the P1.2 quantitative decision model with weighted alternatives, tender scoring response matrix, three-scenario CAPEX/OPEX/TCO/benefit/NPV/IRR/ROI/payback calculations, and sensitivity variables.
- Routed the quantitative model into solution-pack APIs, Markdown exports, formal feasibility/proposal appendices, TypeScript contracts, and the research delivery summary UI while keeping missing finance inputs as explicit assumptions instead of fabricated numbers.
- Added a source-backed real-business golden sample gate for 2026 Shanghai medical AI, 2026 Shanghai culture-tourism AI, and 2026 Yangtze River Delta government AI opportunity themes.
- Registered the three real-business themes as semantic-challenger golden samples and added deterministic validation covering source integrity, four document compilers, P1.2 no-amount finance degradation, and P0.3 golden alignment.
- Hardened policy/pilot source handling so non-tender public sources no longer generate fake procurement projects or pseudo-financial estimates; delivery wording now falls back to policy/pilot opportunity preparation when no real tender evidence exists.
- Started P2 formal delivery engineering by adding controlled Word-compatible HTML and PDF-preview rendering for feasibility-study and project-proposal exports, including A4 styles, metadata tables, table of contents, stable section/appendix numbering, header/footer hooks, and round-trip checklists.
- Extended the simple PDF renderer with optional page headers and footers, and added formal-rendering regression coverage for numbering, tables, headers/footers, PDF previews, and legacy text-search compatibility.
- Added P2.2 native DOCX export for feasibility-study and project-proposal Word tasks using in-repo OpenXML generation, with `.docx` MIME types, `content_base64` artifacts, and retained HTML previews.
- Added controlled PDF render diagnostics for formal exports, including shared round-trip checklists, Chinese proofreading findings, and visual-regression fingerprints.
- Added editable PPTX solution-delivery export, backend/API/WorkBuddy task typing, frontend download support, and an Inbox button for customer-facing deck output.
- Added deterministic Chinese proofreading for formal deliverables, covering punctuation, units, spacing, brackets, overclaiming, and unresolved validation markers.
- Refreshed 30 light/dark product screenshots through the screenshot regression harness after P2.2.
- Upgraded formal DOCX output to a P2.3 professional template with executive dashboard, Word-updatable TOC field, Office settings, media layout placeholders, stronger styles, and chart/image placeholder guidance.
- Upgraded editable PPTX output with a theme, professional cards, chart and image placeholders, and customer-facing layout scaffolding.
- Added non-GUI Office round-trip validation for DOCX/PPTX/PDF artifacts, local Word/PowerPoint/QuickLook/LibreOffice capability detection, and an explicit `npm run office:roundtrip` script.
- Extended semantic dark-theme coverage to every primary product route, including the active research progress card, knowledge commercial/account surfaces, import queues, Focus, Collector, settings, and research workspaces; regenerated 30 light/dark release screenshots.
- Fixed WeChat Favorites manual-import batch persistence and stale frontend polling recovery so a returned batch remains queryable and resumes after refresh.
- Added an opt-in local WeChat Favorites auto-import adapter around `wechat-cli favorites --type article`, incremental URL deduplication, daemon diagnostics, and a visible setup/unavailable state without installing or modifying WeChat automatically.
- Hardened WeChat article extraction by waiting for the real `#js_content` body, recognizing parameter-error/verification/expired-link shells, retaining canonical URLs, and falling back instead of summarizing an error page.
- Upgraded research delivery structure with perspective-guided decomposition, cross-source contradiction checks, alternative comparison, operations, impact evaluation, evidence matrices, and NDRC-aligned feasibility/proposal outlines.
- Fixed the legacy OpenAI adapter's missing quota exception and Chinese quota detection; configured fallback credentials now take over correctly instead of forcing every report onto deterministic mock output.
- Added locked `regions` and `entities` to independent-review artifacts and immutable-context validation so the `1.7.2` scope corrections can receive meaningful post-change approval.
- Repaired `1.7.2` release metadata across the Chinese README, changelog, screenshot manifest, screenshot coverage notes, and current roadmap without recapturing unchanged UI assets.

## 1.7.2+20260615 - 2026-06-15

- Applied 78 expert scope comments to the locked research evaluation set by replacing broad or empty regions and missing research subjects with concrete province/city scopes and named targets.
- Preserved every reviewed behavior label, reference answer term, and expected source domain; kept the unanswered but already concrete `transport-003` case unchanged.
- Upgraded the dataset to `1.2.0`, removed all remaining national/global/empty region scopes, and wrote a new reproducible lock digest.
- Added an auditable scope-feedback resolution map, repeatable application script, regression coverage, and explicit documentation that applied feedback is not independent post-change approval.

## 1.7.1+20260614 - 2026-06-14

- Added independent-review template export, reviewer finalization, immutable locked-context validation, reviewer separation checks, attestations, and a review-content digest.
- Added a 100-case live-evaluation budget plan with a target ceiling of `$81.50`, split into 20 default batches of five cases.
- Required live-provider runs to provide a validated independent-review artifact and explicit approved budget, with a default maximum of five cases per invocation.
- Added immediate runtime stops when provider pricing is unavailable or observed spend exceeds the approved budget.

## 1.7.0+20260614 - 2026-06-14

- Locked all 100 research evaluation cases with explicit behavior labels, answer terms, first-party source-domain expectations, review metadata, and a reproducible SHA-256 digest.
- Added a no-network, no-model-cost deterministic/LangGraph parity gate and passed all 100 cases with equivalent reports, callbacks, snapshots, metrics, and cost ledgers.
- Promoted `langgraph` to the default research workflow engine while retaining `deterministic` as an immediate rollback and `langgraph_shadow` as a compatibility alias.
- Overrode the vulnerable PostCSS transitive dependency with `8.5.15` while keeping Next.js `16.2.9`, rejecting the audit tool's incompatible Next.js 9 downgrade.

## 1.6.0+20260613 - 2026-06-13

- Extracted shared Focus/session countdown, progress, and source-coverage behavior into a tested frontend runtime owner.
- Added pre-hydration preference bootstrap so theme, font, text size, and language attributes are correct before React mounts.
- Added an isolated production screenshot harness with automatic port allocation and explicit light/dark coverage for four primary routes.
- Added a dark-theme compatibility layer for legacy Tailwind slate/white utilities and visually verified the resulting release screenshots.
- Removed 40 unreferenced private compatibility wrappers from `research_service.py` and migrated the remaining owner tests away from facade-private calls.

## 1.5.0+20260613 - 2026-06-13

- Split work-task context/PDF/formal-document responsibilities and knowledge-intelligence entity-quality/commercial-text/report-metadata responsibilities into owned backend modules while retaining compatibility exports.
- Extracted inbox research form behavior and markdown archive parsing/comparison behavior into testable frontend model owners without changing route or presentation contracts.
- Added Vitest, Testing Library, jsdom, frontend model/component regression tests, and a unified frontend test step in `npm run check`.
- Added a day/night preference regression test covering system-theme resolution and DOM theme/font/text/language attributes.
- Upgraded Next.js and its ESLint config from `16.1.6` to `16.2.9` to address current framework security advisories.

## 1.4.0+20260613 - 2026-06-13

- Added a LangGraph `StateGraph` adapter behind the framework-neutral research workflow protocol.
- Preserved deterministic setup/generation dependency ports, callbacks, snapshots, and run-metric keys for direct parity measurement.
- Added explicit `deterministic` and `langgraph_shadow` engine selection while retaining deterministic production defaults.
- Added bounded LangGraph evaluation CLI selection without automatic production dual-runs or hidden model-cost multiplication.
- Pinned the LangGraph 1.x dependency line and documented the shadow promotion gates.

## 1.3.0+20260613 - 2026-06-13

- Added an executable 100-case research evaluation runner with bounded case selection and machine-readable JSON artifacts.
- Added case-level and aggregate scoring for citation support, answer-term coverage, behavior accuracy, latency, cost, and human-curated retrieval relevance.
- Kept retrieval metrics unavailable until expected source domains or URLs are curated, preventing keyword proxies from being reported as Recall, MRR, or NDCG.
- Added release-gate eligibility checks requiring a locked dataset, the complete case set, every required metric, and passing targets.
- Added an explicit live-provider cost confirmation before evaluation can use configured remote credentials.

## 1.2.1+20260613 - 2026-06-13

- Split the legacy LLM facade into protocol, mock provider, OpenAI adapter, fallback composition, and provider-router owner modules while retaining import compatibility.
- Persisted per-job research workflow metrics, node latency, token usage, and cost-ledger snapshots for successful and failed background jobs.
- Added a typed research-job metrics API plus Alembic and SQLite compatibility migrations.
- Added tracked-file secret scanning to CI and corrected the Focus E2E frontend health check to use the configured port `3010`.

## 1.2.0+20260613 - 2026-06-13

- Added a framework-neutral `LLMRunResult` contract for provider/model identity, token usage, cost estimates, attempts, response identifiers, finish reasons, and adapter metadata while preserving the existing JSON-string `run_prompt()` facade.
- Added the `langchain_openai` provider route with prompt-specific Pydantic structured output, `json_schema` as the primary method, and configurable `json_mode` fallback for compatible gateways.
- Added independent generation and strategy provider routing across `mock`, legacy `openai`, and `langchain_openai`, including fallback-key and mock-fallback composition.
- Added configurable model prices per one million input, cached-input, and output tokens instead of hard-coding time-sensitive vendor prices.
- Upgraded the research cost ledger to consume provider-reported usage and cached-token details, with estimated counting retained only for legacy compatibility services.
- Extended the LLM configuration and dry-run diagnostics with route, structured-output, usage, model, and pricing visibility.

## 1.1.1+20260612 - 2026-06-12

- Completed the research owner and dependency-seam migration for scope, entity policy, ranking, storage canonicalization, delivery, runtime dependencies, and report row quality while preserving the public research facade.
- Added the framework-neutral `ResearchWorkflowEngine` contract and kept the deterministic workflow as the default production implementation ahead of a future LangGraph shadow adapter.
- Added per-run `ResearchRunMetrics` and `CostLedger` snapshots for workflow stages, node latency, model-call status, estimated token volume, source counts, and section counts without logging prompt or source content.
- Added a versioned 100-case draft research evaluation dataset covering ten industry/guardrail suites and retrieval, citation, correctness, refusal, latency, and cost targets.
- Removed the real WeChat Mini Program AppID from the tracked worktree, stopped tracking private DevTools config, and retained explicit Git-history cleanup guidance for the remaining historical AppID exposure.

## 1.1.0+20260602 - 2026-06-02

- Expanded the solution architect workbench with capability-to-architecture mappings, ADR-style architecture decision records, and integration dependency diagnostics.
- Extended solution delivery markdown and the research report card to surface architecture decisions, source systems, API/data contracts, auth boundaries, deployment assumptions, owners, risks, and validation actions.
- Refactored the backend research and collector surfaces toward thinner workflow/application modules, including generation workflow, delivery materials, market intelligence, source enrichment, corrective expansion, and collector route domains.
- Split Research Center, Collector Ops, Topic Workspace, Knowledge Detail, Research Report Card, and Session Summary presentation/controller logic into smaller feature modules.
- Continued semantic theme-token migration across report cards, research panels, collector operations, knowledge detail, and session surfaces so light and dark modes share a stable design-system contract.
- Added bilingual README major-version highlights for GitHub and ModelScope distribution.

## 1.0.0+20260520 - 2026-05-20

- Added WeChat Favorites import for exported HTML/TXT, clipboard text, and `mp.weixin.qq.com` link lists, turning public-account favorites into normal homepage triage cards.
- Added backend parsing, URL normalization, deduplication, deferred processing, and import result reporting for WeChat Favorites batches.
- Switched WeChat Favorites URL imports onto the URL-first extraction route and added swipe/auto-advance triage for quick ignore/save handling in the homepage card deck.
- Added a latest-import review queue on the homepage with ready/processing/failed counts and item-id filtered feed refresh so WeChat Favorites batches become visible while background parsing is still running.
- Added batch retry for failed imported items, allowing the latest WeChat Favorites queue to reprocess failures without opening each item detail page.
- Made the latest WeChat Favorites queue shrink as users ignore or save cards, so processed items no longer return after the next automatic refresh.
- Added a WeChat Favorites preflight preview API and homepage preview button so users can verify recognized public-account links and text blocks before starting a batch import.
- Expanded WeChat Favorites parsing to keep mixed URL and text-block exports in one batch, and added multi-file `.url` / `.webloc` import support on the homepage panel.
- Hardened WeChat Favorites URL discovery for HTML entities, JSON-escaped links, and percent-encoded `.url` / browser shortcut exports while avoiding shortcut metadata as fake text cards.
- Kept the homepage refresh action scoped to the active WeChat Favorites review queue and added clearer all-failed parsing feedback with a compact queue progress bar.
- Persisted WeChat Favorites import batches in the backend, added batch list/detail APIs, and restored the latest unfinished homepage review queue after reload with done-count tracking.
- Added a solution architect workbench to delivery packs with customer scenarios, stakeholder question maps, decision criteria, validation actions, next-meeting agendas, markdown export, and research-report-card surfacing.
- Added the Alembic migration, SQLite compatibility coverage, API-level import/batch restoration tests, and release metadata for the 1.0.0 local-first baseline.

## 0.8.0+20260518 - 2026-05-18

- Added a solution-architecture readiness layer for generated solution delivery packs, scoring business alignment, architecture completeness, integration readiness, security/compliance readiness, and delivery feasibility.
- Added an architecture blueprint to the solution pack: business/role layer, application capability layer, model-data-integration layer, and security/deployment/operations layer, each with evidence and open questions.
- Extended solution delivery markdown exports and the research report card with architecture readiness, integration risks, non-functional requirements, stakeholder questions, and validation actions for solution architects and industry consultants.
- Repositioned README, whitepaper, launch kit, growth copy, screenshot coverage, and release history around solution architects, industry consultants, pre-sales teams, and advisory-grade delivery work.

## 0.7.0+20260518 - 2026-05-18

- Added a headless-source-first Focus collection path: starting or resuming Focus now brings up the source collector daemon first, with the WeChat PC agent kept as a supplementary URL harvester.
- Added collector run coverage metrics and source-level health diagnostics, including handled count, coverage rate, body success rate, poor/watch source counts, and per-source recommendations.
- Extended collector reports, Focus status, miniapp startup, and Collector Ops with source health visibility so operators can see which公众号 source is stale, failing, skipped, or under-covered instead of only seeing total coverage.
- Refreshed version metadata, GitHub-facing documentation, release screenshot coverage, product whitepaper, and commercial launch copy for the 0.7.0 reliability release.

## 0.6.11+20260514 - 2026-05-14

- Expanded GitHub-facing screenshot capture from the previous five-highlight set to release-grade coverage across the primary product surfaces: home, inbox, saved, focus, session summary, collector, settings, knowledge library, commercial hub, merge workflow, research center, topic workspace, compare workspace, experiment orchestration, and archive viewer.
- Added screenshot quality gates and a generated manifest so release screenshots fail fast on runtime overlays or suspiciously small/blank captures before they are committed.
- Added a feature screenshot coverage gallery and a release history / feature map that document historical major-version progress, the latest complete capability set, and industry-standard release checks for future iterations.
- Refreshed English and Chinese README product screenshots, current version metadata, and links to the full screenshot and capability-map docs.

## 0.6.10+20260514 - 2026-05-14

- Injected active experiment runtime config into report generation so query recovery and source-reranker policies can affect the actual research pipeline, not only retrieval APIs.
- Added runtime strategy diagnostics to research source diagnostics, including applied/fallback lanes, warnings, query-recovery state, and source-reranker state.
- Extended the experiment control panel with report-generation runtime config so operators can inspect query recovery and source reranker behavior before expanding rollout.

## 0.6.9+20260514 - 2026-05-14

- Added an effective runtime config resolver for query generation, section routing, retrieval search, source reranking, and all-lane consumers.
- Wired retrieval-index search and section-retrieval packs to consume the active experiment strategy layer for parent-block boost and official-source bias.
- Surfaced the effective retrieval config in the research-center experiment panel so operators can see the applied lanes, fallback lanes, and runtime warnings before rollout expansion.

## 0.6.8+20260514 - 2026-05-14

- Added a runtime strategy snapshot for promoted experiment policies, translating active query/routing/reranker lanes into explicit runtime config with provenance, gate metrics, and version-drift warnings.
- Added `/api/research/experiments/runtime-snapshot` so downstream strategy readers can consume the current default policy set without reparsing rollout manifests.
- Surfaced the runtime snapshot in the research-center experiment panel, including ready/degraded/empty status, lane config previews, and conflict or version warnings.

## 0.6.7+20260513 - 2026-05-13

- Added an active experiment policy registry that resolves promoted rollout manifests into one current strategy per lane and reports any remaining same-lane conflicts.
- Promotion now automatically supersedes older active rollout manifests in the same lane, revoking the previous policy and recording the superseded plan IDs in the activation payload.
- Extended the research-center experiment panel and repository screenshot set with the active policy registry so the GitHub README shows the new control-plane surface.

## 0.6.6+20260513 - 2026-05-13

- Added experiment rollout audit history: each gate evaluation is now appended to a bounded history instead of replacing the only decision record.
- Added rollout manifests for allowed strategies, including activation payload, baseline version, gate metrics, promotion note, and revocation state so rollout decisions are auditable before they touch runtime defaults.
- Extended the research-center orchestration panel with gate-history counts, rollout confirmation/revocation actions, manifest status, and promoted/revoked plan counters.

## 0.6.5+20260513 - 2026-05-13

- Upgraded the diagnostics control plane into a persistent experiment orchestration layer with configurable strategy plans, frozen cohorts, locked version baselines, and rollout gate decisions.
- Added backend persistence, Alembic migration, SQLite compatibility backfill, API endpoints, and service tests for experiment plan creation, cohort freeze, baseline lock, and gate evaluation.
- Added a research-center orchestration panel so operators can create plans, inspect frozen samples, lock baselines, and review allow/hold/block gate reasons beside existing diagnostics.

## 0.6.4+20260513 - 2026-05-13

- Added a research experiment control plane that compares query-recovery cohorts, follow-up routing cohorts, and same-sample reranker official-source Recall@5 so rollout choices are inspectable instead of implicit.
- Added follow-up delta offline evaluation for title handling, summary handling, impacted-section routing, and official-source support yield, with weak-sample surfacing for unfinished delta behavior.
- Added delivery export diagnostics history and adjacent-version comparisons across markdown archives, preserving quality snapshots, follow-up impact summaries, and export-change counts in one panel.
- Expanded retrieval-index runtime status into an optimization panel for remaining chunks, persisted-cache reuse, resume readiness, cache health, and recovery recommendations.

## 0.6.3+20260513 - 2026-05-13

- Extended the offline evaluation control plane with delivery-quality regressions: solution-delivery pass rate, project-proposal pass rate, and delivery self-review gain rate now sit beside retrieval, target-support, evidence-quota, and official-source recall metrics.
- Enriched weak-report regression entries with delivery-quality scores, worst delivery status, and missing proposal-review axes so operators can see which old reports still fail China-tech delivery expectations.
- Updated the research center regression panel and compare-snapshot compatibility parser so both live evaluations and frozen historical snapshots tolerate the expanded evaluation payload.

## 0.6.2+20260513 - 2026-05-13

- Added a China-tech delivery quality control plane for solution packs, feasibility-study exports, and project-proposal exports: outputs are scored against structure completeness, evidence grounding, execution readiness, and review governance.
- Added deterministic self-review and self-repair for weak delivery materials, automatically filling missing demand, architecture, safety/compliance, procurement/implementation, budget/performance, and risk/acceptance sections without upgrading weak evidence into strong claims.
- Surfaced solution-pack and project-proposal quality scores, self-review deltas, and delivery gaps in the research report card, while formal exported documents now append a delivery-quality audit trail before release.

## 0.6.1+20260510 - 2026-05-10

- Added quality-triggered public-source expansion for research reports and advisory delivery materials: when self-evaluation stays at watch/fail quality, the pipeline expands beyond configured source settings into public procurement, public resource, official, disclosure, open web, and public WeChat channels, merges new evidence, rebuilds material packs, and re-evaluates the result.
- Surfaced quality-expansion diagnostics in the research report card, including rounds, added public source count, self-evaluation score movement, expansion notes, and representative public search queries.

## 0.6.0+20260508 - 2026-05-08

- Upgraded research reranking from the local heuristic path to a lazy SentenceTransformers CrossEncoder adapter with backend diagnostics and local fallback, and added offline reranker official-source Recall@5.
- Hardened the CrossEncoder adapter fallback path so missing SentenceTransformers dependencies or malformed model score counts keep all candidate sources via local reranking instead of silently truncating results.
- Cleaned WeChat local homepage/OCR headers so account name + timestamp strings no longer become feed card titles after switching into Focus mode.
- Added retrieval-index status reporting and research-center visualization for resumable rebuild progress, persisted chunk counts, parent-block links, and orphan child chunks while preserving official-source priority under parent-block routing boost.
- Added Watchlist run history, default failed-run retry, notification summaries, SQLite/Alembic persistence, API client types, and Markdown digest export in the research center.
- Added advisory-grade delivery artifacts in the solution delivery pack: client brief, bidding prep memo, and execution materials, all carrying source policy and review checklist metadata.
- Tightened semiconductor entity cleanup so product/project strings like "12英寸CIS集成" and "300毫米硅片全自动智能" trim back to real organization candidates instead of leaking as ranked entities.

## 0.5.2+20260507 - 2026-05-07

- Closed the 0.5.0.x retrieval substrate follow-up with schema v2 chunks, sentence-window splitting, stable chunk IDs, report/section parent links, richer region / industry / perspective metadata, and broader retrieval-index search filters.
- Added the first 0.5.1.x reranker and evaluation follow-up: feature-flagged local cross-encoder-style top-k reranking diagnostics plus offline official-source Recall@5 and unsupported-target-rate metrics.
- Added Watchlist operations health summary for the continuous research workspace, including due / overdue / stale / failed-topic counts, recommendations, API client types, and research-center UI surfacing.
- Verified with full backend tests, frontend lint, and production build before release tagging.

## 0.5.1+20260502 - 2026-05-02

- Added CRAG-style retrieval correction profile that grades each source as accepted / ambiguous / rejected, generates corrective query plans, and renders compressed retrieval context for prompt injection (`research_rag_quality_service`).
- Added a generation grounding review pass that classifies report claims as supported vs unsupported against the source corpus and emits `generation_grounding_score`, `response_quality_score`, and `generation_review_notes`.
- Added a research report self-evaluation profile (`research_report_evaluation_service`) covering faithfulness, answer relevancy, context coverage, citation quality, and entity recall, with per-metric evidence and corrective query suggestions surfaced in the report card so weak reports are visible before export.
- Surfaced supported claims, unsupported claims, and per-metric evidence in the API client types and report card UI.
- Cross-encoder reranker model integration and offline ms-marco evaluation remain the next 0.5.1.x step.

## 0.5.0+20260502 - 2026-05-02

- Indexed watchlists, watchlist change events, Commercial Hub signals, account context, and archive recap diagnostics as first-class retrieval documents on the unified retrieval substrate (rolls up the in-tree 0.5.0+20260429 draft).
- Added `knowledge_cleaning_service` for low-signal pruning, row deduplication, and title normalization across knowledge intake (`item_processor`, `knowledge_service`), intelligence (`knowledge_intelligence_service`), and retrieval (`knowledge_retrieval_service`) surfaces.
- Tightened entity quality pipeline: candidate procurement and organization extraction, role-aware deduplication, and review-queue hand-off so noisy or ambiguous entities no longer leak into account, competitor, and partner rankings.
- Refreshed knowledge UI cards (detail, account workspace, commercial hub) to render cleaned content and surface low-signal placeholders instead of empty rows.
- Parent-child chunking, sentence-window chunks, stable chunk IDs across re-index, and broader API filters remain part of the 0.5.0.x follow-up step.

## 0.4.3+20260502 - 2026-05-02

- Added structured follow-up section impact diagnostics (`ResearchFollowupSectionImpactOut`) so every follow-up run lists impacted chapters, reasons, retrieval support score, official-source hit count, and next action instead of generic notes.
- Distinguished follow-up title and summary resolution (`kept baseline` vs `corrected`) and propagated the result through workspace store, archive cards, topic timeline, and compare/export metadata.
- Fed impacted-section hints into report generation prompt context so follow-up mode prioritizes affected chapters rather than flattening the whole report.
- Surfaced impacted sections and follow-up resolution in the research center, topic workspace, archive viewer, compare matrix, and report card.

## Operations and platform - 2026-05-02

- Added LLM provider quota fallback (`openai_fallback_api_key`, `strategy_openai_fallback_api_key`) and a tolerant JSON parser that accepts markdown-fenced and trailing-comma payloads so model responses with near-valid JSON no longer fail validation.
- Added a summary boilerplate stripper that removes WeChat collector article-metric headers (`本文字数 / 阅读时长 ...`) before prompt rendering, keeping summaries focused on substantive content.
- Allowed `finish_session` to regenerate summary text on already-finished sessions instead of raising, so users can re-trigger summary generation if the original finish call missed language settings.
- Added two end-to-end probes (`scripts/wechat_pc_right_click_probe.py`, `scripts/wechat_pc_open_in_browser_probe.py`) for the WeChat PC article window so the collector reliability roadmap item can be validated outside the main daemon.

## 0.4.2+20260424 - 2026-04-24

- Added a scenario/customer/vertical-scene review loop in the research workspace with direct refresh of market intelligence and solution delivery packs.
- Added standalone Markdown exports for the three-year market-intelligence pack and the solution-delivery/PPT-outline pack.
- Updated formal feasibility-study and project-proposal exports to rebuild scenario intelligence from the current delivery supplement instead of stale report-side packs.
- Preserved labeled metadata rows in formal documents so target customer, scenario, vertical scene, source count, and evidence notes remain readable in exports.
- Replaced the remote `next/font/google` Geist dependency with local fallback font stacks so `next build` succeeds in offline or restricted-network environments.
- Refreshed the GitHub-facing README, Chinese README, repository about copy, homepage link, topics, and launch/growth copy to better position the project for open-source discovery.
- Added real product screenshots and a reusable `npm run repo:screenshots` capture script for GitHub-facing documentation assets.
- Brought section-level retrieval packs into generation-time prompt context and delivery-time report enrichment so report chapters use ranked evidence instead of diagnostics-only display.
- Surfaced follow-up routing diagnostics through topic side-by-side compare, archive compare/export metadata, and delivery digests so title/summary handling and impacted sections stay visible after archival.

## 0.4.1+20260423 - 2026-04-23

- Added a three-year public tender and product intelligence pack to research reports, covering tender/project details, product lists, technical parameters, source queries, evidence gaps, and Markdown export content.
- Added solution delivery package generation for concrete scenarios such as ecommerce digital humans, cultural-tourism AIGC platforms, AI marketing platforms, and government AI solutions.
- Added feasibility-study, project-proposal, and client-facing PPT outline structures with review checklists before final document refinement.
- Surfaced tender/product/technical-parameter intelligence and solution delivery outlines in the research report card.
- Extended formal feasibility-study and project-proposal exports with tender intelligence, product lists, and technical-parameter evidence.

## 0.4.0+20260423 - 2026-04-23

- Added chapter-level retrieval packs that convert methodology axes into section-specific retrieval targets and route research retrieval index hits back to report sections.
- Added golden report evaluation with fixed government-cloud, compute/LLM, and weak generic cases measuring professional score, intelligence value, target-account support, and section evidence quota pass rate.
- Added persistent research retrieval index storage with SQLite chunk records, rebuild checkpoints, resumable batch rebuild, incremental upsert, persistent load, and search endpoints.
- Added API and frontend client types for section retrieval packs, golden evaluation, persistent retrieval-index rebuild, and persistent retrieval-index search.
- Extended SQLite compatibility backfill and tests for the new retrieval-index tables.

## 0.3.1+20260423 - 2026-04-23

- Added a report quality profile focused on professional rigor, intelligence value, actionability, and evidence strength.
- Added industry methodology playbooks for government cloud, compute/LLM infrastructure, AI applications, and generic B2B solution research.
- Added section-level evidence packs that expose support score, official-evidence count, quota gaps, risks, and next verification actions.
- Surfaced the quality profile in API types and the report card UI so report quality gaps are visible before export or follow-up.
- Tightened report and outline prompts around methodology gates, intelligence value, evidence anchors, and actionability checks.
- Documented the next version iteration plan with date-stamped versioning rules.

## 0.3.0+20260423 - 2026-04-23

- Stabilized the compare/export delivery chain with version diff recap, evidence appendix, Markdown/PDF/Exec Brief exports, archive recap exports, and section-level diagnostics.
- Added persistent `compare_snapshot.metadata_payload` with SQLite compatibility backfill, frozen offline-evaluation snapshots, and legacy snapshot backfill disclosure in the compare UI and exports.
- Added offline research evaluation metrics for retrieval hit rate, target-account support rate, and section evidence quota pass rate.
- Strengthened research quality gates around canonical organization linking, official-source support, guarded backlog handling, and low-quality report rewrite/backfill.
- Added the first RAG quality-engineering baseline: hybrid retrieval tests, knowledge retrieval previews, and report-level evidence chunk retrieval.
- Fixed the antifomo Web port baseline to `3010` and refreshed the local start/stop scripts around the dedicated port.
