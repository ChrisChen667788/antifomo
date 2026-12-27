import {
  fireEvent,
  render,
  screen,
  waitFor,
  cleanup,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useEffect } from "react";
import {
  WorkspaceNavigationProvider,
  useWorkspaceNavigation,
  useNavigationSession,
  useReturnState,
  useWorkspaceUnsaved,
  preferredSpace,
  isNewLayoutEnabled,
} from "./workspace-navigation";

const space = "00000000-0000-4000-a000-000000000001";
const deal = "00000000-0000-4000-a000-000000000002";
function Probe() {
  const store = useNavigationSession(),
    nav = useWorkspaceNavigation();
  useEffect(() => {
    store.reset(space, true, true);
  }, [store]);
  const [filter, setFilter] = useReturnState("filter", "all");
  const [dirty, setDirty] = useReturnState("dirty", false);
  useWorkspaceUnsaved(dirty);
  return (
    <>
      <output>
        {[nav.route.tab, nav.route.opportunityId, filter].join("|")}
      </output>
      <button onClick={() => setFilter("mine")}>过滤</button>
      <button onClick={() => setDirty(true)}>编辑</button>
      <button onClick={() => nav.go({ section: "history", tool: "library" })}>
        资料
      </button>
      <button onClick={nav.backToQueue}>回到来源</button>
      <button
        data-return-focus="source"
        onClick={() =>
          nav.go({
            tab: "business",
            opportunityId: deal,
            section: "presales",
            tool: "bid",
          })
        }
      >
        商机
      </button>
      <button
        onClick={() => store.reset(space, true, false, { tab: "business" })}
      >
        撤权
      </button>
      <button onClick={() => store.reset("", false)}>登出</button>
    </>
  );
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/commercial");
});
function open(search = "") {
  window.history.replaceState(null, "", "/commercial" + search);
  render(
    <WorkspaceNavigationProvider>
      <Probe />
    </WorkspaceNavigationProvider>,
  );
}
it("only reopens an authorized space and whitelisted route fields after login", () => {
  open(
    "?space=" +
      space +
      "&tab=business&opportunityId=" +
      deal +
      "&section=bad&tool=bid&token=secret&q=client",
  );
  expect(screen.getByRole("status")).toHaveTextContent("business|" + deal);
  expect(window.location.search).not.toMatch(/secret|client|bad/);
  expect(preferredSpace([deal])).toBe(deal);
  fireEvent.click(screen.getByText("登出"));
  expect(window.location.search).not.toContain(deal);
});
it("preserves allowed queue filters, discards duplicated or free text fields and clears them on logout", () => {
  open("?space="+space+"&tab=today&queue_view=closed&queue_owner=mine&queue_sort=due&queue_sort=private&queue_due=free-text&queue_title=fixture-title");
  const query=new URLSearchParams(location.search);
  expect(query.get("queue_view")).toBe("closed");
  expect(query.get("queue_owner")).toBe("mine");
  expect(location.search).not.toMatch(/queue_sort|queue_due|fixture-title/);
  fireEvent.click(screen.getByText("登出"));
  expect(location.search).not.toContain("queue_");
});
it("ignores queue filter links scoped to a different space", () => {
  open("?space="+deal+"&tab=today&queue_view=closed&queue_owner=mine");
  expect(location.search).not.toContain("queue_");
});
it("rejects identifiers from another space and public query text as identifiers", () => {
  open("?space=" + deal + "&tab=business&opportunityId=customer-title");
  expect(screen.getByRole("status")).toHaveTextContent("today||all");
  expect(window.location.search).not.toContain("customer-title");
});
it("restores filters on back, forwards without data mixing and discards revoked history", async () => {
  open();
  fireEvent.click(screen.getByText("过滤"));
  fireEvent.click(screen.getByText("商机"));
  expect(screen.getByRole("status")).toHaveTextContent(
    "business|" + deal + "|all",
  );
  window.history.back();
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent("today||mine"),
  );
  window.history.forward();
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent("business|" + deal),
  );
  fireEvent.click(screen.getByText("撤权"));
  window.history.back();
  await waitFor(() =>
    expect(new URL(window.location.href).searchParams.get("tab")).toBe(
      "business",
    ),
  );
  expect(screen.getByRole("status")).toHaveTextContent("business||all");
});
it("prompts only on unsaved work and bypasses draft prompts on revocation", () => {
  open();
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  fireEvent.click(screen.getByText("编辑"));
  fireEvent.click(screen.getByText("商机"));
  expect(screen.getByRole("status")).toHaveTextContent("today");
  expect(confirm).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("撤权"));
  expect(screen.getByRole("status")).toHaveTextContent("business||all");
  expect(confirm).toHaveBeenCalledTimes(1);
});

it("restricts gradual rollout to configured spaces and supports the classic override", () => {
  expect(isNewLayoutEnabled(deal, false, space)).toBe(false);
  expect(isNewLayoutEnabled(space, false, space + ", " + deal)).toBe(true);
  expect(isNewLayoutEnabled(space, true, space)).toBe(false);
  expect(isNewLayoutEnabled(space, false, undefined)).toBe(true);
});

it("cancelling browser Back keeps the current record and unsaved work", async () => {
  open();
  fireEvent.click(screen.getByText("商机"));
  fireEvent.click(screen.getByText("编辑"));
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  window.history.back();
  await waitFor(() => expect(confirm).toHaveBeenCalledTimes(1));
  await waitFor(() =>
    expect(new URL(location.href).searchParams.get("opportunityId")).toBe(deal),
  );
  expect(screen.getByRole("status")).toHaveTextContent("business|" + deal);
  confirm.mockReturnValue(true);
  window.history.back();
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent("today||all"),
  );
});
it("removed records skip nested object history and restore the origin queue", async () => {
  open();
  fireEvent.click(screen.getByText("过滤"));
  fireEvent.click(screen.getByText("商机"));
  fireEvent.click(screen.getByText("资料"));
  expect(new URL(location.href).searchParams.get("tool")).toBe("library");
  fireEvent.click(screen.getByText("回到来源"));
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent("today||mine"),
  );
});

function Continuity() {
  const session = useNavigationSession();
  const nav = useWorkspaceNavigation();
  useEffect(() => session.reset(space, true), [session]);
  const [query, search] = useReturnState("records-query", "");
  const [privateText, type] = useReturnState("private-body", "");
  const [radar, setRadar] = useReturnState("radar-filter", "");
  return <>
    <button onClick={()=>nav.go({tab:"business"})}>档案</button>
    <button onClick={()=>nav.go({tab:"intelligence"})}>雷达</button>
    <button onClick={()=>nav.go({tab:"intelligence",radarWorkId:deal})}>直达</button>
    <button onClick={()=>nav.go({tab:"collaboration",opportunityId:deal,tool:"work"})}>协同</button>
    <button onClick={()=>{search("内测公司");type("不能记住的正文");}}>填入</button>
    <button onClick={()=>setRadar("公示")}>搜公告</button>
    <button onClick={()=>search("")}>清掉</button>
    <button onClick={()=>session.reset(space,true)}>重验权限</button>
    <output>{[nav.route.tab,query,privateText,radar].join("|")}</output>
  </>;
}
it("recalls only list filters across sections and clears them on permission refresh", () => {
  render(<WorkspaceNavigationProvider><Continuity/></WorkspaceNavigationProvider>);
  const press=(...names:string[])=>names.forEach(n=>fireEvent.click(screen.getByText(n)));
  press("档案","填入","协同");
  expect(screen.getByText("collaboration|||")).toBeVisible();
  press("档案");
  expect(screen.getByText("business|内测公司||")).toBeVisible();
  expect(decodeURIComponent(window.location.search)+JSON.stringify(window.history.state)).not.toMatch(/内测公司|正文/);
  press("清掉","协同","档案");
  expect(screen.getByText("business|||")).toBeVisible();
  press("填入","协同","重验权限","档案");
  expect(screen.getByText("business|||")).toBeVisible();
});
it("does not silently filter out a directly opened notice", () => {
  render(<WorkspaceNavigationProvider><Continuity/></WorkspaceNavigationProvider>);
  for (const name of ["雷达","搜公告","协同","直达"]) fireEvent.click(screen.getByText(name));
  expect(screen.getByText("intelligence|||")).toBeVisible();
});

it("returns to a remounted queue item before the old scroll height is available", async () => {
  const callbacks: FrameRequestCallback[] = [];
  vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => callbacks.push(cb));
  vi.spyOn(window, "scrollY", "get").mockReturnValue(600);
  open();
  const origin = screen.getByText("商机");
  origin.focus();
  fireEvent.click(origin);
  screen.getByText("过滤").focus();
  window.history.back();
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("today||all"));
  const tick = () => callbacks.splice(0).forEach((cb) => cb(performance.now()));
  tick();
  expect(origin).toHaveFocus();
  const replacement = origin.cloneNode(true) as HTMLElement;
  origin.replaceWith(replacement);
  try {
    tick();
    expect(replacement).toHaveFocus();
    const filter = screen.getByText("过滤");
    fireEvent.keyDown(filter, { key: "Tab" });
    filter.focus();
    tick();
    expect(filter).toHaveFocus();
  } finally {
    replacement.replaceWith(origin);
  }
});
