import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { intelligenceApi } from "@/lib/api/intelligence";
import {
  ClaimDispatch,
  DispatchNotices,
  type DispatchData,
} from "./claim-dispatch";

const scope = {
  buyer: "合成单位",
  identifier: null,
  project_number: "SYN-1",
  match_candidates: [],
  lots: ["A", "B"].map((lot_id, i) => ({
    lot_id,
    changed: false,
    revision: i + 1,
    token: "t",
    selection: { action: "reuse", account_id: "acc" },
  })),
};
function mount(data: DispatchData, persona = "sales", conflict = false) {
  const submitted: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_: string, init: RequestInit) => {
      if (init.method === "POST") {
        submitted.push(JSON.parse(String(init.body)));
        return conflict
          ? Response.json({ detail: "原负责人已变更" }, { status: 409 })
          : Response.json({});
      }
      return Response.json([
        { user_id: "sa", name: "合成售前", persona: "sa" },
        { user_id: "sales", name: "甲销售", persona: "sales" },
      ]);
    }),
  );
  const refresh = vi.fn(async () => {});
  render(
    <ClaimDispatch
      token="synthetic"
      space={{ space_id: "space", name: "团队", role: "reviewer" }}
      api={intelligenceApi}
      userId={persona}
      persona={persona}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
      path="/signals/s"
      refresh={refresh}
      scope={scope}
      data={data}
    />,
  );
  return { submitted, refresh };
}
const assigned = {
  assignee_id: "sales",
  assignee_name: "甲销售",
  status: "accepted",
  assignment_id: "s",
  accepted_at: "2026-12-01T06:00:00Z",
  due_at: "2029-02-01T06:00:00Z",
};
const pair = {
  lot_id: "A",
  owner_id: "sales",
  owner_name: "甲销售",
  meeting_id: "planned",
  customer_confirmation: "unknown",
  revision: 9,
  requires_review: false,
  purpose: "决策",
  customer_todo: "提样",
  next_contact: "周一",
  hypothesis: "负载",
  deliverable: "报告",
  events: [],
  tasks: {
    sales: assigned,
    presales: {
      ...assigned,
      assignee_id: "sa",
      assignment_id: "p",
      assignee_name: "合成售前",
      status: "pending",
      accepted_at: null,
    },
  },
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const enter = (label: RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
it("派发以选中包的比对版本为准，期限按北京时间提交", async () => {
  const { submitted, refresh } = mount({ owner_revision: 4, items: [] });
  await screen.findByText("合成售前");
  enter(/办理标包/, "B");
  enter(/本次决策用途/, "选型");
  enter(/客户待办/, "提样");
  enter(/下次接触安排/, "周一");
  enter(/售前验证假设/, "负载");
  enter(/售前需交付的材料/, "报告");
  enter(/售前接收人/, "sa");
  enter(/回复期限/, "2029-02-01T14:00");
  fireEvent.click(screen.getByRole("button", { name: "认领并派工" }));
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(submitted[0]).toMatchObject({
    lot_id: "B",
    match_revision: 2,
    owner_revision: 4,
    expected_revision: 0,
    role: "sales",
    action: "dispatch",
    assignee_id: "sa",
    purpose: "选型",
    customer_todo: "提样",
    next_contact: "周一",
    hypothesis: "负载",
    deliverable: "报告",
    due_at: "2029-02-01T06:00:00.000Z",
  });
});
it("售前可退回单项核查，销售已接收与客户待确认分开显示", async () => {
  const { submitted, refresh } = mount(
    { owner_revision: 2, items: [pair] },
    "sa",
  );
  expect(screen.getByText(/客户待确认/)).toBeTruthy();
  expect(screen.getByText(/销售 · 甲销售 · 已接收/)).toBeTruthy();
  expect(screen.queryByLabelText(/销售办理动作/)).toBeNull();
  enter(/售前办理动作/, "return");
  await screen.findByRole("option", { name: "甲销售" });
  enter(/补件人/, "sales");
  enter(/缺少的材料/, "待补授权");
  fireEvent.click(screen.getByRole("button", { name: "缺件退回" }));
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(submitted[0]).toMatchObject({
    action: "return",
    role: "presales",
    lot_id: "A",
    expected_revision: 9,
    assignee_id: "sales",
    note: "待补授权",
  });
});
it("办理冲突时可重读派工，新撤回提醒回到原信号", async () => {
  const { refresh } = mount({ owner_revision: 2, items: [pair] }, "sa", true);
  fireEvent.click(screen.getByRole("button", { name: "接收行动" }));
  const retry = await screen.findByRole("button", {
    name: "重读最新负责人和派工状态",
  });
  expect(refresh).not.toHaveBeenCalled();
  fireEvent.click(retry);
  expect(refresh).toHaveBeenCalledTimes(1);
  const open = vi.fn();
  render(
    <DispatchNotices
      items={[
        {
          title: "合成项目",
          signal_id: "signal",
          role: "presales",
          lot_id: "B",
          status: "withdrawn",
        },
      ]}
      open={open}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: /B 包 · 售前 · 已撤回/ }));
  expect(open).toHaveBeenCalledWith("signal");
});
