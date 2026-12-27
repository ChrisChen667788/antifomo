import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import {
  HandoffInbox,
  ScopeScenario,
  alternatives,
  quote,
  handoffRows,
} from "./r17-handoff";
import type { Handoff, DeliveryData } from "./project-delivery-data";
afterEach(cleanup);
const item = {
  id: "a",
  title: "联调",
  owner_id: "me",
  status: "accepted",
  revision: 2,
  due_at: "2026-01-12T12:00:00Z",
} as Handoff;
const items = [
  item,
  {
    ...item,
    id: "b",
    title: "核查",
    status: "returned",
    owner_id: "you",
    due_at: "",
  },
];
const change = {
  id: "1",
  status: "proposed",
  item_id: "a",
  item_revision: 2,
  new_value: "多一轮",
  delay_days: 3,
  additional_cost: 12.1,
  effort_days: 1.2,
};
const data = {
  items,
  changes: [
    change,
    { ...change, id: "2", new_value: "多两轮", additional_cost: 24.2 },
    { ...change, item_id: "b", id: "3", delay_days: 4 },
  ],
} as DeliveryData;
it("2.183 separates returned and expired, omits closed, jumps to the right original", () => {
  const rows = handoffRows(
    [...items, { ...item, status: "signed" }, { ...item, status: "excluded" }],
    Date.parse("2026-02-01"),
  );
  expect(rows.map((r) => r.late)).toEqual([true, false]);
  render(
    <>
      <HandoffInbox items={items} member={(x) => x} userId="me" prefix="a" />
      <details id="a-item-a">
        <summary>原件</summary>
      </details>
    </>,
  );
  fireEvent.click(screen.getByText(/交接待核清单/));
  fireEvent.click(screen.getByText("我负责 1"));
  expect(screen.queryByText("核查")).toBeNull();
  fireEvent.click(screen.getByText("联调"));
  expect(document.activeElement).toBe(screen.getByText("原件"));
  expect(screen.getByText("原件").parentElement?.hasAttribute("open")).toBe(
    true,
  );
});
it("2.184 disallows stale and competing estimates, replaces same item, avoids double counting delay", () => {
  expect(quote(data.changes)).toBeNull();
  expect(quote([data.changes[1], data.changes[2]])).toEqual({
    cost: 36.3,
    effort: 2.4,
    delay: 4,
  });
  expect(
    quote([{ ...data.changes[0], effort_days: undefined }])?.effort,
  ).toBeNull();
  const changed = {
    items,
    changes: data.changes.map((c, i) =>
      i === 0
        ? { ...c, status: "approved" }
        : i === 2
          ? { ...c, item_revision: 1 }
          : c,
    ),
  };
  expect(alternatives(changed).map((r) => !!r.block)).toEqual([
    false,
    true,
    true,
  ]);
  render(<ScopeScenario prefix="a" data={data} />);
  fireEvent.click(screen.getByText(/试算待定/));
  const options = screen.getAllByRole("checkbox") as HTMLInputElement[];
  options.forEach((el) => fireEvent.click(el));
  expect(options.map((el) => el.checked)).toEqual([false, true, true]);
  expect(screen.getByText("¥36.30")).toBeTruthy();
});
