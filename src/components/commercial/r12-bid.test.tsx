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
