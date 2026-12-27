import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { LocalMethods } from "./v4-methods";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("opens the approved method only on request, sends no history and binds the version", async () => {
  const result = {
    stage: "lead",
    manager: false,
    owner: false,
    own: [],
    uses: [],
    entries: [],
    recipients: [],
    suggestions: [
      {
        job: "sales",
        id: "test",
        revision: 3,
        expires: "2030-01-01",
        fields: {
          condition: "适用条件一",
          question: "谁负责验收",
          stop: "已验收",
          handoff: "问题清单",
          verify: "负责人确认",
        },
      },
    ],
  };
  const fetcher = vi.fn(async (_: RequestInfo | URL, init?: RequestInit) =>
    Response.json(init?.method === "POST" ? { revision: 1 } : result),
  );
  vi.stubGlobal("fetch", fetcher);
  const props = {
    lang: "zh",
    token: "fixture",
    path: "/fixtures/lessons/methods",
    onExpired: vi.fn(),
    onForbidden: vi.fn(),
  } as unknown as Parameters<typeof LocalMethods>[0];
  render(<LocalMethods {...props} />);
  expect(fetcher).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("跨项目经验 · 本地方法库"));
  expect(await screen.findByText("谁负责验收")).toBeVisible();
  fireEvent.click(screen.getByText("选用并自行核实"));
  await waitFor(() =>
    expect(fetcher.mock.calls.length).toBeGreaterThanOrEqual(3),
  );
  const mutation = fetcher.mock.calls.find(
    ([, opts]) => opts?.method === "POST",
  );
  const body = String(mutation?.[1]?.body);
  expect(body).not.toContain("谁负责验收");
  expect(JSON.parse(body)).toMatchObject({
    method_id: "test",
    version: 3,
    action: "select",
    region: "CN",
  });
  expect(screen.queryByText("独立复核并发布")).toBeNull();
});

it("pins the selected current evidence gap without submitting a historical proof", async () => {
  const target = (i: number) => ({
    pin: "pin-" + i,
    kind: "proof",
    lot: "Lot-" + i,
    page: i,
    line: i + 3,
    required: ["authorization"],
  });
  const data = {
    stage: "proposal",
    manager: false,
    owner: false,
    entries: [],
    own: [],
    uses: [],
    recipients: [],
    suggestions: [
      {
        id: "method",
        revision: 2,
        job: "sa",
        fields: {
          question: "需要何种授权证明",
          condition: "缺证明",
          handoff: "疑问清单",
          stop: "不适用",
          verify: "回到原文",
        },
        expires: "2030-01-01",
        targets: [target(1), target(2)],
      },
    ],
  };
  const fetcher = vi.fn(async (_: RequestInfo | URL, opts?: RequestInit) =>
    Response.json(opts?.method === "POST" ? {} : data),
  );
  vi.stubGlobal("fetch", fetcher);
  const props = {
    lang: "zh",
    token: "fixture",
    path: "/lessons/methods",
    onExpired: vi.fn(),
    onForbidden: vi.fn(),
  } as unknown as Parameters<typeof LocalMethods>[0];
  render(<LocalMethods {...props} />);
  fireEvent.click(screen.getByText("跨项目经验 · 本地方法库"));
  fireEvent.change(
    await screen.findByRole("combobox", { name: "绑定本项目待办" }),
    { target: { value: "pin-2" } },
  );
  fireEvent.click(screen.getByText("选用并自行核实"));
  await waitFor(() =>
    expect(fetcher.mock.calls.length).toBeGreaterThanOrEqual(3),
  );
  const body = String(
    fetcher.mock.calls.find(([, opts]) => opts?.method === "POST")?.[1]?.body,
  );
  expect(JSON.parse(body)).toMatchObject({
    method_id: "method",
    version: 2,
    target: "pin-2",
  });
  expect(body).not.toContain("授权证明");
});
