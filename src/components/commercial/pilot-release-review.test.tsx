import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { ReleaseReview } from "./pilot-release-review";
import {
  exampleBuild,
  previousBuild,
  rolloutGaps,
  reviewFixture,
} from "../../test/r15-release-review-fixture";
const props = {
  path: "/pilot/p",
  token: "sim",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  stopped: false,
  rehearsal: true,
};
const empty = {
  revision: 0,
  items: [],
  history: [],
  external_actions: 0,
  build_digest: null,
};
const set = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
const endpoint = "/pilot/p/release-review";
function start(
  opts: {
    empty?: boolean;
    stopped?: boolean;
    changed?: boolean;
    denied?: boolean;
  } = {},
) {
  const calls: { url: string; body: Record<string, unknown> }[] = [];
  const fetch = vi.fn(async (url: string, init: RequestInit) => {
    const q = new URL(url, "http://localhost");
    expect(q.pathname.endsWith(endpoint)).toBeTruthy();
    const build = q.searchParams.get("build_digest");
    if (init.method === "POST")
      calls.push({ url, body: JSON.parse(String(init.body)) });
    if (build && opts.denied)
      return Response.json({ detail: "授权已变化" }, { status: 403 });
    if (!build && opts.empty) return Response.json(empty);
    const data = reviewFixture(build ?? exampleBuild);
    if (build && opts.changed) data.revision++;
    return Response.json(data);
  });
  vi.stubGlobal("fetch", fetch);
  render(<ReleaseReview {...props} stopped={!!opts.stopped} />);
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("工程交接与发布审阅"));
  return { calls, fetch };
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});
it("首次无版本不显示控制项，候选摘要经校验后读取 28 项", async () => {
  const { fetch } = start({ empty: true });
  await screen.findByText(/尚无交接登记/);
  expect(screen.queryByRole("table")).toBeNull();
  set("候选版本 SHA-256", "bad");
  expect(screen.getByText("核对候选版本")).toBeDisabled();
  set("候选版本 SHA-256", exampleBuild.toUpperCase());
  fireEvent.click(screen.getByText("核对候选版本"));
  const table = await screen.findByRole("table");
  expect(within(table).getAllByRole("button")).toHaveLength(28);
  expect(fetch.mock.calls[1][0]).toContain(
    endpoint + "?build_digest=" + exampleBuild,
  );
});
it("原生限定、增强待核、外写缺权与扩围五类缺项分开呈现，历史只读", async () => {
  const { calls } = start();
  await screen.findByRole("table");
  expect(screen.getByText(/合成演练，无真实签发效力/)).toBeTruthy();
  fireEvent.click(
    screen.getByRole("button", { name: "MemOS 组织记忆 · 销售 · 待核" }),
  );
  expect(screen.getByText("缺净节时证明")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /CRM 外写 · 售前/ }));
  expect(screen.getByText("缺外写授权")).toBeTruthy();
  fireEvent.click(
    screen.getByRole("button", { name: "正式推广 · 服务 · 暂缓" }),
  );
  for (const line of rolloutGaps) expect(screen.getByText(line)).toBeTruthy();
  fireEvent.click(screen.getByText(/历史决定（只读）/));
  const old = screen.getByText(/旧版签收已撤销/).closest("article")!;
  expect(within(old).queryByRole("button")).toBeNull();
  expect(calls).toHaveLength(0);
});
it("新版本清空旧范围，提交使用面板总修订，不允许手填通过状态或回执", async () => {
  const { calls } = start();
  await screen.findByRole("table");
  set("候选版本 SHA-256", previousBuild);
  expect(screen.queryByLabelText("范围代码")).toBeNull();
  fireEvent.click(screen.getByText("核对候选版本"));
  await screen.findByText("新版请重新核证");
  expect(screen.getByLabelText("范围代码")).toHaveValue("");
  expect(screen.queryByLabelText("登记类型")).toBeNull();
  set("范围代码", "demo-local");
  set("回退版本号", "2.133");
  fireEvent.click(screen.getByText("仅登记决定"));
  await waitFor(() => expect(calls).toHaveLength(1));
  expect(calls[0].url.endsWith(endpoint)).toBeTruthy();
  expect(calls[0].body).toMatchObject({
    component: "native",
    role: "sales",
    build_digest: previousBuild,
    scope: "demo-local",
    action: "register",
    expected_revision: 3,
    idempotency_key: expect.any(String),
  });
  expect(calls[0].body).not.toHaveProperty("state");
  expect(calls[0].body).not.toHaveProperty("receipt_digests");
});
it("撤销按原范围办理，停调度后仅可撤销，日期或版本越界不发送", async () => {
  const { calls } = start({ stopped: true });
  await screen.findByRole("table");
  expect(screen.queryByText("追加登记")).toBeNull();
  set("范围代码", "bad code");
  fireEvent.click(screen.getByText("仅登记撤销"));
  await screen.findByText(/限 1–40/);
  set("范围代码", "other");
  fireEvent.click(screen.getByText("仅登记撤销"));
  await screen.findByText(/须沿用原范围/);
  set("范围代码", "内部范围码");
  set("回退版本号", "old");
  fireEvent.click(screen.getByText("仅登记撤销"));
  await screen.findByText(/请填写数字版本号/);
  set("回退版本号", "2.133");
  const next = (screen.getByLabelText("下次复核日") as HTMLInputElement).value;
  set("下次复核日", "2019-01-01");
  fireEvent.click(screen.getByText("仅登记撤销"));
  await screen.findByText(/复核日期应为未来/);
  expect(calls).toHaveLength(0);
  set("下次复核日", next);
  fireEvent.click(screen.getByText("仅登记撤销"));
  await waitFor(() =>
    expect(calls[0]?.body).toMatchObject({
      action: "revoke",
      scope: "内部范围码",
      expected_revision: 3,
    }),
  );
});
it("下载先查当前修订，不带出人名、自由文本和旧签收", async () => {
  const click = vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(() => {});
  const createObjectURL = vi.fn((blob: Blob) => "blob:synthetic-" + blob.size);
  const base = URL;
  class Local extends base {
    static createObjectURL = createObjectURL;
    static revokeObjectURL = vi.fn();
  }
  vi.stubGlobal("URL", Local);
  const { calls, fetch } = start();
  fireEvent.click(await screen.findByText("下载脱敏决定单"));
  await waitFor(() => expect(click).toHaveBeenCalledOnce());
  expect(fetch.mock.calls[1][0]).toContain("build_digest=" + exampleBuild);
  expect(calls).toHaveLength(0);
  const reader = new FileReader();
  const text = await new Promise<string>((resolve) => {
    reader.onload = () => resolve(String(reader.result));
    reader.readAsText(createObjectURL.mock.calls[0][0]);
  });
  expect(text).not.toMatch(/内部范围码|历史范围码|模拟签收人|缺净节时证明/);
  const record = JSON.parse(text);
  expect(record.entries).toHaveLength(28);
  expect(record.provenance).toBe("rehearsal");
  expect(text).not.toContain(previousBuild);
});
it("下载前版本有变化即停止", async () => {
  const click = vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(() => {});
  start({ changed: true });
  fireEvent.click(await screen.findByText("下载脱敏决定单"));
  await screen.findByText(/决定已变化/);
  expect(click).not.toHaveBeenCalled();
});
it("改查越权版本后不再显示旧签收记录", async () => {
  start({ denied: true });
  await screen.findByRole("table");
  set("候选版本 SHA-256", previousBuild);
  fireEvent.click(screen.getByText("核对候选版本"));
  await waitFor(() => expect(props.onForbidden).toHaveBeenCalled());
  expect(screen.queryByRole("table")).toBeNull();
  expect(document.body.textContent).not.toContain("模拟签收人");
});

it("岗位清单可直接定位，重复或缺失项不得导出", async () => {
  const { fetch } = start();
  await screen.findByRole("table");
  fireEvent.click(screen.getByText("按岗位查复核期限与缺项"));
  fireEvent.click(screen.getAllByText(/MemOS 组织记忆 · 缺/)[0]);
  expect(
    screen.getByRole("button", { name: "MemOS 组织记忆 · 销售 · 待核" }),
  ).toHaveAttribute("aria-pressed", "true");
  const corrupt = reviewFixture();
  corrupt.items[1] = corrupt.items[0];
  fetch.mockResolvedValueOnce(Response.json(corrupt));
  fireEvent.click(screen.getByText("下载脱敏决定单"));
  expect(await screen.findByText(/凭据或决定已变化/)).toBeTruthy();
});
