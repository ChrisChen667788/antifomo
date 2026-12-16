import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { intelligenceApi } from "@/lib/api/intelligence";
import { TrackReasons } from "./track-reasons";
const auth = {
  api: intelligenceApi,
  token: "synthetic",
  space: { space_id: "s", name: "合成团队", role: "editor" as const },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const item = {
  signal_id: "a",
  revision_id: "r",
  scope_kind: "mixed",
  disposition: "manual_review",
  title: "采购公告",
  reason: "设备与软件并存",
  rules_revision: 4,
  reasons: ["r", "old"].map((id) => ({
    revision_id: id,
    field: "implementation",
    polarity: "include",
    term: "知识库",
    term_group: "软件",
    quote: id === "r" ? "实施要求：部署知识库" : "异版证据",
    span_id: id,
    offset: 31,
  })),
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("只有同版理由可以定位，需核范围只发起一项交接，缺原件时只提示补证", () => {
  const openWork = vi.fn();
  const node = render(
    <TrackReasons auth={auth} item={item} openWork={openWork} />,
  );
  fireEvent.click(screen.getByText(/命中理由/));
  expect(screen.getByText("实施要求：部署知识库")).toBeTruthy();
  expect(screen.queryByText("异版证据")).toBeNull();
  expect(screen.getByText(/定位原件 · 第 32 字/)).toBeTruthy();
  fireEvent.click(screen.getByText("核实范围"));
  expect(openWork).toHaveBeenCalledExactlyOnceWith("a");
  node.rerender(
    <TrackReasons
      auth={auth}
      item={{ ...item, revision_id: undefined }}
      openWork={openWork}
    />,
  );
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.getByText(/请先补证/)).toBeTruthy();
});
it("跟踪意向前复核修订，归档写入同版反馈", async () => {
  const calls: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_: string, init: RequestInit) => {
      if (init.body) calls.push(JSON.parse(String(init.body)));
      return Response.json({
        items: [{ intent: { revision_id: "r" }, revision: 3, tracked: false }],
      });
    }),
  );
  render(
    <TrackReasons
      auth={auth}
      item={{ ...item, disposition: "track_intention" }}
      openWork={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText("跟踪意向"));
  await screen.findByText(/已加入意向跟踪/);
  expect(calls[0]).toMatchObject({
    decision: "track",
    expected_revision: 3,
    intent_revision: "r",
  });
  fireEvent.click(screen.getByText("归档为研究资料"));
  await waitFor(() =>
    expect(calls[1]).toMatchObject({
      revision_id: "r",
      outcome: "research_only",
    }),
  );
});
