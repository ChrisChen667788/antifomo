import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { projectApi } from "@/lib/api/commercial-project";
import { Opportunity } from "@/lib/api/commercial-business";
import { migrationApi } from "@/lib/api/commercial-migrations";
import { ProjectPlaybook } from "./project-playbook";
import { ProjectMeetings, ProjectBidDecision } from "./project-meetings";
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
const props = {
  token: "token",
  space: { space_id: "s", name: "测试", role: "reviewer" as const },
  opportunity: { id: "opp" } as Opportunity,
  assignees: [{ user_id: "sa", name: "售前甲", role: "editor" }],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
it("records a customer response and a single assigned next action for the chosen role", async () => {
  vi.spyOn(projectApi, "guide").mockImplementation(async (_t, _o, role) => ({
    role,
    people: ["业务发起人"],
    materials: ["样本"],
    completion: ["确认负责人"],
    questions: [role === "sales" ? "谁发起？" : "接口在哪里？"],
  }));
  vi.spyOn(projectApi, "meetings").mockResolvedValue({ items: [] });
  const save = vi
    .spyOn(projectApi, "visit")
    .mockResolvedValue({
      id: "v1",
      revision: 1,
      created_at: "2026-11-18T00:00:00Z",
      data: {
        role: "sa",
        customer_facts: "甲方确认接口",
        next_contact: "",
        unconfirmed: "",
        next_action: "核对验收方法",
        owner_id: "sa",
      },
    });
  render(<ProjectMeetings {...props} />);
  await screen.findByText("谁发起？");
  fireEvent.change(screen.getByLabelText("拜访角色"), { target: { value: "sa" } });
  await screen.findByText("接口在哪里？");
  fireEvent.change(screen.getByLabelText("客户确认的事实"), { target: { value: "甲方确认接口" } });
  fireEvent.change(screen.getByLabelText("下一步"), { target: { value: "核对验收方法" } });
  fireEvent.change(screen.getByLabelText("行动负责人"), { target: { value: "sa" } });
  fireEvent.click(screen.getByRole("button", { name: "保存拜访并分派" }));
  await screen.findByText("拜访和下一步任务已保存。");
  expect(save).toHaveBeenCalledWith(
    "token",
    "opp",
    expect.objectContaining({
      role: "sa",
      owner_id: "sa",
      customer_facts: "甲方确认接口",
      next_action: "核对验收方法",
      idempotency_key: expect.any(String),
    }),
  );
});
it("prevents continuing a bid with a failed hard condition", async () => {
  vi.spyOn(projectApi, "decision").mockResolvedValue({
    current: null,
    procurement: { deadline_status: "unknown", deadlines: [] },
    schedule: [],
  });
  render(<ProjectBidDecision {...props} />);
  await screen.findByLabelText("资格状态");
  fireEvent.change(screen.getByLabelText("资格状态"), { target: { value: "failed" } });
  expect(screen.getByRole("option", { name: "继续跟进" })).toBeDisabled();
  expect(screen.getByRole("option", { name: "暂缓" })).toBeEnabled();
  await waitFor(() => expect(screen.getByRole("button", { name: "保存投标判断" })).toBeDisabled());
});

const meetingGuide = {
  role: "sales" as const,
  people: [],
  materials: [],
  completion: [],
  questions: ["本次报名窗口由谁确认？"],
};

it("refreshes the bid clock and independently reviewed evidence before a visit", async () => {
  const field_checks = { confirmed: 1, needs_evidence: 0, stale: 0 };
  const pin = { signal_id: "s", revision_id: "r", span_id: "p", title: "发布元数据", url: "https://source.example/v1", quote: "可在离线环境解析文档。" };
  vi.spyOn(projectApi, "guide").mockResolvedValueOnce({
    ...meetingGuide, preparation: { field_checks, pending: [], lot: {
      status: "upcoming", review_required: false, submission_at: "2095-05-27T07:30:00Z",
      qualification_changed: true, sources: [{ revision_id: "c", title: "更正公告", url: "https://source.example/c", notice_kind: "correction" }],
    }, verified: [{
      topic: "文档解析", title: "集成分工", subject: "集成伙伴", category: "partner", statement: "解析既有文档",
      limit: "只适用于原生文本", valid_until: "2095-05-30T08:00:00Z", revision: 2, evidence: [pin.quote],
      product_version: "2.0", partner_responsibility: "核对解析样例", claim_type: "public_fact", source_refs: [pin],
    }] },
  }).mockResolvedValueOnce({
    ...meetingGuide, preparation: { field_checks, pending: [], verified: [],
      lot: { status: "unknown", review_required: true, submission_at: null, qualification_changed: false, sources: [] } },
  });
  vi.spyOn(projectApi, "meetings").mockResolvedValue({ items: [] });
  render(<ProjectMeetings {...props} />);
  expect(await screen.findByText(/2095-05-27 15:30:00（北京时间）/)).toBeVisible();
  expect(screen.getByRole("link", { name: "更正公告" })).toHaveAttribute("href", "https://source.example/c");
  fireEvent.click(screen.getByText(/文档解析 · 集成伙伴/));
  expect(screen.getByRole("link", { name: pin.title })).toHaveAttribute("href", pin.url);
  expect(screen.getByText(pin.quote)).toBeVisible();
  expect(screen.getByText(/核对解析样例/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "刷新会前依据" }));
  expect(await screen.findByText("有效提交时间待核")).toBeVisible();
  expect(screen.queryByText(pin.quote)).not.toBeInTheDocument();
  expect(screen.queryByText("更正公告")).not.toBeInTheDocument();
});

it("expands unique source excerpts, including a correction, without showing their internal IDs", async () => {
  const quote = "采购需求：验收时提供接口清单。";
  const correction = "更正公告：报名时间延至周五。";
  const revision = "42c3d4f3-e374-42a9-bd05-df0484c3e07c";
  vi.spyOn(projectApi, "guide").mockResolvedValue({
    ...meetingGuide,
    guide_mode: "source_linked",
    source_refs: [
      { quote, span_id: "span-1", revision_id: revision },
      { quote: `  ${quote}  `, span_id: "span-2", revision_id: revision },
      { quote: correction },
      { quote: " " },
      { revision_id: revision },
    ],
  });
  vi.spyOn(projectApi, "meetings").mockResolvedValue({ items: [] });
  render(<ProjectMeetings {...props} />);
  const summary = await screen.findByText("查看提问依据");
  const details = summary.closest("details")!;
  expect(details.open).toBe(false);
  fireEvent.click(summary);
  expect(details.open).toBe(true);
  expect(screen.getAllByText(quote)).toHaveLength(1);
  expect(screen.getByText(correction)).toBeVisible();
  expect(screen.queryByText(revision)).not.toBeInTheDocument();
  fireEvent.click(summary);
  expect(details.open).toBe(false);
});

it("shows a permission fallback only for an explicitly generic guide and removes prior excerpts", async () => {
  const guide = vi.spyOn(projectApi, "guide").mockResolvedValueOnce({
    ...meetingGuide, guide_mode: "source_linked", source_refs: [{ quote: "受限原文" }],
  }).mockResolvedValueOnce({
    ...meetingGuide, guide_mode: "generic", source_refs: [],
  });
  vi.spyOn(projectApi, "meetings").mockResolvedValue({ items: [] });
  const view = render(<ProjectMeetings {...props} />);
  expect(await screen.findByText("查看提问依据")).toBeInTheDocument();
  view.rerender(<ProjectMeetings {...props} token="new-actor" />);
  expect(screen.queryByText("受限原文")).not.toBeInTheDocument();
  expect(await screen.findByText("当前账号无法查看商机来源，已显示通用提纲。")).toBeVisible();
  expect(screen.queryByText("查看提问依据")).not.toBeInTheDocument();
  expect(guide).toHaveBeenCalledTimes(2);
});

it.each([{}, { guide_mode: "source_linked" as const, source_refs: [] }])(
  "keeps guides with absent or empty references readable without a permission notice",
  async (version) => {
    vi.spyOn(projectApi, "guide").mockResolvedValue({ ...meetingGuide, ...version });
    vi.spyOn(projectApi, "meetings").mockResolvedValue({ items: [] });
    render(<ProjectMeetings {...props} />);
    expect(await screen.findByText(meetingGuide.questions[0])).toBeVisible();
    expect(screen.queryByText("查看提问依据")).not.toBeInTheDocument();
    expect(screen.queryByText(/通用提纲/)).not.toBeInTheDocument();
  },
);


it("can save another report when the last plan is withdrawn and hidden from the selector", async () => {
  vi.spyOn(projectApi, "playbooks").mockResolvedValue({ items: [], current_revision: 2 });
  vi.spyOn(projectApi, "assignments").mockResolvedValue({ items: [] });
  vi.spyOn(migrationApi, "batches").mockResolvedValue({ items: [{ id: "batch", status: "applied" }] });
  vi.spyOn(migrationApi, "batch").mockResolvedValue({
    id: "batch", status: "applied",
    items: [{ id: "item", source_id: "source", source_kind: "report", status: "imported", title: "新获准报告" }],
  });
  const plan = { id: "p3", revision: 3, migration_item_id: "item", mode: "formal", cards: [], rule_version: "fixed" };
  vi.spyOn(projectApi, "preview").mockResolvedValue(plan);
  const save = vi.spyOn(projectApi, "savePlan").mockResolvedValue(plan);
  render(<ProjectPlaybook {...props} />);
  await screen.findByRole("option", { name: /batch/ });
  fireEvent.change(screen.getByLabelText("已迁入的报告批次"), { target: { value: "batch" } });
  await screen.findByRole("option", { name: "新获准报告" });
  fireEvent.change(screen.getByLabelText("可用报告"), { target: { value: "item" } });
  fireEvent.click(screen.getByRole("button", { name: "预览行动卡" }));
  fireEvent.click(await screen.findByRole("button", { name: "保存项目行动版本" }));
  expect(save).toHaveBeenCalledWith("token", "opp", expect.objectContaining({ migration_item_id: "item", expected_revision: 2 }));
  expect(await screen.findByRole("option", { name: "第 3 版" })).toBeInTheDocument();
});
