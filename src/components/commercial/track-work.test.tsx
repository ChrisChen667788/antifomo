import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { TrackMonitor } from "./track-monitor";
import { RadarProjectSources, RadarWork } from "./radar-work";
import type { IntelligenceProps } from "./source-panels";
import type { SpaceRole } from "@/lib/api/commercial";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const base = "/api/commercial/spaces/S";
function props(role: SpaceRole = "editor") {
  return {
    space: { space_id: "S", name: "团队", role },
    token: "auth",
    api: { sources: vi.fn(async () => []) },
    onExpired: vi.fn(),
    onForbidden: vi.fn(),
    userId: "me",
    persona: "sales",
    openSignal: vi.fn(),
    openWork: vi.fn(),
  } as unknown as IntelligenceProps & {
    userId: string;
    persona: string;
    openSignal: (id: string) => void;
    openWork: (id: string) => void;
  };
}
function serve(
  handler: (
    path: string,
    method: string,
    data: Record<string, unknown>,
  ) => unknown,
) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const u = new URL(url);
      const value = await handler(
        u.pathname + u.search,
        init.method ?? "GET",
        JSON.parse((init.body as string) || "{}"),
      );
      return value instanceof Response ? value : Response.json(value);
    }),
  );
}
const config = {
  name: "企业 AI",
  terms: ["知识库"],
  aliases: [],
  regions: [],
  exclude_terms: [],
  source_ids: [],
  index_domains: ["ccgp.gov.cn"],
  max_queries: 4,
  interval_minutes: 1440,
  timezone: "Asia/Shanghai",
  enabled: true,
  schedule_enabled: false,
};
const track = { id: "T", revision: 1, data: config };
const candidate = {
  candidate_key: "doc",
  title: "园区知识库项目",
  url: "https://example.org/project",
  stage: "invitation",
  disposition: "priority_review",
  reason: "公告可查",
  fit_reason: "软件采购",
  matched_terms: ["知识库"],
  signal_id: "SIG",
  evidence: { level: "source", quote: "采购标的：知识库" },
};
const run = {
  id: "R",
  status: "succeeded",
  coverage: "covered",
  sources: [],
  queries: [],
  candidates: [candidate],
  created_at: "2026-01-01T00:00:00Z",
};
const row = {
  signal_id: "SIG",
  title: "园区数字化采购",
  revision: 2,
  work_revision: 4,
  owner_id: "me",
  evidence_id: "E",
  status: "claimed",
  next_role: "sales",
  change_pending: true,
  change_token: "change",
  versions: [{ revision: 2, title: "园区数字化采购", evidence_id: "E" }],
  history: [],
  related: [],
};
const metrics = {
  assigned: 1,
  handed_off: 0,
  accepted: 0,
  adoption_rate: null,
  tracks: [],
};
const board = { rows: [row], views: [], metrics };
const change = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

it("creates a real subscription and retains filter, channel, budget and schedule values", async () => {
  const writes: Record<string, unknown>[] = [];
  serve((path, method, data) => {
    if (path === base + "/tracks" && method === "POST") {
      writes.push(data);
      return track;
    }
    if (path === base + "/tracks")
      return { items: writes.length ? [track] : [] };
    return { items: [] };
  });
  render(<TrackMonitor {...props()} />);
  fireEvent.click(await screen.findByRole("button", { name: "新建订阅" }));
  change("订阅名称", "企业 AI");
  change("赛道关键词", "知识库，工业软件");
  change("地区", "上海");
  change("排除词", "打印机");
  change("公开索引域名", "ccgp.gov.cn");
  fireEvent.click(screen.getByLabelText("采购意向"));
  fireEvent.click(screen.getByLabelText("定时监测"));
  change("单次查询预算", "3");
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "保存订阅" })).toBeEnabled(),
  );
  fireEvent.click(screen.getByRole("button", { name: "保存订阅" }));
  await waitFor(() => expect(writes).toHaveLength(1));
  expect(writes[0]).toMatchObject({
    name: "企业 AI",
    terms: ["知识库", "工业软件"],
    regions: ["上海"],
    exclude_terms: ["打印机"],
    stages: ["intention"],
    max_queries: 3,
    schedule_enabled: true,
    index_domains: ["ccgp.gov.cn"],
    idempotency_key: expect.any(String),
  });
  await screen.findByRole("button", { name: "立即试搜" });
});

it("reuses the failed launch key and drills from a primary-source candidate into the right team record", async () => {
  const launches: Record<string, unknown>[] = [];
  serve((path, method, data) => {
    if (path.endsWith("/tracks")) return { items: [track] };
    if (method === "POST") {
      launches.push(data);
      return launches.length === 1
        ? Response.json({ detail: "retry" }, { status: 503 })
        : run;
    }
    return { items: launches.length >= 2 ? [run] : [] };
  });
  const p = props();
  render(<TrackMonitor {...p} />);
  const launch = await screen.findByRole("button", { name: "立即试搜" });
  await waitFor(() => expect(launch).toBeEnabled());
  fireEvent.click(launch);
  await screen.findByRole("alert");
  fireEvent.click(launch);
  fireEvent.click(await screen.findByText(candidate.title));
  expect(launches[0].idempotency_key).toBe(launches[1].idempotency_key);
  expect(screen.getByText(candidate.evidence.quote)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "进入岗位协作" }));
  expect(p.openWork).toHaveBeenCalledWith("SIG");
  change("候选处置视图", "policy_watch");
  expect(screen.queryByText(candidate.title)).toBeNull();
  expect(screen.getByText("当前处置视图没有候选。")).toBeVisible();
});

it("distinguishes failed channels and withheld receipts from genuine zero hits for a viewer", async () => {
  const failed = {
    ...run,
    coverage: "partial",
    queries: [
      { domain: "example.org", query: "工业软件", status: "timeout", count: 0 },
    ],
    skipped_domains: ["ccgp.gov.cn"],
    candidates: [],
  };
  serve((path) =>
    path.endsWith("/tracks")
      ? { items: [track] }
      : {
          items: [
            failed,
            {
              ...run,
              id: "hidden",
              coverage: "restricted",
              sources: [],
              queries: [],
              candidates: [],
            },
          ],
        },
  );
  render(<TrackMonitor {...props("viewer")} />);
  await screen.findByText(/所有已尝试的渠道均未取得有效回执/);
  expect(screen.getByText("预算内未扫描")).toBeVisible();
  expect(screen.queryByRole("button", { name: "立即试搜" })).toBeNull();
  change("监测记录", "hidden");
  expect(screen.getByText(/来源授权已变更/)).toBeVisible();
  expect(screen.queryByText(/请查看各渠道回执/)).toBeNull();
});

it("hands off the selected evidence snapshot to a member of the chosen role and stores a shared view", async () => {
  const events: Record<string, unknown>[] = [];
  const views: Record<string, unknown>[] = [];
  serve((path, method, data) => {
    if (path.includes("/board")) return { ...board, views };
    if (path.endsWith("/assignees"))
      return [
        { user_id: "me", name: "销售本人", persona: "sales" },
        { user_id: "other", name: "售前甲", persona: "sa" },
      ];
    if (path.endsWith("/actions")) {
      events.push(data);
      return {};
    }
    if (path.endsWith("/views") && method === "POST") {
      views.push({ ...data, id: "V" });
      return { id: "V" };
    }
    return row;
  });
  render(<RadarWork {...props()} />);
  fireEvent.click(await screen.findByRole("button", { name: row.title }));
  await screen.findByLabelText("办理动作");
  change("办理动作", "handoff");
  change("接手岗位", "presales");
  await screen.findByRole("option", { name: "售前甲" });
  change("接手人", "other");
  change("办理说明", "核查标包一");
  fireEvent.click(screen.getByRole("button", { name: "移交" }));
  await waitFor(() => expect(events).toHaveLength(1));
  expect(events[0]).toMatchObject({
    action: "handoff",
    expected_revision: 4,
    evidence_id: "E",
    role: "presales",
    recipient_id: "other",
    note: "核查标包一",
  });
  fireEvent.click(screen.getByRole("button", { name: "保存视图" }));
  change("视图名称", "售前待接手");
  change("使用范围", "team");
  change("筛选岗位", "presales");
  change("筛选状态", "handed_off");
  fireEvent.click(screen.getByRole("button", { name: "保存当前视图" }));
  await waitFor(() =>
    expect(views[0]).toMatchObject({
      role: "presales",
      scope: "team",
      status: "handed_off",
    }),
  );
  await screen.findByRole("option", { name: /售前待接手/ });
});

it("sends the exact change token for an owner and records a citation-scoped presales opinion", async () => {
  const writes: Record<string, unknown>[] = [];
  const pkg = {
    lot: "01",
    stage: "invitation",
    fields: [
      {
        field: "eligibility",
        value: "运维认证",
        span_id: "span-01",
        excerpt: "资格要求：运维认证",
      },
    ],
  };
  serve((path, method, data) => {
    if (path.includes("/board")) return board;
    if (path.endsWith("/assignees")) return [];
    if (method === "POST") {
      writes.push(data);
      return {};
    }
    return {
      ...row,
      packages: [pkg],
      versions: [
        { revision: 2, evidence_id: "E", title: "园区更正", packages: [pkg] },
      ],
    };
  });
  render(<RadarWork {...props("reviewer")} persona="sa" initialSignal="SIG" />);
  await screen.findByLabelText("办理动作");
  change("办理动作", "ack_change");
  fireEvent.click(screen.getByRole("button", { name: "确认更正" }));
  await waitFor(() =>
    expect(writes[0]).toMatchObject({
      change_token: "change",
      evidence_id: "E",
      expected_revision: 4,
    }),
  );
  await screen.findByLabelText("办理动作");
  change("办理动作", "annotate");
  change("核查事项", "qualification");
  change("关联原文", "span-01");
  change("岗位核查意见", "请补齐认证附件");
  fireEvent.click(screen.getByRole("button", { name: "记录岗位核查" }));
  await waitFor(() =>
    expect(writes[1]).toMatchObject({
      action: "annotate",
      check: "qualification",
      span_id: "span-01",
      role: "presales",
    }),
  );
});

it("limits a viewer to personal views and leaves empty quality denominators visible", async () => {
  serve((path) => (path.includes("/board") ? board : row));
  render(<RadarWork {...props("viewer")} initialSignal="SIG" />);
  await screen.findByRole("article", { name: "项目办理详情" });
  await screen.findByText("暂无人工办理记录。");
  expect(screen.queryByLabelText("办理动作")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "保存视图" }));
  expect(
    within(screen.getByLabelText("使用范围")).queryByText("团队共享"),
  ).toBeNull();
  fireEvent.click(screen.getByText("跟进与样本质量"));
  expect(screen.getByText(/交接接收率 待积累样本/)).toBeVisible();
});

function expand(label: string) {
  const node = screen.getByText(label).closest("details")!;
  node.open = true;
  fireEvent(node, new Event("toggle"));
}

it("reads health only on demand and distinguishes missed windows and delayed discovery from new demand", async () => {
  const requests: string[] = [];
  serve((path) => {
    requests.push(path);
    if (path.endsWith("/tracks")) return { items: [track] };
    if (path.endsWith("/health"))
      return {
        failure_count: 2,
        sources: [],
        skipped_domains: ["ccgp.gov.cn"],
        alerts: [],
        missed_windows: [
          { from: "2026-01-01T00:00:00Z", to: "2026-01-05T00:00:00Z" },
        ],
        cross_day_discoveries: [
          { signal_id: "SIG", days: 3, first_seen_at: "2026-01-05T00:00:00Z" },
        ],
      };
    return { items: [] };
  });
  const p = props("viewer");
  render(<TrackMonitor {...p} />);
  await screen.findByText("来源健康与漏扫范围");
  expect(requests.some((x) => x.endsWith("/health"))).toBe(false);
  expand("来源健康与漏扫范围");
  await screen.findByText(/漏扫区间/);
  fireEvent.click(screen.getByRole("button", { name: /较发布日晚 3 天发现/ }));
  expect(p.openWork).toHaveBeenCalledWith("SIG");
});

it("resolves opportunity sources from its own authorized route and selects the cited notice", async () => {
  const open = vi.fn();
  const p = props();
  const urls: string[] = [];
  serve((path) => {
    urls.push(path);
    return {
      items: [
        {
          signal_id: "SIG",
          title: "本包采购公告",
          revision: 3,
          evidence_id: "E",
          lots: [
            {
              lot: "03",
              stage: "invitation",
              fields: [
                {
                  field: "subject",
                  value: "接口实施",
                  span_id: "P1",
                  excerpt: "采购标的：接口实施",
                },
              ],
            },
          ],
        },
      ],
    };
  });
  render(<RadarProjectSources {...p} opportunityId="OP" onSelect={open} />);
  expand("雷达标包原文");
  await screen.findByText("标包 03 · 采购公告");
  expect(urls).toEqual([base + "/radar-work/opportunities/OP/sources"]);
  fireEvent.click(screen.getByRole("button", { name: "查看岗位办理记录" }));
  expect(open).toHaveBeenCalledWith("SIG");
});

it("retains the entered reason on a conflicting revision and refreshes explicitly before retry", async () => {
  let current = row.work_revision;
  const calls: Record<string, unknown>[] = [];
  serve((path, method, data) => {
    if (path.includes("/board")) return board;
    if (path.endsWith("/assignees")) return [];
    if (method === "POST") {
      calls.push(data);
      if (calls.length === 1) {
        current++;
        return Response.json({ detail: "商机已更新" }, { status: 409 });
      }
      return {};
    }
    return { ...row, work_revision: current };
  });
  render(<RadarWork {...props()} initialSignal="SIG" />);
  await screen.findByLabelText("办理动作");
  change("办理动作", "return");
  change("退回原因", "采购范围不符");
  fireEvent.click(screen.getByRole("button", { name: "退回" }));
  await screen.findByRole("alert");
  expect(screen.getByLabelText("退回原因")).toHaveValue("采购范围不符");
  fireEvent.click(screen.getByRole("button", { name: "刷新队列" }));
  await screen.findByLabelText("办理动作");
  change("办理动作", "return");
  change("退回原因", "已核对最新版");
  fireEvent.click(screen.getByRole("button", { name: "退回" }));
  await waitFor(() =>
    expect(calls[1]).toMatchObject({
      expected_revision: 5,
      note: "已核对最新版",
    }),
  );
});

it("opens the specific changed record from personal notifications and shows what to review", async () => {
  const changed = {
    ...row,
    changes: [
      {
        kind: "submission",
        old: "2026-11-18",
        new: "2026-11-20",
        scope: "第 1 包",
        excerpt: "响应截止变更为 11 月 20 日",
      },
    ],
  };
  serve((path) =>
    path.includes("/board")
      ? {
          ...board,
          notifications: [
            {
              signal_id: "SIG",
              title: "更正后的本包",
              change_token: "C",
              changes: [{ signal_id: "SIG", revision: 2 }],
            },
          ],
        }
      : path.endsWith("/assignees")
        ? []
        : changed,
  );
  render(<RadarWork {...props()} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "更正后的本包 · 1 项修订" }),
  );
  await screen.findByText("第 1 包");
  expect(screen.getByText("2026-11-18 → 2026-11-20")).toBeVisible();
});

it("renders each saved view's columns and preserves optimistic concurrency when updating its sort", async () => {
  const selected = {
    id: "V",
    name: "销售盯盘",
    scope: "team",
    role: "sales",
    status: "all",
    columns: ["title", "source", "owner"],
    sort: "recent",
    revision: 3,
  };
  const changed: Record<string, unknown>[] = [];
  serve((path, method, data) => {
    if (method === "POST") {
      changed.push(data);
      return { ...selected, ...data };
    }
    if (path.includes("/board"))
      return {
        ...board,
        views: [selected],
        rows: [{ ...row, owner_name: "李楠", source_name: "交易中心" }],
        columns: path.includes("?") ? selected.columns : undefined,
      };
    return row;
  });
  render(<RadarWork {...props()} />);
  await screen.findByRole("option", { name: /销售盯盘/ });
  change("岗位视图", "V");
  await screen.findByRole("columnheader", { name: "负责人" });
  expect(screen.getByText("李楠")).toBeVisible();
  expect(screen.queryByRole("columnheader", { name: "公告修订" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "编辑岗位视图" }));
  expect(screen.getByLabelText("视图名称")).toBeDisabled();
  fireEvent.click(screen.getByLabelText("标包"));
  change("默认排序", "title");
  fireEvent.click(screen.getByRole("button", { name: "保存当前视图" }));
  await waitFor(() =>
    expect(changed[0]).toMatchObject({
      expected_revision: 3,
      sort: "title",
      columns: ["title", "source", "owner", "lot"],
    }),
  );
});

it("labels pending independent reviews and reports undefined precision for a single vote", async () => {
  serve((path) =>
    path.includes("/board")
      ? {
          ...board,
          metrics: {
            ...metrics,
            tracks: [
              {
                track: "企业软件",
                reviewed: 1,
                independent: 0,
                disputed: 0,
                pending: 1,
                relevant: 0,
                irrelevant: 0,
                missed: 0,
                precision: null,
                recall: null,
              },
            ],
          },
        }
      : {
          ...row,
          history: [
            {
              action: "review",
              role: "presales",
              blind_pending: true,
              verdict: null,
              note: "",
              revision: 1,
              created_at: "2026-12-01T00:00:00Z",
            },
          ],
        },
  );
  render(<RadarWork {...props("viewer")} initialSignal="SIG" />);
  await screen.findByText("记录样本判断 · 售前 · 待双岗复核");
  fireEvent.click(screen.getByText("跟进与样本质量"));
  const sample = screen.getByText("企业软件").closest("tr")!;
  expect(within(sample).getAllByText("待积累样本")).toHaveLength(2);
});
