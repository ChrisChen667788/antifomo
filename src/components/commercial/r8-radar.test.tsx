import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RadarSearch } from "./r8-radar-search";
import { ResearchBrief, ChangeImpacts } from "./r8-project-research";
import type { ProjectProps } from "./project-tools";
import type { IntelligenceProps } from "./source-panels";

const props = {
  userId: "seller",
  persona: "sales",
  space: { space_id: "S", role: "editor", name: "合成空间" },
  token: "t",
  opportunity: { id: "deal" },
  assignees: [],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function expand(title: string) {
  const el = screen.getByText(title).closest("details")!;
  el.open = true;
  fireEvent(el, new Event("toggle"));
}

it("loads only the current search and opens the selected authorized signal", async () => {
  const openSignal = vi.fn();
  let resume!: (r: Response) => void;
  const requests: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const url = new URL(input);
      if (url.pathname.endsWith("views")) return Response.json({ items: [] });
      requests.push(url.search);
      const region = url.searchParams.get("region");
      if (region === "上海")
        return new Promise<Response>((resolve) => {
          resume = resolve;
        });
      return Response.json({
        items: [
          {
            id: "visible",
            title: "苏州设备",
            kind: "procurement",
            buyer: "测试采购中心",
            package: "02",
            version: 1,
          },
        ],
        total: 1,
      });
    }),
  );
  render(
    <RadarSearch
      {...(props as unknown as IntelligenceProps)}
      openSignal={openSignal}
    />,
  );
  await screen.findByRole("button", { name: "苏州设备" });
  fireEvent.change(screen.getByLabelText("地域关键词"), {
    target: { value: "上海" },
  });
  fireEvent.click(screen.getByText("应用检索条件"));
  await waitFor(() => expect(resume).toBeTypeOf("function"));
  fireEvent.change(screen.getByLabelText("地域关键词"), {
    target: { value: "苏州" },
  });
  fireEvent.click(screen.getByText("应用检索条件"));
  await screen.findByRole("button", { name: "苏州设备" });
  await act(async () => {
    resume(
      Response.json({
        items: [{ id: "old", title: "旧地区已限制", version: 1 }],
        total: 1,
      }),
    );
  });
  expect(screen.queryByText("旧地区已限制")).toBeNull();
  const results = within(screen.getByRole("table", { name: "信号检索结果" }));
  expect(
    results.getAllByRole("columnheader").map((cell) => cell.textContent),
  ).toEqual(["公告名称", "信号类别", "采购主体", "标包", "修订"]);
  expect(results.getByRole("cell", { name: "02 包" })).toBeInTheDocument();
  expect(screen.getByText("地域关键词 · 苏州")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("地域关键词"), {
    target: { value: "北京" },
  });
  expect(screen.getByText("地域关键词 · 苏州")).toBeInTheDocument();
  expect(screen.queryByText("地域关键词 · 北京")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "苏州设备" }));
  expect(openSignal).toHaveBeenCalledWith("visible");
});

it("keeps a project author from reviewing their own draft and removes statements on revocation", async () => {
  const draft = {
    revision: 1,
    brief: {
      revision: 1,
      data: {
        author_id: "seller",
        title: "未公开简报",
        claims: [{ statement: "仅团队可见" }],
        status: "draft",
      },
    },
    sources_changed: false,
    sources: [],
  };
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json(draft))
    .mockResolvedValueOnce(
      Response.json({ ...draft, brief: null, sources_changed: true }),
    );
  vi.stubGlobal("fetch", fetch);
  render(<ResearchBrief {...props} />);
  expand("项目调研简报");
  await screen.findByDisplayValue("仅团队可见");
  expect(screen.queryByRole("button", { name: "通过简报复核" })).toBeNull();
  fireEvent.focus(window);
  await screen.findByText(/已有简报的来源已变更/);
  expect(screen.queryByDisplayValue("仅团队可见")).toBeNull();
  expect(screen.queryByDisplayValue("未公开简报")).toBeNull();
});

it("only opens a disposition on the selected package and keeps noncommercial personas read-only", async () => {
  const impact = {
    package: "02",
    kind: "bond",
    paragraph: 5,
    impact_key: "k",
    bid_revision: 2,
    signal_id: "s",
    span_id: "p",
    revision_id: "r",
    excerpt: "纸质保函送达时间变更",
    title: "更正",
    version: 2,
    action: null,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(Response.json({ items: [impact] })),
  );
  render(<ChangeImpacts {...props} persona="service" />);
  expand("本商机标包更正处置");
  fireEvent.click(
    await screen.findByRole("button", { name: /02 包 · 纸质保函/ }),
  );
  expect(screen.getByText(impact.excerpt)).toBeVisible();
  expect(screen.queryByRole("button", { name: "登记本项处置" })).toBeNull();
});

const reference = {
  signal_id: "s",
  revision_id: "r",
  span_id: "p",
  title: "采购公告",
  version: 1,
  paragraph: 2,
  quote: "依据原文",
};
const emptyBrief = {
  revision: 0,
  brief: null,
  sources_changed: false,
  sources: [reference],
};
const basisImpact = {
  ...reference,
  impact_key: "row",
  package: "02",
  kind: "bond",
  bid_revision: 1,
  excerpt: "保函送达",
  action_current: false,
  action: null,
};

// Keep a reauthorization request in flight so the check also covers the hidden interval.
function reading(initial: unknown) {
  let serve = () => Promise.resolve(Response.json(initial));
  vi.stubGlobal(
    "fetch",
    vi.fn(() => serve()),
  );
  return {
    pending() {
      let finish!: (r: Response) => void;
      serve = () =>
        new Promise<Response>((r) => {
          finish = r;
        });
      fireEvent.focus(window);
      return async (body: unknown, status = 200) => {
        await act(async () => finish(Response.json(body, { status })));
      };
    },
    async refresh(body: unknown) {
      serve = () => Promise.resolve(Response.json(body));
      await act(async () => fireEvent.focus(window));
    },
  };
}
function enter(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

it("restores the brief title, multiple claims and pins only after an unchanged read", async () => {
  const read = reading(emptyBrief);
  render(<ResearchBrief {...props} />);
  expand("项目调研简报");
  await screen.findByLabelText("简报题目");
  enter("简报题目", "专项调研");
  enter("判断内容 1", "需要保函");
  enter("引用依据 1", "p");
  fireEvent.click(screen.getByRole("button", { name: "增加判断" }));
  enter("判断内容 2", "询证开标时间");
  const visible = vi.spyOn(document, "hidden", "get");
  try {
    visible.mockReturnValue(true);
    fireEvent(document, new Event("visibilitychange"));
    expect(screen.queryByLabelText("简报题目")).toBeNull();
    expect(screen.queryByText("依据原文")).toBeNull();
    visible.mockReturnValue(false);
    const finish = read.pending();
    expect(screen.queryByDisplayValue("需要保函")).toBeNull();
    expect(screen.queryByRole("button", { name: "保存简报草稿" })).toBeNull();
    await finish(emptyBrief);
    expect(screen.getByLabelText("简报题目")).toHaveValue("专项调研");
    expect(screen.getByLabelText("判断内容 2")).toHaveValue("询证开标时间");
    expect(screen.getByLabelText("引用依据 1")).toHaveValue("p");
    expect(screen.getByText("依据原文")).toBeVisible();
  } finally {
    visible.mockRestore();
  }
});

it("permanently discards a draft when a source is withdrawn or the server denies access", async () => {
  const read = reading(emptyBrief);
  render(<ResearchBrief {...props} />);
  expand("项目调研简报");
  await screen.findByLabelText("判断内容 1");
  enter("判断内容 1", "曾引用授权公告");
  await read.refresh({ ...emptyBrief, sources: [] });
  expect(screen.getByLabelText("判断内容 1")).toHaveValue("");
  await read.refresh(emptyBrief);
  expect(screen.getByLabelText("判断内容 1")).toHaveValue("");
  enter("简报题目", "撤权前草稿");
  await read.pending()({ detail: "权限变更" }, 403);
  expect(screen.queryByLabelText("简报题目")).toBeNull();
  await read.refresh(emptyBrief);
  expect(screen.getByLabelText("简报题目")).toHaveValue("");
  enter("简报题目", "旧修订的草稿");
  await read.refresh({ ...emptyBrief, revision: 1 });
  expect(screen.getByLabelText("简报题目")).toHaveValue("");
});

it("retains a review comment across a focus check but clears it on an actor change", async () => {
  const draft = {
    ...emptyBrief,
    revision: 1,
    brief: {
      revision: 1,
      data: {
        title: "待审稿",
        claims: [{ statement: "判断正文" }],
        status: "draft",
        author_id: "author",
        review: null,
      },
    },
  };
  const read = reading(draft);
  const view = render(<ResearchBrief {...props} />);
  expand("项目调研简报");
  await screen.findByLabelText("简报复核意见");
  enter("简报复核意见", "要求再次确认");
  await read.refresh(draft);
  expect(screen.getByLabelText("简报复核意见")).toHaveValue("要求再次确认");
  view.rerender(<ResearchBrief {...props} userId="other" />);
  expect(await screen.findByLabelText("简报复核意见")).toHaveValue("");
});

it("retains unsubmitted package handling across focus and discards it on revision or withdrawal", async () => {
  const start = { items: [basisImpact] };
  const read = reading(start);
  render(<ChangeImpacts {...props} />);
  expand("本商机标包更正处置");
  fireEvent.click(
    await screen.findByRole("button", { name: /02 包 · 纸质保函/ }),
  );
  enter("处置结论", "adjusted");
  enter("处置依据或下一步", "向投标组核实");
  const finish = read.pending();
  expect(screen.queryByLabelText("处置依据或下一步")).toBeNull();
  expect(screen.queryByText("保函送达")).toBeNull();
  await finish(start);
  expect(screen.getByLabelText("处置结论")).toHaveValue("adjusted");
  expect(screen.getByLabelText("处置依据或下一步")).toHaveValue("向投标组核实");
  const updated = { items: [{ ...basisImpact, bid_revision: 2 }] };
  await read.refresh(updated);
  expect(screen.getByLabelText("处置结论")).toHaveValue("pending");
  expect(screen.getByLabelText("处置依据或下一步")).toHaveValue("");
  enter("处置依据或下一步", "仅原经办人可读");
  await read.refresh({ items: [] });
  expect(screen.queryByLabelText("处置依据或下一步")).toBeNull();
  await read.refresh(updated);
  expect(screen.getByLabelText("处置依据或下一步")).toHaveValue("");
});
