import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { WaveRadar } from "./wave-radar";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const props = {
  token: "demo",
  space: { space_id: "space", role: "editor" },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as Parameters<typeof WaveRadar>[0];
const button = (name: string | RegExp) => screen.getByRole("button", { name });
async function open(...responses: unknown[]) {
  const fetcher = vi.fn(async () => Response.json(responses.shift()));
  vi.stubGlobal("fetch", fetcher);
  render(<WaveRadar {...props} />);
  fireEvent.click(screen.getByText(/Notice review/));
  await screen.findByText("读取我的批次");
  return fetcher;
}
const input = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const plan = {
  countries: ["FRA", "DEU"],
  cpv: "72000000",
  pages: 1,
  limit: 5,
  start: "2026-02-05",
  end: "2026-02-05",
  skip_dates: [],
};
const batch = {
  id: "case",
  plan,
  budget: 2,
  attempts: 0,
  paused: false,
  pending: "FRA/2026-02-05",
  active: null,
  retry: null,
  calendar: {},
  days: {},
  notices: [],
  observed_codes: {},
  cooldown_seconds: 3,
};
it("requires a separate explicit action per public call, restores a batch and clears on tab leave", async () => {
  const f = await open(
    { revision: 0, batch: null },
    { revision: 1, batch },
    {
      revision: 3,
      batch: {
        ...batch,
        pending: "DEU/2026-02-05",
        distinct_notice_numbers: 1,
        observed_codes: { "72200000": { notices: 1, same_prefix: true } },
        notices: [
          {
            number: "123-2026",
            language: "eng",
            published: plan.start,
            title: "Open case",
            country: "FRA",
            decision: "verify_lots",
            codes: ["72200000"],
          },
        ],
      },
    },
  );
  expect(f).not.toHaveBeenCalled();
  fireEvent.click(button("读取我的批次"));
  await screen.findByLabelText("采购国三字码");
  input("采购国三字码", "fra,DEU");
  input("开始日期", plan.start);
  input("结束日期", plan.end);
  input("八位 CPV", plan.cpv);
  fireEvent.click(button(/确认保存批次/));
  await screen.findByText(/确认查询 TED/);
  expect(f).toHaveBeenCalledTimes(2);
  const calls = f.mock.calls as unknown as [string, { body: string }][];
  expect(calls[1][0]).toContain(
    "/api/commercial/spaces/space/review-lab/radar",
  );
  expect(JSON.parse(calls[1][1].body)).toMatchObject({
    action: "plan",
    params: { revision: 0, budget: 2, plan, confirmed: true },
  });
  fireEvent.click(button(/确认查询 TED/));
  await screen.findByText("Open case");
  expect(JSON.parse(calls[2][1].body)).toMatchObject({
    action: "advance",
    params: { confirmed: true, revision: 1 },
  });
  expect(screen.getByRole("link").getAttribute("href")).toBe(
    "https://ted.europa.eu/en/notice/-/detail/123-2026",
  );
  fireEvent(document, new Event("visibilitychange"));
  await waitFor(() => expect(screen.queryByText("Open case")).toBeNull());
  expect(f).toHaveBeenCalledTimes(3);
});
it("rechecks consent after URL edits, never sends the source text", async () => {
  const f = await open(
    {
      sources: [
        {
          id: "s",
          revision_id: "r",
          title: "Case",
          url: "https://www.ccgp.gov.cn/",
        },
      ],
    },
    { state: "changed", review: true, expected: "a", observed: "b" },
  );
  fireEvent.click(button("来源复检"));
  fireEvent.click(button("读取近期授权公告"));
  await screen.findByText("Case");
  input("原公告", "s");
  fireEvent.click(screen.getByRole("checkbox"));
  input("迁移候选地址（留空核对原址）", "https://www.ccgp.gov.cn/changed");
  fireEvent.click(button("核对来源"));
  expect(f).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(button("核对来源"));
  await screen.findByText(/正文变化/);
  expect(f).toHaveBeenCalledTimes(2);
});
it("prevents incomplete trials and removes estimated costs after an assumption changes", async () => {
  const sample = {
    id: "x",
    date: "2026-02-01",
    name: "Alpha",
    track: "CRM",
    sample_size: 3,
    ready: true,
  };
  const score = {
    valid: 2,
    false_positive: 0,
    false_negative: 0,
    cny: "10",
    cny_per_valid: "5.00",
    minutes: 4,
    minutes_per_valid: 2,
  };
  await open(
    { trials: [sample, { ...sample, id: "y", ready: false }] },
    {
      comparisons: [
        { ...sample, old: score, new: score, excluded: 0, complete: true },
      ],
    },
  );
  fireEvent.click(button("English"));
  fireEvent.click(button("Review costs"));
  fireEvent.click(button("Load recent trials"));
  const checks = await screen.findAllByRole("checkbox");
  expect(checks[1].hasAttribute("disabled")).toBe(true);
  fireEvent.click(checks[0]);
  fireEvent.click(button("Estimate cost per valid lead"));
  await screen.findByText(/Candidate · ¥5/);
  input("Review cost (CNY/hour)", "150");
  expect(screen.queryByText(/Candidate · ¥5/)).toBeNull();
});
it("requires plan and XML files and conceals all review tools from viewers", async () => {
  const f = await open();
  fireEvent.click(button("更正与资质"));
  fireEvent.click(button("核对公告与标包"));
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(f).not.toHaveBeenCalled();
  cleanup();
  render(<WaveRadar {...props} space={{ ...props.space, role: "viewer" }} />);
  expect(screen.queryByText(/Notice review/)).toBeNull();
});
