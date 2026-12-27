import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { IntelligenceProps } from "./source-panels";
import { R7Coverage } from "./r7-radar";
const props: IntelligenceProps = {
  token: "synthetic",
  space: { space_id: "s", name: "合成团队", role: "editor" },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  api: {
    sources: vi.fn(async () => [{ id: "src", name: "合成栏目" }]),
  } as unknown as IntelligenceProps["api"],
};
const entry = {
  id: "reg",
  revision: 2,
  data: {
    source_id: "src",
    start: "2026-12-01",
    end: "2026-12-07",
    manifest_ref: "合成目录",
    manifest_complete: false,
    expected_urls: ["https://example.org/1", "https://example.org/2"],
  },
  source_name: "合成栏目",
  covered_on_time: 1,
  missing: 1,
  late: 0,
  rows: [
    {
      url: "https://example.org/1",
      status: "missing",
      stage: "failed",
      error_code: "source_timeout",
      last_attempt_at: "2026-12-01T08:00:00+08:00",
      run_id: "run-1",
      track_id: "tid",
    },
    { url: "https://example.org/2", status: "covered", stage: "unmatched" },
  ],
  pending: {
    lists: [{ url: "https://example.org/list" }],
    details: [{ url: "https://example.org/1" }],
  },
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("按环节定位订阅任务，失权刷新清空网址、正文提示和旧表单", async () => {
  let visible = true;
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ items: visible ? [entry] : [] })),
  );
  render(<R7Coverage {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: /合成栏目/ }));
  expect(screen.getByText(/目录未核全/)).toBeTruthy();
  expect(screen.getByText(/列表页积压 1/)).toBeTruthy();
  expect(screen.getByText(/详情页积压 1/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText(/按环节筛选/), {
    target: { value: "failed" },
  });
  expect(screen.queryByText("https://example.org/2")).toBeNull();
  expect(screen.getByText(/source_timeout/)).toBeTruthy();
  fireEvent.click(screen.getByText("查看任务 run-1"));
  expect(screen.getByText(/订阅编号 tid/)).toBeTruthy();
  visible = false;
  fireEvent.focus(window);
  await screen.findByText("尚未登记核查周期。");
  expect(document.body.innerText ?? document.body.textContent).not.toContain(
    "example.org",
  );
  expect(screen.queryByText(/合成目录/)).toBeNull();
  expect(
    (
      screen.getByRole("textbox", {
        name: /应收录公告网址/,
      }) as HTMLTextAreaElement
    ).value,
  ).toBe("");
});
it("新目录默认待核，保留原地址次序和显式分类", async () => {
  const send = vi.fn(async () => Response.json({ items: [] }));
  vi.stubGlobal("fetch", send);
  render(<R7Coverage {...props} />);
  await screen.findByText("尚未登记核查周期。");
  fireEvent.change(screen.getByLabelText("来源栏目"), {
    target: { value: "src" },
  });
  fireEvent.change(screen.getByLabelText(/应收录公告网址/), {
    target: {
      value:
        "政策 https://example.org/1\n采购意向 https://example.org/2\nhttps://example.org/3",
    },
  });
  fireEvent.submit(screen.getByText("保存核查周期").closest("form")!);
  await waitFor(() => expect(send.mock.calls.length).toBeGreaterThan(1));
  const body = JSON.parse(
    (send.mock.calls as unknown as [string, RequestInit][])[1][1]
      .body as string,
  );
  expect(body.manifest_complete).toBe(false);
  expect(body.categories).toEqual(["policy", "intention", "unknown"]);
  expect(body.expected_urls).toEqual([
    "https://example.org/1",
    "https://example.org/2",
    "https://example.org/3",
  ]);
});
