import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DailySchedule } from "./daily-schedule";
import { schedule, instant } from "./daily-schedule-data";

afterEach(cleanup);
const rows = [
  { id: "1", title: "A", deadline: "2026-10-25T00:30:00Z" },
  { id: "2", title: "B", deadline: "2026-10-25T01:30:00Z" },
  { id: "3", title: "C", deadline: "2026-10-26T01:30:00Z" },
  { id: "4", title: "D" },
  { id: "5", title: "E", deadline: "2026-02-30T11:59Z" },
];
const now = "2026-10-25T00:45:00Z";

it("shows the offset on both copies of a repeated wall-clock minute", () => {
  const day = schedule([...rows, ...rows], "Europe/London", now)!;
  expect(day.rows.map((r) => r.bucket)).toEqual([
    "overdue",
    "today",
    "later",
    "undated",
    "undated",
  ]);
  expect(day.rows[0].minute).toBe("01:30 UTC+01:00");
  expect(day.rows[1].minute).toBe("01:30 UTC");
  expect(day.available).toBe(1395);
});
it("calculates local remaining minutes across spring-forward and year boundaries", () => {
  expect(
    schedule([], "America/New_York", "2026-03-08T00:00:00-05:00")?.available,
  ).toBe(1380);
  const later = schedule([], "Asia/Singapore", "2026-12-31T15:59:45Z")!;
  expect(later.tomorrow).toBe("2027-01-01");
  expect(later.available).toBe(0);
});
it.each([
  "2026-02-29T23:59Z",
  "2026-03-01",
  "2026-03-01T14:30:00",
  "not a date",
  null,
])("does not use the local device clock for %s", (value) => {
  expect(instant(value)).toBeNull();
});
it("accepts aware fractions, rejects bad server clocks and marks a UTC fallback", () => {
  expect(instant("2028-02-29T08:10:00.123456+08:00")).toBe(
    Date.parse("2028-02-29T00:10:00.123Z"),
  );
  expect(schedule([], "UTC", "bad")).toBeNull();
  expect(schedule([], "invalid", now)).toMatchObject({
    zone: "UTC",
    fallback: true,
  });
});
it("filters and opens only the selected project and lists invalid and absent times separately", () => {
  const open = vi.fn();
  render(
    <DailySchedule
      projects={rows}
      open={open}
      lang="en"
      now={now}
      zone="Europe/London"
    />,
  );
  fireEvent.click(screen.getByText("Deadline calendar"));
  fireEvent.click(screen.getByRole("button", { name: "Overdue 1" }));
  fireEvent.click(screen.getByRole("button", { name: /A 2026-10-25/ }));
  expect(open).toHaveBeenCalledWith("1");
  fireEvent.click(screen.getByRole("button", { name: "Unscheduled 2" }));
  expect(screen.getByText("Check date or time zone")).toBeVisible();
  expect(screen.getByText("No deadline")).toBeVisible();
});
