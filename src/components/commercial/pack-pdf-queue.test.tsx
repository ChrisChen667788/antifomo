import { afterEach, beforeEach, it, expect, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ServicePacks } from "./project-service-pack";
import type { Opportunity } from "@/lib/api/commercial-business";
import type { Pack } from "./project-delivery-data";

const pack: Pack = {
  id: "pack",
  revision: 3,
  created_at: "2026-12-12T00:00:00Z",
  data: {
    purpose: "internal",
    delivery_id: "project",
    delivery_revision: 7,
    rollback: "仅供内部核查",
    open_issues: [],
  },
};
const props = {
  onSourceRevoked: vi.fn(),
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  onSave: vi.fn(),
  userId: "author",
  token: "synthetic",
  space: { space_id: "space", name: "临时团队", role: "viewer" as const },
  opportunity: { id: "opp" } as Opportunity,
  assignees: [],
  context: { pocs: [], projects: [], signals: [], sources: [], packs: [pack] },
};
const base = "/api/commercial/opportunities/opp/service-packs/pack/pdf-jobs";
type Seed = { request_id: string; revision: number; document: string };
const files: string[] = [];
const tasks: Seed[] = [];
function status(seed: Seed, state: string, reason?: string) {
  return Response.json({
    ...seed,
    content_digest: "digest",
    status: state,
    position: state === "queued" ? 4 : 0,
    attempt: 1,
    reason,
  });
}
function okPDF() {
  return new Response("%PDF-1.7 mock", {
    headers: { "X-Content-Digest": "digest", "Content-Type": "application/pdf" },
  });
}
function denied() {
  return Response.json({ detail: { code: "commercial_service_pack_source_revoked" } }, { status: 403 });
}
function mock(callback: (url: string, req: RequestInit) => Response | Promise<Response>) {
  const handler = vi.fn(async (url: string, init: RequestInit = {}) => {
    if (url.endsWith(base) && init.method === "POST") tasks.push(JSON.parse(String(init.body)));
    return callback(url, init);
  });
  vi.stubGlobal("fetch", handler);
  return handler;
}
beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    files.push(this.download);
  });
  vi.stubGlobal(
    "URL",
    class extends URL {
      static createObjectURL() {
        return "blob:synthetic";
      }
      static revokeObjectURL() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  files.length = tasks.length = 0;
});
async function click(name: string) {
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name }));
  });
}
async function tick(ms = 1500) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}
function choose(name: string, value: string) {
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
}

it("同版 Word 在排队期间可直接取件，切换文档后仍按原冻结版次下载 PDF", async () => {
  let checks = 0;
  const fetch = mock((url) => {
    if (url.includes("/export?")) return new Response("word");
    if (url.endsWith(base)) return status(tasks[0], "queued");
    if (url.endsWith("/file")) return okPDF();
    return status(tasks[0], ++checks === 1 ? "running" : "ready");
  });
  render(<ServicePacks {...props} />);
  choose("导出移交包版本", "1");
  choose("导出文档", "solution");
  await click("排队生成 PDF");
  expect(tasks).toEqual([{ request_id: expect.any(String), revision: 1, document: "solution" }]);
  expect(screen.getByText(/队列第 4 位/)).toBeInTheDocument();
  choose("导出文档", "operations");
  choose("导出移交包版本", "2");
  await click("下载同版 Word");
  expect(files).toEqual(["方案说明-pack-r1.docx"]);
  expect(fetch.mock.calls[1][0]).toContain("/export?revision=1&format=docx&document=solution");
  await tick();
  expect(screen.getByText(/正在生成 PDF/)).toBeInTheDocument();
  await tick();
  await click("下载已生成 PDF");
  expect(fetch.mock.calls.at(-1)![0]).toContain(base + "/" + tasks[0].request_id + "/file");
  expect(files).toEqual(["方案说明-pack-r1.docx", "方案说明-pack-r1.pdf"]);
  await tick(10000);
  expect(checks).toBe(2);
});

it("取消会废弃在途轮询；重新排队更换请求号且沿用同版输入", async () => {
  let resolve!: (r: Response) => void;
  const fetch = mock((url, init) => {
    if (url.endsWith(base)) return status(tasks.at(-1)!, "queued");
    if (url.endsWith("/cancel") && init.method === "POST") return status(tasks[0], "cancelled");
    return new Promise((r) => {
      resolve = r;
    });
  });
  render(<ServicePacks {...props} />);
  await click("排队生成 PDF");
  await tick();
  await click("取消排队请求");
  expect(fetch.mock.calls[1][1]?.signal?.aborted).toBe(true);
  expect(screen.getByText(/已取消本人/)).toBeInTheDocument();
  await act(async () => resolve(status(tasks[0], "ready")));
  expect(screen.queryByText("下载已生成 PDF")).toBeNull();
  await click("重新排队");
  expect(tasks[1]).toMatchObject({ revision: 3, document: "full" });
  expect(tasks[1].request_id).not.toBe(tasks[0].request_id);
});

it("满载、超时和中文缺字各有原因，原 Word 按版次保留", async () => {
  const reasons = [
    "converter_timeout",
    "missing_embedded_cjk_font",
    "missing_visible_chinese",
    "missing_chinese_text",
    "converter_unavailable",
    "preview_busy",
  ];
  mock((url) => {
    if (url.includes("/export?")) return new Response("word");
    if (tasks.length === 1)
      return Response.json(
        { detail: { code: "commercial_pdf_unavailable", reason: "queue_full" } },
        { status: 503 },
      );
    return status(tasks.at(-1)!, "failed", reasons[tasks.length - 2]);
  });
  render(<ServicePacks {...props} />);
  await click("排队生成 PDF");
  expect(screen.getByText(/队列已满/)).toBeInTheDocument();
  await click("下载同版 Word");
  expect(files).toEqual(["服务移交-pack-r3.docx"]);
  for (const message of [
    /转换超时/,
    /未嵌入所需中文字体/,
    /未通过字形核查/,
    /未能核对中文正文/,
    /缺少可用的转换环境/,
    /转换服务繁忙/,
  ]) {
    await click("重新排队");
    expect(screen.getByText(message)).toBeInTheDocument();
  }
  expect(new Set(tasks.map((t) => t.request_id)).size).toBe(7);
});

it("取件时来源失权撤下本包入口，其他包仍可申请，不发文件", async () => {
  mock((url) => (url.endsWith("/file") ? denied() : status(tasks[0], "ready")));
  const view = render(<ServicePacks {...props} />);
  await click("排队生成 PDF");
  view.rerender(
    <ServicePacks {...props} context={{ ...props.context, packs: [pack, { ...pack, id: "other" }] }} />,
  );
  await click("下载已生成 PDF");
  expect(props.onSourceRevoked).toHaveBeenCalledWith("pack");
  expect(props.onForbidden).not.toHaveBeenCalled();
  expect(screen.queryByText("下载已生成 PDF")).toBeNull();
  expect(screen.queryByText("重新排队")).toBeNull();
  expect(screen.getAllByText("排队生成 PDF")).toHaveLength(1);
  expect(files).toHaveLength(0);
});

it("换账号立即清掉旧请求，迟到的成功文件和未执行轮询都被丢弃", async () => {
  let resolve!: (r: Response) => void;
  const fetch = mock((url) => {
    if (url.endsWith("/file"))
      return new Promise((r) => {
        resolve = r;
      });
    return status(tasks.at(-1)!, tasks.length === 1 ? "ready" : "queued");
  });
  const view = render(<ServicePacks {...props} />);
  await click("排队生成 PDF");
  await click("下载已生成 PDF");
  view.rerender(<ServicePacks {...props} token="other" userId="other" />);
  await act(async () => resolve(okPDF()));
  expect(files).toHaveLength(0);
  expect(screen.queryByText("下载已生成 PDF")).toBeNull();
  await click("排队生成 PDF");
  view.unmount();
  await tick(15000);
  expect(fetch).toHaveBeenCalledTimes(3);
});

it("提交结果不确定时沿用请求号，错版与摘要不一致不得取件，过期须重新申请", async () => {
  let check = 0;
  mock((url) => {
    if (url.endsWith(base) && tasks.length === 1) throw new Error("interrupt");
    if (url.endsWith(base) && tasks.length === 2) return status({ ...tasks[0], revision: 1 }, "ready");
    if (url.endsWith("/file")) {
      if (++check === 1)
        return new Response("pdf", {
          headers: { "Content-Type": "application/pdf", "X-Content-Digest": "mismatch" },
        });
      return new Response(null, { status: 410 });
    }
    return status(tasks[0], "ready");
  });
  render(<ServicePacks {...props} />);
  await click("排队生成 PDF");
  await click("重新核对请求");
  expect(tasks[1]).toEqual(tasks[0]);
  expect(screen.queryByText("下载已生成 PDF")).toBeNull();
  await click("重新核对请求");
  await click("下载已生成 PDF");
  expect(screen.getByText(/摘要与当前版不符/)).toBeInTheDocument();
  await click("重新核对请求");
  await click("下载已生成 PDF");
  expect(screen.getByText(/本次请求已失效/)).toBeInTheDocument();
  expect(screen.queryByText("下载已生成 PDF")).toBeNull();
  expect(files).toEqual([]);
});
