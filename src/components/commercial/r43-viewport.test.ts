import { afterEach, expect, it, vi } from "vitest";
import { fieldOffset, keepEditingFieldVisible } from "./r43-viewport";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});
it("keeps a visible field still and pans by the clipped part only", () => {
  expect(fieldOffset(50, 95, 22, 230)).toBe(0);
  expect(fieldOffset(202, 262, 22, 230)).toBe(22);
  expect(fieldOffset(5, 52, 22, 230)).toBe(-29);
  expect(fieldOffset(-52, 780, 22, 230)).toBe(0);
  expect(fieldOffset(100, 146, 0, 0)).toBe(0);
});
it("respects manual scrolling, zoom, focus changes and teardown on touch", () => {
  vi.useFakeTimers();
  const vp = Object.assign(new EventTarget(), {
    scale: 1,
    offsetTop: 10,
    height: 240,
  });
  vi.stubGlobal("visualViewport", vp);
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  const scroll = vi.fn();
  vi.stubGlobal("scrollBy", scroll);
  document.body.innerHTML =
    '<div class="r21-root"><article class="r21-page"><input></article></div>';
  const field = document.querySelector("input")!;
  field.getBoundingClientRect = () => new DOMRect(12, 250, 120, 46);
  const stop = keepEditingFieldVisible();
  const resize = () => vp.dispatchEvent(new Event("resize"));
  field.focus();
  resize();
  vi.advanceTimersByTime(200);
  expect(scroll).toHaveBeenCalledWith({ top: 58, behavior: "instant" });
  resize();
  document.dispatchEvent(new Event("touchmove"));
  vi.advanceTimersByTime(200);
  vp.scale = 2;
  resize();
  vi.advanceTimersByTime(200);
  vp.scale = 1;
  resize();
  field.blur();
  vi.advanceTimersByTime(200);
  field.focus();
  stop?.();
  resize();
  vi.advanceTimersByTime(200);
  expect(scroll).toHaveBeenCalledTimes(1);
});
