import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IntelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { IntelligencePanel } from "./intelligence-panel";

afterEach(cleanup);
const space = { space_id: "synthetic-space", name: "合成空间", role: "viewer" as const };
const auth = { onExpired: vi.fn(), onForbidden: vi.fn() };
function signal(id: string, kind: IntelligenceSignal["kind"], title: string): IntelligenceSignal {
  return { id, kind, title, space_id: space.space_id, source_id: "source", canonical_key: id, state: "active", revision_id: `revision-${id}`, signal_revision_id: `signal-revision-${id}`, version: 1, url: "https://example.org/synthetic", publisher: "合成资料", published_at: null, fetched_at: "2026-10-30T00:00:00Z", notice_kind: "unknown", entity: null, buyer: null, project: { number: null, package_number: null, project_key: null }, facts: {}, changed_fields: [], unknowns: ["deadline"], source_health: "success", verification_status: "authorized_manual_source_unverified", content_sha256: "0".repeat(64), parser_version: "synthetic", spans: [{ id: `span-${id}`, revision_id: `revision-${id}`, text: `仅供测试的${title}原文`, char_start: 0, char_end: 20, page_no: null }], attachments: [] };
}
const examples = [signal("a", "procurement", "合成采购公告"), signal("b", "policy", "合成政策通知")];
function apiWith(items: IntelligenceSignal[]): IntelligenceApi {
  return { signals: vi.fn().mockResolvedValue(items) } as unknown as IntelligenceApi;
}

describe("radar split-view reading and empty states", () => {
  it("changes the evidence detail with a type filter and clears stale detail when the query has no match", async () => {
    render(<IntelligencePanel api={apiWith(examples)} token="synthetic" space={space} {...auth} />);
    const detail = await screen.findByRole("region", { name: "情报证据详情" });
    expect(within(detail).getByRole("heading", { name: "合成采购公告" })).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("group", { name: "情报类型" })).getByRole("button", { name: "政策" }));
    expect(within(screen.getByRole("region", { name: "情报证据详情" })).getByRole("heading", { name: "合成政策通知" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("筛选事件或主体"), { target: { value: "未收录的关键词" } });
    expect(screen.getByText("没有符合当前筛选的情报")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "情报证据详情" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "清除筛选" }));
    expect(within(screen.getByRole("group", { name: "情报类型" })).getByRole("button", { name: "全部" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("2 条可读事件")).toBeInTheDocument();
  });
  it("distinguishes an unresolved load from a completed empty list", async () => {
    let resolve!: (value: IntelligenceSignal[]) => void;
    const api = { signals: vi.fn(() => new Promise<IntelligenceSignal[]>(done => { resolve = done; })) } as unknown as IntelligenceApi;
    render(<IntelligencePanel api={api} token="synthetic" space={space} {...auth} />);
    expect(screen.getByRole("status")).toHaveTextContent("正在读取当前有权访问的情报");
    expect(screen.queryByText("当前没有可读信号")).not.toBeInTheDocument();
    resolve([]);
    await screen.findByText("当前没有可读信号");
    expect(screen.queryByText("没有符合当前筛选的情报")).not.toBeInTheDocument();
  });
  it("keeps source statements and unknowns visible without giving a viewer decision controls", async () => {
    render(<IntelligencePanel api={apiWith(examples)} token="synthetic" space={space} {...auth} />);
    const detail = await screen.findByRole("region", { name: "情报证据详情" });
    expect(within(detail).getByText("人工导入，来源仍待核")).toBeInTheDocument();
    expect(within(detail).getAllByText("未知/待核")).toHaveLength(3);
    expect(within(detail).getByText("仅供测试的合成采购公告原文")).toBeVisible();
    expect(screen.queryByRole("button", { name: "记录反馈" })).not.toBeInTheDocument();
  });
});

it("summarizes the initial field register and exposes the technical names only on demand",async()=>{
 const first={...examples[0],changed_fields:["agency","issued_date","first_notice_date","correction_date","deposit_deadline"]};
 render(<IntelligencePanel api={apiWith([first])} token="synthetic" space={space} {...auth}/>);
 const start=await screen.findByText("首次收录");
 expect(screen.getByText("agency")).not.toBeVisible();
 fireEvent.click(start);
 expect(screen.getByText("agency")).toBeVisible();
 expect(screen.getByText("采购代理机构")).toBeVisible();
 expect(screen.getByText("保证金缴纳截止时间")).toBeVisible();
});
it("searches by full-width project or package identifiers and moves focus without selecting",async()=>{
 const mixed=examples.map(item=>({...item,project:{...item.project,number:"q-55",package_number:"07"}}));
 render(<IntelligencePanel api={apiWith(mixed)} token="synthetic" space={space} {...auth}/>);
 const search=screen.getByLabelText("筛选事件或主体");
 await screen.findByText("2 条可读事件");
 fireEvent.change(search,{target:{value:"Ｑ-55 ０７"}});
 const list=screen.getByRole("region",{name:"情报事件列表"});
 const procurement=within(list).getByRole("button",{name:/合成采购公告/});
 const policy=within(list).getByRole("button",{name:/合成政策通知/});
 fireEvent.keyDown(search,{key:"ArrowDown"});
 expect(procurement).toHaveFocus();
 fireEvent.keyDown(procurement,{key:"ArrowDown"});
 expect(policy).toHaveFocus();
 expect(procurement).toHaveAttribute("aria-pressed","true");
 fireEvent.keyDown(policy,{key:"Escape"});
 expect(search).toHaveFocus();
 fireEvent.click(screen.getByText("清除筛选"));
 expect(search).toHaveValue("");
});
it("moves across radar functions without opening a background workflow on focus",()=>{
 render(<IntelligencePanel api={{signals:()=>new Promise(()=>{})} as unknown as IntelligenceApi} teamRadar token="synthetic" space={space} {...auth}/>);
 const nav=within(screen.getByRole("navigation",{name:"情报功能"}));
 const inbox=nav.getByRole("button",{name:"雷达收件箱"});
 fireEvent.keyDown(inbox,{key:"ArrowRight"});
 expect(nav.getByRole("button",{name:"信号检索"})).toHaveFocus();
 expect(inbox).toHaveAttribute("aria-pressed","true");
});

it("returns from the compact reader to the selected row and preserves the search", async () => {
  render(<IntelligencePanel api={apiWith(examples)} token="synthetic" space={space} {...auth} />);
  const search = screen.getByLabelText("筛选事件或主体");
  fireEvent.change(search, { target: { value: "政策" } });
  const row = await screen.findByRole("button", { name: /合成政策通知/ });
  fireEvent.click(row);
  expect(row.closest("[data-reading]")).toHaveAttribute("data-reading", "true");
  fireEvent.click(screen.getByText("返回事件列表"));
  expect(row.closest("[data-reading]")).toHaveAttribute("data-reading", "false");
  expect(search).toHaveValue("政策");
  expect(row).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(row);
  expect(row.closest("[data-reading]")).toHaveAttribute("data-reading", "true");
});
