import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { TrackScreening } from "./r17-screening";
import { SectorRules } from "./sector-rules";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("2.167 adds scenario synonyms without broad AI keywords or breaking the subscription cap", () => {
  const change = vi.fn();
  const view = render(<SectorRules words={{}} change={change} />);
  fireEvent.click(screen.getByText("按行业补充词表"));
  const option = screen.getByRole("option", {
    name: "智能客服与知识应用",
  }) as HTMLOptionElement;
  fireEvent.change(screen.getByLabelText("行业主题"), {
    target: { value: option.value },
  });
  const add = screen.getByText("追加到草稿");
  expect(change).not.toHaveBeenCalled();
  fireEvent.click(add);
  const config = change.mock.calls[0][0];
  expect(config.synonym_groups).toContain("坐席辅助");
  expect(config.synonym_groups).toContain("检索增强生成");
  expect(new Set(config.synonym_groups.split(/[，|=]/)).size).toBe(24);
  view.rerender(<SectorRules words={{ terms: "另有关注" }} change={change} />);
  expect(add).toBeDisabled();
});

const original = {
  checked_at: "2026-01-01T02:00:00+00:00",
  snapshot: "a".repeat(64),
  batches: [
    { track: "t", state: "partial", started_at: "2026-01-01T01:00:00+00:00" },
  ],
  skipped: { unavailable: 2, snippet: 1 },
  merged: 1,
  rows: [
    {
      ref: "a123456789012345",
      title: "数字档案招标",
      signal_id: "one",
      deadline: "2026-01-01T06:00:00Z",
      kind: "software",
      window: "within24",
      queue: "urgent",
      checks: [],
      flags: [],
      evidence: [{ code: "software", offset: 20, quote: "采购标的：档案软件" }],
      matches: [{ track: "t", terms: ["数字档案"], reason: "响应期限尚未到" }],
    },
    {
      ref: "b123456789012345",
      title: "智能客服采购",
      signal_id: "two",
      deadline: null,
      kind: "mixed",
      window: "later",
      queue: "qualify",
      checks: ["bundle"],
      flags: [],
      evidence: [{ code: "bundle", offset: 50, quote: "须整包响应" }],
      matches: [{ track: "t", terms: ["客服"], reason: "已核时间" }],
    },
  ],
};
function mount(role = "owner") {
  const props = {
    base: "/api/commercial/spaces/test/tracks",
    tracks: [{ id: "t", data: { enabled: true, name: "应用开发" } }],
    space: { space_id: "test", role },
    token: "synthetic",
    onForbidden: vi.fn(),
    onExpired: vi.fn(),
    close: vi.fn(),
    openWork: vi.fn(),
    openSignal: vi.fn(),
  } as unknown as Parameters<typeof TrackScreening>[0];
  render(
    <section className="af-monitor">
      <TrackScreening {...props} />
    </section>,
  );
  return props;
}

it("2.172 intersects scope and risk, shows partial coverage, opens original and work views", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json(original)),
  );
  const props = mount();
  expect(await screen.findByText("数字档案招标")).toBeVisible();
  expect(screen.getByText(/覆盖不全/)).toHaveTextContent(
    "原件变化或不可读 2 条",
  );
  fireEvent.change(screen.getByLabelText("交付能力"), {
    target: { value: "mixed" },
  });
  expect(screen.queryByText("数字档案招标")).toBeNull();
  fireEvent.change(screen.getByLabelText("风险筛选"), {
    target: { value: "urgent" },
  });
  expect(screen.getByText(/暂无符合/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("风险筛选"), {
    target: { value: "checks" },
  });
  fireEvent.click(screen.getByText("智能客服采购"));
  expect(screen.getByText(/须整包响应/)).toBeVisible();
  fireEvent.click(screen.getByText("查看收件箱证据"));
  fireEvent.click(screen.getByText("进入岗位协作"));
  expect(props.openSignal).toHaveBeenCalledWith("two");
  expect(props.openWork).toHaveBeenCalledWith("two");
  fireEvent.click(screen.getByText("清空筛选"));
  await waitFor(() => expect(screen.getByText("数字档案招标")).toBeVisible());
  fireEvent.click(screen.getByLabelText("应用开发"));
  expect(screen.queryByText("数字档案招标")).toBeNull();
});

it("2.173 allocates current group in priority order, including empty or invalid budgets", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json(original)),
  );
  mount();
  fireEvent.click(await screen.findByText("核读估算 · 2 条约 10 分钟"));
  fireEvent.change(screen.getByLabelText("本轮可用分钟"), {
    target: { value: "7" },
  });
  fireEvent.click(screen.getByLabelText("仅看本轮清单"));
  expect(screen.getByText(/本轮可核 1 条，剩余 1 条/)).toBeVisible();
  expect(screen.getByText("数字档案招标")).toBeVisible();
  expect(screen.queryByText("智能客服采购")).toBeNull();
  fireEvent.click(screen.getByText("售前核资 1"));
  expect(screen.getByText("智能客服采购")).toBeVisible();
  expect(screen.getByText(/本轮可核 1 条，剩余 0 条/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("每条分钟"), {
    target: { value: "10" },
  });
  expect(screen.getByText(/本轮不足/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("每条分钟"), {
    target: { value: "0" },
  });
  expect(screen.getByText(/请填写整数/)).toBeVisible();
  expect(screen.getByText("智能客服采购")).toBeVisible();
});

it("2.174 fetches a fresh digest and exports only visible rows with bounded local labels", async () => {
  const send = vi.fn(async (url: string) =>
    Response.json(
      url.includes("confirm=")
        ? {
            snapshot: original.snapshot,
            rows: original.rows.map((r) => ({
              ...r,
              hits: 1,
              title: "=danger",
            })),
          }
        : original,
    ),
  );
  vi.stubGlobal("fetch", send);
  const anchor = vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(() => {});
  const file = vi.fn(() => "blob:trial");
  vi.stubGlobal("URL", { createObjectURL: file, revokeObjectURL: vi.fn() });
  try {
    mount();
    fireEvent.click(await screen.findByText("优先核读 1"));
    fireEvent.click(screen.getByText("导出脱敏表 · 1 条"));
    await waitFor(() => expect(anchor).toHaveBeenCalledOnce());
    expect(send.mock.calls[1][0]).toContain(
      "screen_track=t&confirm=" + original.snapshot,
    );
    const blob = (file.mock.calls as unknown as [Blob][])[0][0];
    const csv = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(blob);
    });
    expect(csv).toContain("R-a123456789012345,优先核读,软件与应用,24 小时内");
    expect(csv).not.toMatch(/danger|数字档案|b123456789012345|原文|https/);
  } finally {
    anchor.mockRestore();
  }
});

it("2.174 masks stale material after failed revalidation and keeps export off for viewers", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      url.includes("confirm=")
        ? Response.json({}, { status: 409 })
        : Response.json(original),
    ),
  );
  mount("viewer");
  await screen.findByText("数字档案招标");
  expect(screen.queryByText(/导出脱敏表/)).toBeNull();
  cleanup();
  mount();
  fireEvent.click(await screen.findByText("导出脱敏表 · 2 条"));
  await screen.findByText(/本次导出已取消/);
  expect(screen.queryByText("数字档案招标")).toBeNull();
});
