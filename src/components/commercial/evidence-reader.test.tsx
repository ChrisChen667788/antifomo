import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { EvidenceReader } from "./evidence-reader";
import { WorkbenchEditionProvider } from "./workbench-edition";
import type { IntelligenceSignal } from "@/lib/api/intelligence";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
function revision(id: string, version: number, text: string, space = "space") {
  return {
    id: "signal",
    space_id: space,
    revision_id: id,
    version,
    title: "合成采购文件",
    url: "https://fixture.example/procurement",
    changed_fields: ["eligibility"],
    spans: [
      {
        id: "span-" + id,
        revision_id: id,
        text,
        char_start: 0,
        char_end: text.length,
        page_no: 2,
      },
    ],
  } as IntelligenceSignal;
}
const props = {
  token: "isolated",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  spaceId: "space",
  signalId: "signal",
  revisionId: "r1",
  spanId: "span-r1",
  context: "02 包 · 制造商授权",
  label: "核对条款原文",
};
it("uses the intelligence revision endpoint even when the project carries its business API; clears revoked pins on a new read", async () => {
  let visible = true;
  const request = vi.fn(async (url: RequestInfo | URL) => {
    expect(String(url)).toContain("/signals/signal/revisions");
    return new Response(
      JSON.stringify([
        revision("r2", 2, "新版增加文件清单"),
        ...(visible ? [revision("r1", 1, "旧版原文有签章要求")] : []),
        revision("other", 8, "其他工作区的正文", "other"),
      ]),
    );
  });
  vi.stubGlobal("fetch", request);
  const project = { ...props, api: { opportunities: vi.fn() } };
  render(<EvidenceReader {...project} />);
  const open = screen.getByRole("button", { name: "核对条款原文" });
  fireEvent.click(open);
  expect(await screen.findByText("旧版原文有签章要求")).toBeTruthy();
  expect(String(request.mock.calls[0]?.[0])).toContain(
    "/signals/signal/revisions",
  );
  expect(screen.queryByText("其他工作区的正文")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "展开全文与版本" }));
  const dialog = await screen.findByLabelText("全文与版本");
  const selection = await within(dialog).findByLabelText("可读修订");
  fireEvent.change(selection, { target: { value: "r2" } });
  expect(within(dialog).getByText("新版增加文件清单")).toBeTruthy();
  visible = false;
  fireEvent.focus(window);
  await waitFor(() =>
    expect(screen.queryByText("旧版原文有签章要求")).toBeNull(),
  );
  await waitFor(() =>
    expect(screen.queryByText("新版增加文件清单")).toBeNull(),
  );
  expect(screen.queryByText("其他工作区的正文")).toBeNull();
});
it("refuses a missing span and restores keyboard focus on dismiss", async () => {
  const revisionApi = {
    signalRevisions: vi.fn(async () => [revision("r1", 1, "此段不应展示")]),
  };
  render(
    <EvidenceReader {...props} spanId="missing" revisionApi={revisionApi} />,
  );
  const trigger = screen.getByRole("button", { name: "核对条款原文" });
  fireEvent.click(trigger);
  expect(
    await screen.findByText("原文或指定段落当前不可读，请向资料负责人核对。"),
  ).toBeTruthy();
  expect(screen.queryByText("此段不应展示")).toBeNull();
  fireEvent.keyDown(screen.getByRole("complementary", { name: "证据侧阅" }), {
    key: "Escape",
  });
  expect(document.activeElement).toBe(trigger);
});

it("returns focus on immediate Escape during a delayed permission check, then removes denied text", async () => {
  let finish: (rows: IntelligenceSignal[]) => void = () => {};
  const revisionApi = {
    signalRevisions: vi
      .fn()
      .mockResolvedValueOnce([revision("r1", 1, "有权限时的片段")])
      .mockImplementationOnce(
        () =>
          new Promise<IntelligenceSignal[]>((resolve) => {
            finish = resolve;
          }),
      ),
  };
  render(<EvidenceReader {...props} revisionApi={revisionApi} />);
  const opener = screen.getByRole("button", { name: "核对条款原文" });
  fireEvent.click(opener);
  const expand = await screen.findByRole("button", { name: "展开全文与版本" });
  fireEvent.click(expand);
  const dialog = screen.getByLabelText("全文与版本");
  fireEvent(dialog, new Event("cancel", { bubbles: true, cancelable: true }));
  expect(document.activeElement).toBe(expand);
  expect(screen.queryByText("有权限时的片段")).toBeNull();
  finish([]);
  await waitFor(() => expect(document.activeElement).toBe(opener));
  expect(screen.queryByRole("complementary", { name: "证据侧阅" })).toBeNull();
});

it("prints the selected readable revision only and removes the print copy on a failed recheck", async () => {
  let allowed = true;
  const revisionApi = {
    signalRevisions: vi.fn(async () =>
      allowed
        ? [
            revision("r1", 1, "首版授权签章要求"),
            revision("r2", 2, "第二版补交期限"),
            revision("cross", 3, "外部空间的正文", "other"),
          ]
        : [],
    ),
  };
  render(
    <WorkbenchEditionProvider value>
      <EvidenceReader {...props} revisionApi={revisionApi} />
    </WorkbenchEditionProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "核对条款原文" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "展开全文与版本" }),
  );
  const dialog = within(screen.getByLabelText("全文与版本"));
  const print = within(screen.getByLabelText("所选修订打印件"));
  expect(await print.findByText("首版授权签章要求")).toBeTruthy();
  expect(print.getByText(/引用位置/)).toBeTruthy();
  fireEvent.change(dialog.getByLabelText("可读修订"), {
    target: { value: "r2" },
  });
  expect(print.queryByText("首版授权签章要求")).toBeNull();
  expect(print.getByText("第二版补交期限")).toBeTruthy();
  expect(print.queryByText("外部空间的正文")).toBeNull();
  expect(print.queryByText(/引用位置/)).toBeNull();
  const startPrint = vi.spyOn(window, "print").mockImplementation(() => {});
  fireEvent.click(dialog.getByText("打印所选修订"));
  expect(startPrint).toHaveBeenCalledOnce();
  allowed = false;
  fireEvent.focus(window);
  await waitFor(() =>
    expect(dialog.queryByText("打印所选修订")).toBeNull(),
  );
  expect(print.queryByText("第二版补交期限")).toBeNull();
  expect(print.getByText("当前修订尚无可打印的授权正文。")).toBeTruthy();
});

it("finds authorised paragraphs in place, resets on revision change and keeps every paragraph", async () => {
  const old = revision("r1", 1, "第 01 包 · 授权书");
  old.spans.push({ ...old.spans[0], id: "second", text: "第 02 包 · 授权书" });
  const revisionApi = {
    signalRevisions: vi.fn(async () => [old, revision("r2", 2, "新版公告")]),
  };
  render(<EvidenceReader {...props} revisionApi={revisionApi} />);
  fireEvent.click(screen.getByText(props.label));
  fireEvent.click(await screen.findByText("展开全文与版本"));
  const dialog = within(await screen.findByLabelText("全文与版本"));
  const search = await dialog.findByLabelText("查找本版原文");
  fireEvent.change(search, { target: { value: "授权书" } });
  expect(dialog.getByText("1 / 2 段")).toBeInTheDocument();
  fireEvent.click(dialog.getByLabelText("下一匹配段"));
  expect(dialog.getByText("第 02 包 · 授权书").parentElement).toHaveAttribute("data-match", "true");
  fireEvent.change(search, { target: { value: "０００" } });
  expect(dialog.getByText("无匹配段落")).toBeInTheDocument();
  expect(dialog.getByText("第 01 包 · 授权书")).toBeInTheDocument();
  fireEvent.change(dialog.getByLabelText("可读修订"), { target: { value: "r2" } });
  expect(dialog.getByLabelText("查找本版原文")).toHaveValue("");
  expect(dialog.queryByText("第 02 包 · 授权书")).toBeNull();
});
