import { useState } from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SlidesEditor, SlidePreview } from "./slides-editor";
import { changedSlides } from "./slides-workflow";
import type { Slide, SlideDeck } from "./slides-types";

const slide: Slide = {
  title: "Review the pilot",
  layout: "brief",
  notes: "Check the scope",
  body: ["Collect evidence", "Confirm the owner"],
  source: "Plan, p. 3",
  image: "",
  locked: false,
};
const deck: SlideDeck = {
  title: "Pilot",
  theme: "azure",
  warnings: [],
  slides: [slide, { ...slide, title: "Next steps", layout: "action" }],
};
const click = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
const edit = (name: string, value: string) =>
  fireEvent.change(screen.getByRole("textbox", { name }), {
    target: { value },
  });
const title = () => screen.getByRole("textbox", { name: "Slide title" });
function png() {
  const bytes = Uint8Array.from(
    atob(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
    ),
    (c) => c.charCodeAt(0),
  );
  return new File([bytes], "image.png", { type: "image/png" });
}
function Session({
  initial = deck,
  onRevise = vi.fn(),
}: {
  initial?: SlideDeck;
  onRevise?: (text: string) => void;
}) {
  const [draft, set] = useState(initial);
  const [index, select] = useState(0);
  return (
    <SlidesEditor
      lang="en"
      deck={draft}
      index={index}
      onChange={(next, i) => {
        set(next);
        if (i !== undefined) select(i);
      }}
      onRevise={onRevise}
      onSelect={select}
      disabled={false}
    />
  );
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("keeps the edited slide selected through copy, move, insertion and confirmed deletion", () => {
  render(<Session />);
  click("Duplicate");
  edit("Slide title", "Modified");
  click("Move forward");
  expect(title()).toHaveValue("Modified");
  expect(screen.getByRole("button", { name: "Move forward" })).toBeDisabled();
  click("Previous slide");
  expect(title()).toHaveValue("Next steps");
  click("Add");
  expect(title()).toHaveValue("New slide");
  click("Delete");
  click("Cancel");
  expect(title()).toHaveValue("New slide");
  click("Delete");
  click("Confirm deletion");
  expect(title()).toHaveValue("Modified");
  click("Slide 1 · Review the pilot");
  expect(title()).toHaveValue(slide.title);
  expect(deck.slides[0]).toEqual(slide);
});
it("locks page content and single-slide AI requests, but allows an unlocked working copy", () => {
  const revise = vi.fn();
  render(<Session onRevise={revise} />);
  click("Lock");
  expect(title()).toBeDisabled();
  for (const k of ["Flow", "Delete", "Revise slide"])
    expect(screen.getByRole("button", { name: k })).toBeDisabled();
  click("Duplicate");
  expect(title()).toBeEnabled();
  edit("Revision for this slide", "  Emphasise delivery  ");
  click("Revise slide");
  expect(revise).toHaveBeenCalledWith("Emphasise delivery");
  click("Previous slide");
  expect(title()).toBeDisabled();
  click("Unlock");
  expect(title()).toBeEnabled();
});
it("preserves speaker notes separately from the source and keeps changes scoped to one slide", () => {
  render(<Session />);
  click("Flow");
  click("Add point");
  edit("Point 3", "Check forecast");
  click("Remove Point 1");
  expect(screen.getByRole("textbox", { name: "Point 2" })).toHaveValue(
    "Check forecast",
  );
  click("Notes & sources");
  edit("Speaker notes", "Private reminder");
  edit("Source in footer", "Public report");
  expect(
    screen.getAllByRole("img", { name: /Check forecast.*Public report/ })
      .length,
  ).toBeGreaterThan(0);
  expect(screen.queryByRole("img", { name: /Private reminder/ })).toBeNull();
  click("Next slide");
  expect(screen.getByRole("textbox", { name: "Speaker notes" })).toHaveValue(
    slide.notes,
  );
  click("Previous slide");
  expect(screen.getByRole("textbox", { name: "Speaker notes" })).toHaveValue(
    "Private reminder",
  );
});
it("supports keyboard navigation, and guards the first and final slide boundaries", () => {
  render(<Session />);
  const group = within(screen.getByRole("group", { name: "Slide thumbnails" }));
  fireEvent.keyDown(group.getAllByRole("button")[0], { key: "End" });
  expect(title()).toHaveValue("Next steps");
  expect(group.getAllByRole("button")[1]).toHaveFocus();
  click("Delete");
  click("Confirm deletion");
  expect(screen.getByRole("button", { name: "Delete" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Previous slide" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Next slide" })).toBeDisabled();
});
it("rejects unsupported files, preserves the prior image and allows image removal", () => {
  const initial = {
    ...deck,
    slides: [{ ...slide, image: "data:image/png;base64,aaaa" }],
  };
  render(<Session initial={initial} />);
  click("Image");
  fireEvent.change(screen.getByLabelText("Replace image"), {
    target: {
      files: [new File(["<svg/>"], "unsafe.svg", { type: "image/svg+xml" })],
    },
  });
  expect(screen.getByRole("alert")).toHaveTextContent("PNG or JPEG");
  expect(screen.getByLabelText("Replace image")).toBeTruthy();
  click("Remove image");
  expect(screen.getByLabelText("Add image")).toBeTruthy();
});
it("does not apply a pending replacement to another slide after navigation", async () => {
  let accept!: () => void;
  const pending = new Promise<void>((resolve) => {
    accept = resolve;
  });
  const decode = vi.fn(() => pending);
  class Decoded {
    naturalWidth = 640;
    naturalHeight = 360;
    decode = decode;
  }
  vi.stubGlobal("Image", Decoded);
  try {
    render(<Session />);
    click("Image");
    fireEvent.change(screen.getByLabelText("Add image"), {
      target: {
        files: [png()],
      },
    });
    await waitFor(() => expect(decode).toHaveBeenCalledOnce());
    click("Next slide");
    accept();
    await waitFor(() =>
      expect(screen.getByLabelText("Add image")).toBeEnabled(),
    );
    click("Content");
    expect(title()).toHaveValue("Next steps");
    click("Previous slide");
    click("Image");
    expect(screen.getByLabelText("Add image")).toBeTruthy();
  } finally {
    vi.unstubAllGlobals();
  }
});
it("shows all six flow nodes while ignoring external image URLs", () => {
  const { container } = render(
    <SlidePreview
      slide={{
        ...slide,
        layout: "flow",
        body: ["A", "B", "C", "D", "E", "F"],
        image: "https://example.invalid/track.png",
      }}
      index={1}
      total={7}
      theme="midnight"
      lang="zh"
    />,
  );
  expect(
    screen.getByRole("img", { name: /第 2 页.*A · B · C · D · E · F/ }),
  ).toBeVisible();
  expect(screen.getByText("02 / 07")).toBeVisible();
  expect(container.querySelector("img")).toBeNull();
});

it("inherits the studio fieldset lock even though editor inputs use nested fieldsets", () => {
  render(
    <fieldset disabled>
      <Session />
    </fieldset>,
  );
  expect(title()).toBeDisabled();
  expect(
    screen.getByRole("textbox", { name: "Revision for this slide" }),
  ).toBeDisabled();
  for (const key of [
    "Duplicate",
    "Lock",
    "Next slide",
    "Flow",
    "Add point",
    "Enlarge preview",
  ]) {
    expect(screen.getByRole("button", { name: key })).toBeDisabled();
  }
});

it("rejects renamed files and oversized dimensions before applying valid pictures", async () => {
  let width = 9000;
  class Decoded {
    get naturalWidth() {
      return width;
    }
    naturalHeight = 3000;
    decode = () => Promise.resolve();
  }
  vi.stubGlobal("Image", Decoded);
  try {
    render(<Session />);
    click("Image");
    const attach = (file: File) =>
      fireEvent.change(screen.getByLabelText("Add image"), {
        target: { files: [file] },
      });
    attach(new File(["<svg/>"], "renamed.png", { type: "image/png" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Unable to read",
    );
    attach(png());
    expect(await screen.findByRole("alert")).toHaveTextContent("8,192");
    width = 6000;
    attach(png());
    expect(await screen.findByRole("alert")).toHaveTextContent("16 MP");
    width = 1200;
    attach(png());
    expect(await screen.findByLabelText("Replace image")).toBeEnabled();
    expect(screen.queryByRole("alert")).toBeNull();
  } finally {
    vi.unstubAllGlobals();
  }
});

const supportingSlide: Slide = {
  ...slide,
  layout: "journey",
  title: "Prove the answer",
  body: [
    "Check the evidence",
    "Scope｜Use the original order",
    "Review｜Verify the rule",
    "Escalate missing cases",
  ],
};

it("compares five live directions locally, keeps the original on cancel and applies only the selected layout", () => {
  const onChange = vi.fn();
  const onRevise = vi.fn();
  render(
    <SlidesEditor
      lang="en"
      deck={deck}
      index={0}
      disabled={false}
      onSelect={vi.fn()}
      onChange={onChange}
      onRevise={onRevise}
    />,
  );
  click("Compare layouts");
  const picker = within(
    screen.getByRole("dialog", { name: "Compare layouts" }),
  );
  const options = picker.getAllByRole("radio");
  expect(options).toHaveLength(5);
  for (const candidate of options) {
    expect(candidate.querySelector("[data-layout]")).toBeTruthy();
  }
  expect(options[0]).toHaveFocus();
  fireEvent.keyDown(options[0], { key: "End" });
  expect(options[4]).toHaveFocus();
  expect(options[4]).toHaveAttribute("aria-checked", "true");
  fireEvent.keyDown(options[4], { key: "ArrowRight" });
  expect(options[0]).toHaveFocus();
  click("View original");
  expect(picker.getByRole("button", { name: "Apply to slide" })).toBeDisabled();
  expect(
    picker.getByRole("img", { name: /Review the pilot.*Collect evidence/ }),
  ).toHaveAttribute("data-layout", "brief");
  click("Keep original");
  expect(screen.queryByRole("dialog", { name: "Compare layouts" })).toBeNull();
  expect(onChange).not.toHaveBeenCalled();
  click("Compare layouts");
  fireEvent.click(screen.getByRole("radio", { name: "Layers" }));
  click("Apply to slide");
  expect(onRevise).not.toHaveBeenCalled();
  expect(onChange).toHaveBeenCalledTimes(1);
  expect(onChange.mock.calls[0][0]).toEqual({
    ...deck,
    slides: [{ ...slide, layout: "layers" }, deck.slides[1]],
  });
});

it("edits heading and detail independently, inserts before the conclusion and preserves the text in standard layouts", () => {
  render(<Session initial={{ ...deck, slides: [supportingSlide] }} />);
  expect(screen.getByRole("textbox", { name: "Lead" })).toHaveValue(
    "Check the evidence",
  );
  expect(screen.getByRole("textbox", { name: "Step 2 heading" })).toHaveValue(
    "Review",
  );
  edit("Step 2 heading", "Match");
  edit("Step 2 details", "Compare the source｜Keep this suffix");
  click("Add point");
  edit("Step 3", "Ask the manager");
  expect(screen.getByRole("textbox", { name: "Decision" })).toHaveValue(
    "Escalate missing cases",
  );
  click("Brief");
  expect(screen.getByRole("textbox", { name: "Point 3" })).toHaveValue(
    "Match｜Compare the source｜Keep this suffix",
  );
  expect(screen.getByRole("textbox", { name: "Point 4" })).toHaveValue(
    "Ask the manager",
  );
  expect(screen.getByRole("textbox", { name: "Point 5" })).toHaveValue(
    "Escalate missing cases",
  );
});

it("keeps unsplit details and empty rows editable, with no accidental title when the prefix is too long", () => {
  const long = "A much longer title than requested｜Keep every word";
  render(
    <Session
      initial={{
        ...deck,
        slides: [
          {
            ...supportingSlide,
            layout: "layers",
            body: [long, "", "Second item", "Last item"],
          },
        ],
      }}
    />,
  );
  expect(screen.queryByRole("textbox", { name: "Lead" })).toBeNull();
  expect(screen.getByRole("textbox", { name: "Layer 1" })).toHaveValue(long);
  click("Compare layouts");
  expect(screen.getByRole("radio", { name: "Layers" })).toHaveAttribute(
    "aria-checked",
    "true",
  );
  expect(screen.getByRole("button", { name: "Apply to slide" })).toBeDisabled();
  click("Keep original");
});

it("preserves the image composition and the chosen layout through image removal and page locking", () => {
  render(
    <Session
      initial={{
        ...deck,
        slides: [{ ...supportingSlide, image: "data:image/png;base64,aaaa" }],
      }}
    />,
  );
  const button = () => screen.getByRole("button", { name: "Compare layouts" });
  expect(button()).toBeDisabled();
  expect(screen.getByRole("textbox", { name: "Point 2" })).toHaveValue(
    "Scope｜Use the original order",
  );
  click("Image");
  click("Remove image");
  expect(button()).toBeEnabled();
  click("Content");
  expect(screen.getByRole("textbox", { name: "Step 1 heading" })).toHaveValue(
    "Scope",
  );
  click("Lock");
  expect(button()).toBeDisabled();
  expect(
    screen.getByRole("textbox", { name: "Step 1 details" }),
  ).toBeDisabled();
});

it("closes stale comparisons when the target is replaced", () => {
  const change = vi.fn();
  const props = {
    lang: "zh" as const,
    deck,
    index: 0,
    disabled: false,
    onSelect: vi.fn(),
    onChange: change,
    onRevise: vi.fn(),
  };
  const { rerender } = render(<SlidesEditor {...props} />);
  click("比较版式");
  fireEvent.click(screen.getByRole("radio", { name: "分层架构" }));
  rerender(
    <SlidesEditor
      {...props}
      deck={{ ...deck, slides: [{ ...slide, locked: true }] }}
    />,
  );
  expect(screen.queryByRole("dialog", { name: "比较版式" })).toBeNull();
  expect(change).not.toHaveBeenCalled();
});

it("adds and refills an optional heading without losing its paired text", async () => {
  render(
    <Session
      initial={{
        ...deck,
        slides: [
          { ...supportingSlide, layout: "evidence", body: ["One condition"] },
        ],
      }}
    />,
  );
  click("Add heading to Evidence 1");
  const caption = screen.getByRole("textbox", { name: "Evidence 1 heading" });
  await waitFor(() => expect(caption).toHaveFocus());
  edit("Evidence 1 heading", "Scope");
  edit("Evidence 1 details", "");
  expect(caption).toHaveValue("Scope");
  edit("Evidence 1 details", "New condition");
  edit("Evidence 1 heading", "");
  edit("Evidence 1 heading", "Access");
  click("Brief");
  expect(screen.getByRole("textbox", { name: "Point 1" })).toHaveValue(
    "Access｜New condition",
  );
});

it("imports a two-column series locally, previews the page and restores its original layout on removal", () => {
  const revise = vi.fn();
  render(
    <Session
      initial={{ ...deck, slides: [supportingSlide] }}
      onRevise={revise}
    />,
  );
  click("Add chart");
  edit("Series name", "Review time");
  edit("Unit", "min");
  click("Paste table");
  edit("Two-column data", "Stage A，2.375\r\nStage B\t-4\nStage C,5.25\n");
  click("Import rows");
  expect(screen.getByRole("textbox", { name: "Value 2" })).toHaveValue("-4");
  click("Line");
  const dialog = screen.getByRole("dialog", { name: "Add chart" });
  expect(dialog.querySelectorAll('svg[data-chart="line"] circle')).toHaveLength(
    3,
  );
  expect(
    within(dialog).getByRole("img", {
      name: /Review time.*Stage A 2.375.*Stage B -4/,
    }),
  ).toBeVisible();
  click("Apply chart");
  expect(screen.queryByRole("button", { name: "Compare layouts" })).toBeNull();
  expect(screen.getByRole("textbox", { name: "Point 2" })).toHaveValue(
    "Scope｜Use the original order",
  );
  click("Image");
  expect(screen.queryByLabelText("Add image")).toBeNull();
  click("Edit chart");
  edit("Value 2", "-8");
  click("Cancel");
  click("Edit chart");
  expect(screen.getByRole("textbox", { name: "Value 2" })).toHaveValue("-4");
  click("Remove row 3");
  expect(screen.getByRole("button", { name: "Remove row 2" })).toBeDisabled();
  click("Column");
  edit("Value 2", "0");
  click("Apply chart");
  expect(screen.getByRole("button", { name: "Edit chart" })).toBeEnabled();
  click("Lock");
  expect(screen.getByRole("button", { name: "Edit chart" })).toBeDisabled();
  click("Unlock");
  click("Edit chart");
  click("Remove chart");
  expect(screen.getByLabelText("Add image")).toBeEnabled();
  click("Content");
  expect(screen.getByRole("textbox", { name: "Step 1 heading" })).toHaveValue(
    "Scope",
  );
  expect(revise).not.toHaveBeenCalled();
});

it("never invents data or accepts missing, unsafe or ambiguous chart inputs", () => {
  const { container } = render(<Session />);
  click("Add chart");
  click("Apply chart");
  expect(screen.getByRole("alert")).toHaveTextContent("series name");
  edit("Series name", "Total");
  edit("Category 1", "A");
  edit("Category 2", "A");
  edit("Value 1", "0");
  expect(screen.getByRole("alert")).toHaveTextContent("Duplicate");
  edit("Category 2", "=B");
  expect(screen.getByRole("alert")).toHaveTextContent("label");
  edit("Category 2", "B");
  for (const value of [
    "",
    " ",
    "0.00001",
    "Infinity",
    "1e2",
    "1000000001",
    "1,000",
    "=8",
  ]) {
    edit("Value 2", value);
    expect(screen.getByRole("alert")).toHaveTextContent("number");
    expect(container.querySelector("svg[data-chart]")).toBeNull();
  }
  edit("Value 2", "0");
  expect(container.querySelector("svg[data-chart]")).toBeTruthy();
  expect(container.querySelector("svg[data-chart]")?.innerHTML).not.toMatch(
    /NaN|Infinity/,
  );
  click("Paste table");
  edit("Two-column data", "A,1,2\nB,3");
  expect(screen.getByRole("button", { name: "Import rows" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Apply chart" })).toBeDisabled();
  click("Keep rows");
  expect(screen.getByRole("textbox", { name: "Value 1" })).toHaveValue("0");
  for (let i = 0; i < 4; i++) click("Add row");
  expect(screen.getByRole("button", { name: "Add row" })).toBeDisabled();
  click("Cancel");
  expect(container.querySelector("svg[data-chart]")).toBeNull();
});

it("disables chart editing for image pages and invalidates a stale chart dialog on page replacement", () => {
  const change = vi.fn();
  const cfg = {
    lang: "zh" as const,
    deck,
    index: 0,
    disabled: false,
    onSelect: vi.fn(),
    onChange: change,
    onRevise: vi.fn(),
  };
  const { rerender } = render(<SlidesEditor {...cfg} />);
  click("添加图表");
  expect(screen.getByRole("dialog", { name: "添加图表" })).toBeVisible();
  rerender(
    <SlidesEditor
      {...cfg}
      deck={{
        ...deck,
        slides: [{ ...slide, image: "data:image/png;base64,aaaa" }],
      }}
    />,
  );
  expect(screen.queryByRole("dialog", { name: "添加图表" })).toBeNull();
  expect(screen.getByRole("button", { name: "添加图表" })).toBeDisabled();
  expect(change).not.toHaveBeenCalled();
});

it("compares chart-only changes and removal of optional fields", () => {
  const withPlot = (value: number): SlideDeck => ({
    ...deck,
    slides: [
      {
        ...slide,
        transition: "fade",
        chart: {
          kind: "line",
          unit: "%",
          series: "Verified",
          points: [
            { label: "A", value: 30 },
            { label: "B", value },
          ],
        },
      },
      deck.slides[1],
    ],
  });
  expect(changedSlides(deck, withPlot(70))).toEqual([0]);
  expect(changedSlides(withPlot(70), withPlot(70))).toEqual([]);
  expect(changedSlides(withPlot(70), withPlot(80))).toEqual([0]);
  expect(changedSlides(withPlot(70), deck)).toEqual([0]);
  const onlyEffect: SlideDeck = {
    ...deck,
    slides: [slide, { ...deck.slides[1], transition: "push" }],
  };
  expect(changedSlides(onlyEffect, deck)).toEqual([1]);
});
