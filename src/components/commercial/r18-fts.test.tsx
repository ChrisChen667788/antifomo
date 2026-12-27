import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { compare, parseFile, type Notice } from "./r18-fts-data";
import { PublicNoticePreview } from "./r18-fts";
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const now = Date.parse("2026-02-01T00:00:00Z");
const lot: Notice = {
  notice: "001234-2026",
  process: "ocds-abcdef-123",
  title: "Digital operations",
  published: "2026-01-01T00:00:00+00:00",
  subject: "Application development",
  lot: "A",
  stage: "invitation",
  own: ["72200000"],
  shared: ["48000000"],
  unmapped: 0,
  deadline: "2026-03-01T00:00:00+00:00",
  enquiry: "2026-01-21T00:00:00+00:00",
};
const updated: Notice = {
  ...lot,
  published: "2026-01-02T00:00:00+00:00",
  notice: "001235-2026",
  stage: "update",
  deadline: null,
};
const sibling: Notice = {
  ...lot,
  lot: "B",
  subject: "Equipment",
  own: ["30200000"],
};
const json = (rows: Notice[]) =>
  JSON.stringify({
    schema: "af-fts-1",
    source_sha256: "f".repeat(64),
    collected: lot.published,
    rows,
  });
const upload = (raw: string) =>
  fireEvent.change(screen.getByLabelText(/选择一至两批文件/), {
    target: {
      files: [
        { name: "example.json", size: raw.length, text: async () => raw },
      ],
    },
  });

it("2.202.1 compares only the matching lot and never carries an omitted lot forward", () => {
  const rows = compare([lot, sibling, updated, lot], now);
  expect(rows.map((r) => r.history.length)).toEqual([2, 1]);
  expect(rows[0]).toMatchObject({
    changed: true,
    status: "核对更正",
    bin: "specific",
  });
  expect(rows[1]).toMatchObject({
    stale: true,
    status: "新版未列本包",
    bin: "shared",
  });
  expect(() => compare([lot, { ...lot, title: "different" }], now)).toThrow();
});
it("2.202.2 keeps the enquiry and submission clocks independent", () => {
  expect(compare([lot], now)[0].status).toBe("提问已截止");
  expect(
    compare([{ ...lot, enquiry: "2026-05-20T00:00:00+00:00" }], now)[0].status,
  ).toBe("时点冲突");
  expect(compare([lot], Date.parse(lot.deadline!))[0].status).toBe("已过截止");
});
it("2.203.1 refuses unrecognized schemas and arbitrary links without a network request", async () => {
  const fetch = vi.spyOn(globalThis, "fetch");
  expect(() =>
    parseFile(json([{ ...lot, notice: "https://example.invalid" }])),
  ).toThrow();
  expect(() =>
    parseFile(json([{ ...lot, title: "owner@example.invalid" }])),
  ).toThrow();
  expect(() =>
    parseFile(json([{ ...lot, deadline: "2026-02-30T09:00:00+00:00" }])),
  ).toThrow();
  render(<PublicNoticePreview close={vi.fn()} />);
  upload("x".repeat(600000));
  expect(await screen.findByRole("alert")).toHaveTextContent("512 KB");
  upload('{"rows":[]}');
  expect(await screen.findByText(/文件格式不符/)).toBeVisible();
  expect(fetch).not.toHaveBeenCalled();
});
it("2.203.2 compares notices, filters inherited categories and clears on pagehide", async () => {
  render(<PublicNoticePreview close={vi.fn()} />);
  upload(json([lot, sibling, updated]));
  fireEvent.click(await screen.findByText("本包 IT 分类 1"));
  expect(screen.queryByText("Equipment")).toBeNull();
  fireEvent.click(screen.getByText("Application development"));
  expect(screen.getByText("响应时间有变化")).toBeVisible();
  expect(screen.getByText("查看官方公告 001235-2026")).toHaveAttribute(
    "href",
    "https://www.find-tender.service.gov.uk/Notice/001235-2026",
  );
  expect(screen.getByText("查看官方公告 001234-2026")).toBeVisible();
  fireEvent(window, new Event("pagehide"));
  expect(screen.queryByText("Application development")).toBeNull();
});
