import { expect, it } from "vitest";
import { revealItem } from "./horizontal-focus";

function strip(width = 240, extent = 900) {
  const bar = document.createElement("nav");
  Object.defineProperties(bar, {
    clientWidth: { value: width },
    scrollWidth: { value: extent },
  });
  bar.getBoundingClientRect = () => new DOMRect(40, 0, width, 36);
  return bar;
}

function item(left: number, width: number) {
  const button = document.createElement("button");
  button.getBoundingClientRect = () => new DOMRect(left, 0, width, 36);
  return button;
}

it("reveals a partly obscured item without pulling the page vertically", () => {
  const bar = strip();
  bar.scrollTop = 10;
  revealItem(bar, item(270, 85));
  expect(bar.scrollLeft).toBe(80);
  revealItem(bar, item(26, 80));
  expect(bar.scrollLeft).toBe(61);
  expect(bar.scrollTop).toBe(10);
});

it("reserves the arrow overlay and clamps the margin for long labels", () => {
  const bar = strip();
  revealItem(bar, item(160, 114), 34);
  expect(bar.scrollLeft).toBe(28);
  revealItem(bar, item(60, 220), 34);
  expect(bar.scrollLeft).toBe(38);
  revealItem(bar, item(85, 120), 34);
  expect(bar.scrollLeft).toBe(38);
});

it("does not shift a vertical-only list or an absent selection", () => {
  const bar = strip(220, 220);
  revealItem(bar, item(260, 120));
  revealItem(bar, null);
  expect(bar.scrollLeft).toBe(0);
});
