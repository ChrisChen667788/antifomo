import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { RadarFollowup } from "./r19-radar";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const row = {
  ref: "a",
  basis: "version",
  revision: 0,
  title: "系统开发采购公告",
  lot: "1",
  buyer: "合成机构",
  number: "X",
  terms: ["知识库"],
  queue: "待核读",
  next_step: "核交付",
  status: "open",
  ownership: "none",
  can_finish: true,
  timeline: [
    {
      signal_id: "original",
      revision_id: "rev",
      title: "系统开发采购公告",
      stage: "采购",
      match: "current",
      published: true,
      when: "2029-06-02",
      deadline: "2029-06-10T08:00:00+08:00",
      files: [
        {
          state: "可定位",
          version: 3,
          locator: "表 1 · 第 3 行",
          term: "知识库",
        },
      ],
    },
  ],
  suggestions: [],
};
function mount(role = "viewer", items: object[] = [row]) {
  const props = {
    base: "/api/commercial/spaces/s/tracks",
    token: "test",
    space: { space_id: "s", role },
    openSignal: vi.fn(),
    onExpired: vi.fn(),
    onForbidden: vi.fn(),
    close: vi.fn(),
  } as unknown as Parameters<typeof RadarFollowup>[0];
  const fetcher = vi.fn(
    async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") return Response.json({ status: "claimed" });
      return Response.json({ items, count: items.length, truncated: false });
    },
  );
  vi.stubGlobal("fetch", fetcher);
  render(<RadarFollowup {...props} />);
  return { props, fetcher };
}
it("2.227.2 exposes source locator but no reviewer controls to viewers", async () => {
  const { props } = mount();
  fireEvent.click(await screen.findByText("系统开发采购公告"));
  expect(screen.getByText(/第 3 行/)).toBeVisible();
  expect(screen.queryByText("认领核读")).toBeNull();
  fireEvent.click(screen.getByText("回原文核附件"));
  expect(props.openSignal).toHaveBeenCalledWith("original");
});
it("2.228.1 binds the claim to the read version and selected window", async () => {
  const { fetcher } = mount("owner");
  fireEvent.click(await screen.findByText("系统开发采购公告"));
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "4" } });
  fireEvent.click(screen.getByText("认领核读"));
  expect(await screen.findByText(/已认领，请留意/)).toBeVisible();
  const post = fetcher.mock.calls.find(([, init]) => init?.method === "POST");
  expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
    ref: "a",
    basis: "version",
    action: "claim",
    hours: 4,
    expected_revision: 0,
  });
});
it("2.228.2 withdraws completion for stale material", async () => {
  mount("owner", [{ ...row, status: "stale", ownership: "mine" }]);
  fireEvent.click(await screen.findByText("系统开发采购公告"));
  expect(screen.getByText("重新认领")).toBeVisible();
  expect(screen.queryByText("标记本版已核读")).toBeNull();
});
it("2.229.2 preserves the secondary lane and permits reopening", async () => {
  mount("owner", [
    row,
    {
      ...row,
      title: "设备招标公告",
      ref: "another",
      terms: [],
      scope_warning: "硬件为主",
    },
  ]);
  fireEvent.click(await screen.findByText("次读 · 1"));
  expect(screen.queryByText("系统开发采购公告")).toBeNull();
  fireEvent.click(screen.getByText("设备招标公告"));
  expect(screen.getByText(/建议次读/)).toBeVisible();
  fireEvent.click(screen.getByText("全部 · 2"));
  const restored = screen.getByRole("button", {
    name: /^系统开发采购公告/,
    expanded: false,
  });
  expect(restored).toBeVisible();
  fireEvent.click(restored);
  expect(restored).toHaveAttribute("aria-expanded", "true");
  expect(
    screen.getByRole("button", { name: "查看系统开发采购公告" }),
  ).toBeVisible();
});
