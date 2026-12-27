import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, fireEvent, screen } from "@testing-library/react";
import { intelligenceApi } from "@/lib/api/intelligence";
import { TEDSearch } from "./ted-search";
const props = {
  token: "example",
  space: { space_id: "synthetic", role: "editor" as const, name: "Example" },
  api: intelligenceApi,
  path: "/tests",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const filters = {
  country: "FRA",
  cpv: "72000000",
  since: "2025-02-03",
  until: "2025-02-07",
  limit: 5,
};
const row = {
  number: "12-2025",
  title: "Original",
  language: "eng",
  published: "2025-02-05",
  codes: ["72100000"],
  match: "category",
};
function sample(title: string, sha: string) {
  return Response.json({
    total: 1,
    retrieved: 1,
    excluded: 0,
    truncated: false,
    filters,
    items: [{ ...row, title }],
    response_sha256: sha,
  });
}
function submit() {
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(
    screen.getByRole("button", { name: /查询 TED 公告|重新查询首页/ }),
  );
}
async function initial(response?: Response) {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(sample("Original", "a".repeat(64)))
    .mockResolvedValueOnce(response ?? sample("Update", "b".repeat(64)));
  vi.stubGlobal("fetch", fetcher);
  const { rerender } = render(<TEDSearch {...props} />);
  for (const [label, value] of [
    ["采购方国家三字码", filters.country],
    ["CPV 采购分类", filters.cpv],
    ["发布起日", filters.since],
    ["发布止日", filters.until],
  ])
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  submit();
  fireEvent.click(await screen.findByRole("button", { name: "保留本次基线" }));
  expect(screen.getByText(/基线已读/)).toBeTruthy();
  return { fetcher, rerender };
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});
it("compares only after fresh consent, keeps evidence local and allows reversible review", async () => {
  const { fetcher } = await initial();
  expect(fetcher).toHaveBeenCalledTimes(1);
  submit();
  const mark = await screen.findByRole("button", { name: "标记已比对" });
  expect(screen.getByText("a".repeat(64))).toBeTruthy();
  expect(screen.getByText("b".repeat(64))).toBeTruthy();
  expect(
    screen.getByText(/12-2025 · 标题文字变化/, { selector: "p" }),
  ).toBeTruthy();
  fireEvent.click(mark);
  expect(screen.getByText("待复核 0 / 1 条")).toBeTruthy();
  const pending = screen.getByRole("button", { name: "仅看待复核" });
  fireEvent.click(pending);
  expect(screen.queryByText("Original")).toBeNull();
  fireEvent.click(pending);
  fireEvent.click(screen.getByRole("button", { name: "撤销比对标记" }));
  expect(screen.getByText("待复核 1 / 1 条")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("差异类型"), {
    target: { value: "missing" },
  });
  expect(screen.getByText(/当前筛选没有/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "清除基线" }));
  expect(screen.queryByText(/基线已读/)).toBeNull();
  expect(screen.getByText("Update")).toBeTruthy();
  expect(fetcher).toHaveBeenCalledTimes(2);
  expect(JSON.parse(fetcher.mock.calls[1][1].body)).toEqual({
    ...filters,
    confirmed: true,
    action: "ted_search",
  });
});
it.each([
  "path",
  "token",
  "space",
  "role",
  "condition",
  "pagehide",
  "visibility",
])("forgets the baseline on %s change", async (change) => {
  const { rerender } = await initial();
  if (change === "condition")
    fireEvent.change(screen.getByLabelText("CPV 采购分类"), {
      target: { value: "72200000" },
    });
  else if (change === "pagehide") fireEvent(window, new Event("pagehide"));
  else if (change === "visibility")
    fireEvent(document, new Event("visibilitychange"));
  else
    rerender(
      <TEDSearch
        {...props}
        token={change === "token" ? "another" : props.token}
        path={change === "path" ? "/other" : props.path}
        space={{
          ...props.space,
          space_id: change === "space" ? "other" : "synthetic",
          role: change === "role" ? "viewer" : "editor",
        }}
      />,
    );
  expect(screen.queryByText(/基线已读/)).toBeNull();
  expect(screen.queryByText("Original")).toBeNull();
});
it.each([401, 403, 404])("removes data after a %i response", async (status) => {
  await initial(Response.json({ detail: { code: "denied" } }, { status }));
  submit();
  await screen.findByRole("button", { name: "查询 TED 公告" });
  expect(screen.queryByText(/基线已读/)).toBeNull();
});
it("does not infer missing notices from a transport error", async () => {
  await initial(
    Response.json({ detail: { code: "ted_unavailable" } }, { status: 502 }),
  );
  submit();
  await screen.findByText(/未取得完整/);
  expect(screen.getByText(/基线已读/)).toBeTruthy();
  expect(screen.queryByText(/本次暂未见/)).toBeNull();
});

it("distinguishes an empty successful lookup from being withdrawn", async () => {
  await initial(
    Response.json({
      total: 0,
      retrieved: 0,
      excluded: 0,
      truncated: false,
      filters,
      items: [],
    }),
  );
  submit();
  await screen.findByText(/12-2025 · 本次暂未见/, { selector: "p" });
  expect(screen.getByText(/未见不代表撤回/)).toBeTruthy();
  expect(screen.getByText(/两次覆盖范围可能不同/)).toBeTruthy();
});
it("cautions on a title at the server truncation limit", async () => {
  await initial(sample("x".repeat(420), "invalid"));
  submit();
  await screen.findByText(/标题可能已截断/);
  expect(screen.getByText(/本页无可核对的摘要/)).toBeTruthy();
});
