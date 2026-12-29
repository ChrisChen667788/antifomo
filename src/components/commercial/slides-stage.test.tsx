import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { SlidesStage } from "./slides-stage";
import { samplePage, reviewSlides, changedSlides } from "./slides-workflow";
import { chartAxis } from "./slides-scale";
import type { SlideDeck } from "./slides-types";

const deck: SlideDeck = {
  title: "Test deck",
  theme: "azure",
  warnings: [],
  slides: [
    { ...samplePage(true), notes: "Internal detail" },
    { ...samplePage(true), locked: true, title: "Second", transition: "push" },
  ],
};
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
it("keeps notes off, navigates and restores edit position without changing locked transitions", () => {
  const exit = vi.fn(),
    change = vi.fn();
  render(
    <SlidesStage
      deck={deck}
      start={0}
      lang="en"
      onExit={exit}
      onEffect={change}
    />,
  );
  const dialog = screen.getByRole("dialog", { name: "Rehearsal" });
  expect(screen.queryByText("Internal detail")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Notes" }));
  expect(screen.getByText("Internal detail")).toBeVisible();
  const effects = screen.getByLabelText("Transition");
  fireEvent.change(effects, { target: { value: "wipe" } });
  expect(change).toHaveBeenCalledWith(0, "wipe");
  fireEvent.keyDown(dialog, { key: "ArrowRight" });
  expect(effects).toBeDisabled();
  expect(effects).toHaveValue("push");
  fireEvent.keyDown(dialog, { key: "Home" });
  expect(effects).not.toBeDisabled();
  fireEvent.keyDown(dialog, { key: "End" });
  fireEvent.keyDown(dialog, { key: "Escape" });
  expect(exit).toHaveBeenCalledWith(1);
});
it("keeps axes zero-anchored and checks data even when no number appears in paragraphs", () => {
  expect(chartAxis([-5, 20], "")).toEqual([-10, 30, 10]);
  expect(chartAxis([0, 0], "")).toEqual([0, 1, 0.2]);
  expect(chartAxis([12.2, 98], "%")).toEqual([0, 100, 20]);
  expect(chartAxis([0.1, 0.3], "")).toEqual([0, 0.4, 0.1]);
  const d: SlideDeck = {
    ...deck,
    slides: [
      {
        ...samplePage(true),
        body: [],
        source: "",
        chart: {
          kind: "column",
          series: "Time",
          unit: "",
          points: [
            { label: "One", value: 2 },
            { label: "Two", value: 3 },
          ],
        },
      },
    ],
  };
  expect(reviewSlides(d, true)[0]?.issues).toContain(
    "Check figures and cite the source",
  );
  expect(changedSlides(d, JSON.parse(JSON.stringify(d)))).toEqual([]);
});
