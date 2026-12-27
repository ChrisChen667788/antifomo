import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ProjectDivider } from "./project-divider";

const key = "af.project-rail.width.v1";
const split = (collapsed = false, en = false) => (
  <section>
    <ProjectDivider controls="queue" collapsed={collapsed} en={en} />
    <aside id="queue">
      <input aria-label="Find" />
    </aside>
  </section>
);
let width = 1440;
const handle = () => screen.getByRole("separator");
const press = (key: string, shiftKey = false) =>
  fireEvent.keyDown(handle(), { key, shiftKey });
const expectWidth = (n: number) => {
  expect(handle()).toHaveAttribute("aria-valuenow", String(n));
  expect(
    handle().closest("section")?.style.getPropertyValue("--project-rail-width"),
  ).toBe(n + "px");
};
function point(eventName: string, x: number, id = 42, button = 0) {
  const event = new MouseEvent(eventName, {
    clientX: x,
    clientY: 120,
    button,
    bubbles: true,
    cancelable: true,
  });
  Object.defineProperties(event, {
    isPrimary: { value: true },
    pointerId: { value: id },
  });
  fireEvent(handle(), event);
}
function capture() {
  const element = handle();
  Object.assign(element, {
    setPointerCapture: vi.fn(),
    releasePointerCapture: vi.fn(),
    hasPointerCapture: () => true,
  });
  return element;
}

beforeEach(() => {
  width = 1440;
  localStorage.clear();
  vi.spyOn(Element.prototype, "clientWidth", "get").mockImplementation(
    () => width,
  );
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
});
it("exposes a vertical separator with reversible arrow, fine tuning and endpoint keys", () => {
  render(split());
  expect(handle()).toHaveAccessibleName("商机队列宽度");
  expect(handle()).toHaveAttribute("aria-controls", "queue");
  expect(handle()).toHaveAttribute("aria-orientation", "vertical");
  expect(handle()).toHaveAttribute("aria-valuemin", "232");
  expect(handle()).toHaveAttribute("aria-valuemax", "448");
  expectWidth(281);
  expect(localStorage.length).toBe(0);
  press("ArrowRight");
  expectWidth(289);
  press("ArrowLeft", true);
  expectWidth(288);
  press("End");
  press("ArrowRight");
  expectWidth(448);
  press("Home");
  press("ArrowLeft");
  expectWidth(232);
  expect(localStorage.getItem(key)).toBe("232");
  press("Enter");
  expectWidth(281);
  expect(localStorage.length).toBe(0);
});
it("never stores transient drag positions, text, or project context", () => {
  render(split());
  const rail = capture();
  point("pointerdown", 280);
  point("pointermove", 388);
  expectWidth(389);
  expect(localStorage.length).toBe(0);
  point("pointermove", 470, 43);
  expectWidth(389);
  point("pointerup", 388);
  expectWidth(389);
  expect(localStorage.length).toBe(1);
  expect(localStorage.getItem(key)).toBe("389");
  expect(rail.setPointerCapture).toHaveBeenCalledWith(42);
});
it.each([
  "Escape",
  "blur",
  "pointercancel",
  "lostpointercapture",
  "visibilitychange",
])("rolls back an interrupted drag on %s", (reason) => {
  localStorage.setItem(key, "300");
  render(split());
  const rail = capture();
  point("pointerdown", 300);
  point("pointermove", 390);
  expectWidth(390);
  if (reason === "Escape") press(reason);
  else if (reason === "blur") fireEvent(window, new Event("blur"));
  else if (reason === "visibilitychange")
    fireEvent(document, new Event(reason));
  else point(reason, 390);
  expectWidth(300);
  point("pointerup", 400);
  expectWidth(300);
  expect(localStorage.getItem(key)).toBe("300");
  expect(rail).toHaveFocus();
});
it("offers non-drag width controls and restores focus after Escape or selection", () => {
  render(split(false, true));
  capture();
  expect(handle()).toHaveAccessibleName("Opportunity list width");
  point("pointerdown", 281);
  point("pointerup", 281);
  fireEvent.click(screen.getByRole("button", { name: /Wide/ }));
  expectWidth(448);
  expect(handle()).toHaveFocus();
  press(" ");
  press("ArrowDown");
  const first = screen.getByRole("button", { name: /Compact/ });
  expect(first).toHaveFocus();
  fireEvent.keyDown(first, { key: "ArrowUp" });
  const last = screen.getByRole("button", { name: /Wide/ });
  expect(last).toHaveFocus();
  fireEvent.keyDown(last, {
    key: "Escape",
  });
  expect(screen.queryByRole("group")).toBeNull();
  expect(handle()).toHaveFocus();
  fireEvent.doubleClick(handle());
  expectWidth(281);
});
it("adapts to available space without replacing the preferred width, even across collapse", () => {
  localStorage.setItem(key, "410");
  const view = render(split());
  expectWidth(410);
  width = 950;
  fireEvent.resize(window);
  expectWidth(342);
  width = 801;
  fireEvent.resize(window);
  expectWidth(253);
  width = 800;
  fireEvent.resize(window);
  expect(screen.queryByRole("separator")).toBeNull();
  width = 1440;
  fireEvent.resize(window);
  expectWidth(410);
  view.rerender(split(true));
  expect(screen.queryByRole("separator")).toBeNull();
  view.rerender(split());
  expectWidth(410);
  expect(localStorage.getItem(key)).toBe("410");
});
it("rejects malformed preferences, modifier keys, secondary clicks and composition events", () => {
  localStorage.setItem(key, "250px");
  render(split());
  fireEvent.keyDown(handle(), { key: "End", isComposing: true });
  fireEvent.keyDown(handle(), { key: "End", ctrlKey: true });
  point("pointerdown", 280, 42, 2);
  point("pointerup", 290, 42, 2);
  expectWidth(281);
  expect(screen.queryByRole("group")).toBeNull();
  expect(localStorage.getItem(key)).toBe("250px");
});
it("resizes in memory when the browser refuses storage access", () => {
  const unavailable = () => {
    throw new Error("Blocked");
  };
  for (const method of ["getItem", "setItem", "removeItem"] as const)
    vi.spyOn(Storage.prototype, method).mockImplementation(unavailable);
  render(split());
  press("ArrowRight");
  expectWidth(289);
  press("Enter");
  expectWidth(281);
});
