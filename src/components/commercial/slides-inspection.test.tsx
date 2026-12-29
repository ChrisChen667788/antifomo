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
import {
  localStyleWeights,
  localStyleBrand,
  parseLocalStyle,
  readLocalStyle,
  type LocalStyle,
} from "./slides-learning";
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

const profile: LocalStyle = {
  format: "af-style-1",
  decks: 12,
  pages: 120,
  assets: 30,
  accent: "175CAB",
  points: [
    [-8, 8, -6, -4, -3],
    [1, 2, 3, 4, 5],
    [2, 1, 0, -1, -2],
  ],
};
const styleText = JSON.stringify(profile);
const requestStyle = (text = styleText) =>
  fireEvent.change(screen.getByLabelText("本地风格文件"), {
    target: { files: [new File([text], "preferences.json")] },
  });
it("accepts bounded aggregate style values and rejects private fields or malformed data", async () => {
  expect(parseLocalStyle(styleText)).toEqual(profile);
  for (const bad of [
    { format: "af-style-2" },
    { pages: "100" },
    { pages: 11 },
    { decks: 2 },
    { decks: 3.1 },
    { assets: -1 },
    { assets: 10_000_001 },
    { accent: "175cab" },
    { accent: "777777" },
    { accent: "102030\n" },
    { accent: "white" },
    { filename: "original.pptx" },
    { points: [profile.points[1]] },
    { points: [[0, 0, 0, 0, 9], ...profile.points.slice(1)] },
    { points: [["1", 1, 1, 1, 1], ...profile.points.slice(1)] },
  ])
    expect(
      parseLocalStyle(JSON.stringify({ ...profile, ...bad })),
    ).toBeUndefined();
  expect(
    parseLocalStyle(styleText.replace('{"format"', '{"pages":33,"format"')),
  ).toBeUndefined();
  expect(
    parseLocalStyle(JSON.stringify({ ...profile, accent: "767676" }))?.accent,
  ).toBe("767676");
  expect(
    await readLocalStyle(new File([styleText], "profile.pptx")),
  ).toBeUndefined();
  expect(
    await readLocalStyle(new File([styleText.padEnd(16385)], "x.JSON")),
  ).toBeUndefined();
  expect(
    await readLocalStyle(new File([styleText.padEnd(16384)], "x.JSON")),
  ).toEqual(profile);
});
it("chooses the learned row by trimmed Unicode length without line separators", () => {
  const rows = ["  " + "💡".repeat(50), "信".repeat(50) + "  "];
  expect(localStyleWeights(profile, rows)("brief")).toEqual(-8);
  expect(localStyleWeights(profile, [...rows, "甲"])("brief")).toEqual(1);
  expect(localStyleWeights(profile, [...rows, ...rows])("layers")).toEqual(5);
  expect(
    localStyleWeights(profile, [...rows, ...rows, "乙"])("layers"),
  ).toEqual(-2);
});
it("only reweights eligible candidates and prioritizes render safety over preferences", () => {
  const item = { ...slide, body: ["Alpha", "Beta"] };
  const base = audienceOptions(item, "en", "auto");
  const options = audienceOptions(item, "en", "auto", "", profile);
  expect(base[0].id).toBe("brief");
  expect(options[0].id).toBe("compare");
  expect(
    audienceOptions({ ...item, locked: true }, "en", "auto", "", profile),
  ).toEqual([]);
  expect(
    audienceOptions(
      { ...item, body: ["Alpha"] },
      "en",
      "auto",
      "",
      profile,
    ).some((o) => o.id === "compare"),
  ).toBe(false);
  const data = proofInput({ ...deck, slides: [item] }, 0, options);
  expect(JSON.stringify(data)).not.toContain("af-style-1");
  const r = review(data);
  r.pages[0].before.blocked = true;
  expect(rankRendered(options, r)[0].id).not.toBe("compare");
});
it("previews locally, requires confirmation, and clears ranking without mutating the original", async () => {
  const data = { ...deck, slides: [slide] };
  const { commit, send, alert } = show(data, null);
  requestStyle();
  expect(
    await screen.findByText(/12 份文稿 · 120 页 · 30 份素材/),
  ).toBeVisible();
  expect(commit).not.toHaveBeenCalled();
  requestStyle("{}");
  await vi.waitFor(() => expect(alert).toHaveBeenCalled());
  expect(screen.getByText("#175CAB")).toBeVisible();
  fireEvent.click(screen.getByText("预览配色"));
  const dialog = within(screen.getByRole("dialog", { name: "确认本地风格" }));
  expect(dialog.getByText("#175CAB")).toBeVisible();
  expect(commit).not.toHaveBeenCalled();
  fireEvent.click(dialog.getByText("取消"));
  expect(commit).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("预览配色"));
  fireEvent.click(screen.getByText("应用到全稿"));
  expect(commit).toHaveBeenCalledWith(
    { ...data, brand: localStyleBrand(profile) },
    0,
  );
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("清除本地风格"));
  expect(screen.queryByText("预览配色")).toBeNull();
  expect(commit).toHaveBeenCalledTimes(1);
  expect(data.brand).toBeUndefined();
});
it("protects existing branding and locked pages even after loading style data", async () => {
  const { commit, send, ui, props } = show(deck, undefined);
  requestStyle();
  expect(await screen.findByText("预览配色")).toBeDisabled();
  ui.rerender(
    <SlidesInspection
      {...props}
      lang="en"
      deck={{ ...deck, brand, slides: [slide] }}
    />,
  );
  const preview = screen.getByText("Preview colors");
  expect(preview).toBeDisabled();
  fireEvent.click(preview);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(commit).not.toHaveBeenCalled();
  expect(send).not.toHaveBeenCalled();
  ui.unmount();
  show(deck, null);
  expect(screen.queryByText("清除本地风格")).toBeNull();
});
it("uses ranking locally and omits the learning profile from render requests", async () => {
  const item = { ...slide, body: ["Alpha", "Beta"] };
  const current = { ...deck, slides: [item] };
  const { send } = show(current, { available: false, message: "No renderer" });
  requestStyle();
  await screen.findByText("预览配色");
  fireEvent.click(screen.getByText("实测选版"));
  expect(send.mock.calls[0][0]).toBe("proof");
  expect(send.mock.calls[0][1].deck.slides[0].layout).toBe("compare");
  expect(JSON.stringify(send.mock.calls)).not.toContain(profile.accent);
  fireEvent.click(screen.getByText("清除本地风格"));
  fireEvent.click(screen.getByText("实测选版"));
  expect(send.mock.calls[1][1].deck.slides[0].layout).toBe("brief");
});
