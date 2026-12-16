import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Opportunity } from "@/lib/api/commercial-business";
import { projectApi } from "@/lib/api/commercial-project";
import { migrationApi } from "@/lib/api/commercial-migrations";
import { BidClarificationPicker } from "./bid-clarification-picker";
import { VisitCardEvidence } from "./opportunity-first-visit";
import { ProjectPlaybook } from "./project-playbook";
import { SignedHandoff } from "./signed-handoff";
import type { Delivery } from "./project-delivery-data";

const project = {
  token: "synthetic",
  userId: "u",
  space: { space_id: "s", name: "隔离团队", role: "editor" as const },
  assignees: [{ user_id: "u", name: "售前新人", role: "editor" }],
  opportunity: { id: "opp", revision: 1 } as Opportunity,
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const answer = {
  id: "e",
  title: "答疑甲",
  source: "模拟公告",
  signal_id: "a",
  revision_id: "r",
  version: 1,
  identity: { buyer: "虚构单位", project_number: "P1", package_number: "A" },
  status: "matched",
};
const bid = {
  token: project.token,
  boundary: project,
  target: "q",
  send: vi.fn(async () => true),
  saving: false,
};
const find = () =>
  fireEvent.click(screen.getByText("查找已入库的独立答疑公告"));
const cursor = "甲|b/+==&c";
function late() {
  let resolve!: (r: Response) => void;
  const promise = new Promise<Response>((ok) => {
    resolve = ok;
  });
  return { promise, send: (data: unknown) => resolve(Response.json(data)) };
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it("查答疑只先取摘要，分页往返保留特殊字符，改词即清空旧选择", async () => {
  const requests: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const url = new URL(input);
      requests.push(url);
      const second = url.searchParams.has("after");
      return Response.json({
        items: [{ ...answer, title: second ? "答疑乙" : "答疑甲" }],
        identity_incomplete: false,
        next_cursor: second ? null : cursor,
      });
    }),
  );
  render(<BidClarificationPicker {...bid} url="/a/clarifications" />);
  const search = screen.getByLabelText("答疑标题或正文");
  fireEvent.change(search, { target: { value: "件数+日期" } });
  find();
  fireEvent.click(await screen.findByText("下一页答疑"));
  await screen.findByText(/答疑乙/);
  expect(requests[1].searchParams.get("after")).toBe(cursor);
  fireEvent.click(screen.getByText("上一页答疑"));
  await screen.findByText(/答疑甲/);
  expect(requests.map((r) => Object.fromEntries(r.searchParams))).toEqual([
    { query: "件数+日期", summary: "true", limit: "25" },
    { query: "件数+日期", summary: "true", limit: "25", after: cursor },
    { query: "件数+日期", summary: "true", limit: "25" },
  ]);
  fireEvent.change(search, { target: { value: "更正" } });
  expect(screen.queryByText(/答疑甲/)).toBeNull();
  expect(screen.queryByText("下一页答疑")).toBeNull();
});

it("切换标包后旧修订迟到不能回流，身份不全不标成无匹配", async () => {
  const stale = late();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const path = new URL(input).pathname;
      if (path.endsWith("/e")) return stale.promise;
      return Response.json(
        path.startsWith("/a/")
          ? { items: [answer] }
          : { items: [], identity_incomplete: true },
      );
    }),
  );
  const view = render(
    <BidClarificationPicker {...bid} url="/a/clarifications" />,
  );
  find();
  fireEvent.click(await screen.findByText(/答疑甲/));
  view.rerender(<BidClarificationPicker {...bid} url="/b/clarifications" />);
  find();
  await screen.findByText(/项目编号待核/);
  await act(async () =>
    stale.send({ ...answer, spans: [{ id: "x", text: "过期的答复" }] }),
  );
  expect(screen.queryByText(/过期的答复|没有找到当前可读|答疑甲/)).toBeNull();
  expect(screen.queryByText("登记答疑公告原句")).toBeNull();
});

it("跨页条件失效必须重搜首页，复核原文遇到失权立即清空", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({ items: [answer], next_cursor: cursor }),
    )
    .mockResolvedValueOnce(
      Response.json({ detail: "internal" }, { status: 422 }),
    )
    .mockResolvedValueOnce(Response.json({ items: [answer] }))
    .mockResolvedValueOnce(
      Response.json(
        { detail: { code: "source_access_denied" } },
        { status: 403 },
      ),
    );
  vi.stubGlobal("fetch", fetcher);
  render(<BidClarificationPicker {...bid} url="/a/clarifications" />);
  find();
  fireEvent.click(await screen.findByText("下一页答疑"));
  await screen.findByText(/查询范围已变化/);
  expect(screen.queryByText(/答疑甲/)).toBeNull();
  find();
  fireEvent.click(await screen.findByText(/答疑甲/));
  await screen.findByText(/资料来源的阅读权限已变化/);
  expect(project.onForbidden).toHaveBeenCalledWith("source");
  expect(screen.queryByText(/答疑甲/)).toBeNull();
  expect(new URL(fetcher.mock.calls[2][0]).searchParams.has("after")).toBe(
    false,
  );
});

const plan = {
  id: "v2",
  mode: "formal",
  revision: 2,
  opportunity_id: "opp",
  card_count: 1,
  rule_version: "fixed",
};
const detail = {
  ...plan,
  cards: [
    {
      action_type: "next",
      title: "评估接口",
      summary: "甲方所需条件",
      evidence: ["来源片段"],
      recommended_steps: [],
    },
  ],
};
function setupPlans() {
  vi.spyOn(projectApi, "assignments").mockResolvedValue({ items: [] });
  vi.spyOn(migrationApi, "batches").mockResolvedValue({ items: [] });
}
it("行动卡按选择加载单版，翻页保留可比较的相邻版本，旧依据被撤回即清屏", async () => {
  setupPlans();
  const urls: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const url = new URL(input);
      urls.push(url);
      const p = url.searchParams;
      if (p.has("revision"))
        return p.get("revision") === "2"
          ? Response.json(detail)
          : Response.json(
              { detail: { code: "source_access_denied" } },
              { status: 403 },
            );
      const more = p.has("after");
      return Response.json({
        items: [more ? { ...plan, revision: 1, id: "v1" } : plan],
        current_revision: 2,
        next_cursor: more ? null : cursor,
      });
    }),
  );
  render(<ProjectPlaybook {...project} />);
  await screen.findByText("第 2 版");
  expect(urls).toHaveLength(1);
  expect(urls[0].searchParams.get("summary")).toBe("true");
  expect(screen.queryByText("甲方所需条件")).toBeNull();
  fireEvent.change(screen.getByLabelText("查看已保存版本"), {
    target: { value: "2" },
  });
  await screen.findByText("甲方所需条件");
  expect(urls[1].search).toBe("?revision=2");
  fireEvent.click(screen.getByText("更早的行动版本"));
  await screen.findByText("与上一可读版本比较");
  expect(urls[2].searchParams.get("after")).toBe(cursor);
  fireEvent.change(screen.getByLabelText("查看已保存版本"), {
    target: { value: "1" },
  });
  await screen.findByText(/资料来源的阅读权限已变化/);
  expect(screen.queryByText("来源片段")).toBeNull();
  expect(screen.queryByText("第 2 版")).toBeNull();
});

it("换账号期间的计划详情不能盖过新账号的空列表", async () => {
  setupPlans();
  const stale = late();
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(Response.json({ items: [plan] }))
      .mockReturnValueOnce(stale.promise)
      .mockResolvedValueOnce(Response.json({ items: [] })),
  );
  const view = render(<ProjectPlaybook {...project} />);
  fireEvent.change(await screen.findByLabelText("查看已保存版本"), {
    target: { value: "2" },
  });
  view.rerender(<ProjectPlaybook {...project} userId="other" token="other" />);
  await screen.findByText("当前没有可读的行动版本。");
  await act(async () => stale.send(detail));
  expect(screen.queryByText("来源片段")).toBeNull();
  expect(screen.queryByText("第 2 版")).toBeNull();
});

it("首访只读取最新可见行动卡，不请求整份历史正文", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        current_revision: 3,
        items: [plan, { ...plan, id: "v1", revision: 1 }],
      }),
    )
    .mockResolvedValueOnce(Response.json(detail));
  vi.stubGlobal("fetch", fetcher);
  render(<VisitCardEvidence {...project} />);
  await screen.findByText("来源片段");
  expect(fetcher.mock.calls.map((call) => new URL(call[0]).search)).toEqual([
    "?summary=true&limit=1",
    "?revision=2",
  ]);
});

const handoff = {
  ...project,
  lead: true,
  write: vi.fn(async () => true),
  busy: false,
  base: "/handoff",
  delivery: {
    id: "del",
    revision: 2,
    data: { delivery_owner_id: "u" },
  } as Delivery,
};
const summary = {
  source: {
    bid_id: "bid",
    bid_revision: 7,
    book_revision: 3,
    receipt_id: "r",
    section_id: "s",
    criterion_id: "c",
  },
  heading: "安全章节",
  criterion: "甲包验收",
  package_key: "A",
  detail_key: cursor,
  sha256: "digest",
  imported_item_id: null,
  was_excluded: false,
};
const signed = {
  ...summary,
  wording: "合同约定条件",
  requirement_quote: "采购要求原句",
};

it("签发列表按需读取明细，拒绝同名不同签发摘要", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({ items: [summary], affected: [], next_cursor: cursor }),
    )
    .mockResolvedValueOnce(Response.json(signed))
    .mockResolvedValueOnce(
      Response.json({
        items: [{ ...summary, criterion: "乙包验收" }],
        affected: [],
      }),
    )
    .mockResolvedValueOnce(Response.json({ ...signed, sha256: "different" }));
  vi.stubGlobal("fetch", fetcher);
  render(<SignedHandoff {...handoff} />);
  const first = await screen.findByText(/甲包验收/);
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(screen.queryByText(/合同约定条件/)).toBeNull();
  fireEvent.click(first);
  await screen.findByText(/合同约定条件/);
  expect(new URL(fetcher.mock.calls[1][0]).searchParams.get("detail_key")).toBe(
    cursor,
  );
  fireEvent.click(screen.getByText("下一页签发承诺"));
  fireEvent.click(await screen.findByText(/乙包验收/));
  await screen.findByText(/签发依据或接收状态已变化/);
  expect(new URL(fetcher.mock.calls[2][0]).searchParams.get("after")).toBe(
    cursor,
  );
  expect(screen.queryByText(/合同约定条件|甲包验收|乙包验收/)).toBeNull();
  expect(screen.queryByText("带入交付清单")).toBeNull();
  expect(handoff.write).not.toHaveBeenCalled();
});

it("切换交付版本后丢弃旧承诺的迟到回包", async () => {
  const old = late();
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ items: [summary], affected: [] }))
    .mockReturnValueOnce(old.promise)
    .mockResolvedValueOnce(Response.json({ items: [], affected: [] }));
  vi.stubGlobal("fetch", fetcher);
  const view = render(<SignedHandoff {...handoff} />);
  fireEvent.click(await screen.findByText(/甲包验收/));
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
  view.rerender(
    <SignedHandoff
      {...handoff}
      delivery={{ ...handoff.delivery, revision: 3 }}
    />,
  );
  await screen.findByText("当前没有可带入的签发承诺。");
  await act(async () => old.send(signed));
  expect(screen.queryByText(/甲包验收|合同约定条件/)).toBeNull();
});

it("保存新版本后放弃旧的分页依据，重新读取下一页", async () => {
  vi.spyOn(projectApi, "assignments").mockResolvedValue({ items: [] });
  vi.spyOn(migrationApi, "batches").mockResolvedValue({
    items: [{ id: "batch", status: "applied" }],
  });
  vi.spyOn(migrationApi, "batch").mockResolvedValue({
    id: "batch",
    status: "applied",
    items: [
      {
        id: "item",
        source_id: "s",
        source_kind: "report",
        status: "imported",
        title: "示例报告",
      },
    ],
  });
  const saved = { ...detail, id: "v3", revision: 3, migration_item_id: "item" };
  vi.spyOn(projectApi, "preview").mockResolvedValue(saved);
  vi.spyOn(projectApi, "savePlan").mockResolvedValue(saved);
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        items: [plan],
        current_revision: 2,
        next_cursor: "old-cursor",
      }),
    )
    .mockResolvedValueOnce(
      Response.json({
        items: [{ ...plan, id: "v3", revision: 3 }],
        current_revision: 3,
        next_cursor: "fresh-cursor",
      }),
    )
    .mockResolvedValueOnce(
      Response.json({ items: [plan], current_revision: 3, next_cursor: null }),
    );
  vi.stubGlobal("fetch", fetcher);
  render(<ProjectPlaybook {...project} />);
  await screen.findByRole("option", { name: /batch/ });
  fireEvent.change(screen.getByLabelText("已迁入的报告批次"), {
    target: { value: "batch" },
  });
  await screen.findByText("示例报告");
  fireEvent.change(screen.getByLabelText("可用报告"), {
    target: { value: "item" },
  });
  fireEvent.click(screen.getByText("预览行动卡"));
  fireEvent.click(await screen.findByText("保存项目行动版本"));
  await screen.findByText("第 3 版");
  fireEvent.click(screen.getByText("更早的行动版本"));
  await screen.findByText("第 2 版");
  expect(
    fetcher.mock.calls.map((c) => new URL(c[0]).searchParams.get("after")),
  ).toEqual([null, null, "fresh-cursor"]);
});

it("改词主动取消旧答疑查询，旧接口即使忽略取消也不能重现旧结果", async () => {
  const old = late();
  const fetcher = vi
    .fn()
    .mockReturnValueOnce(old.promise)
    .mockResolvedValueOnce(
      Response.json({ items: [], identity_incomplete: false }),
    );
  vi.stubGlobal("fetch", fetcher);
  render(<BidClarificationPicker {...bid} url="/a/clarifications" />);
  find();
  const signal = fetcher.mock.calls[0][1].signal;
  fireEvent.change(screen.getByLabelText("答疑标题或正文"), {
    target: { value: "新关键词" },
  });
  expect(signal.aborted).toBe(true);
  await act(async () => old.send({ items: [answer] }));
  expect(screen.queryByText(/答疑甲/)).toBeNull();
  find();
  await screen.findByText(/没有找到当前可读/);
});
