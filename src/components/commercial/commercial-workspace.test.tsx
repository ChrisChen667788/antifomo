import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { businessApi as liveBusinessApi } from "@/lib/api/commercial-business";
import { CommercialWorkspace } from "./commercial-workspace";
import { CommercialApi, CommercialApiError, CommercialDraft, CommercialReview } from "@/lib/api/commercial";

beforeEach(() => {
  window.history.replaceState(null,"","/commercial");
  vi.stubGlobal("localStorage", { getItem: vi.fn(), setItem: vi.fn(), removeItem: vi.fn() });
  vi.stubGlobal("sessionStorage", { getItem: vi.fn(), setItem: vi.fn(), removeItem: vi.fn() });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const draft: CommercialDraft = { id: "draft-1", space_id: "space-A", owner_id: "user-1", title: "客户发现草稿", kind: "discovery_brief", revision: 1, content: { business_question: "是否需要改进订单录入", facts: "合成材料待核查" }, content_digest: "a".repeat(64), status: "draft" };
const review: CommercialReview = { id: "review-1", space_id: "space-A", draft_id: "draft-1", title: draft.title, draft_revision: 1, content_digest: draft.content_digest, purpose: "internal", status: "open", decision: "pending", effective: false, reviewer_id: "", reason: "", external_action_authorized: false };
function makeApi(): CommercialApi {
  return {
    login: vi.fn().mockResolvedValue({ access_token: "example-token-in-memory", token_type: "bearer", expires_at: "2026-10-30T20:00:00Z" }),
    me: vi.fn().mockResolvedValue({ user_id: "user-1", persona: "product", spaces: [{ space_id: "space-A", name: "商业化空间", role: "owner" }, { space_id: "space-B", name: "另一空间", role: "viewer" }] }),
    logout: vi.fn().mockResolvedValue(undefined), profile: vi.fn().mockResolvedValue({ space_id: "space-A", revision: 0, profile: null }), saveProfile: vi.fn(),
    drafts: vi.fn().mockResolvedValue([]), draft: vi.fn().mockResolvedValue(draft), createDraft: vi.fn().mockResolvedValue(draft), updateDraft: vi.fn(),
    reviews: vi.fn().mockResolvedValue([]), requestReview: vi.fn().mockResolvedValue(review), decideReview: vi.fn().mockResolvedValue({ ...review, status: "closed", decision: "approved", effective: true }),
    members: vi.fn().mockResolvedValue({ space_id: "space-A", members: [] }), setMember: vi.fn(), deleteMember: vi.fn(), runs: vi.fn().mockResolvedValue([]), cancelRun: vi.fn(),
  };
}
async function signIn(api: CommercialApi) {
  render(<CommercialWorkspace api={api} businessApi={{ ...liveBusinessApi, today: vi.fn().mockResolvedValue({ actionable: [], evidence_needed: [], exploration: [], closed: [], policy_version: "fixture" }) }} />);
  fireEvent.change(screen.getByLabelText("账号"), { target: { value: "owner" } });
  fireEvent.change(screen.getByLabelText("密码"), { target: { value: "valid-password" } });
  fireEvent.click(screen.getByRole("button", { name: "登录" }));
  await screen.findByLabelText("当前工作空间");
  fireEvent.click(screen.getByRole("button", { name: "草稿与审阅" }));
  await waitFor(() => expect(api.drafts).toHaveBeenCalled());
}

describe("trusted commercial workspace", () => {
  it("reads a role card with the reviewer's identity and refuses a mismatched digest", async () => {
    const api = makeApi();
    const digest = "c".repeat(64);
    const ref = { resource_type: "evidence" as const, resource_id: "revision-1", revision: 2, content_digest: digest };
    const manifest = { ...draft, kind: "experience", content: {
      type: "approved_experience_manifest_v1", audience: "project", destination: "local",
      memory_id: "memory-1", memory_revision: 1, memory_digest: digest,
    }};
    vi.mocked(api.drafts).mockResolvedValue([manifest]);
    vi.mocked(api.reviews).mockResolvedValue([{ ...review, purpose: "experience_promotion" }]);
    const card = { id: "memory-1", display_ttl_ms: 25000, content_digest: digest, space_id: draft.space_id, owner_user_id: "another",
      revision: 1, audience: "project", destination: "local", status: "candidate", kind: "procedure",
      content: "办理步骤：交付前核对测试报告。", source_refs: [ref], expires_at: null, review_ref: null };
    const preview = { record: card, review_id: review.id, draft_digest: draft.content_digest,
      sources: [{ ...ref, title: "核对原件", url: "https://docs.example/receipt" }] };
    api.reviewExperience = vi.fn().mockResolvedValue({ ...preview, record: { ...card, content_digest: "other" } });
    await signIn(api);
    const details = (await screen.findByText("阅读待审内容")).closest("details")!;
    fireEvent.change(screen.getByLabelText(`审阅理由：${draft.title}`), { target: { value: "核对项目版本" } });
    fireEvent.click(details.querySelector("summary")!);
    await waitFor(() => expect(api.reviewExperience).toHaveBeenCalledWith("example-token-in-memory", review.id));
    await screen.findByText(/暂时无法核对当前版本/);
    expect(screen.queryByText(card.content)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "接受" })).toBeDisabled();
    fireEvent.click(details.querySelector("summary")!);
    await waitFor(() => expect(details.open).toBe(false));
    api.reviewExperience = vi.fn().mockResolvedValue(preview);
    fireEvent.click(details.querySelector("summary")!);
    await screen.findByText(card.content);
    expect(screen.queryByText("未填写")).not.toBeInTheDocument();
    expect(screen.getByRole("link", {name: "核对原件"})).toHaveAttribute("href", preview.sources[0].url);
    expect(screen.getByRole("button", { name: "接受" })).toBeEnabled();
    fireEvent.click(details.querySelector("summary")!);
    await waitFor(() => expect(screen.getByRole("button", {name: "接受"})).toBeDisabled());
    expect(screen.queryByText(card.content)).not.toBeInTheDocument();
    expect(api.decideReview).not.toHaveBeenCalled();
  });
  it("clears the workspace on 401 and never persists bearer tokens", async () => {
    const api = makeApi();
    vi.mocked(api.drafts).mockResolvedValueOnce([draft]).mockRejectedValueOnce(new CommercialApiError(401, null));
    await signIn(api);
    await screen.findByText(draft.title);
    fireEvent.click(screen.getByRole("button", { name: "刷新草稿与审阅" }));
    await screen.findByRole("heading", { name: "登录团队空间" });
    expect(screen.queryByText(draft.title)).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("登录已失效");
    expect(window.localStorage.setItem).not.toHaveBeenCalled();
    expect(window.sessionStorage.setItem).not.toHaveBeenCalled();
  });

  it("hides cached content on 403 and requires an explicit permission refresh", async () => {
    const api = makeApi();
    vi.mocked(api.drafts).mockResolvedValueOnce([draft]).mockRejectedValueOnce(new CommercialApiError(403, "Space access denied"));
    await signIn(api);
    await screen.findByText(draft.title);
    fireEvent.click(screen.getByRole("button", { name: "刷新草稿与审阅" }));
    await screen.findByText(/空间内容已隐藏/);
    expect(screen.queryByText(draft.title)).not.toBeInTheDocument();
    const picker = screen.getByLabelText("当前工作空间");
    expect(picker).toBeDisabled();
    fireEvent.change(picker, { target: { value: "space-B" } });
    expect(picker).toHaveValue("space-A");
    expect(screen.queryByRole("navigation", { name: "商业工作台功能" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "刷新空间权限" }));
    await waitFor(() => expect(screen.getByLabelText("当前工作空间")).toBeEnabled());
    expect(api.me).toHaveBeenCalledTimes(2);
  });

  it("keeps classic layout edits if a user declines to go home", async () => {
    window.history.replaceState(null, "", "/commercial?layout=classic");
    const api = makeApi();
    vi.mocked(api.drafts).mockResolvedValue([draft]);
    await signIn(api);
    fireEvent.click(await screen.findByRole("button", { name: /客户发现草稿/ }));
    fireEvent.change(screen.getByLabelText("事实与出处"), { target: { value: "仍在编辑" } });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    try {
      const home = screen.getByRole("button", { name: "Anti-FOMO 返回首页" });
      fireEvent.click(home);
      expect(screen.getByLabelText("事实与出处")).toHaveValue("仍在编辑");
      fireEvent.click(home);
      expect(screen.queryByLabelText("事实与出处")).toBeNull();
      expect(confirm).toHaveBeenCalledTimes(2);
    } finally {
      confirm.mockRestore();
    }
  });

  it("preserves local input after a 409 and does not silently replace the draft", async () => {
    const api = makeApi();
    vi.mocked(api.drafts).mockResolvedValue([draft]);
    vi.mocked(api.updateDraft).mockRejectedValue(new CommercialApiError(409, "Draft revision changed"));
    await signIn(api);
    fireEvent.click(await screen.findByRole("button", { name: /客户发现草稿/ }));
    fireEvent.change(screen.getByLabelText("事实与出处"), { target: { value: "本地尚未保存的新事实" } });
    fireEvent.click(screen.getByRole("button", { name: "保存新版本" }));
    await screen.findByText(/内容已被修改/);
    expect(screen.getByLabelText("事实与出处")).toHaveValue("本地尚未保存的新事实");
    expect(api.updateDraft).toHaveBeenCalledWith("example-token-in-memory", "draft-1", expect.objectContaining({ expected_revision: 1 }));
    expect(screen.getByRole("button", { name: "提交审阅" })).toBeDisabled();
  });

  it("creates a business draft, requests version-bound review and records acceptance only after reading", async () => {
    const api = makeApi();
    await signIn(api);
    fireEvent.click(screen.getByRole("button", { name: "新建草稿" }));
    fireEvent.change(screen.getByLabelText("草稿标题"), { target: { value: draft.title } });
    fireEvent.change(screen.getByLabelText("决策问题"), { target: { value: "是否需要改进订单录入" } });
    fireEvent.click(screen.getByRole("button", { name: "保存草稿" }));
    await screen.findByRole("button", { name: "提交审阅" });
    fireEvent.click(screen.getByRole("button", { name: "提交审阅" }));
    await screen.findByText("待审阅");
    expect(screen.getByRole("button", { name: "接受" })).toBeDisabled();
    const details = screen.getByText("阅读待审内容").closest("details")!;
    details.open = true;
    fireEvent(details, new Event("toggle"));
    fireEvent.change(screen.getByLabelText(`审阅理由：${draft.title}`), { target: { value: "已核对当前版本与内部用途" } });
    await waitFor(() => expect(screen.getByRole("button", { name: "接受" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "接受" }));
    await screen.findByText("当前版本已接受");
    expect(api.decideReview).toHaveBeenCalledWith("example-token-in-memory", "review-1", { expected_revision: 1, expected_digest: draft.content_digest, decision: "approved", reason: "已核对当前版本与内部用途" });
    expect(screen.getByText(/不授权对外发送、报价、投标/)).toBeInTheDocument();
  });

  it("shows stale purpose-bound review without offering another acceptance", async () => {
    const api = makeApi();
    vi.mocked(api.drafts).mockResolvedValue([{ ...draft, revision: 2, content_digest: "b".repeat(64) }]);
    vi.mocked(api.reviews).mockResolvedValue([{ ...review, purpose: "customer_facing", status: "stale", decision: "approved", effective: false }]);
    await signIn(api);
    await screen.findByText("已失效 · 需要新版本审阅");
    expect(screen.getByText(/对客材料审阅 · 第 1 版/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "接受" })).not.toBeInTheDocument();
  });

  it("clears the previous space content before loading a different space", async () => {
    const api = makeApi();
    vi.mocked(api.drafts).mockResolvedValueOnce([draft]).mockResolvedValueOnce([]);
    await signIn(api);
    await screen.findByText(draft.title);
    fireEvent.change(screen.getByLabelText("当前工作空间"), { target: { value: "space-B" } });
    await waitFor(() => expect(api.drafts).toHaveBeenLastCalledWith("example-token-in-memory", "space-B"));
    expect(screen.queryByText(draft.title)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "新建草稿" })).not.toBeInTheDocument();
  });

  it("loads the organization form and saves a versioned profile instead of a raw JSON editor", async () => {
    const api = makeApi();
    vi.mocked(api.saveProfile).mockImplementation(async (_, value) => ({ space_id: "space-A", revision: 1, profile: value.profile }));
    await signIn(api);
    fireEvent.click(screen.getByRole("button", { name: "空间管理" }));
    fireEvent.click(screen.getByRole("button", { name: "组织配置" }));
    await screen.findByText(/尚未配置/);
    fireEvent.change(screen.getByLabelText("组织名称"), { target: { value: "合成商业团队" } });
    fireEvent.click(screen.getByRole("button", { name: "保存组织配置" }));
    await screen.findByText("配置已保存为第 1 版。");
    expect(api.saveProfile).toHaveBeenCalledWith("example-token-in-memory", expect.objectContaining({ expected_revision: 0, space_id: "space-A", profile: expect.objectContaining({ name: "合成商业团队", hardware_policy: "research" }) }));
  });

  it("preserves configured optional memory policies while editing the organization", async () => {
    const api = makeApi();
    const memoryPolicy = { memmy_enabled: true, memos_enabled: false, team_promotion_enabled: true };
    vi.mocked(api.profile).mockResolvedValue({ space_id: "space-A", revision: 2, profile: {
      name: "原团队", domains: [{ key: "ai", name: "AI与数字化", keywords: [], negative_examples: [], routes: ["bi"] }],
      industries: [], regions: [], capability_scope: [], hardware_policy: "partner", data_mode: "synthetic",
      priority_weights: { value: 25, timing: 20, feasibility: 20, fit: 20, path: 15 }, memory_policy: memoryPolicy,
    } });
    vi.mocked(api.saveProfile).mockImplementation(async (_, value) => ({ space_id: "space-A", revision: 3, profile: value.profile }));
    await signIn(api);
    fireEvent.click(screen.getByRole("button", { name: "空间管理" }));
    fireEvent.click(screen.getByRole("button", { name: "组织配置" }));
    await screen.findByDisplayValue("原团队");
    fireEvent.change(screen.getByLabelText("组织名称"), { target: { value: "更新团队" } });
    fireEvent.click(screen.getByRole("button", { name: "保存组织配置" }));
    await screen.findByText("配置已保存为第 3 版。");
    expect(api.saveProfile).toHaveBeenCalledWith("example-token-in-memory", expect.objectContaining({ expected_revision: 2, profile: expect.objectContaining({ memory_policy: memoryPolicy }) }));
  });

  it("revokes a member only after explicit confirmation and keeps the owner protected", async () => {
    const api = makeApi();
    vi.mocked(api.members).mockResolvedValue({ space_id: "space-A", members: [{ user_id: "user-1", role: "owner" }, { user_id: "member-2", role: "editor" }] });
    vi.mocked(api.deleteMember).mockResolvedValue(undefined);
    await signIn(api);
    fireEvent.click(screen.getByRole("button", { name: "空间管理" }));
    fireEvent.click(screen.getByRole("button", { name: "成员权限" }));
    const revoke = await screen.findAllByRole("button", { name: "撤销权限" });
    expect(revoke).toHaveLength(1);
    fireEvent.click(revoke[0]);
    expect(api.deleteMember).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "确认撤销" }));
    await screen.findByText("已撤销该成员的空间权限。");
    expect(api.deleteMember).toHaveBeenCalledWith("example-token-in-memory", "space-A", "member-2");
    expect(screen.queryByText("member-2")).not.toBeInTheDocument();
  });

  it("requires a cancellation reason and renders the actual returned run status", async () => {
    const api = makeApi();
    const run = { id: "run-1", space_id: "space-A", actor_id: "user-1", workflow_key: "draft_preparation", status: "running", revision: 1, stages: [], tool_calls: [], budget_minor_units: 100, spent_minor_units: 10, reserved_minor_units: 5, max_tool_calls: 5, tool_calls_used: 1, external_write_supported: false };
    vi.mocked(api.runs).mockResolvedValue([run]);
    vi.mocked(api.cancelRun).mockResolvedValue({ ...run, status: "cancelled", revision: 2 });
    await signIn(api);
    fireEvent.click(screen.getByRole("button", { name: "空间管理" }));
    fireEvent.click(screen.getByRole("button", { name: "运行状态" }));
    fireEvent.click(await screen.findByRole("button", { name: "取消任务" }));
    expect(screen.getByRole("button", { name: "确认取消任务" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("取消原因"), { target: { value: "本次资料需重新核对" } });
    fireEvent.click(screen.getByRole("button", { name: "确认取消任务" }));
    await screen.findByText("已取消");
    expect(api.cancelRun).toHaveBeenCalledWith("example-token-in-memory", "run-1", "本次资料需重新核对");
  });
});

it("keeps the open draft and review visible when filtering draft titles", async () => {
  const api = makeApi();
  const second = {...draft, id:"second", title:"试点建议", kind:"strategy"};
  vi.mocked(api.drafts).mockResolvedValue([draft, second]);
  vi.mocked(api.reviews).mockResolvedValue([review]);
  await signIn(api);
  fireEvent.click(await screen.findByRole("button", {name:/客户发现草稿/}));
  const facts = screen.getByLabelText("事实与出处");
  fireEvent.change(facts, {target: {value: "工作中，不可重置"}});
  fireEvent.change(screen.getByRole("searchbox", {name:"筛选已载入的草稿"}), {target: {value: "策略草稿"}});
  expect(screen.queryByRole("button", {name:/客户发现草稿/})).toBeNull();
  expect(screen.getByRole("button", {name:/试点建议/})).toBeVisible();
  expect(facts).toHaveValue("工作中，不可重置");
  expect(screen.getByText("待审阅")).toBeVisible();
  expect(api.updateDraft).not.toHaveBeenCalled();
});
