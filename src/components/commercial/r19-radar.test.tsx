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
function mount(
  role = "viewer",
  items: object[] = [row],
  snapshot?: { as_of: string; truncated?: boolean },
) {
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
      return Response.json({
        items,
        count: items.length,
        truncated: false,
        ...snapshot,
      });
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

const snapshot = { as_of: "2029-06-10T06:00:00+08:00" };
const revised = {
  ...row,
  title: "数据治理更正项目",
  ref: "change",
  queue: "变更待核",
  number: "F-123",
  deadline: "2029-06-10T08:00:00+08:00",
  submission: {
    window: "h4",
    revision_id: "rev",
    previous: "2029-06-10T09:15:00+08:00",
    shift_minutes: -75,
  },
};
const gap = {
  ...row,
  title: "待补附件的项目",
  ref: "files",
  queue: "附件待补",
  gap: true,
  can_finish: false,
  ownership: "other",
  status: "claimed",
  deadline: "2029-06-11T06:00:00+08:00",
  submission: { window: "h24", revision_id: "rev" },
};
const late = {
  ...row,
  title: "内部核读已超时",
  ref: "reading",
  ownership: "mine",
  status: "claimed",
  due: "2029-06-08T10:00:00+08:00",
  overdue: true,
  deadline: "2029-07-01T09:00:00+08:00",
  submission: { window: "later" },
};

it("surfaces corrected and attachment-blocked deadlines independently from internal reading expiry", async () => {
  const { fetcher } = mount("viewer", [late, gap, revised], snapshot);
  fireEvent.click(await screen.findByRole("button", { name: "24 小时内 2" }));
  expect(
    screen
      .getAllByRole("article")
      .map((item) => item.querySelector("strong")?.textContent),
  ).toEqual([revised.title, gap.title]);
  expect(screen.queryByText(late.title)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "临期未认领 1" }));
  expect(screen.getByText(revised.title)).toBeVisible();
  expect(screen.queryByText(gap.title)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "更正提前 1" }));
  fireEvent.click(screen.getByText(revised.title));
  expect(screen.getByText(/递交时点提前 1 小时 15 分钟/)).toHaveTextContent(
    "上次 2029-06-10 09:15，本次 2029-06-10 08:00",
  );
  expect(screen.getByText("当前递交时点出处")).toBeVisible();
  expect(screen.queryByText("认领核读")).toBeNull();
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("previews the cap before claiming and never changes a claim from a filter click", async () => {
  const { fetcher } = mount("owner", [revised], snapshot);
  fireEvent.click(await screen.findByText(revised.title));
  expect(screen.getByText(/距递交不足 24 小时/)).toHaveTextContent(
    "最晚至 2029-06-10 08:00",
  );
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "4" } });
  expect(screen.getByText(/距递交不足 4 小时/)).toBeVisible();
  expect(fetcher).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("认领核读"));
  await screen.findByText(/已认领，请留意/);
  const post = fetcher.mock.calls.find(([, init]) => init?.method === "POST");
  expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
    hours: 4,
    ref: "change",
    basis: "version",
  });
});

it("intersects normalised queries, workflow groups and deadlines, then clears an empty filter with keyboard focus", async () => {
  const { fetcher } = mount("viewer", [gap, revised, late], snapshot);
  const search = await screen.findByRole("searchbox");
  fireEvent.change(search, { target: { value: "Ｆ-１２３　知识库 １包" } });
  expect(screen.getAllByRole("article")).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "4 小时内 1" }));
  fireEvent.click(screen.getByText("附件待补 · 0"));
  expect(screen.queryByText(revised.title)).toBeNull();
  fireEvent.click(screen.getByText("清除全部筛选"));
  expect(search).toHaveFocus();
  expect(search).toHaveValue("");
  expect(screen.getAllByRole("article")).toHaveLength(3);
  expect(
    screen.getByRole("button", { name: "全部时点 3", pressed: true }),
  ).toBeVisible();
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("keeps stopped, uncertain and unmatched historical clocks out of the live window", async () => {
  const { fetcher } = mount(
    "viewer",
    [
      { ...revised, submission: { window: "unknown" }, deadline: null },
      { ...gap, submission: { window: "stopped" }, deadline: null },
      { ...late, submission: { window: "watch" }, deadline: null },
    ],
    { ...snapshot, truncated: true },
  );
  expect(await screen.findByText(/仅检查最近 150 份/)).toBeVisible();
  expect(screen.getByRole("button", { name: "48 小时内 0" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "时点不明 1" }));
  expect(screen.getByText(revised.title)).toBeVisible();
  expect(screen.queryByText(gap.title)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "停办核对 1" }));
  expect(screen.queryByText(revised.title)).toBeNull();
  expect(screen.getByText(gap.title)).toBeVisible();
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("matches an explicit package exactly and never carries the review period to another package", async () => {
  const second = {
    ...revised,
    title: "采购第 01 包更正公告关联",
    ref: "second",
    lot: "11",
  };
  mount("owner", [revised, second], snapshot);
  const search = await screen.findByRole("searchbox");
  for (const query of ["第 ０１ 包", "一包", "包号：01", "标包 1"]) {
    fireEvent.change(search, { target: { value: query } });
    expect(screen.getByText(revised.title)).toBeVisible();
    expect(screen.queryByText(second.title)).toBeNull();
  }
  fireEvent.click(screen.getByText(revised.title));
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "4" } });
  fireEvent.change(search, { target: { value: "第十一包" } });
  fireEvent.click(screen.getByText(second.title));
  expect(screen.getByRole("combobox")).toHaveValue("24");
  expect(screen.queryByText(revised.title)).toBeNull();
});

const morningRows = [
  {
    ...row,
    title: "合成客户甲待报名",
    ref: "R-PRIVATE",
    shift: "claim",
    submission: { window: "h4" },
    deadline: "2029-06-10T08:00:00+08:00",
    owner_name: "个体甲",
  },
  { ...revised, shift: "recheck", title: "合成客户甲有补遗" },
  { ...gap, shift: "later", title: "合成客户甲明日递交" },
  {
    ...late,
    shift: "follow",
    title: "合成客户甲今日待确认",
    deadline: "2029-06-10T16:00:00+08:00",
    submission: { window: "h24" },
  },
  {
    ...row,
    ref: "halt",
    shift: "stopped",
    title: "合成客户甲已终止",
    submission: { window: "stopped" },
  },
  { ...row, ref: "unmatched", shift: "claim", title: "合成客户乙" },
];

it("hands off only the confirmed intersection and restores search, category, window and focus", async () => {
  const { fetcher } = mount("viewer", morningRows, snapshot);
  fireEvent.change(await screen.findByRole("searchbox"), {
    target: { value: "客户甲" },
  });
  fireEvent.click(screen.getByText("附件线索 · 5"));
  fireEvent.click(screen.getByRole("button", { name: "24 小时内 4" }));
  fireEvent.click(screen.getByText("按此范围交班"));
  const text = screen.getByLabelText(/交班摘要 ·/) as HTMLTextAreaElement;
  expect(text.value).toContain("当前筛选 4 条");
  expect(text.value).toContain("今日待认领 1 条");
  expect(text.value).toContain("时点须复验 1 条");
  expect(text.value).not.toContain("已停办或已过期");
  fireEvent.click(screen.getByRole("button", { name: /^今日待认领/ }));
  expect(screen.getAllByRole("article")).toHaveLength(1);
  expect(
    screen.getByRole("button", { name: /^合成客户甲待报名/ }),
  ).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: /^时点须复验/ }));
  expect(
    screen.getByRole("button", { name: /^合成客户甲有补遗/ }),
  ).toHaveFocus();
  fireEvent.click(screen.getByText("返回原筛选"));
  expect(screen.getByRole("searchbox")).toHaveValue("客户甲");
  expect(screen.getByRole("searchbox")).toHaveFocus();
  expect(
    screen.getByRole("button", { name: "24 小时内 4", pressed: true }),
  ).toBeVisible();
  expect(
    screen.getByRole("button", { name: "附件线索 · 4", pressed: true }),
  ).toBeVisible();
  expect(screen.getAllByRole("article")).toHaveLength(4);
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("copies only the visible aggregate and never copies project data or staff identities", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal(
    "navigator",
    Object.create(navigator, { clipboard: { value: { writeText } } }),
  );
  const { fetcher } = mount("owner", morningRows, snapshot);
  fireEvent.click(await screen.findByText("按此范围交班"));
  expect(writeText).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("复制交班摘要"));
  await screen.findByText("已复制交班摘要。");
  const summary = writeText.mock.calls[0][0];
  expect(summary).toContain("今日待认领 2 条");
  expect(summary).toContain("已停办或已过期 1 条");
  expect(summary).not.toMatch(
    /合成|客户甲|个体甲|知识库|R-PRIVATE|F-123|rev|original|2029-06-10 08:00/,
  );
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("does not interpret a truncated scope as zero unclaimed submissions, and selects the text on clipboard failure", async () => {
  vi.stubGlobal(
    "navigator",
    Object.create(navigator, {
      clipboard: {
        value: {
          writeText: vi.fn().mockRejectedValue(new Error("unavailable")),
        },
      },
    }),
  );
  mount("viewer", [morningRows[1], morningRows[4]], {
    ...snapshot,
    truncated: true,
  });
  fireEvent.click(await screen.findByText("按此范围交班"));
  expect(
    screen.getByRole("button", { name: /^今日待认领 · 待核/ }),
  ).toBeDisabled();
  fireEvent.click(screen.getByText("复制交班摘要"));
  await screen.findByText(/无法直接复制/);
  const text = screen.getByLabelText(/交班摘要 ·/) as HTMLTextAreaElement;
  expect(text).toHaveFocus();
  expect(text.selectionEnd - text.selectionStart).toBe(text.value.length);
  expect(text.value).toContain("不能确认今日待认领总数");
  expect(text.value).not.toContain("今日待认领 0 条");
  fireEvent.click(screen.getByRole("button", { name: /^已停办或已过期/ }));
  expect(screen.getAllByRole("article")).toHaveLength(1);
  expect(screen.getByText("合成客户甲已终止")).toBeVisible();
});
