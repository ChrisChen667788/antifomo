import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { R12BidBook } from "./r12-bid";
import type { ProjectProps } from "./project-tools";
import type { Book } from "./r12-bid-editor";
const props = {
  token: "token",
  space: { space_id: "s", role: "editor" },
  opportunity: { id: "opp" },
  assignees: [],
  userId: "user",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
const base: Book = {
  revision: 0,
  bid_revision: 4,
  rows: [
    {
      id: "row",
      label: "权限审计",
      source_keys: ["src"],
      proof_available: false,
    },
  ],
  sources: {
    src: {
      quote: "必须具备访问审计",
      signal_id: "signal",
      span_id: "span",
      revision_id: "rev",
    },
  },
  criteria: [],
  coverage: [{ key: "src", rows: ["row"] }],
  questions: [],
  sections: [],
  receipts: [],
  reply_keys: [],
  queue: [],
  blockers: [{ code: "unsplit", label: "请拆分要求", target: "row" }],
  clock: null,
  document: "审计",
  sha256: "abc",
  citation_count: 0,
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function stub(view: Book, posts: unknown[] = []) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/bids"))
        return Response.json({
          items: [
            { id: "bid-a", data: { package_key: "A", title: "合成项目" } },
          ],
        });
      if (path.includes("/verify/"))
        return Response.json({ valid: false, sha256: "hash-old" });
      if (init?.method === "POST") {
        posts.push(JSON.parse(String(init.body)));
        return Response.json({
          ...view,
          revision: 1,
          criteria: [
            {
              id: "c",
              row_id: "row",
              check: "检查审计报告",
              obligation: "required",
              pin: view.sources.src,
              ready: false,
              status: "unassessed",
            },
          ],
        });
      }
      return Response.json(view);
    }),
  );
}
it("captures a real clause and the selected package and book revisions", async () => {
  const posts: unknown[] = [];
  stub(base, posts);
  render(<R12BidBook {...props} />);
  expect(await screen.findByLabelText("条款原文")).toHaveValue("src");
  expect(screen.getByLabelText("验收原句")).toHaveValue("必须具备访问审计");
  fireEvent.change(screen.getByLabelText("验收检查项"), {
    target: { value: "检查审计报告" },
  });
  fireEvent.click(screen.getByRole("button", { name: "登记验收子项" }));
  expect(await screen.findByText("检查审计报告")).toBeInTheDocument();
  expect(posts).toEqual([
    expect.objectContaining({
      action: "split",
      row_id: "row",
      source_key: "src",
      quote: "必须具备访问审计",
      obligation: "required",
      check: "检查审计报告",
      bid_revision: 4,
      expected_revision: 0,
    }),
  ]);
});
it("keeps a viewer on read-only preflight and checks a lapsed receipt on demand", async () => {
  stub({
    ...base,
    receipts: [
      {
        id: "r",
        valid: false,
        sha256: "hash-old",
        at: "2030-01-01T10:00:00+08:00",
      },
    ],
  });
  render(<R12BidBook {...props} space={{ ...props.space, role: "viewer" }} />);
  expect(await screen.findByLabelText("标包条款")).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "登记验收子项" }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "截标检查与签发" }));
  expect(screen.getByText("截标时间待核实")).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "下载已签响应稿" }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "核验回执" }));
  expect(await screen.findByText(/签发已失效.*hash-old/)).toBeInTheDocument();
});
it("requires at least one reviewed criterion before drafting a paragraph", async () => {
  stub({
    ...base,
    criteria: [
      {
        id: "c",
        row_id: "row",
        check: "已核实审计",
        obligation: "required",
        pin: base.sources.src,
        ready: true,
        status: "verified",
      },
    ],
  });
  render(<R12BidBook {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "响应正文" }));
  fireEvent.change(screen.getByLabelText("段落标题"), {
    target: { value: "审计" },
  });
  fireEvent.change(screen.getByLabelText("写入对外响应稿的正文"), {
    target: { value: "将交付报告。" },
  });
  expect(screen.getByRole("button", { name: "保存响应段落" })).toBeDisabled();
  fireEvent.click(screen.getByLabelText("已核实审计"));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "保存响应段落" })).toBeEnabled(),
  );
});

it("keeps an editor in the workspace after a blocked historical source and asks for explicit recovery", async () => {
  const posts: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/bids"))
        return Response.json({
          items: [{ id: "b", data: { package_key: "A", title: "采购标包" } }],
        });
      if (path.endsWith("?recovery=true"))
        return Response.json({
          restart_available: true,
          revision: 11,
          bid_revision: 4,
        });
      if (init?.method === "POST") {
        posts.push(JSON.parse(String(init.body)));
        return Response.json({
          ...base,
          revision: 12,
          restart: {
            by: "user",
            at: "2030-01-01T10:00:00Z",
            reason: "依据撤回",
            sealed_through: 11,
          },
        });
      }
      return Response.json({ detail: "Knowledge withdrawn" }, { status: 403 });
    }),
  );
  const forbidden = vi.fn();
  render(<R12BidBook {...props} onForbidden={forbidden} />);
  expect(await screen.findByText("旧稿的依据已不可读取")).toBeInTheDocument();
  expect(screen.queryByText("核实审计")).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("重新建稿原因"), {
    target: { value: "依据撤回" },
  });
  const confirmation = screen.getByLabelText("输入“封存旧稿并重新建稿”以确认");
  fireEvent.change(confirmation, { target: { value: "同意" } });
  fireEvent.click(screen.getByRole("button", { name: "确认封存并重新建稿" }));
  expect(await screen.findByText("确认短句须完整匹配。")).toBeInTheDocument();
  expect(posts).toEqual([]);
  fireEvent.change(confirmation, { target: { value: "封存旧稿并重新建稿" } });
  fireEvent.click(screen.getByRole("button", { name: "确认封存并重新建稿" }));
  expect(
    await screen.findByText("旧稿已封存，已从当前授权标包建立空白稿。"),
  ).toBeInTheDocument();
  expect(screen.getByText("本稿重建记录")).toBeInTheDocument();
  expect(posts).toEqual([
    expect.objectContaining({
      action: "restart",
      reason: "依据撤回",
      confirmation: "封存旧稿并重新建稿",
      expected_revision: 11,
      bid_revision: 4,
    }),
  ]);
  expect(forbidden).not.toHaveBeenCalled();
});
it("does not offer recovery if the current package itself is no longer authorized", async () => {
  const forbidden = vi.fn();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) =>
      path.endsWith("/bids")
        ? Response.json({
            items: [{ id: "b", data: { package_key: "A", title: "标包" } }],
          })
        : Response.json(
            { detail: { code: "source_access_denied" } },
            { status: 403 },
          ),
    ),
  );
  render(<R12BidBook {...props} onForbidden={forbidden} />);
  await waitFor(() => expect(forbidden).toHaveBeenCalledWith("source"));
  expect(screen.queryByText("旧稿的依据已不可读取")).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "确认封存并重新建稿" }),
  ).not.toBeInTheDocument();
});

it("focuses the missing proof and keeps the draft across a concurrent revision", async () => {
  const view = {
    ...base,
    revision: 2,
    rows: base.rows.map((r) => ({ ...r, proof_available: true })),
    criteria: [
      {
        id: "c",
        row_id: "row",
        check: "核查支持证明",
        obligation: "required",
        pin: base.sources.src,
        ready: false,
        status: "unassessed",
      },
    ],
  };
  let posts = 0;
  const revisions: number[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/bids"))
        return Response.json({
          items: [{ id: "b", data: { package_key: "A", title: "标包" } }],
        });
      if (init?.method === "POST") {
        const raw = JSON.parse(String(init.body));
        revisions.push(raw.expected_revision);
        posts++;
        if (posts === 1)
          return Response.json(
            { detail: { code: "bid_proof_required", field: "proof" } },
            { status: 422 },
          );
        if (posts === 2)
          return Response.json(
            {
              detail: {
                code: "bid_revision_changed",
                field: "expected_revision",
              },
            },
            { status: 409 },
          );
        return Response.json({ ...view, revision: 4 });
      }
      if (
        path.includes("knowledge-entries") ||
        path.includes("capability-claims")
      )
        return Response.json({ items: [] });
      return Response.json({ ...view, revision: posts > 1 ? 3 : 2 });
    }),
  );
  render(<R12BidBook {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "证明与澄清" }));
  fireEvent.change(screen.getByLabelText("满足度"), {
    target: { value: "full" },
  });
  fireEvent.change(screen.getByLabelText("判断依据（内部）"), {
    target: { value: "这是模拟售前要保留的判断" },
  });
  fireEvent.click(screen.getByRole("button", { name: "提交满足度判断" }));
  expect(
    await screen.findByRole("button", { name: "载入已审核的证明" }),
  ).toBeInTheDocument();
  await waitFor(() => expect(screen.getByLabelText("支持材料")).toHaveFocus());
  fireEvent.change(screen.getByLabelText("支持材料"), {
    target: { value: "row" },
  });
  fireEvent.click(screen.getByRole("button", { name: "提交满足度判断" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "核对最新版本并保留草稿" }),
  );
  await screen.findByText(/已载入第 3 版/);
  expect(screen.getByLabelText("判断依据（内部）")).toHaveValue(
    "这是模拟售前要保留的判断",
  );
  fireEvent.click(screen.getByRole("button", { name: "提交满足度判断" }));
  await screen.findByText("标包响应记录已保存");
  expect(revisions).toEqual([2, 2, 3]);
});

it("searches inside the package, previews an edition and only submits its selected current answer", async () => {
  const view = {
    ...base,
    criteria: [
      {
        id: "c",
        row_id: "row",
        check: "支持证明",
        obligation: "required",
        pin: base.sources.src,
        ready: false,
        status: "unassessed",
      },
    ],
    questions: [
      { id: "q", target: "c", question: "接受电子报告吗？", reply: null },
    ],
  };
  const item = {
    id: "edition",
    title: "采购答疑",
    source: "采购方",
    signal_id: "signal",
    revision_id: "revision",
    version: 3,
    identity: {
      buyer: "合成机构",
      project_number: "RC-08",
      package_number: "A",
    },
    status: "matched",
  };
  const posts: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/bids"))
        return Response.json({
          items: [{ id: "b", data: { package_key: "A", title: "标包" } }],
        });
      if (path.includes("/clarifications?"))
        return Response.json({
          items: [
            item,
            { ...item, id: "old", version: 2, status: "historical" },
          ],
          next_cursor: null,
          identity_incomplete: false,
        });
      if (path.endsWith("/clarifications/old"))
        return Response.json({
          ...item,
          version: 2,
          status: "historical",
          spans: [{ id: "p0", text: "答复：纸质。" }],
        });
      if (path.endsWith("/clarifications/edition"))
        return Response.json({
          ...item,
          spans: [{ id: "p1", text: "答复：接受电子报告。" }],
        });
      if (init?.method === "POST") posts.push(JSON.parse(String(init.body)));
      return Response.json(view);
    }),
  );
  render(<R12BidBook {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "证明与澄清" }));
  fireEvent.click(
    screen.getByRole("button", { name: "查找已入库的独立答疑公告" }),
  );
  fireEvent.click(
    await screen.findByRole("button", { name: "采购答疑 · 第 2 版" }),
  );
  expect(
    await screen.findByText("历史修订供核查，请选择当前有效修订登记答复。"),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "登记答疑公告原句" }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "采购答疑 · 第 3 版" }));
  fireEvent.change(await screen.findByLabelText("采购答疑公告与段落"), {
    target: { value: "0" },
  });
  fireEvent.change(screen.getByLabelText("核对后的答复原句"), {
    target: { value: "接受电子报告" },
  });
  fireEvent.click(screen.getByRole("button", { name: "登记答疑公告原句" }));
  await waitFor(() => expect(posts).toHaveLength(1));
  expect(posts[0]).toMatchObject({
    target: "q",
    action: "reply",
    evidence: {
      signal_id: "signal",
      revision_id: "revision",
      span_id: "p1",
      quote: "接受电子报告",
    },
  });
});

function multi() {
  const criteria = ["第一项", "第二项"].map((check, i) => ({
    id: "c" + i,
    row_id: "row",
    check,
    obligation: "required",
    pin: base.sources.src,
    ready: false,
    status: i ? "unassessed" : "submitted",
  }));
  return {
    ...base,
    revision: 7,
    package_key: "A",
    clock: "2099-08-11T09:00:00+08:00",
    criteria,
    blockers: [
      { target: "c1", code: "unassessed", label: "第二项 · 待判断满足度" },
    ],
    impact: {
      package_key: "A",
      bid_id: "bid-a",
      manual: false,
      terminated: false,
      rows: criteria.map((c) => ({
        criterion_id: c.id,
        row_id: c.row_id,
        reason: c.status,
        edition: 1,
        changed: false,
        current_quotes: [c.pin.quote],
        sections: [],
        dependent_ids: [],
        proof_digest: null,
      })),
    },
  };
}
it("子项待办筛选和签发检查直接定位同一子项", async () => {
  stub(multi());
  render(<R12BidBook {...props} />);
  fireEvent.click(await screen.findByLabelText(/只看阻碍签发的子项/));
  expect(screen.getAllByRole("article")).toHaveLength(1);
  fireEvent.click(screen.getByText("查看证明与澄清"));
  expect(screen.getByLabelText("核验子项")).toHaveValue("c1");
  fireEvent.click(screen.getByText("截标检查与签发"));
  fireEvent.click(screen.getByText("处理证明与澄清"));
  expect(screen.getByLabelText("核验子项")).toHaveValue("c1");
  expect(screen.queryByText("按当前正文指纹签发")).toBeNull();
});
it("登记缺口同次分派，提交当前包和未判断子项，查看者无此入口", async () => {
  const posts: unknown[] = [];
  stub(multi(), posts);
  const assignees = [{ user_id: "sa", role: "editor", name: "售前甲" }];
  const view = render(<R12BidBook {...props} assignees={assignees} />);
  const toggle = await screen.findByText("缺材料，直接派工");
  fireEvent.click(toggle);
  fireEvent.change(await screen.findByLabelText("补证负责人"), {
    target: { value: "sa" },
  });
  fireEvent.change(screen.getByLabelText("补证期限"), {
    target: { value: "2099-08-10T08:00" },
  });
  fireEvent.change(screen.getByLabelText("所缺材料及要求"), {
    target: { value: "补充授权页" },
  });
  fireEvent.click(screen.getByText("登记缺口并派工"));
  await waitFor(() =>
    expect(posts).toEqual([
      expect.objectContaining({
        action: "assign_gap",
        target: "c1",
        reason: "补充授权页",
        due_at: new Date("2099-08-10T08:00").toISOString(),
        owner_id: "sa",
        expected_revision: 7,
        bid_revision: 4,
      }),
    ]),
  );
  view.rerender(
    <R12BidBook
      {...props}
      assignees={assignees}
      space={{ ...props.space, role: "viewer" }}
    />,
  );
  await screen.findByLabelText(/只看阻碍签发的子项/);
  expect(screen.queryByText("缺材料，直接派工")).toBeNull();
});
it("标包身份冲突时拒绝展示其他包记录", async () => {
  const value = multi();
  stub({ ...value, impact: { ...value.impact, bid_id: "other" } });
  render(<R12BidBook {...props} />);
  await screen.findByText(/返回的包号或标包编号/);
  expect(screen.queryByLabelText("条款变更与复核")).toBeNull();
  expect(screen.queryByText("截标检查与签发")).toBeNull();
});
