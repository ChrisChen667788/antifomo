import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { TargetPicker } from "./v4-target-picker";

afterEach(cleanup);
it("pages 600 targets locally, preserves an explicit selection across searches and drops it after revocation", () => {
  const destinations = Array.from({ length: 600 }, (_, i) => ({
    name: "Example.pdf",
    row: {
      location: "Page " + (i + 1),
      text: "Clause " + (i + 1),
      ref: "ref-" + i,
    },
  }));
  const editor = (items: typeof destinations) => (
    <form>
      <TargetPicker t={(_, en) => en} destinations={items} />
    </form>
  );
  const ui = render(editor(destinations));
  expect(screen.getAllByRole("option")).toHaveLength(41);
  fireEvent.click(screen.getByText("Next targets"));
  expect(screen.getByText("41–80 / 600")).toBeVisible();
  const search = screen.getByLabelText("Find target line");
  fireEvent.change(search, { target: { value: "clause 600" } });
  const target = screen.getByLabelText("Target line") as HTMLSelectElement;
  fireEvent.change(target, { target: { value: "ref-599" } });
  fireEvent.change(search, { target: { value: "no match" } });
  expect(screen.getByText("No matching targets")).toBeVisible();
  expect(new FormData(target.form!).get("target")).toEqual("ref-599");
  ui.rerender(editor(destinations.slice(0, -1)));
  expect(target).toHaveValue("");
  expect(target.checkValidity()).toBe(false);
  expect(screen.queryByText("Clause 600")).toBeNull();
});
