import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { it, expect, vi, afterEach } from "vitest";
import {
  audienceOptions,
  applyReflow,
  proofInput,
  rankRendered,
} from "./slides-audience";
import { SlidesInspection } from "./slides-inspection";
import type {
  SlideDeck,
  RenderReview,
  Slide,
  SlideBrand,
} from "./slides-types";
const slide: Slide = {
  layout: "brief",
  title: "Store policies",
  body: ["服务台｜核对答复", "检索服务｜查询制度", "制度库｜保留版本"],
  source: "demo",
  image: "",
  notes: "Do not share",
  locked: false,
};
const deck: SlideDeck = {
  title: "Presentation",
  theme: "azure",
  warnings: [],
  slides: [slide, { ...slide, locked: true }],
};
const brand: SlideBrand = {
  paper: "FFFFFF",
  ink: "102034",
  accent: "008857",
  heading: "Heading",
  body: "Body",
  headingLatin: "Avenir",
  bodyLatin: "Arial",
  logo: { image: "data:image/png;base64,AAAA", x: 800, y: 3, w: 100, h: 22 },
};
afterEach(cleanup);
function review(doc: SlideDeck): RenderReview {
  return {
    available: true,
    message: "",
    changed: [],
    pages: doc.slides.map(({ layout }, index) => {
      const metrics = {
        blocked: false,
        effectiveLayout: layout,
        issues: [],
        score: 92,
        density: 15,
        hierarchy: 1.3,
        balance: 65,
        collisions: 0,
      };
      return {
        index,
        layout,
        proposed: layout,
        before: metrics,
        after: { ...metrics },
        action: "Check",
        preview: "data:image/jpeg;base64,AA==",
        revised: "",
      };
    }),
  };
}
it("limits options to suitable plain pages and weights roles separately", () => {
  for (const page of [
    { ...slide, image: "x" },
    { ...slide, locked: true },
    { ...slide, body: [" "] },
    { ...slide, layout: "cover" as const },
  ])
    expect(audienceOptions(page, "zh", "auto")).toEqual([]);
  const candidates = audienceOptions(slide, "zh", "engineering");
  expect(candidates[0].id).toBe("layers");
  expect(audienceOptions(slide, "zh", "bid")[0].id).toBe("evidence");
  expect(audienceOptions(slide, "zh", "delivery")[0].id).toBe("journey");
  expect(candidates).toHaveLength(3);
  const input = proofInput({ ...deck, brand }, 0, candidates);
  expect(
    input.slides.every((p) => !p.notes && p.locked && p.body === slide.body),
  ).toBe(true);
  expect(input.brand).toEqual(brand);
  expect(slide.notes).toBe("Do not share");
});
it("demotes rendering hazards even for a strongly requested layout", () => {
  const options = audienceOptions(slide, "zh", "engineering", "技术架构");
  const result = review(proofInput(deck, 0, options));
  result.pages[0].before.blocked = true;
  expect(rankRendered(options, result)[0].id).not.toBe("layers");
  result.pages[0].before.blocked = false;
  result.pages[0].before.effectiveLayout = "brief";
  expect(rankRendered(options, result)[0].id).not.toBe("layers");
  result.pages.reverse();
  expect(() => rankRendered(options, result)).toThrow();
});
it("keeps all copy, notes, visual pages and locked slides intact", () => {
  const current = {
    ...deck,
    brand,
    slides: [...deck.slides, { ...slide, image: "x" }],
  };
  const result = applyReflow(
    current,
    new Map([
      [0, "layers"],
      [1, "brief"],
      [2, "journey"],
    ]),
  );
  expect(result.slides).toEqual([
    { ...slide, layout: "layers" },
    ...current.slides.slice(1),
  ]);
  expect(result.brand).toBe(brand);
  expect(current.slides[0].layout).toBe("brief");
});
function show(data: SlideDeck, result: unknown) {
  const commit = vi.fn(),
    send = vi.fn().mockResolvedValue(result),
    alert = vi.fn(),
    selectSlide = vi.fn();
  const props = {
    deck: data,
    lang: "zh" as const,
    index: 0,
    validate: () => true,
    send,
    commit,
    alert,
    selectSlide,
    run: (_: string, fn: (signal: AbortSignal) => Promise<void>) =>
      fn(new AbortController().signal),
  };
  const ui = render(<SlidesInspection {...props} />);
  return { commit, send, alert, ui, props, selectSlide };
}
it("allows inspection without branding permission and accepts only reviewed changes", async () => {
  const r = review(deck);
  Object.assign(r.pages[0], {
    revised: r.pages[0].preview,
    proposed: "layers",
  });
  r.changed = [0];
  const { commit, send } = show(deck, r);
  expect(screen.getByText("套用品牌模板")).toBeDisabled();
  fireEvent.click(screen.getByText("逐页复审"));
  const modal = within(await screen.findByRole("dialog"));
  expect(send.mock.calls[0][1].deck.slides[0].notes).toBe("");
  expect(commit).not.toHaveBeenCalled();
  fireEvent.click(modal.getByText("自动改稿"));
  fireEvent.click(modal.getByText("采用本页改稿"));
  expect(commit.mock.calls[0][0].slides).toEqual([
    { ...slide, layout: "layers" },
    deck.slides[1],
  ]);
});
it("offers preview and logo opt-out before brand application", async () => {
  const data = { ...deck, slides: [slide] };
  const { commit } = show(data, { brand, warnings: ["Simulated"] });
  fireEvent.change(screen.getByLabelText("品牌模板文件"), {
    target: { files: [new File(["PPTX"], "sample.pptx")] },
  });
  const modal = within(await screen.findByRole("dialog"));
  expect(commit).not.toHaveBeenCalled();
  fireEvent.click(modal.getByRole("checkbox"));
  fireEvent.click(modal.getByText("应用到全稿"));
  expect(commit.mock.calls[0][0].brand).toEqual({ ...brand, logo: null });
});
it("does not accept selections from stale decks or show unavailable results", async () => {
  const { alert, ui, props, commit } = show(deck, {
    available: false,
    message: "Missing renderer",
  });
  fireEvent.click(screen.getByText("逐页复审"));
  await vi.waitFor(() =>
    expect(alert).toHaveBeenCalledWith("Missing renderer"),
  );
  expect(screen.queryByRole("dialog")).toBeNull();
  props.send.mockResolvedValueOnce(review(deck));
  fireEvent.click(screen.getByText("逐页复审"));
  await screen.findByRole("dialog");
  ui.rerender(<SlidesInspection {...props} deck={{ ...deck, title: "New" }} />);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(commit).not.toHaveBeenCalled();
});
