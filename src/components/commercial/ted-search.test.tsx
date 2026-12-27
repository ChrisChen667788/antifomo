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
