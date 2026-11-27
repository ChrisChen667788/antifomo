/**
 * Explicit synthetic UI fixtures. No provider clients, fetch, persistence or secrets.
 * These adapters demonstrate interactions; they are not a substitute for the server's
 * authorization, scoring, review or collection contracts. Reload resets every change.
 */
import { CommercialApiError } from "@/lib/api/commercial";
import type { CommercialApi, CommercialDraft, CommercialMe, CommercialReview, CommercialRun, Membership, ProfileRecord, ReviewPurpose } from "@/lib/api/commercial";
import type { AssessmentInput, BusinessAccount, BusinessApi, BusinessAssessment, EvidenceRef, FactKey, Finding, Opportunity, Priority, Procurement } from "@/lib/api/commercial-business";
import type { IntelligenceApi, IntelligenceSignal, IntelligenceSource, SourceKind, Watchlist } from "@/lib/api/intelligence";
import type { MemoryApi, MemoryRecord, MemoryReceipt } from "@/lib/api/commercial-memory";

const SPACE = "example-preview-space";
const OWNER = "example-preview-owner";
const SALES = "example-preview-sales";
const SA = "example-preview-sa";
const SNAPSHOT = "2026-10-30T09:30:00+08:00";
const copy = <T,>(value: T): T => structuredClone(value);
const reply = async <T,>(value: T): Promise<T> => copy(value);
const find = <T extends { id: string }>(items: T[], id: string): T => {
  const item = items.find((value) => value.id === id);
  if (!item) throw new CommercialApiError(404, { code: "preview_record_missing" });
  return item;
};
const checkRevision = (actual: number, expected: number) => {
  if (actual !== expected) throw new CommercialApiError(409, { code: "preview_revision_conflict" });
};
const externalDisabled = async (): Promise<never> => {
  throw new CommercialApiError(422, { code: "preview_external_action_disabled" });
};

function makeSignal(index: number, title: string, kind: SourceKind, company: string, notice: string, lines: string[], options: { version?: number; changes?: string[]; published?: string | null } = {}): IntelligenceSignal {
  const id = `example-signal-${index}`;
  const revision = `${id}-revision-${options.version ?? 1}`;
  let offset = 0;
  const spans = lines.map((text, line) => {
    const span = { id: `${revision}-span-${line}`, revision_id: revision, text, char_start: offset, char_end: offset + text.length, page_no: null };
    offset += text.length + 1;
    return span;
  });
  const values: Record<string, { prefix: string; label: string }> = {
    buyer: { prefix: "采购人：", label: "采购人" }, project_number: { prefix: "项目编号：", label: "项目编号" },
    budget: { prefix: "预算：", label: "预算" }, deadline: { prefix: "提交截止：", label: "提交截止" },
    effective_date: { prefix: "生效时间：", label: "生效时间" }, eligibility: { prefix: "资格条件：", label: "资格条件" },
  };
  const facts = Object.fromEntries(Object.entries(values).map(([key, config]) => {
    const span = spans.find((item) => item.text.startsWith(config.prefix));
    return [key, { value: span ? span.text.slice(config.prefix.length) : null, status: span ? "supported" : "unknown", span_ids: span ? [span.id] : [], raw_text: span?.text }];
  }));
  const entity = company ? { id: `example-entity-${index}`, name: company, identifier_scheme: null, identifier_value: null, resolution: "candidate" } : null;
  return {
    id, space_id: SPACE, source_id: `example-source-${kind}`, canonical_key: id, kind, state: "needs_verification",
    revision_id: revision, signal_revision_id: `${revision}-signal`, version: options.version ?? 1, title,
    url: `https://example.invalid/antifomo-preview/${index}`, publisher: "合成资料 · 非真实公告",
    published_at: options.published === undefined ? "2026-10-29T16:00:00+08:00" : options.published,
    fetched_at: SNAPSHOT, notice_kind: notice, entity, buyer: entity,
    project: { number: kind === "procurement" ? `SYN-2026-${index.toString().padStart(3, "0")}` : null, package_number: null, project_key: null },
    facts, changed_fields: options.changes ?? [], unknowns: Object.keys(facts).filter((key) => facts[key].status === "unknown"),
    source_health: "synthetic_fixture", verification_status: "authorized_manual_source_unverified",
    content_sha256: `example-synthetic-digest-${index}`, parser_version: "synthetic-ui-fixture-v1", spans,
    attachments: kind === "procurement" ? [{ url: `https://example.invalid/antifomo-preview/${index}/requirements.pdf`, state: "not_fetched" }] : [],
  };
}

function evidence(signal: IntelligenceSignal, index = 0): EvidenceRef {
  const span = signal.spans[index] ?? signal.spans[0];
  return { signal_id: signal.id, revision_id: signal.revision_id, span_id: span.id, quote: span.text };
}

function priority(values: Partial<Record<"value" | "timing" | "feasibility" | "fit" | "path", Finding["value"]>>): Priority {
  const weights = { value: 25, timing: 20, feasibility: 20, fit: 20, path: 15 };
  const dimensions = Object.fromEntries(Object.entries(weights).map(([key, weight]) => {
    const value = values[key as keyof typeof values] ?? "unknown";
    return [key, { value, lower: value === "yes" ? weight : 0, upper: value === "no" ? 0 : weight, reason: value === "unknown" ? "合成案例尚未补齐该项证据" : "合成案例的人工判断，展示规则区间" }];
  }));
  return { lower: Object.values(dimensions).reduce((sum, item) => sum + item.lower, 0), upper: Object.values(dimensions).reduce((sum, item) => sum + item.upper, 0), coverage: Object.entries(weights).reduce((sum, [key, weight]) => sum + (dimensions[key].value === "unknown" ? 0 : weight), 0) / 100, dimensions, policy_version: "commercial_priority_v1", profile_revision: 3, not_win_probability: true };
}

function assessment(id: string, opportunity: string, signal: IntelligenceSignal, kind: AssessmentInput["problem_type"], problem: string, scores: Priority, values: Partial<Record<FactKey, Finding["value"]>>, options: { oneOff?: boolean; stale?: boolean } = {}): BusinessAssessment {
  const facts: Partial<Record<FactKey, Finding>> = {};
  for (const [key, value] of Object.entries(values)) facts[key as FactKey] = { value, evidence: value === "unknown" ? [] : [evidence(signal, 1)], note: "合成预览判断，真实使用需重新核验原文与适用条件。" };
  const input: AssessmentInput = { expected_revision: 2, idempotency_key: id, problem, value_baseline: "示例基线：现有处理时间与返工量待在首次访谈中测量。", current_process: kind === "migration" ? "旧 ERP 导出与人工校验，迁移窗口已进入排期讨论。" : "业务系统、共享盘与人工处理并存，先比较现有流程改进。", problem_type: kind, one_off: options.oneOff ?? false, facts, memory_mode: "none" };
  const route = kind === "knowledge" ? { key: "rag", label: "检索增强问答", status: "candidate" as const, reason: "知识检索问题与授权样本已明确，先用代表问题验证检索质量；能力适配仍需批准。" } : kind === "analytics" ? { key: "bi_data_governance", label: "BI 与数据治理", status: "prerequisite" as const, reason: "指标口径与数据质量尚未统一，优先补齐治理条件，再比较预测或自动分析。" } : { key: "rules_process", label: "流程、规则或迁移服务", status: "candidate" as const, reason: "当前价值来自流程和系统衔接，一次性迁移仍有业务价值，无需以 AI 为前提。" };
  return { id, opportunity_id: opportunity, opportunity_revision: 3, input, result: { facts, problem, value_baseline: input.value_baseline, current_process: input.current_process, problem_type: kind, one_off: input.one_off, routes: [{ key: "existing_process", label: "现有系统与流程改进", status: "baseline", reason: "比较人工、规则与现有工具的成本和价值，再决定是否引入新方案。" }, route], recommended_route: route.key, discovery_questions: ["哪一类任务最值得先改善，如何记录当前耗时与返工？", "谁确认数据范围、授权边界与验收口径？", "哪些能力已有批准依据，哪些需要伙伴补位？"], unknowns: Object.entries(facts).filter(([, finding]) => finding?.value === "unknown").map(([key]) => key), priority: scores, memory: { mode: "none", status: "preview_no_external_calls", content_persisted: false } }, profile_revision: 3, created_at: SNAPSHOT, stale: options.stale ?? false };
}

export function createPreviewApis() {
  let sequence = 100;
  const nextId = (prefix: string) => `example-${prefix}-${++sequence}`;
  const initialSession = { token: "example-preview-session", me: { user_id: OWNER, persona: "sa", spaces: [{ space_id: SPACE, name: "AI 与数字化 · 示例空间", role: "owner" as const }] } satisfies CommercialMe };
  const assignees = [{ user_id: OWNER, name: "林知远 · 当前预览角色", role: "owner" }, { user_id: SALES, name: "陈予 · 销售（虚构）", role: "reviewer" }, { user_id: SA, name: "周禾 · 方案架构师（虚构）", role: "editor" }];
  let members: Membership[] = assignees.map((item) => ({ user_id: item.user_id, role: item.role === "owner" ? "owner" : item.role === "reviewer" ? "reviewer" : "editor" }));
  let profile: ProfileRecord = { space_id: SPACE, revision: 3, profile: { name: "AI 与企业数字化商业化团队 · 合成预览", domains: [{ key: "enterprise_ai", name: "企业 AI 应用", keywords: ["企业知识", "文档智能", "流程协作"], negative_examples: ["只有热度，没有业务触发"], routes: ["RAG", "文档理解", "Agent"] }, { key: "digital_transformation", name: "企业数字化转型", keywords: ["数据治理", "ERP 迁移", "业务流程"], negative_examples: ["不可交付的空泛方案"], routes: ["规则流程", "BI", "迁移服务"] }], industries: ["先进制造", "企业服务", "产业园区"], regions: ["中国市场"], capability_scope: ["能力范围是研究方向，具体交付能力需单独审阅批准"], hardware_policy: "partner", priority_weights: { value: 25, timing: 20, feasibility: 20, fit: 20, path: 15 }, data_mode: "synthetic", memory_policy: { memmy_enabled: false, memos_enabled: false, team_promotion_enabled: false } } };
  const signals: IntelligenceSignal[] = [
    makeSignal(1, "澄川制造｜质量知识服务进入需求澄清", "company", "澄川制造（虚构）", "unknown", ["采购人：澄川制造（虚构）", "业务场景：质量团队需要缩短查阅制度与历史问题的时间，已提供授权的合成制度样本。", "推进路径：质量负责人将参与下一次范围确认；采购预算与交付范围仍待核。", "本材料为 UI 合成案例，不是真实客户需求或已确认商机。"]),
    makeSignal(2, "望岳科技｜ERP 迁移窗口与业务验收讨论", "company", "望岳科技（虚构）", "unknown", ["采购人：望岳科技（虚构）", "业务场景：计划在一个迁移窗口完成旧 ERP 主数据迁移，导出接口与实施负责人已明确。", "实施条件：一次性迁移任务，先讨论对账规则、数据质量与回滚窗口。", "本材料为合成案例，不代表真实预算或采购意向。"]),
    makeSignal(3, "启明园区｜能耗分析项目发布采购意向", "procurement", "启明园区（虚构）", "intention", ["采购人：启明园区（虚构）", "项目编号：SYN-2026-003", "建设范围：统一能耗数据口径与楼宇分析看板；现有表计数据质量尚待梳理。", "预算：示例采购意向预算约 120 万元，不是合同金额。", "资格条件：以正式采购文件为准，当前资格未知。", "提交截止：尚未公告。"], { published: "2026-10-30T08:00:00+08:00" }),
    makeSignal(4, "企业数字化项目申报｜适用范围与材料清单", "policy", "", "unknown", ["政策主题：合成地区企业数字化项目申报指南。", "适用条件：优先核对申报主体、项目支出范围、材料与时间窗口；不据摘要判断符合资格。", "生效时间：待核对正式发布文件。", "这是政策解读界面样本，不构成真实政策或申报建议。"]),
    makeSignal(5, "云栖服务｜文档平台采购项目已终止", "procurement", "云栖服务（虚构）", "termination", ["采购人：云栖服务（虚构）", "项目编号：SYN-2026-005", "公告状态：本合成采购项目终止，停止当前投标准备。", "预算：原项目上限口径需回查历史公告。"], { version: 2, changes: ["notice_kind", "content"] }),
    makeSignal(6, "启明园区｜指标口径调整，需复核原发现提纲", "company", "启明园区（虚构）", "correction", ["采购人：启明园区（虚构）", "变化事项：合成业务访谈将能耗口径从楼宇总量改为租户可比口径，原分析假设需重新复核。", "待补证：计量边界、数据授权与指标负责人。"], { version: 2, changes: ["content"], published: null }),
  ];
  const sources: IntelligenceSource[] = (["company", "policy", "procurement", "industry"] as SourceKind[]).map((kind) => ({ id: `example-source-${kind}`, space_id: SPACE, owner_id: OWNER, name: ({ company: "客户访谈与授权资料 · 示例", policy: "政策原文登记 · 示例", procurement: "采购公告观察 · 示例", industry: "行业研究资料 · 示例" })[kind], revision: 1, status: kind === "industry" ? "paused" : "active", access_revoked: false, config: { entry_url: `https://example.invalid/${kind}`, kind, parser_key: "html", approved_domains: ["example.invalid"], authorization_ref: "synthetic UI material only; no live collection", audience: "space", max_pages: 1, max_items: 5, max_bytes: 131072, interval_minutes: 120 }, health: { last_status: kind === "industry" ? "failed" : "synthetic_fixture", error_code: kind === "industry" ? "preview_source_unavailable" : null, last_success_at: null, next_due_at: null, attempts: [] } }));
  const watchlists: Watchlist[] = [{ id: "example-watchlist-1", space_id: SPACE, name: "制造业 AI 与知识应用", source_ids: [sources[0].id, sources[1].id], keywords: ["企业知识", "质量", "数字化"], enabled: true, revision: 1 }, { id: "example-watchlist-2", space_id: SPACE, name: "园区数据治理与采购", source_ids: [sources[2].id], keywords: ["能耗", "数据治理", "采购意向"], enabled: true, revision: 1 }];
  const accounts: BusinessAccount[] = [signals[0], signals[1], signals[2], signals[4]].map((signal, index) => ({ id: `example-account-${index + 1}`, space_id: SPACE, name: signal.entity?.name ?? "合成客户", identifier_scheme: null, identifier_value: null, identity_status: "candidate", parent_id: null, merged_into_id: null, owner_id: OWNER, revision: 1, signal_ids: [signal.id], aliases: [], merges: [] }));
  const scores = [priority({ value: "yes", timing: "yes", feasibility: "yes", path: "yes" }), priority({ value: "yes", timing: "yes", feasibility: "yes", path: "yes" }), priority({ value: "yes", timing: "yes", feasibility: "no" }), priority({ value: "yes", timing: "no", feasibility: "yes", path: "no" }), priority({ value: "yes" })];
  const titles = ["澄川制造 · 质量知识服务", "望岳科技 · ERP 主数据迁移", "启明园区 · 能耗数据治理", "云栖服务 · 文档平台采购", "启明园区 · 经营分析探索"];
  const actions = ["确认 20 条代表问题与知识权限边界", "与实施负责人确认迁移窗口和回滚标准", "补齐表计清单、指标口径与数据授权", "归档终止公告，停止本轮投标准备", "访谈业务负责人，确认优先改善的分析问题"];
  const opportunities: Opportunity[] = titles.map((title, index) => {
    const signal = signals[[0, 1, 2, 4, 5][index]];
    const stage = index === 3 ? "lost" as const : index === 0 ? "discovery" as const : "lead" as const;
    const id = `example-opportunity-${index + 1}`;
    const latest = assessment(`example-assessment-${index + 1}`, id, signal, index === 1 ? "migration" : index >= 2 ? "analytics" : "knowledge", index === 0 ? "质量人员查找制度与历史问题耗时，希望先建立可追溯的知识问答试点。" : index === 1 ? "在确定窗口迁移旧 ERP 主数据，同时控制数据差异与业务中断。" : "经营分析指标口径不一致，需先确认数据质量与使用授权。", scores[index], { pain_value: "yes", timing: index < 3 ? "yes" : "unknown", data_ready: index < 2 ? "yes" : "no", data_authorized: index < 2 ? "yes" : "unknown", interface_ready: index === 1 ? "yes" : "unknown", capability_fit: "unknown", stakeholder_path: index < 2 ? "yes" : "unknown", qualification: index < 2 ? "yes" : "unknown", hardware_only: "no" }, { oneOff: index === 1, stale: index === 4 });
    return { id, space_id: SPACE, account_id: accounts[Math.min(index, 3)].id, signal_id: signal.id, title, owner_id: OWNER, stage, next_action: actions[index], deadline: index < 2 ? `2026-11-0${index + 2}T10:00:00+08:00` : null, revision: 3, stage_events: [{ id: `${id}-event-1`, from_stage: null, to_stage: "lead", reason: "合成预览：接受线索进入需求发现。", evidence: [evidence(signal)], actor_id: OWNER, created_at: "2026-10-29T10:00:00+08:00" }], actions: [{ id: `${id}-action-1`, owner_id: OWNER, summary: actions[index], deadline: index < 2 ? `2026-11-0${index + 2}T10:00:00+08:00` : null, opportunity_revision: 3, current: true }], latest_assessment: latest, priority: scores[index] };
  });
  opportunities[4].account_id = accounts[2].id;
  opportunities[4].priority = undefined;
  if (opportunities[4].latest_assessment) opportunities[4].latest_assessment.profile_revision = 2;
  for (const item of [opportunities[0], opportunities[3]]) item.stage_events.push({ id: `${item.id}-event-2`, from_stage: "lead", to_stage: item.stage, reason: item.stage === "lost" ? "合成预览：采购公告终止，负责人停止推进。" : "合成预览：负责人确认业务问题，进入需求发现。", evidence: [evidence(find(signals, item.signal_id))], actor_id: OWNER, created_at: SNAPSHOT });
  const drafts: CommercialDraft[] = [
    { id: "example-draft-1", space_id: SPACE, owner_id: OWNER, title: "澄川制造 · 首次需求发现提纲", kind: "discovery_brief", revision: 2, content: { business_question: "如何以可衡量的小范围试点改善质量知识查找？", facts: "合成资料：已明确质量知识检索场景，样本范围和数据权限可供讨论。", hypotheses: "检索增强问答可能缩短查找时间；需与现有搜索和人工整理对照。", unknowns: "现有耗时基线、代表问题覆盖、能力批准与交付边界。", next_action: "由 SA 与质量负责人确认 20 条代表问题和授权清单。" }, content_digest: "example-draft-1-r2", status: "draft" },
    { id: "example-draft-2", space_id: SPACE, owner_id: OWNER, title: "启明园区 · 指标口径变化复核", kind: "strategy", revision: 2, content: { business_question: "数据条件改变后，是否先完成治理再进入 AI 分析？", facts: "合成访谈修订了楼宇与租户的统计口径。", hypotheses: "现有 BI 与数据治理可能先满足目标。", unknowns: "计量边界、租户授权、跨楼宇可比性。", next_action: "退回业务与数据负责人补充口径，并复核原提纲。" }, content_digest: "example-draft-2-r2", status: "draft" },
    { id: "example-draft-3", space_id: SPACE, owner_id: OWNER, title: "迁移发现阶段 · 项目经验候选", kind: "experience", revision: 1, content: { business_question: "首次迁移访谈应优先确认哪些条件？", facts: "示例经验仅适用于已授权、具备导出条件的场景。", hypotheses: "先确认对账、回滚和责任人，可降低方案遗漏。", unknowns: "不同 ERP 版本、字段口径与历史数据质量的适用差异。", next_action: "请方案负责人核对适用条件后再批准共享使用。", memory_id: "example-memory-2" }, content_digest: "example-draft-3-r1", status: "draft" },
  ];
  const reviews: CommercialReview[] = [
    { id: "example-review-1", space_id: SPACE, draft_id: drafts[0].id, title: drafts[0].title, draft_revision: 2, content_digest: drafts[0].content_digest, purpose: "internal", status: "open", decision: "pending", effective: false, reviewer_id: "", reason: "", external_action_authorized: false },
    { id: "example-review-2", space_id: SPACE, draft_id: drafts[1].id, title: drafts[1].title, draft_revision: 1, content_digest: "example-draft-2-r1", purpose: "internal", status: "stale", decision: "approved", effective: false, reviewer_id: SA, reason: "原版本仅作内部讨论；来源变化后需重新核对。", external_action_authorized: false },
  ];
  const memories: MemoryRecord[] = [
    { id: "example-memory-1", space_id: SPACE, owner_user_id: OWNER, audience: "personal", destination: "local", kind: "working_context", content: "合成个人上下文：本周先准备质量知识服务访谈。优先确认现有耗时、20 条代表问题与权限边界；不自动复制到共享诊断。", source_refs: [{ resource_type: "evidence", resource_id: signals[0].revision_id, revision: 1, content_digest: signals[0].content_sha256 }], content_digest: "example-memory-1-v1", revision: 1, status: "approved", review_ref: "example-review-personal", expires_at: "2026-11-30T18:00:00+08:00" },
    { id: "example-memory-2", space_id: SPACE, owner_user_id: OWNER, audience: "project", destination: "local", kind: "procedure", content: "合成共享经验候选：ERP 迁移先确认字段对账、回滚窗口与业务负责人。适用条件是已获授权并存在可用导出接口；其他场景需重新核查。", source_refs: [{ resource_type: "evidence", resource_id: signals[1].revision_id, revision: 1, content_digest: signals[1].content_sha256 }], content_digest: "example-memory-2-v1", revision: 1, status: "candidate", review_ref: null, expires_at: null },
    { id: "example-memory-3", space_id: SPACE, owner_user_id: OWNER, audience: "project", destination: "local", kind: "lesson", content: "合成已撤销经验：沿用旧楼宇口径直接比较租户能耗。来源口径已修订，该经验不再进入检索结果。", source_refs: [{ resource_type: "evidence", resource_id: "example-obsolete-revision", revision: 1, content_digest: "example-obsolete-digest" }], content_digest: "example-memory-3-v1", revision: 1, status: "revoked", review_ref: null, expires_at: null },
  ];
  const runs: CommercialRun[] = [{ id: "example-run-1", space_id: SPACE, actor_id: OWNER, workflow_key: "synthetic_source_preview", status: "succeeded", revision: 3, stages: [{ key: "intelligence_fetch", status: "synthetic_fixture" }, { key: "intelligence_record", status: "synthetic_fixture" }], tool_calls: [], budget_minor_units: 0, spent_minor_units: 0, reserved_minor_units: 0, max_tool_calls: 0, tool_calls_used: 0, created_at: SNAPSHOT, external_write_supported: false }];
  const idempotency = new Map<string, string>();
  const reviewDraft = (draft: CommercialDraft, purpose: ReviewPurpose): CommercialReview => {
    const review: CommercialReview = { id: nextId("review"), space_id: SPACE, draft_id: draft.id, title: draft.title, draft_revision: draft.revision, content_digest: draft.content_digest, purpose, status: "open", decision: "pending", effective: false, reviewer_id: "", reason: "", external_action_authorized: false };
    reviews.unshift(review); return review;
  };
  const localReceipt = (): MemoryReceipt => ({ status: "not_published", remote_id_count: 0, retrieval_readiness: "preview_local_only" });
  const procurementFor = (id: string): Procurement => {
    const opportunity = find(opportunities, id); const signal = find(signals, opportunity.signal_id);
    return { opportunity_id: id, notice_kind: signal.notice_kind, project: signal.project, buyer: signal.buyer, budget: signal.facts.budget ?? { value: null, status: "unknown" }, deadlines: [], deadline_status: signal.notice_kind === "termination" ? "ended" : "unknown", bid_recommendation: signal.notice_kind === "termination" ? "do_not_bid" : "needs_qualification_and_human_review", unknowns: ["正式截止时间", "资格材料与附件内容"], automatic_submission: false };
  };
  const api: CommercialApi = {
    login: async () => ({ access_token: initialSession.token, token_type: "preview", expires_at: "2099-01-01T00:00:00Z" }), me: () => reply(initialSession.me), logout: async () => undefined,
    profile: () => reply(profile), saveProfile: async (_token, value) => { checkRevision(profile.revision, value.expected_revision); profile = { space_id: SPACE, revision: profile.revision + 1, profile: copy({ ...value.profile, data_mode: "synthetic", memory_policy: { memmy_enabled: false, memos_enabled: false, team_promotion_enabled: false } }) }; return copy(profile); },
    drafts: () => reply(drafts), draft: (_token, id) => reply(find(drafts, id)),
    createDraft: async (_token, value) => { const existing = idempotency.get(value.idempotency_key); if (existing) return copy(find(drafts, existing)); const id = nextId("draft"); const draft: CommercialDraft = { id, space_id: SPACE, owner_id: OWNER, title: value.title, kind: value.kind, content: copy(value.content), revision: 1, content_digest: `${id}-r1`, status: "draft" }; drafts.unshift(draft); idempotency.set(value.idempotency_key, id); return copy(draft); },
    updateDraft: async (_token, id, value) => { const draft = find(drafts, id); checkRevision(draft.revision, value.expected_revision); draft.content = copy(value.content); draft.revision++; draft.content_digest = `${id}-r${draft.revision}`; for (const review of reviews) if (review.draft_id === id) { review.status = "stale"; review.effective = false; } return copy(draft); },
    reviews: () => reply(reviews), requestReview: async (_token, value) => { const draft = find(drafts, value.draft_id); checkRevision(draft.revision, value.expected_revision); return copy(reviewDraft(draft, value.purpose)); },
    decideReview: async (_token, id, value) => { const review = find(reviews, id); const draft = find(drafts, review.draft_id); checkRevision(draft.revision, value.expected_revision); if (value.expected_digest !== draft.content_digest || review.status !== "open") throw new CommercialApiError(409, {}); review.status = "closed"; review.decision = value.decision; review.effective = value.decision === "approved"; review.reason = value.reason; review.reviewer_id = OWNER; return copy(review); },
    members: () => reply({ space_id: SPACE, members }), setMember: async (_token, _space, user, role) => { if (user === OWNER) throw new CommercialApiError(409, {}); const item = { user_id: user, role }; members = [...members.filter((member) => member.user_id !== user), item]; return copy(item); }, deleteMember: async (_token, _space, user) => { if (user === OWNER) throw new CommercialApiError(409, {}); members = members.filter((member) => member.user_id !== user); },
    runs: () => reply(runs), cancelRun: async (_token, id) => { const run = find(runs, id); run.status = "cancelled"; return copy(run); },
  };
  const intelligenceApi: IntelligenceApi = {
    assignees: () => reply(assignees), signals: () => reply(signals), signal: (_token, id) => reply(find(signals, id)), signalRevisions: (_token, id) => reply([find(signals, id)]),
    feedback: async (_token, id, value) => { const signal = find(signals, id); if (signal.revision_id !== value.revision_id) throw new CommercialApiError(409, {}); return { preview: true, stored_in: "browser_memory", message_sent: false, outcome: value.outcome }; },
    sources: () => reply(sources), createSource: async (_token, value) => { const item: IntelligenceSource = { id: nextId("source"), space_id: SPACE, owner_id: OWNER, name: value.name, revision: 1, status: value.status, access_revoked: false, config: copy(value), health: { last_status: "preview_not_fetched" } }; sources.push(item); return copy(item); },
    updateSource: async (_token, id, value) => { const item = find(sources, id); checkRevision(item.revision, value.expected_revision); if (value.access_revoked) return externalDisabled(); if (value.kind !== item.config.kind) throw new CommercialApiError(422, { code: "source_kind_change_requires_new_registration" }); Object.assign(item, { name: value.name, status: value.status, access_revoked: value.access_revoked, config: copy(value), revision: item.revision + 1 }); return copy(item); }, health: (_token, id) => reply(find(sources, id).health), fetchSource: externalDisabled, importSource: externalDisabled,
    watchlists: () => reply(watchlists), createWatchlist: async (_token, value) => { const item: Watchlist = { id: nextId("watchlist"), space_id: SPACE, name: value.name, source_ids: [...value.source_ids], keywords: [...value.keywords], enabled: value.enabled, revision: 1 }; watchlists.push(item); return copy(item); }, updateWatchlist: async (_token, id, value) => { const item = find(watchlists, id); checkRevision(item.revision, value.expected_revision); Object.assign(item, copy(value), { revision: item.revision + 1 }); return copy(item); },
  };
  const businessApi: BusinessApi = {
    assignees: () => reply(assignees), accounts: () => reply(accounts), account: (_token, id) => reply(find(accounts, id)),
    createAccount: async (_token, value) => { const existing = idempotency.get(value.idempotency_key); if (existing) return copy(find(accounts, existing)); const item: BusinessAccount = { id: nextId("account"), space_id: SPACE, owner_id: OWNER, name: value.name, identifier_scheme: null, identifier_value: null, identity_status: "candidate", parent_id: value.parent_id ?? null, merged_into_id: null, revision: 1, signal_ids: [...value.signal_ids], aliases: value.legacy_slug ? [{ kind: "legacy_slug", value: value.legacy_slug, status: "candidate_unmigrated" }] : [], merges: [] }; accounts.push(item); idempotency.set(value.idempotency_key, item.id); return copy(item); },
    mergeAccount: externalDisabled, undoMerge: externalDisabled,
    opportunities: () => reply(opportunities), opportunity: (_token, id) => reply(find(opportunities, id)),
    createOpportunity: async (_token, value) => { const existing = opportunities.find((item) => item.signal_id === value.signal_id && item.account_id === value.account_id); if (existing) return copy(existing); const item: Opportunity = { id: nextId("opportunity"), space_id: SPACE, account_id: value.account_id, signal_id: value.signal_id, title: value.title, owner_id: value.owner_id, stage: "lead", next_action: value.next_action, deadline: value.deadline ?? null, revision: 1, stage_events: [], actions: [], latest_assessment: null }; opportunities.push(item); return copy(item); },
    updateOpportunity: async (_token, id, value) => { const item = find(opportunities, id); checkRevision(item.revision, value.expected_revision); if (value.owner_id) item.owner_id = value.owner_id; if (value.next_action) item.next_action = value.next_action; if (value.deadline !== undefined) item.deadline = value.deadline; item.revision++; item.actions.forEach((action) => { action.current = false; }); item.actions.push({ id: nextId("action"), owner_id: item.owner_id, summary: item.next_action, deadline: item.deadline, opportunity_revision: item.revision, current: true }); return copy(item); },
    changeStage: externalDisabled,
    assessments: (_token, id) => { const latest = find(opportunities, id).latest_assessment; return reply(latest ? [latest] : []); }, assess: externalDisabled,
    procurement: (_token, id) => reply(procurementFor(id)), addDeadline: externalDisabled,
    today: () => { const open = opportunities.filter((item) => item.stage !== "lost" && item.stage !== "won"); const actionable = open.filter((item) => item.latest_assessment && !item.latest_assessment.stale && item.latest_assessment.result.priority.coverage >= .8); const needed = open.filter((item) => !actionable.includes(item)); return reply({ actionable, evidence_needed: needed, exploration: needed.slice(-1), closed: opportunities.filter((item) => item.stage === "lost" || item.stage === "won"), policy_version: "commercial_priority_v1" }); },
  };
  const memoryApi: MemoryApi = {
    list: () => reply({ items: memories, limit: 200 }), configuration: async () => ({ configured_providers: [], external_calls_default: false, local_source_guard_configured: true }),
    create: async (_token, _space, value) => { const item: MemoryRecord = { id: nextId("memory"), space_id: SPACE, owner_user_id: OWNER, audience: value.audience, destination: value.destination, kind: value.kind, content: value.content, source_refs: copy(value.source_refs), content_digest: `example-memory-digest-${sequence}`, revision: 1, status: "candidate", review_ref: null, expires_at: value.expires_at ?? null }; memories.unshift(item); return copy(item); },
    requestReview: async (_token, _space, id) => { const memory = find(memories, id); const draft: CommercialDraft = { id: nextId("memory-manifest"), space_id: SPACE, owner_id: OWNER, title: "合成经验候选 · 版本审阅", kind: "experience", content: { business_question: "核对示例经验的适用范围", facts: "预览经验版本清单；私人正文不复制进共享审阅。", memory_id: id }, content_digest: memory.content_digest, revision: 1, status: "draft" }; drafts.unshift(draft); const review = reviewDraft(draft, "experience_promotion"); memory.review_ref = review.id; return copy(review); },
    approve: async (_token, _space, id, value) => { const item = find(memories, id); checkRevision(item.revision, value.expected_revision); const review = find(reviews, value.review_id); if (!review.effective || item.content_digest !== value.expected_digest || item.review_ref !== review.id) throw new CommercialApiError(409, {}); item.status = "approved"; return copy(item); },
    recall: async (_token, _space, value) => ({ items: memories.filter((item) => item.status === "approved" && (item.content.includes(value.query) || value.query.length <= 2)).slice(0, value.limit).map((item) => ({ id: item.id, content: item.content, kind: item.kind, audience: item.audience, source_refs: copy(item.source_refs), retrieval_mode: "local_lexical", lexical_overlap: 1 })), provider_status: { preview: "no_external_calls" }, evidence_class: "synthetic_preview_not_evidence" }),
    revokedProjections: () => reply({items: [], next_offset: null}), reconcileAbsent: externalDisabled,
    receipt: async () => localReceipt(), publish: externalDisabled, revoke: async (_token, _space, id) => { find(memories, id).status = "revoked"; return { preview: true, status: "revoked", remote_delete_requested: false }; }, deleteProjection: externalDisabled, feedback: async () => ({ preview: true, stored_in: "browser_memory" }),
  };
  return { api, businessApi, intelligenceApi, memoryApi, initialSession };
}
