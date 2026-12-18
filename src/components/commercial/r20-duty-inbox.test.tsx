import { afterEach, expect, it, vi } from "vitest";
import { useEffect } from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { R20DutyInbox } from "./r20-duty-inbox";
import { JointDiscovery } from "./r19-pursuit";
import type { ProjectProps } from "./project-tools";
import {
  useNavigationSession,
  useWorkspaceNavigation,
  WorkspaceNavigationProvider,
} from "./workspace-navigation";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const oid = "ffd20ace-a2a9-4c7f-b574-e3f0cb24a655";
const project = {
  token: "test",
  userId: "sa",
  opportunity: { id: oid },
  space: { space_id: "team", role: "editor" },
  assignees: [
    { user_id: "sa", name: "工程师", persona: "sa" },
    { user_id: "seller", name: "客户经理", persona: "sales" },
  ],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
const row = {
  opportunity_id: oid,
  title: "共享数据平台",
  kind: "pool",
  revision: 2,
  requester: "seller",
  start: "2036-01-02T08:00:00Z",
  end: "2036-01-02T09:00:00Z",
};
const board = {
  opportunity_id: oid,
  signal_revision: "s",
  revision: 2,
  closed: false,
  questions: [
    { topic: "pain", fact: { quote: "人工处理耗时" } },
    { topic: "metric", fact: { quote: "十分钟内" } },
  ],
  signal_title: "核实工单时效",
  discovery: "可申请售前协同",
  meetings: [],
  prior: [],
  links: [],
  chain: { roles: [], contacts: 0, next: "" },
  options: {},
  objections: [],
  slot: {
    ...row,
    assignee: null,
    state: "request",
    deliverable: "同一环境复测",
  },
  duty: {
    eligible: true,
    available: true,
    can_release: false,
    assigned_unavailable: false,
    recent: [],
  },
};
function Desk({ as = "sa" }: { as?: string }) {
  const session = useNavigationSession();
  const { modern, route } = useWorkspaceNavigation();
  useEffect(() => {
    session.reset("team", true, false, { tab: "today" });
  }, [session]);
  if (!modern) return null;
  if (route.tab === "business")
    return <JointDiscovery project={{ ...project, userId: as }} />;
  return <R20DutyInbox {...project} userId={as} spaceId="team" />;
}
function show(as = "sa") {
  return render(
    <WorkspaceNavigationProvider>
      <Desk as={as} />
    </WorkspaceNavigationProvider>,
  );
}
function mock(card: unknown = board) {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init: RequestInit) => {
      if (path.endsWith("pursuit-requests"))
        return Response.json({ items: [row], more: false });
      if (init?.method === "POST") sent.push(JSON.parse(String(init.body)));
      return Response.json(card);
    }),
  );
  return sent;
}
function field(key: string, value: string) {
  fireEvent.change(screen.getByLabelText(key), { target: { value } });
}
it("opens the slot from the queue, reloads project grants and submits one self-claim without a client actor", async () => {
  const sent = mock();
  show();
  fireEvent.click(await screen.findByText("共享数据平台"));
  expect(await screen.findByText("同一环境复测")).toBeTruthy();
  expect(
    screen
      .getByRole("button", { name: "售前协同" })
      .getAttribute("aria-current"),
  ).toBe("page");
  expect(screen.queryByRole("option", { name: "退回补充" })).toBeNull();
  field("协作意见", "同意复验");
  fireEvent.click(screen.getByRole("button", { name: "确认处理申请" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({
    action: "accept",
    reason: "同意复验",
    expected_revision: 2,
  });
  expect(sent[0]).not.toHaveProperty("assignee");
});
it("offers a pooled request and qualified names, without a placeholder assignee in the payload", async () => {
  const sent = mock({
    ...board,
    slot: null,
    duty: { ...board.duty, eligible: false },
  });
  show("seller");
  fireEvent.click(await screen.findByText("共享数据平台"));
  await screen.findByText("发起售前申请");
  expect(screen.queryByRole("option", { name: "客户经理" })).toBeNull();
  expect(screen.getByRole("option", { name: "工程师" })).toBeTruthy();
  field("售前协作人", "pool");
  field("期望开始（本地时间）", "2036-02-01T14:00");
  field("希望售前交付什么", "核验边界条件");
  fireEvent.click(screen.getByRole("button", { name: "发起售前申请" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({
    action: "pool",
    minutes: 60,
    deliverable: "核验边界条件",
  });
  expect(sent[0]).not.toHaveProperty("assignee");
});
it("withdraws a stale slot without proposing a reassignment", async () => {
  const sent = mock({
    ...board,
    slot: { ...board.slot, assignee: "sa", stale: true },
    duty: { ...board.duty, can_release: true },
  });
  show("seller");
  fireEvent.click(await screen.findByText("共享数据平台"));
  await screen.findByText(/情报或核实条件已更新/);
  expect(screen.queryByRole("option", { name: "转到售前值班池" })).toBeNull();
  field("本次处理", "withdraw");
  field("协作意见", "更新依据");
  fireEvent.click(screen.getByRole("button", { name: "确认处理申请" }));
  await waitFor(() => expect(sent[0]).toMatchObject({ action: "withdraw" }));
});
it("does not leave a stale title visible after a page hide or an empty refresh", async () => {
  const load = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ items: [row] }))
    .mockResolvedValueOnce(Response.json({ items: [] }));
  vi.stubGlobal("fetch", load);
  show();
  await screen.findByText("共享数据平台");
  fireEvent(window, new Event("pagehide"));
  expect(screen.queryByText("共享数据平台")).toBeNull();
  fireEvent(window, new Event("pageshow"));
  await waitFor(() => expect(load).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole("region", { name: "售前值班" })).toBeNull();
});
it("ignores a late response after user change", async () => {
  let finish!: (r: Response) => void;
  const load = vi
    .fn()
    .mockReturnValueOnce(
      new Promise<Response>((r) => {
        finish = r;
      }),
    )
    .mockResolvedValueOnce(Response.json({ items: [] }));
  vi.stubGlobal("fetch", load);
  const handle = show();
  await waitFor(() => expect(load).toHaveBeenCalledTimes(1));
  handle.rerender(
    <WorkspaceNavigationProvider>
      <Desk as="other" />
    </WorkspaceNavigationProvider>,
  );
  await waitFor(() => expect(load).toHaveBeenCalledTimes(2));
  finish(Response.json({ items: [row] }));
  await Promise.resolve();
  expect(screen.queryByText("共享数据平台")).toBeNull();
});

it("hides named and shared dispatch when the project cannot be shared", async () => {
  mock({ ...board, slot: null, duty: { ...board.duty, available: false } });
  show("seller");
  fireEvent.click(await screen.findByText("共享数据平台"));
  expect(await screen.findByText(/客户来源的共享权限/)).toBeTruthy();
  expect(screen.queryByLabelText("售前协作人")).toBeNull();
});
it("pages visible results and returns to the first page when the last one empties", async () => {
  let more = true;
  const load = vi.fn(async (path: string) => {
    if (path.endsWith("?page=2"))
      return Response.json({
        items: more ? [{ ...row, title: "第二页任务" }] : [],
        more: false,
      });
    return Response.json({ items: [row], more });
  });
  vi.stubGlobal("fetch", load);
  show();
  fireEvent.click(await screen.findByText("下一页"));
  await screen.findByText("第二页任务");
  fireEvent.click(screen.getByText("上一页"));
  fireEvent.click(await screen.findByText("下一页"));
  await screen.findByText("第二页任务");
  more = false;
  fireEvent.click(screen.getByText("刷新值班"));
  await screen.findByText("共享数据平台");
  expect(screen.queryByText("上一页")).toBeNull();
  expect(screen.queryByText("下一页")).toBeNull();
});
