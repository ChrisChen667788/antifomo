import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CommercialApi, CommercialApiError, CommercialSpace } from "@/lib/api/commercial";
import { IntelligenceApi, IntelligenceSignal, IntelligenceSource } from "@/lib/api/intelligence";
import { BusinessApi, BusinessAssessment, BusinessAccount, Opportunity, Priority, Procurement } from "@/lib/api/commercial-business";
import { MemoryApi, MemoryRecord } from "@/lib/api/commercial-memory";
import { SourcePanel, WatchlistPanel } from "./source-panels";
import { IntelligencePanel, signalEvidence } from "./intelligence-panel";
import { BusinessPanel, TodayPanel } from "./business-panel";
import { WorkbenchEditionProvider } from "./workbench-edition";
import { DiagnosticPanel } from "./diagnostic-panel";
import { ProcurementPanel } from "./procurement-panel";
import { MemoryPanel } from "./memory-panel";
afterEach(cleanup);
const space: CommercialSpace = { space_id: "space-a", name: "合成试点", role: "owner" };
const auth = () => ({ onExpired: vi.fn(), onForbidden: vi.fn() });
const source: IntelligenceSource = { id: "source-1", space_id: space.space_id, owner_id: "user-1", name: "合成官方来源", revision: 3, status: "active", access_revoked: false, health: { last_status: "failed", error_code: "http_403", last_success_at: null, next_due_at: null }, config: { entry_url: "https://example.gov.cn/news", kind: "procurement", parser_key: "html", approved_domains: ["example.gov.cn"], authorization_ref: "合成公开来源依据", audience: "space", max_pages: 1, max_items: 10, max_bytes: 131072, interval_minutes: 60 } };
const signal: IntelligenceSignal = { id: "signal-1", space_id: space.space_id, source_id: source.id, canonical_key: "case-1", kind: "procurement", state: "active", revision_id: "document-rev-2", signal_revision_id: "signal-rev-2", version: 2, title: "合成数字化项目公告", url: "https://example.gov.cn/case1", publisher: "示例机构", published_at: null, fetched_at: "2026-10-30T00:00:00Z", notice_kind: "invitation", entity: null, buyer: null, project: { number: null, package_number: null, project_key: null }, facts: { deadline: { value: null, status: "unknown", span_ids: [] } }, changed_fields: [], unknowns: ["deadline"], source_health: "manual_captured", verification_status: "authorized_manual_source_unverified", content_sha256: "a".repeat(64), parser_version: "v1", spans: [{ id: "span-1", revision_id: "document-rev-2", text: "需要减少订单人工录入错误；截止时间待补附件确认。", char_start: 0, char_end: 28, page_no: null }], attachments: [{ url: "https://example.gov.cn/a.pdf", state: "not_fetched" }] };
const account: BusinessAccount = { id: "account-1", space_id: space.space_id, name: "合成企业", identifier_scheme: null, identifier_value: null, identity_status: "candidate", parent_id: null, merged_into_id: null, owner_id: "user-1", revision: 1, signal_ids: [signal.id], aliases: [], merges: [] };
const opportunity: Opportunity = { id: "opp-1", space_id: space.space_id, account_id: account.id, signal_id: signal.id, title: "合成流程改进机会", owner_id: "user-1", stage: "lead", next_action: "核对现有ERP功能", deadline: null, revision: 1, stage_events: [], actions: [], latest_assessment: null };
const priority: Priority = { lower: 20, upper: 80, coverage: 0.2, dimensions: {}, policy_version: "v1", profile_revision: 1, not_win_probability: true };
const procurement: Procurement = { opportunity_id: opportunity.id, notice_kind: "invitation", project: {}, buyer: null, budget: { value: null, status: "unknown" }, deadlines: [], deadline_status: "unknown", bid_recommendation: "needs_qualification_and_human_review", unknowns: ["deadline"], automatic_submission: false };
function intelligence(): IntelligenceApi { return { assignees: vi.fn().mockResolvedValue([{ user_id: "user-2", name: "同事乙", role: "reviewer" }]), sources: vi.fn().mockResolvedValue([source]), createSource: vi.fn(), updateSource: vi.fn(), health: vi.fn().mockResolvedValue(source.health), fetchSource: vi.fn(), importSource: vi.fn(), watchlists: vi.fn().mockResolvedValue([]), createWatchlist: vi.fn(), updateWatchlist: vi.fn(), signals: vi.fn().mockResolvedValue([signal]), signal: vi.fn().mockResolvedValue(signal), signalRevisions: vi.fn().mockResolvedValue([signal]), feedback: vi.fn().mockResolvedValue({ message_sent: false }) }; }
function business(): BusinessApi { return { assignees: vi.fn().mockResolvedValue([{ user_id: "user-1", name: "当前销售", role: "reviewer" }, { user_id: "user-2", name: "同事乙", role: "editor" }]), accounts: vi.fn().mockResolvedValue([account]), account: vi.fn().mockResolvedValue(account), createAccount: vi.fn(), mergeAccount: vi.fn(), undoMerge: vi.fn(), opportunities: vi.fn().mockResolvedValue([opportunity]), opportunity: vi.fn().mockResolvedValue(opportunity), createOpportunity: vi.fn().mockResolvedValue(opportunity), updateOpportunity: vi.fn(), changeStage: vi.fn(), assessments: vi.fn().mockResolvedValue([]), assess: vi.fn(), today: vi.fn(), procurement: vi.fn().mockResolvedValue(procurement), addDeadline: vi.fn().mockResolvedValue(procurement) }; }
function workspace(): CommercialApi { return { reviews: vi.fn().mockResolvedValue([]), drafts: vi.fn().mockResolvedValue([]) } as unknown as CommercialApi; }
function memory(): MemoryApi { return { revokedProjections: vi.fn().mockResolvedValue({items: [], next_offset: null}), reconcileAbsent: vi.fn(), list: vi.fn().mockResolvedValue({ items: [], limit: 200 }), configuration: vi.fn().mockResolvedValue({ configured_providers: [], external_calls_default: false, local_source_guard_configured: true }), create: vi.fn(), requestReview: vi.fn(), approve: vi.fn(), recall: vi.fn().mockResolvedValue({ items: [], provider_status: {}, evidence_class: "reviewed_experience_not_authoritative_fact" }), receipt: vi.fn(), publish: vi.fn(), revoke: vi.fn(), deleteProjection: vi.fn(), feedback: vi.fn() }; }

describe("intelligence source and signal boundaries", () => {
  it("preserves full source config and local edits after a revision conflict", async () => {
    const api = intelligence(); vi.mocked(api.updateSource).mockRejectedValue(new CommercialApiError(409, null));
    render(<SourcePanel api={api} token="t" space={space} {...auth()} />);
    fireEvent.click(await screen.findByRole("button", { name: /合成官方来源/ }));
    fireEvent.change(screen.getByLabelText("来源状态"), { target: { value: "paused" } });
    fireEvent.click(screen.getByRole("button", { name: "保存来源配置" }));
    await screen.findByText(/内容已被修改/);
    expect(screen.getByLabelText("来源状态")).toHaveValue("paused");
    expect(api.updateSource).toHaveBeenCalledWith("t", source.id, expect.objectContaining({ expected_revision: 3, status: "paused", approved_domains: ["example.gov.cn"], max_bytes: 131072, access_revoked: false }));
    expect(screen.getByText(/失败原因：http_403|失败原因：http|失败原因：http_403/)).toBeInTheDocument();
  });
  it("pauses a watchlist using its complete current version", async () => {
    const api = intelligence(); const list = { id: "watch-1", space_id: space.space_id, name: "数字化采购", source_ids: [source.id], keywords: ["数字化"], enabled: true, revision: 4 };
    vi.mocked(api.watchlists).mockResolvedValue([list]); vi.mocked(api.updateWatchlist).mockResolvedValue({ ...list, enabled: false, revision: 5 });
    render(<WatchlistPanel api={api} token="t" space={space} {...auth()} />);
    fireEvent.click(await screen.findByRole("button", { name: "暂停订阅" }));
    await screen.findByRole("button", { name: "恢复订阅" });
    expect(api.updateWatchlist).toHaveBeenCalledWith("t", list.id, { expected_revision: 4, name: list.name, source_ids: list.source_ids, keywords: list.keywords, enabled: false });
  });
  it("keeps unknown dates and attachment limitations visible and binds feedback to the document revision", async () => {
    const api = intelligence(); render(<IntelligencePanel api={api} token="t" space={space} {...auth()} />);
    fireEvent.click(await screen.findByRole("button", { name: /合成数字化项目公告/ }));
    expect(screen.getByText(/发布：未知/)).toBeInTheDocument(); expect(screen.getByText("附件链接 · 尚未下载或解析")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("对这条信号的反馈"), { target: { value: "duplicate" } }); fireEvent.change(screen.getByLabelText("反馈理由"), { target: { value: "已核对为同一份公告转载" } }); fireEvent.click(screen.getByRole("button", { name: "记录反馈" }));
    await waitFor(() => expect(api.feedback).toHaveBeenCalledWith("t", signal.id, { revision_id: signal.revision_id, outcome: "duplicate", reason: "已核对为同一份公告转载" }));
  });
  it("records a handoff only with a selected readable colleague and never claims a message was sent", async () => {
    const api = intelligence(); render(<IntelligencePanel api={api} token="t" space={space} {...auth()} />);
    fireEvent.click(await screen.findByRole("button", { name: /合成数字化项目公告/ })); fireEvent.change(screen.getByLabelText("对这条信号的反馈"), { target: { value: "handoff" } });
    await screen.findByRole("option", { name: "同事乙" }); fireEvent.change(screen.getByLabelText("反馈理由"), { target: { value: "请核对业务需求" } }); expect(screen.getByRole("button", { name: "记录反馈" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("转交给"), { target: { value: "user-2" } }); fireEvent.click(screen.getByRole("button", { name: "记录反馈" }));
    await screen.findByText(/没有向外发送消息/); expect(api.feedback).toHaveBeenCalledWith("t", signal.id, expect.objectContaining({ target_user_id: "user-2" }));
  });
});

describe("business decisions and evidence", () => {
  it("accepts a signal with an assignee selected by name without manual internal IDs", async () => {
    const api = business(); render(<BusinessPanel api={api} intelligenceApi={intelligence()} workspaceApi={workspace()} token="t" space={space} userId="user-1" {...auth()} />);
    await screen.findByRole("button", { name: /合成流程改进机会/ }); fireEvent.click(screen.getByRole("button", { name: "接受线索为商机" }));
    fireEvent.change(screen.getByLabelText("客户主体"), { target: { value: account.id } }); fireEvent.change(screen.getByLabelText("触发信号"), { target: { value: signal.id } }); fireEvent.change(screen.getByLabelText("商机负责人"), { target: { value: "user-2" } }); fireEvent.change(screen.getByLabelText("商机标题"), { target: { value: "新机会" } }); fireEvent.change(screen.getByLabelText("接受线索的理由"), { target: { value: "公开资料支持需进一步了解" } }); fireEvent.change(screen.getByLabelText("明确下一步动作"), { target: { value: "核实现有流程" } }); fireEvent.click(screen.getByRole("button", { name: "确认接受线索" }));
    await waitFor(() => expect(api.createOpportunity).toHaveBeenCalledWith("t", expect.objectContaining({ account_id: account.id, signal_id: signal.id, owner_id: "user-2", next_action: "核实现有流程" })));
  });
  it("does not offer stage confirmation to a non-owner reviewer", async () => {
    const api = business(); render(<BusinessPanel api={api} intelligenceApi={intelligence()} workspaceApi={workspace()} token="t" space={{ ...space, role: "reviewer" }} userId="another-user" initialOpportunityId={opportunity.id} {...auth()} />);
    await screen.findByText("业务诊断与路线比较"); expect(screen.queryByText("负责人确认阶段")).not.toBeInTheDocument(); expect(screen.queryByRole("button", { name: "保存跟进动作" })).not.toBeInTheDocument();
  });
  it("blocks a definite diagnostic assertion without a current source quote", async () => {
    const api = business(); render(<DiagnosticPanel api={api} token="t" opportunity={opportunity} evidence={signalEvidence(signal)} reviews={[]} editable onSaved={vi.fn()} {...auth()} />);
    fireEvent.change(screen.getByLabelText("业务问题与目标"), { target: { value: "减少订单错误" } }); fireEvent.change(screen.getByLabelText("业务痛点与价值已明确判断"), { target: { value: "yes" } }); fireEvent.click(screen.getByRole("button", { name: "保存诊断并比较路线" }));
    await screen.findByText(/每个明确的是\/否判断都需要当前原文证据/); expect(api.assess).not.toHaveBeenCalled();
  });
  it.each([
    ["knowledge", false, "RAG候选", "candidate"], ["migration", true, "规则与迁移服务", "baseline"], ["analytics", false, "先完成指标治理", "prerequisite"],
  ] as const)("renders the %s synthetic scenario without silently excluding non-AI or one-off work", async (type, oneOff, label, status) => {
    const api = business(); vi.mocked(api.assess).mockImplementation(async (_, __, input) => ({ id: "assessment-1", opportunity_id: opportunity.id, opportunity_revision: 2, input, result: { problem: input.problem, value_baseline: input.value_baseline, current_process: input.current_process, problem_type: type, one_off: oneOff, routes: [{ key: type, label, status, reason: "仍需按范围验证" }], recommended_route: type, discovery_questions: ["当前流程和价值基线是什么？"], unknowns: ["组织供给能力待核"], priority, memory: { mode: "none", status: "disabled" } }, profile_revision: 1, created_at: "2026-10-30T00:00:00Z", stale: false } as BusinessAssessment));
    render(<DiagnosticPanel api={api} token="t" opportunity={opportunity} evidence={signalEvidence(signal)} reviews={[]} editable onSaved={vi.fn()} {...auth()} />);
    fireEvent.change(screen.getByLabelText("业务问题与目标"), { target: { value: "合成业务问题" } }); fireEvent.change(screen.getByLabelText("业务场景"), { target: { value: type } }); if (oneOff) fireEvent.click(screen.getByLabelText("这是一次性业务任务（不会因此被排除）")); fireEvent.click(screen.getByRole("button", { name: "保存诊断并比较路线" }));
    await screen.findByText(new RegExp(label)); expect(api.assess).toHaveBeenCalledWith("t", opportunity.id, expect.objectContaining({ problem_type: type, one_off: oneOff, memory_mode: "none" })); expect(screen.getByText(/不是赢单概率/)).toBeInTheDocument(); expect(screen.getByText("组织供给能力待核")).toBeInTheDocument();
  });
  it("creates an internal review draft with lineage and excludes private recalled content", async () => {
    const api = business(); const drafts = workspace();
    drafts.createDraft = vi.fn().mockResolvedValue({ id: "draft-new" });
    const facts = { pain_value: { value: "yes" as const, note: "原文支持进一步核实", evidence: signalEvidence(signal) } };
    const assessment: BusinessAssessment = { id: "assessment-private", opportunity_id: opportunity.id, opportunity_revision: 1, input: { expected_revision: 1, idempotency_key: "assessment-test", problem: "核实流程成本", value_baseline: "待测量", current_process: "ERP人工录入", problem_type: "process", one_off: false, facts, memory_mode: "memmy" }, result: { problem: "核实流程成本", value_baseline: "待测量", current_process: "ERP人工录入", problem_type: "process", one_off: false, facts, routes: [{ key: "rules", label: "规则改进", status: "baseline", reason: "先比较现有功能" }], recommended_route: "rules", discovery_questions: [], unknowns: ["data_ready"], priority, memory: {} }, private_memory_context: { status: "local_only", items: [{ content: "private-personal-context-do-not-share" }] }, profile_revision: 1, created_at: "2026-10-30T00:00:00Z", stale: false };
    render(<DiagnosticPanel api={api} draftApi={drafts} canCreateDraft token="t" opportunity={{ ...opportunity, latest_assessment: assessment }} evidence={signalEvidence(signal)} reviews={[]} editable onSaved={vi.fn()} {...auth()} />);
    fireEvent.click(screen.getByRole("button", { name: "将诊断整理为内部审阅草稿" }));
    await screen.findByText(/私人记忆参考未复制/);
    const content = vi.mocked(drafts.createDraft).mock.calls[0][1].content;
    expect(content.diagnostic_facts).toEqual(facts); expect(content.evidence_refs).toEqual(signalEvidence(signal)); expect(JSON.stringify(content)).not.toContain("private-personal-context-do-not-share"); expect(JSON.stringify(content)).not.toContain("private_memory_context"); expect(content.unknowns).toBe("数据质量与范围已就绪");
  });

  it("opens a delegated opportunity by its ID even when the list response omitted it", async () => {
    const api = business();
    vi.mocked(api.opportunities).mockResolvedValue([]);
    render(<BusinessPanel api={api} intelligenceApi={intelligence()} workspaceApi={workspace()} token="t"
      space={space} userId="user-2" initialOpportunityId={opportunity.id} {...auth()} />);
    expect(await screen.findByLabelText("切换当前商机")).toHaveValue(opportunity.id);
    expect(api.opportunity).toHaveBeenCalledWith("t", opportunity.id);
  });

  it("keeps unknown procurement dates unknown when saving a cited raw deadline", async () => {
    const api = business(); render(<ProcurementPanel api={api} token="t" opportunity={opportunity} signals={[signal]} editable {...auth()} />);
    await screen.findByText(/截止状态未知/); fireEvent.change(screen.getByLabelText("截止原文"), { target: { value: signal.spans[0].text } }); fireEvent.click(screen.getByLabelText(signal.spans[0].text)); fireEvent.click(screen.getByRole("button", { name: "保存截止证据" }));
    await waitFor(() => expect(api.addDeadline).toHaveBeenCalled()); const body = vi.mocked(api.addDeadline).mock.calls[0][2]; expect(body.at).toBeUndefined(); expect(body.evidence).toEqual(signalEvidence(signal)[0]);
  });
  it.each([false, true])("offers the radar on a genuinely empty queue in candidate=%s", async (candidate) => {
    const api = business();
    vi.mocked(api.today).mockResolvedValue({
      actionable: [], evidence_needed: [], exploration: [], closed: [], policy_version: "v1",
    });
    const navigate = vi.fn();
    const { container } = render(
      <WorkbenchEditionProvider value={candidate}>
        <TodayPanel api={api} token="t" space={space} onOpen={vi.fn()} onNavigate={navigate} {...auth()} />
      </WorkbenchEditionProvider>,
    );
    expect(container.querySelector("[data-work-queue-empty]")).toBeNull();
    await screen.findByRole("heading", { name: "当前还没有可见商机" });
    const illustration = container.querySelector("[data-work-queue-empty] img");
    expect(illustration).toHaveAttribute("alt", "");
    fireEvent.click(screen.getByRole("button", { name: "查看情报雷达" }));
    expect(navigate).toHaveBeenCalledWith("intelligence");
    if (candidate) {
      fireEvent.change(screen.getByLabelText("跟进日期"), { target: { value: "week" } });
      expect(screen.getByText("当前筛选没有匹配的商机。")).toBeVisible();
      expect(container.querySelector("[data-work-queue-empty]")).toBeNull();
    }
  });
  it("keeps high unknown upper bounds in the evidence queue and opens the exact opportunity", async () => {
    const api = business(); const open = vi.fn(); vi.mocked(api.today).mockResolvedValue({ actionable: [], evidence_needed: [{ ...opportunity, priority }], exploration: [], closed: [], policy_version: "v1" }); render(<TodayPanel api={api} token="t" space={space} onOpen={open} {...auth()} />);
    await screen.findByText("暂时没有满足条件的优先行动");
    fireEvent.click(screen.getAllByRole("button", { name: /^待补证/ })[0]);
    const queue = screen.getByRole("region", { name: "今日行动队列" });
    expect(within(queue).getByText(opportunity.title)).toBeInTheDocument();
    fireEvent.click(within(queue).getByRole("button", { name: opportunity.title }));
    expect(open).toHaveBeenCalledWith(opportunity.id);
  });
});

describe("optional memory UI boundaries", () => {
  it("defaults recall to local evidence-governed experience", async () => {
    const api = memory(); render(<MemoryPanel api={api} intelligenceApi={intelligence()} workspaceApi={workspace()} token="t" space={space} onGoReviews={vi.fn()} {...auth()} />);
    await screen.findByText(/未配置（使用本地基线）/); fireEvent.change(screen.getByLabelText("需要什么上下文或经验"), { target: { value: "流程验证经验" } }); fireEvent.click(screen.getByRole("button", { name: "检索当前有权使用的经验" }));
    await waitFor(() => expect(api.recall).toHaveBeenCalledWith("t", space.space_id, { query: "流程验证经验", limit: 8, use_providers: false }));
  });
  it("saves a local candidate pinned to the current document revision and digest", async () => {
    const api = memory(); const record: MemoryRecord = { id: "memory-1", space_id: space.space_id, owner_user_id: "user-1", audience: "personal", destination: "local", kind: "lesson", content: "先核实流程", source_refs: [], content_digest: "b".repeat(64), revision: 1, status: "candidate", review_ref: null, expires_at: null }; vi.mocked(api.create).mockResolvedValue(record); vi.mocked(api.receipt).mockResolvedValue({ status: "not_published", remote_id_count: 0, retrieval_readiness: "not_verified" });
    render(<MemoryPanel api={api} intelligenceApi={intelligence()} workspaceApi={workspace()} token="t" space={space} onGoReviews={vi.fn()} {...auth()} />);
    await screen.findByText(/未配置（使用本地基线）/); fireEvent.click(screen.getByRole("button", { name: "整理经验候选" })); fireEvent.change(screen.getByLabelText("经验内容"), { target: { value: "先核实流程" } }); fireEvent.click(screen.getByLabelText(signal.title)); fireEvent.click(screen.getByRole("button", { name: "保存为经验候选" }));
    await waitFor(() => expect(api.create).toHaveBeenCalledWith("t", space.space_id, expect.objectContaining({ destination: "local", source_refs: [{ resource_type: "evidence", resource_id: signal.revision_id, revision: signal.version, content_digest: signal.content_sha256 }] })));
  });
  it("does not retry an unknown external memory write even when explicitly selected", async () => {
    const api = memory(); const record: MemoryRecord = { id: "memory-1", space_id: space.space_id, owner_user_id: "user-1", audience: "personal", destination: "memmy", kind: "lesson", content: "流程经验", source_refs: [], content_digest: "b".repeat(64), revision: 1, status: "approved", review_ref: null, expires_at: null }; vi.mocked(api.list).mockResolvedValue({ items: [record], limit: 200 }); vi.mocked(api.configuration).mockResolvedValue({ configured_providers: ["memmy"], external_calls_default: false, local_source_guard_configured: true }); vi.mocked(api.receipt).mockResolvedValue({ status: "unknown", remote_id_count: 0, retrieval_readiness: "not_verified" });
    render(<MemoryPanel api={api} intelligenceApi={intelligence()} workspaceApi={workspace()} token="t" space={space} onGoReviews={vi.fn()} {...auth()} />);
    fireEvent.click(await screen.findByRole("button", { name: /流程经验/ })); await screen.findByText(/结果不明确，已禁止直接重试/); fireEvent.click(screen.getByLabelText(/明确请求把本条已批准内容发布到/)); expect(screen.getByRole("button", { name: "发布这条已批准经验" })).toBeDisabled(); expect(api.publish).not.toHaveBeenCalled(); expect(screen.getByText(/连接与可召回性未在此验证/)).toBeInTheDocument();
  });
  it("opens revoked project receipts without body access and requires registered proof for legacy MemOS", async () => {
    const api = memory();
    const old = {memory_id: "archived", provider: "memos", status: "deleted", remote_id_count: 1, retrieval_readiness: "not_verified"};
    vi.mocked(api.revokedProjections).mockResolvedValue({items: [old], next_offset: null});
    vi.mocked(api.reconcileAbsent).mockResolvedValue({...old, cross_store_absence_verified: true});
    render(<MemoryPanel api={api} intelligenceApi={intelligence()} workspaceApi={workspace()} token="t" space={space} onGoReviews={vi.fn()} {...auth()} />);
    fireEvent.click(await screen.findByRole("button", {name: "团队已审阅经验"}));
    fireEvent.click(await screen.findByRole("button", {name: "已撤销"}));
    await screen.findByText(/图存储和向量存储须分别核查/);
    expect(screen.queryByText(/远端已确认删除/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", {name: "按原对象编号请求远端删除"})).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("已获授权的跨存储核查凭证编号"), {target: {value: "server-proof"}});
    fireEvent.click(screen.getByRole("button", {name: "按凭证核对清除结果"}));
    await screen.findByText(/远端已确认删除/);
    expect(api.reconcileAbsent).toHaveBeenCalledWith("t", space.space_id, "archived", "server-proof");
    expect(api.deleteProjection).not.toHaveBeenCalled();
  });
});
