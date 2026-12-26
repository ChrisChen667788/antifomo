import { afterEach, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { WorkbenchEditionProvider, redesignEnabled } from "./workbench-edition";
import { R7Outcomes } from "./r7-outcomes";
import { EvidenceDirectory } from "./evidence-directory";
import { intelligenceApi } from "@/lib/api/intelligence";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("requires an enabled modern space and gives both rollback choices precedence", () => {
  expect(redesignEnabled(true, "A", undefined)).toBe(false);
  expect(redesignEnabled(true, "A", "AA, B")).toBe(false);
  expect(redesignEnabled(true, "A", " B, A ")).toBe(true);
  for (const layout of ["classic", "stable"])
    expect(redesignEnabled(true, "A", "*", layout)).toBe(false);
  expect(redesignEnabled(false, "A", "*")).toBe(false);
  expect(redesignEnabled(true, "", "*")).toBe(false);
});

it("removes restricted directory entries and ignores a slower previously authorized response", async () => {
  const notice = {
    id: "one",
    space_id: "S",
    title: "限阅材料示例",
    version: 1,
  };
  let finishOld!: (response: Response) => void;
  const requests = vi
    .fn()
    .mockResolvedValueOnce(Response.json([notice]))
    .mockImplementationOnce(
      () =>
        new Promise<Response>((resolve) => {
          finishOld = resolve;
        }),
    )
    .mockResolvedValueOnce(Response.json([]));
  vi.stubGlobal("fetch", requests);
  render(
    <EvidenceDirectory
      token="test"
      spaceId="S"
      api={intelligenceApi}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  expect(
    await screen.findByRole("button", { name: notice.title }),
  ).toBeInTheDocument();
  fireEvent.focus(window);
  await waitFor(() => expect(requests).toHaveBeenCalledTimes(2));
  fireEvent.focus(window);
  expect(await screen.findByText("当前没有可查阅的公告。")).toBeInTheDocument();
  await act(async () => {
    finishOld(Response.json([notice]));
  });
  expect(screen.queryByText(notice.title)).not.toBeInTheDocument();
});

it("drills into the server-filtered pairs and retains a negative observation as extra time", async () => {
  const seen: URL[] = [];
  const stats = {
    observations: 3,
    completed: 2,
    failed: 1,
    abandoned: 0,
    pairs: 1,
    slower: 1,
    unattested: 1,
    median_saved_minutes: -3,
    known_cost_fen: 0,
    cost_samples: 1,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const url = new URL(input);
      seen.push(url);
      return Response.json({
        summary: stats,
        by_role: { sales: stats },
        detail_total: url.searchParams.has("role") ? 1 : 3,
        items: [
          {
            day: "2026-11-27",
            pilot_id: "fixture",
            opportunity_id: "one",
            role: "sales",
            difficulty: "routine",
            outcome: "completed",
            attested: true,
            saved_minutes: -3,
            rework_count: 0,
            missed_items: 0,
          },
        ],
        limit: 25,
      });
    }),
  );
  render(
    <WorkbenchEditionProvider value={true}>
      <R7Outcomes
        token="test"
        space={{ space_id: "one", name: "本地", role: "owner" }}
        onExpired={vi.fn()}
        onForbidden={vi.fn()}
        onOpen={vi.fn()}
      />
    </WorkbenchEditionProvider>,
  );
  expect(await screen.findByText("多用 3 分钟（中位数）")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "销售已配对明细" }));
  await waitFor(() =>
    expect(seen.at(-1)?.searchParams.get("role")).toBe("sales"),
  );
  expect(seen.at(-1)?.searchParams.get("cohort")).toBe("paired");
  expect(await screen.findByText("1 条符合条件")).toBeInTheDocument();
});

it("filters the current directory by package, restores all rows and focus without another request", async () => {
  const request = vi.fn().mockResolvedValue(Response.json([
    {id: "notice-a", title: "训练中心", publisher: "采购一处", space_id: "S", version: 1, project: {package_number: "A-03"}},
    {id: "notice-b", title: "第二标段", publisher: "采购二处", space_id: "S", version: 4},
    {id: "outside", title: "其他空间", space_id: "outside", version: 1},
  ]));
  vi.stubGlobal("fetch", request);
  render(<EvidenceDirectory token="test" spaceId="S" api={intelligenceApi} onExpired={vi.fn()} onForbidden={vi.fn()}/>);
  await screen.findByText("训练中心");
  const input = screen.getByRole("searchbox", {name: "筛选本页公告、发布单位或包号"});
  fireEvent.change(input, {target: {value: "a-03"}});
  expect(screen.queryByText("第二标段")).toBeNull();
  expect(screen.getByText("训练中心")).toBeVisible();
  fireEvent.click(screen.getByRole("button", {name: "清除筛选"}));
  expect(input).toHaveFocus();
  expect(screen.getByText("第二标段")).toBeVisible();
  expect(screen.queryByText("其他空间")).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});
