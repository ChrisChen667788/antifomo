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
