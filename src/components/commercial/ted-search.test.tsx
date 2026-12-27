import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { TEDSearch } from "./ted-search";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const props = {
  token: "test",
  path: "/scope/followup/processes",
  space: { role: "editor" },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as Parameters<typeof TEDSearch>[0];
function fill() {
  render(<TEDSearch {...props} />);
  for (const [label, value] of [
    ["采购方国家三字码", "fra"],
    ["CPV 采购分类", "72000000"],
    ["发布起日", "2025-02-03"],
    ["发布止日", "2025-02-07"],
  ]) {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  }
  return screen.getByRole("button", { name: "查询 TED 公告" });
}

it("searches only on explicit confirmation, shows mixed CPVs and wipes stale results", async () => {
  const fetcher = vi.fn().mockResolvedValue(
    Response.json({
      total: 61,
      retrieved: 1,
      excluded: 0,
      truncated: true,
      filters: {
        country: "FRA",
        cpv: "72000000",
        since: "2025-02-03",
        until: "2025-02-07",
      },
      items: [
        {
          title: "Example",
          match: "mixed",
          number: "123-2025",
          language: "eng",
          published: "2025-02-03",
          codes: ["72200000", "90480000"],
        },
      ],
    }),
  );
  vi.stubGlobal("fetch", fetcher);
  const button = fill();
  fireEvent.click(button);
  expect(fetcher).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(button);
  await screen.findByText(/包含其他分类/);
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(JSON.parse(fetcher.mock.calls[0][1].body)).toEqual({
    action: "ted_search",
    cpv: "72000000",
    country: "FRA",
    since: "2025-02-03",
    until: "2025-02-07",
    limit: 5,
    confirmed: true,
  });
  expect(screen.getByRole("link").getAttribute("href")).toBe(
    "https://ted.europa.eu/en/notice/-/detail/123-2025",
  );
  fireEvent.change(screen.getByLabelText("CPV 采购分类"), {
    target: { value: "71000000" },
  });
  expect(screen.queryByText("Example")).toBeNull();
});

it("rejects more than 31 calendar days before calling the server", () => {
  const fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);
  const button = fill();
  fireEvent.change(screen.getByLabelText("发布止日"), {
    target: { value: "2025-04-01" },
  });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(button);
  expect(screen.getByText(/不超过 31 天/)).toBeTruthy();
  expect(fetcher).not.toHaveBeenCalled();
});
it("reports a rate limit without implying zero results and requires fresh confirmation", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValue(
      Response.json(
        { detail: { code: "ted_limited", until: "2031-01-02T12:00:00Z" } },
        { status: 429 },
      ),
    );
  vi.stubGlobal("fetch", fetcher);
  const button = fill();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(button);
  expect(await screen.findByText(/TED 查询已暂停/)).toBeTruthy();
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  expect(screen.queryByText(/公告总数/)).toBeNull();
});

const filters = {
  country: "FRA",
  cpv: "72000000",
  since: "2025-02-03",
  until: "2025-02-07",
  limit: 3,
};
function samplePage(page: number, total = 5) {
  const ids = page === 1 ? [701, 702, 703] : [703, 704];
  return {
    page,
    total,
    page_cap: 10,
    filters,
    items: ids.map((id) => ({
      title: "Dossier " + id,
      number: id + "-2025",
      match: id === 702 ? "mixed" : "category",
      language: "fra",
      published: "2025-02-03",
      codes: id === 702 ? ["72200000", "90480000"] : ["72200000"],
    })),
    retrieved: ids.length,
    range_start: page === 1 ? 1 : 4,
    range_end: page === 1 ? 3 : 5,
    next_page: page === 1 ? 2 : null,
    truncated: page === 1,
    short_page: false,
    invalid: 0,
    excluded: 0,
    duplicates: 0,
  };
}

async function firstPage(...replies: Response[]) {
  const fetcher = vi.fn().mockResolvedValueOnce(Response.json(samplePage(1)));
  replies.forEach((reply) => fetcher.mockResolvedValueOnce(reply));
  vi.stubGlobal("fetch", fetcher);
  const submit = fill();
  fireEvent.change(screen.getByLabelText("每页最多读取"), {
    target: { value: "3" },
  });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(submit);
  const next = await screen.findByRole("button", { name: "确认读取第 2 页" });
  return { next, fetcher };
}
it("deduplicates overlaps and browses or filters cached pages without sending local terms", async () => {
  const { next, fetcher } = await firstPage(Response.json(samplePage(2)));
  expect(screen.getAllByRole("article")).toHaveLength(3);
  fireEvent.change(screen.getByLabelText("本地筛选"), {
    target: { value: "DOSSIER 704" },
  });
  expect(screen.queryAllByRole("article")).toHaveLength(0);
  expect(fetcher).toHaveBeenCalledTimes(1);
  fireEvent.click(next);
  await screen.findByText("Dossier 704");
  expect(screen.getByText(/来源位置 1–5.*跨页重复 1/)).toBeTruthy();
  expect(screen.getAllByRole("article")).toHaveLength(1);
  expect(JSON.parse(fetcher.mock.calls[1][1].body)).toEqual({
    ...filters,
    action: "ted_search",
    confirmed: true,
    page: 2,
  });
  fireEvent.click(screen.getByRole("button", { name: "清除本地筛选" }));
  expect(screen.getAllByRole("article")).toHaveLength(4);
  fireEvent.change(screen.getByLabelText("已读页"), { target: { value: "1" } });
  fireEvent.change(screen.getByLabelText("分类核查"), {
    target: { value: "mixed" },
  });
  expect(screen.getAllByRole("article")).toHaveLength(1);
  expect(screen.getByText("Dossier 702")).toBeTruthy();
  expect(screen.queryByText(/确认读取第/)).toBeNull();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.change(screen.getByLabelText("每页最多读取"), {
    target: { value: "5" },
  });
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  expect(screen.queryAllByRole("article")).toHaveLength(0);
  expect(fetcher).toHaveBeenCalledTimes(2);
});
it("leaves the first page intact after incomplete data and retries only on click", async () => {
  const { next, fetcher } = await firstPage(
    Response.json({ detail: { code: "ted_unavailable" } }, { status: 502 }),
    Response.json(samplePage(2)),
  );
  fireEvent.click(next);
  await screen.findByText(/未取得完整/);
  expect(screen.getByText("Dossier 701")).toBeTruthy();
  expect(fetcher).toHaveBeenCalledTimes(2);
  fireEvent.click(next);
  await screen.findByText("Dossier 704");
  expect(fetcher.mock.calls[1][1].body).toEqual(fetcher.mock.calls[2][1].body);
  expect(screen.queryByText(/未取得完整/)).toBeNull();
});
it("respects provider cooldowns on continuation without automatic retries", async () => {
  const { next, fetcher } = await firstPage(
    Response.json(
      {
        detail: {
          code: "ted_limited",
          until: new Date(Date.now() + 90000).toISOString(),
        },
      },
      { status: 429 },
    ),
  );
  fireEvent.click(next);
  await screen.findByText(/TED 查询已暂停/);
  expect(next).toBeDisabled();
  expect(screen.getByText("Dossier 701")).toBeTruthy();
  expect(screen.getByRole("button", { name: "重新查询首页" })).toBeDisabled();
  fireEvent.click(next);
  expect(fetcher).toHaveBeenCalledTimes(2);
});
it.each(["stale", "total", "offset", "malformed"])(
  "stops on %s rather than merging changed results",
  async (kind) => {
    const reply =
      kind === "stale"
        ? Response.json(
            { detail: { code: "ted_page_changed" } },
            { status: 409 },
          )
        : Response.json({
            ...samplePage(2),
            ...(kind === "total"
              ? { total: 6, truncated: true, short_page: true }
              : kind === "offset"
                ? { range_start: 7 }
                : { items: [{}, {}] }),
          });
    const { next } = await firstPage(reply);
    fireEvent.click(next);
    await screen.findByText(/从首页查询/);
    expect(screen.getByText("Dossier 701")).toBeTruthy();
    expect(screen.queryByText("Dossier 704")).toBeNull();
    expect(screen.queryByText(/确认读取第/)).toBeNull();
  },
);
it("drops previously accessed data after access revocation", async () => {
  const { next } = await firstPage(
    Response.json({ detail: { code: "forbidden" } }, { status: 403 }),
  );
  fireEvent.click(next);
  await screen.findByRole("button", { name: "查询 TED 公告" });
  expect(screen.queryByText("Dossier 701")).toBeNull();
  expect(props.onForbidden).toHaveBeenCalled();
});
it("cannot restore the view with a late reply after switching tabs", async () => {
  const { next, fetcher } = await firstPage();
  let release!: (value: Response) => void;
  fetcher.mockImplementationOnce(
    () =>
      new Promise<Response>((resolve) => {
        release = resolve;
      }),
  );
  fireEvent.click(next);
  fireEvent(document, new Event("visibilitychange"));
  release(Response.json(samplePage(2)));
  await screen.findByRole("button", { name: "查询 TED 公告" });
  expect(screen.queryAllByRole("article")).toHaveLength(0);
});

it("reports an empty first page with a pending cooldown and no continuation", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        ...samplePage(1),
        total: 0,
        items: [],
        retrieved: 0,
        range_start: 0,
        range_end: 0,
        next_page: null,
        truncated: false,
        cooldown_seconds: 3,
      }),
    );
  vi.stubGlobal("fetch", fetcher);
  const submit = fill();
  fireEvent.change(screen.getByLabelText("每页最多读取"), {
    target: { value: "3" },
  });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(submit);
  await screen.findByText(/该筛选范围内没有公告/);
  expect(screen.getByText(/后手动查询/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "重新查询首页" })).toBeDisabled();
  expect(screen.queryByText(/确认读取第/)).toBeNull();
});

it("holds an incomplete page instead of skipping records with an automatic continuation", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        ...samplePage(1),
        items: samplePage(1).items.slice(0, 2),
        range_end: 2,
        retrieved: 2,
        next_page: null,
        short_page: true,
      }),
    );
  vi.stubGlobal("fetch", fetcher);
  const submit = fill();
  fireEvent.change(screen.getByLabelText("每页最多读取"), {
    target: { value: "3" },
  });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(submit);
  await screen.findByText(/本页返回数量不足/);
  expect(screen.getAllByRole("article")).toHaveLength(2);
  expect(screen.queryByText(/确认读取第/)).toBeNull();
  expect(fetcher).toHaveBeenCalledTimes(1);
});
