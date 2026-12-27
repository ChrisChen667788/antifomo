import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useEffect, useState } from "react";
import { Launcher } from "./r20-launcher";
import {
  WorkspaceNavigationProvider,
  useNavigationSession,
  useNavigationTrail,
  useReturnState,
  useWorkspaceNavigation,
  useWorkspaceUnsaved,
} from "./workspace-navigation";

const space = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
const deal = "11111111-1111-1111-1111-111111111111";
const other = "22222222-2222-2222-2222-222222222222";

function Example({ team, en }: { team: boolean; en: boolean }) {
  const store = useNavigationSession();
  const nav = useWorkspaceNavigation();
  const trail = useNavigationTrail();
  const [hidden, hide] = useState(false);
  const [dirty, edit] = useState(false);
  useWorkspaceUnsaved(dirty);
  const [filter, setFilter] = useReturnState("team-search", "");
  const initial = team
    ? { tab: "collaboration", opportunityId: deal, tool: "dealroom" }
    : { tab: "today" };
  useEffect(() => {
    store.reset(
      space,
      true,
      false,
      team
        ? { tab: "collaboration", opportunityId: deal, tool: "dealroom" }
        : { tab: "today" },
    );
  }, [store, team]);
  const records = team
    ? [
        { key: "dealroom", label: en ? "Deal plan" : "客户推进" },
        { key: "bidroom", label: en ? "Bid review" : "投标核对" },
        { key: "work", label: "Overview" },
        { key: "open/" + deal, label: "Project X" },
        ...(hidden ? [] : [{ key: "open/" + other, label: "Project Y" }]),
      ]
    : [
        { key: "today", label: "工作队列" },
        { key: "evidence", label: "依据目录" },
        { key: "business", label: "客户档案" },
      ];
  return (
    <>
      <Launcher
        entries={records.map((row) => ({
          ...row,
          group: "Desk",
          icon: "clock" as const,
        }))}
        go={() => {
          throw Error("recent must use the existing entry");
        }}
        project={team}
        en={en}
      />
      <main
        id={team ? "collaboration-main" : "commercial-content"}
        tabIndex={-1}
      >
        <output>
          {[
            nav.route.tool ?? nav.route.tab,
            filter,
            nav.route.opportunityId,
          ].join("|")}
        </output>
        <button onClick={() => setFilter("internal filter")}>search</button>
        <button onClick={() => setFilter("")}>clear</button>
        <button onClick={() => nav.go({ tool: "bidroom" })}>bid</button>
        <button onClick={() => nav.go({ tab: "business" })}>records</button>
        <button onClick={() => nav.go({ tab: "evidence" })}>sources</button>
        <button onClick={() => nav.go({ opportunityId: other, tool: "work" })}>
          other
        </button>
        <button onClick={() => nav.go({ opportunityId: deal, tool: "work" })}>
          first
        </button>
        <button onClick={() => hide(true)}>filter</button>
        <button onClick={() => edit(true)}>edit</button>
        <button onClick={() => store.reset(space, true, false, initial)}>
          refresh
        </button>
        <button
          onClick={() => {
            const resume = trail.recent[0]?.resume;
            store.reset("", false);
            resume?.();
          }}
        >
          logout
        </button>
      </main>
    </>
  );
}
function open(team = true, en = false) {
  const { container } = render(
    <WorkspaceNavigationProvider>
      <Example team={team} en={en} />
    </WorkspaceNavigationProvider>,
  );
  const box = container.querySelector("dialog")!;
  box.showModal = () => {
    box.open = true;
  };
  box.close = () => {
    box.open = false;
  };
  return within(box);
}
const press = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
const shortcut = () =>
  fireEvent.keyDown(screen.getByRole("combobox"), {
    key: "Enter",
    shiftKey: true,
  });
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/commercial");
});
it("restores the exact project workflow, filter and focus, then goes forward without exposing customer data", async () => {
  const dialog = open();
  press("search");
  press("bid");
  press("clear");
  press("快速前往");
  press("最近");
  expect(dialog.getByText("Project X · 投标核对")).toBeVisible();
  expect(dialog.getByRole("combobox")).toHaveFocus();
  const option = dialog.getByRole("option", { name: /客户推进/ });
  expect(option).toHaveAttribute("aria-selected", "true");
  fireEvent.click(option);
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent(
      "dealroom|internal filter|" + deal,
    ),
  );
  await waitFor(() => expect(screen.getByRole("main")).toHaveFocus());
  press("快速前往");
  shortcut();
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent("bidroom||" + deal),
  );
  expect(
    location.search +
      JSON.stringify(history.state) +
      JSON.stringify(localStorage) +
      JSON.stringify(sessionStorage),
  ).not.toMatch(/internal|Project X/);
});
it("excludes filtered projects and other projects' workflows, localizes the picker and handles cleared scope", () => {
  const dialog = open(true, true);
  press("other");
  press("bid");
  press("first");
  press("Jump to");
  press("Recent");
  expect(dialog.getAllByRole("option")).toHaveLength(2);
  expect(dialog.getByRole("option", { name: /Project Y/ })).toBeVisible();
  expect(dialog.queryByText("Bid review")).toBeNull();
  press("filter");
  expect(dialog.queryByText("Project Y")).toBeNull();
  expect(dialog.getByRole("option")).toHaveTextContent("Deal plan");
});
it("rechecks the unsaved-work guard on jump and restores the interrupted entry on cancellation", async () => {
  const dialog = open();
  press("bid");
  press("edit");
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  press("快速前往");
  shortcut();
  await waitFor(() => expect(confirm).toHaveBeenCalledOnce());
  await waitFor(() =>
    expect(new URL(location.href).searchParams.get("tool")).toBe("bidroom"),
  );
  expect(screen.getByRole("status")).toHaveTextContent("bidroom");
  press("快速前往");
  press("最近");
  expect(dialog.getByRole("option")).toHaveTextContent("客户推进");
});
it("restores another module, drops a discarded forward branch and clears recent destinations on refresh", async () => {
  const dialog = open(false);
  press("records");
  press("快速前往");
  shortcut();
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent("today"),
  );
  press("sources");
  press("快速前往");
  press("最近");
  expect(dialog.getByRole("option")).toHaveTextContent("工作队列");
  press("refresh");
  press("查看全部结果 · 3");
  expect(dialog.queryByRole("button", { name: "最近" })).toBeNull();
});
it("does not allow stale jumps after logout or while composing a query", () => {
  const dialog = open();
  press("bid");
  press("快速前往");
  const go = vi.spyOn(history, "go");
  fireEvent.keyDown(dialog.getByRole("combobox"), {
    key: "Enter",
    shiftKey: true,
    isComposing: true,
  });
  fireEvent.change(dialog.getByRole("combobox"), { target: { value: "投标" } });
  shortcut();
  press("logout");
  expect(go).not.toHaveBeenCalled();
});

it("keeps the local setter stable when no modern session is present", () => {
  const { result } = renderHook(() => useReturnState("search", ""));
  const update = result.current[1];
  act(() => update("revised"));
  expect(result.current[0]).toBe("revised");
  expect(result.current[1]).toBe(update);
});

it("yields to a manual keyboard action instead of stealing focus after navigation", () => {
  open();
  const frames: FrameRequestCallback[] = [];
  vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) =>
    frames.push(callback),
  );
  press("bid");
  expect(frames.length).toBeGreaterThan(0);
  const input = screen.getByRole("button", { name: "search" });
  input.focus();
  fireEvent.keyDown(input, { key: "Tab" });
  act(() => frames.forEach((callback) => callback(0)));
  expect(input).toHaveFocus();
});
