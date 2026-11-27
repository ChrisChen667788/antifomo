import { useEffect } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProjectForm } from "./project-form";
import { R7Outcomes } from "./r7-outcomes";
import { ServiceQueue } from "./service-queue";
import {
  useNavigationSession,
  useWorkspaceNavigation,
  WorkspaceNavigationProvider,
} from "./workspace-navigation";

const space = { space_id: "team", name: "隔离演练", role: "owner" } as const;
const auth = { onExpired: vi.fn(), onForbidden: vi.fn() };
const fields = [{ key: "name", label: "办理人", required: true }];

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

function Workbench({
  start,
  send,
}: {
  start: string;
  send?: (data: Record<string, string>) => Promise<boolean>;
}) {
  const session = useNavigationSession();
  const { modern, route, go, back } = useWorkspaceNavigation();
  useEffect(() => {
    session.reset("team", true, false, { tab: start });
  }, [session, start]);
  if (!modern) return null;
  if (send)
    return (
      <>
        <ProjectForm
          fields={fields}
          busy={false}
          submit="保存记录"
          send={send}
        />
        <button onClick={() => go({ tab: "outcomes" })}>离开编辑器</button>
        <output>{route.tab}</output>
      </>
    );
  if (route.tab === "service")
    return (
      <ServiceQueue
        {...auth}
        token="isolated"
        space={space}
        userId="worker"
        onOpen={(opportunityId, caseId) =>
          go({ tab: "business", opportunityId, caseId })
        }
      />
    );
  if (route.tab === "outcomes")
    return (
      <R7Outcomes
        {...auth}
        token="isolated"
        space={space}
        onOpen={(opportunityId) => go({ tab: "business", opportunityId })}
      />
    );
  return <button onClick={back}>返回上个队列</button>;
}

it("focuses the missing field, guards only real changes and suppresses concurrent submits", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  let finish!: (success: boolean) => void;
  const send = vi.fn(
    () =>
      new Promise<boolean>((resolve) => {
        finish = resolve;
      }),
  );
  render(
    <WorkspaceNavigationProvider>
      <Workbench start="service" send={send} />
    </WorkspaceNavigationProvider>,
  );
  const save = await screen.findByRole("button", { name: "保存记录" });
  const name = screen.getByRole("textbox", { name: "办理人" });
  fireEvent.click(save);
  expect(name).toHaveFocus();
  expect(name).toHaveAttribute("aria-invalid", "true");
  expect(screen.getByRole("alert")).toHaveTextContent("请填写办理人");
  fireEvent.change(name, { target: { value: "周明" } });
  const leave = screen.getByRole("button", { name: "离开编辑器" });
  fireEvent.click(leave);
  expect(confirm).toHaveBeenCalledTimes(1);
  expect(screen.getByText("service")).toBeInTheDocument();
  const form = save.closest("form")!;
  fireEvent.submit(form);
  fireEvent.submit(form);
  expect(send).toHaveBeenCalledTimes(1);
  expect(send).toHaveBeenCalledWith({ name: "周明" });
  await act(async () => finish(true));
  fireEvent.click(leave);
  expect(await screen.findByText("outcomes")).toBeInTheDocument();
  expect(confirm).toHaveBeenCalledTimes(1);
});

it.each(["service", "outcomes"])(
  "restores %s filters and selected row after object return, and loads fresh authorized data",
  async (tab) => {
    const queries: URL[] = [];
    const item = {
      id: "case",
      opportunity_id: "opportunity",
      opportunity_title: "合成商机",
      baseline: { item: "响应", revision: 1 },
      data: {
        title: "已关闭工单",
        state: "closed",
        owner_id: "worker",
        expansions: [],
      },
      clocks: { remaining_minutes: null, work_minutes: 0, waiting_minutes: 0 },
    };
    const stats = {
      observations: 1,
      completed: 1,
      failed: 0,
      abandoned: 0,
      pairs: 0,
      slower: 0,
      unattested: 1,
      median_saved_minutes: null,
      known_cost_fen: null,
      cost_samples: 0,
    };
    const obs = {
      pilot_id: "pilot",
      opportunity_id: "opportunity",
      role: "sales",
      difficulty: "complex",
      outcome: "completed",
      attested: false,
      day: "2026-11-27",
      saved_minutes: null,
      missed_items: null,
      rework_count: 0,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (address: string) => {
        const url = new URL(address);
        queries.push(url);
        if (url.pathname.endsWith("/service-cases"))
          return Response.json({
            items: url.searchParams.get("view") === "closed" ? [item] : [],
          });
        return Response.json({
          summary: stats,
          by_role: { sales: stats },
          items: [obs],
          limit: 25,
        });
      }),
    );
    render(
      <WorkspaceNavigationProvider>
        <Workbench start={tab} />
      </WorkspaceNavigationProvider>,
    );
    if (tab === "service")
      fireEvent.click(await screen.findByRole("button", { name: "已关闭" }));
    else
      fireEvent.change(await screen.findByLabelText("案例难度"), {
        target: { value: "complex" },
      });
    const rowName = tab === "service" ? "已关闭工单" : "打开商机";
    const row = await screen.findByRole("button", { name: rowName });
    row.focus();
    fireEvent.click(row);
    const before = queries.length;
    fireEvent.click(
      await screen.findByRole("button", { name: "返回上个队列" }),
    );
    const returned = await screen.findByRole("button", { name: rowName });
    expect(returned.closest("[data-selected]")).toHaveAttribute(
      "data-selected",
      "true",
    );
    await waitFor(() => expect(returned).toHaveFocus());
    expect(queries.length).toBeGreaterThan(before);
    expect(
      queries
        .at(-1)
        ?.searchParams.get(tab === "service" ? "view" : "difficulty"),
    ).toBe(tab === "service" ? "closed" : "complex");
  },
);
