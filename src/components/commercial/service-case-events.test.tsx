import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { casesApi, type ServiceCase } from "@/lib/api/commercial-service-cases";
import { CaseEvents, type CaseDetailProps } from "./service-case-events";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  sessionStorage.clear();
});
function props(): CaseDetailProps {
  return {
    row: {
      id: "case",
      revision: 2,
      opportunity_id: "deal",
      data: { owner_id: "member", state: "open", events: [] },
    } as unknown as ServiceCase,
    userId: "member",
    space: { space_id: "trial", role: "reviewer" },
    assignees: [],
    token: "fixture",
    busy: false,
    reload: vi.fn().mockResolvedValue(undefined),
    save: vi.fn().mockResolvedValue(true),
  } as unknown as CaseDetailProps;
}
it("stores an offline note in this session and checks the latest revision before sending", async () => {
  const p = props();
  const online = vi
    .spyOn(window.navigator, "onLine", "get")
    .mockReturnValue(false);
  const read = vi
    .spyOn(casesApi, "read")
    .mockResolvedValue({ ...p.row, revision: 3 });
  const view = render(<CaseEvents {...p} />);
  fireEvent.change(screen.getByLabelText("处理依据或回访笔记"), {
    target: { value: "复查客户回执" },
  });
  fireEvent.click(screen.getByText("提交处置记录"));
  expect(read).not.toHaveBeenCalled();
  expect(p.save).not.toHaveBeenCalled();
  expect(
    sessionStorage.getItem("antifomo:case-note:trial:member:case"),
  ).toContain("复查客户回执");
  online.mockReturnValue(true);
  fireEvent.click(screen.getByText("提交处置记录"));
  await waitFor(() => expect(p.reload).toHaveBeenCalledOnce());
  expect(p.save).not.toHaveBeenCalled();
  view.rerender(<CaseEvents {...p} row={{ ...p.row, revision: 3 }} />);
  fireEvent.click(screen.getByText("将旧草稿复制到当前版本"));
  await waitFor(() =>
    expect(screen.getByText("提交处置记录")).toBeInTheDocument(),
  );
  fireEvent.click(screen.getByText("提交处置记录"));
  await waitFor(() =>
    expect(p.save).toHaveBeenCalledWith("events", {
      expected_revision: 3,
      action: "note",
      note: "复查客户回执",
    }),
  );
  await waitFor(() =>
    expect(
      sessionStorage.getItem("antifomo:case-note:trial:member:case"),
    ).toBeNull(),
  );
});
it("does not submit when the source grant expires or display another member's note", async () => {
  const p = props();
  sessionStorage.setItem(
    "antifomo:case-note:trial:other:case",
    JSON.stringify({ note: "其他成员笔记", revision: 2 }),
  );
  vi.spyOn(casesApi, "read").mockRejectedValue(new Error("source withdrawn"));
  render(<CaseEvents {...p} />);
  expect(screen.getByLabelText("处理依据或回访笔记")).toHaveValue("");
  fireEvent.change(screen.getByLabelText("处理依据或回访笔记"), {
    target: { value: "自己的笔记" },
  });
  fireEvent.click(screen.getByText("提交处置记录"));
  await waitFor(() => expect(p.reload).toHaveBeenCalledOnce());
  expect(p.save).not.toHaveBeenCalled();
});

it("keeps a withdrawn queue target closed when another case in the project is still visible", async () => {
  const { ProjectServiceCases } = await import("./project-service-cases");
  const { opportunity, ...project } = props();
  const replacement = {
    id: "other",
    opportunity_id: "deal",
    opportunity_title: "项目",
    revision: 1,
    data: {
      title: "另一张可见工单",
      state: "open",
      owner_id: "other",
      events: [],
      reviews: [],
      expansions: [],
      crm: {},
    },
    baseline: {},
    clocks: {},
  };
  vi.spyOn(casesApi, "list").mockResolvedValue({
    items: [replacement as unknown as ServiceCase],
    crm_write_enabled: false,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ items: [] })),
  );
  render(
    <ProjectServiceCases
      {...project}
      opportunity={{ ...opportunity, id: "deal" }}
      initialCaseId="withdrawn"
    />,
  );
  const select = await screen.findByLabelText("选择工单");
  expect(select).toHaveValue("");
  expect(
    screen.getByRole("option", { name: "原工单当前不可用，请重新选择" }),
  ).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: /另一张可见工单/ })).toBeNull();
  fireEvent.change(select, { target: { value: "other" } });
  expect(
    await screen.findByRole("heading", { name: /另一张可见工单/ }),
  ).toBeInTheDocument();
});

it("offers original-request lookup after direct CRM success without another send", async () => {
  const { CaseCrm } = await import("./service-case-followup");
  const p = props();
  p.space.role = "owner";
  p.row.data.crm = {
    external_id: "test-ticket", synced: true,
    intent: { status: "applied", settled_via: "write", receipt_id: "receipt", note: "已写入" },
  };
  const view = render(<CaseCrm {...p} enabled />);
  fireEvent.click(screen.getByText("外部工单与 CRM 对照"));
  expect(screen.getByLabelText("处理动作")).toHaveValue("reconcile");
  expect(screen.queryByRole("option", { name: "执行已批准写回" })).toBeNull();
  fireEvent.change(screen.getByLabelText("处理依据"), { target: { value: "核对原号" } });
  fireEvent.click(screen.getByText("保存写回处理"));
  await waitFor(() => expect(p.save).toHaveBeenCalledWith("crm", { action: "reconcile", note: "核对原号" }));
  p.row.data.crm.intent!.last_lookup = { status: "unverified" };
  view.rerender(<CaseCrm {...p} enabled />);
  expect(screen.getByText(/本次查账尚未取得匹配回执/)).toBeTruthy();
});
