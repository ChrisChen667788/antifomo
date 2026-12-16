import {
  act,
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
  vi.useRealTimers();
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
it("keeps an interrupted note in memory only and checks the current revision before a manual retry", async () => {
  const p = props();
  const read = vi.spyOn(casesApi, "read").mockResolvedValue({...p.row,revision:3});
  const key="antifomo:case-note:trial:member:case";
  sessionStorage.setItem(key,JSON.stringify({note:"旧缓存",revision:1}));
  const view=render(<CaseEvents {...p}/>);
  expect(screen.getByLabelText("处理依据或回访笔记")).toHaveValue("");
  expect(sessionStorage.getItem(key)).toBeNull();
  fireEvent.change(screen.getByLabelText("处理依据或回访笔记"),{target:{value:"复查客户回执"}});
  fireEvent(window,new Event("offline"));
  expect(screen.queryByDisplayValue("复查客户回执")).toBeNull();
  expect(sessionStorage.length).toBe(0);
  expect(p.save).not.toHaveBeenCalled();
  fireEvent(window,new Event("online"));
  await waitFor(()=>expect(p.reload).toHaveBeenCalledOnce());
  view.rerender(<CaseEvents {...p} row={{...p.row,revision:3}}/>);
  fireEvent.click(await screen.findByText("将旧草稿复制到当前版本"));
  fireEvent.click(await screen.findByText("提交处置记录"));
  await waitFor(()=>expect(p.save).toHaveBeenCalledWith("events",{expected_revision:3,action:"note",note:"复查客户回执",idempotency_key:expect.any(String)}));
  expect(read).toHaveBeenCalled();
  view.unmount();
  render(<CaseEvents {...p}/>);
  expect(screen.getByLabelText("处理依据或回访笔记")).toHaveValue("");
});

it("checks an uncertain first response with its original key, never resubmits a committed response",async()=>{
 const p=props();
 const save=vi.fn(async()=>false);
 vi.spyOn(casesApi,"read").mockResolvedValue(p.row);
 const receipt=vi.spyOn(casesApi,"eventResult").mockResolvedValue({status:"committed",revision:3});
 render(<CaseEvents {...p} save={save}/>);
 fireEvent.change(screen.getByLabelText("处置动作"),{target:{value:"respond"}});
 fireEvent.change(screen.getByLabelText("处理依据或回访笔记"),{target:{value:"先查现场"}});
 fireEvent.click(screen.getByText("提交处置记录"));
 fireEvent.click(await screen.findByText("按原请求核对结果"));
 await waitFor(()=>expect(receipt).toHaveBeenCalledWith("fixture","deal","case",expect.any(String)));
 expect(save).toHaveBeenCalledTimes(1);
 expect(save).toHaveBeenCalledWith("events",expect.objectContaining({idempotency_key:receipt.mock.calls[0][3]}));
 expect(screen.getByLabelText("处理依据或回访笔记")).toHaveValue("");
});

it("masks a visible idle note after revocation and discards it on account change",async()=>{
 vi.useFakeTimers();
 const p=props();
 vi.spyOn(casesApi,"read").mockRejectedValue(new Error("disconnected"));
 const view=render(<CaseEvents {...p}/>);
 fireEvent.change(screen.getByLabelText("处理依据或回访笔记"),{target:{value:"稿件A"}});
 await act(async()=>{await vi.advanceTimersByTimeAsync(29000)});
 expect(screen.queryByDisplayValue("稿件A")).toBeNull();
 view.rerender(<CaseEvents {...p} token="changed"/>);
 expect(screen.getByLabelText("处理依据或回访笔记")).toHaveValue("");
 expect(p.save).not.toHaveBeenCalled();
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

it("offers lookup alone for unknown and shows competing status after rejection", async()=>{
 const {CaseCrm}=await import("./service-case-followup");
 const p=props();
 p.space.role="owner";
 p.row.data.crm={external_id:"ticket",external_revision:"8",intent:{status:"unknown",note:"核对",request_id:"original",external_revision:"8",value:"waiting"}};
 const view=render(<CaseCrm {...p} enabled/>);
 fireEvent.click(screen.getByText("外部工单与 CRM 对照"));
 expect(screen.getByLabelText("处理动作")).toHaveValue("reconcile");
 expect(screen.queryByText("导入只读快照")).toBeNull();
 expect(screen.queryByRole("option",{name:"提出状态写回"})).toBeNull();
 p.row.data.crm.intent={...p.row.data.crm.intent!,status:"rejected",remote_conflict:{current_revision:"9",current_status:"closed"}};
 view.rerender(<CaseCrm {...p} enabled/>);
 expect(screen.getByRole("alert").textContent).toContain("closed");
 expect(screen.queryByLabelText("处理动作")).toBeNull();
});
