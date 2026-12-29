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
import { directSlide } from "./slides-director";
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

it("compares masters and can opt out of graphics separately from the logo", async () => {
  const dark: SlideBrand = {
    ...brand,
    paper: "112540",
    ink: "F4F8FF",
    accent: "84D5F1",
    graphics: [
      {
        layer: "master",
        shape: "rect",
        color: "337FC9",
        x: 0,
        y: 0,
        w: 20,
        h: 540,
      },
      {
        layer: "layout",
        shape: "ellipse",
        color: "FFFFA0",
        x: 20,
        y: 2,
        w: 20,
        h: 20,
      },
    ],
  };
  const { commit } = show(
    { ...deck, slides: [slide] },
    {
      firstPage: 1,
      brand,
      warnings: [],
      alternatives: [{ firstPage: 3, brand: dark, warnings: ["Preview only"] }],
    },
  );
  fireEvent.change(screen.getByLabelText("品牌模板文件"), {
    target: { files: [new File(["PPTX"], "example.pptx")] },
  });
  const modal = await screen.findByRole("dialog", { name: "确认品牌样式" });
  const view = within(modal);
  fireEvent.click(view.getByRole("button", { name: /母版 2/ }));
  expect(view.getByText("深色母版")).toBeInTheDocument();
  expect(view.getByText("Preview only")).toBeInTheDocument();
  expect(modal.querySelectorAll("[data-layer]")).toHaveLength(2);
  const paper = modal.querySelector<HTMLElement>('[data-graphics="true"]');
  expect(paper?.style.getPropertyValue("--b-dark")).toBe("#112540");
  expect(paper?.style.getPropertyValue("--b-light")).toBe("#F4F8FF");
  fireEvent.click(view.getByRole("checkbox", { name: /继承母版/ }));
  expect(modal.querySelector("[data-layer]")).toBeNull();
  expect(commit).not.toHaveBeenCalled();
  fireEvent.click(view.getByText("应用到全稿"));
  expect(commit.mock.calls[0][0].brand).toEqual({ ...dark, graphics: [] });
});

it("holds local choices until one commit, even across locked or illustrated pages", () => {
  const first: Slide = { ...slide, title: "第一章 任务", transition: "fade" };
  const end = { ...slide, title: "三栏并列" };
  const data = {
    ...deck,
    brand,
    slides: [first, deck.slides[1], { ...slide, image: "attached" }, end],
  };
  const { commit, send } = show(data, null);
  fireEvent.click(screen.getByText("整稿自动选版"));
  const dialog = screen.getByRole("dialog");
  const sheet = within(dialog);
  const candidate = (name: string) => sheet.getByRole("button", { name });
  expect(candidate("浅色章节")).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(candidate("深色章节"));
  expect(
    dialog.querySelector('[data-scene="sectionDark-3-0"]'),
  ).toBeInTheDocument();
  fireEvent.click(candidate("下一候选页"));
  expect(candidate("并列三栏")).toHaveAttribute("aria-pressed", "true");
  expect(candidate("下一候选页")).toBeDisabled();
  fireEvent.click(candidate("上一候选页"));
  expect(candidate("深色章节")).toHaveAttribute("aria-pressed", "true");
  expect(commit).not.toHaveBeenCalled();
  fireEvent.click(candidate("采用整稿选版"));
  expect(send).not.toHaveBeenCalled();
  expect(commit).toHaveBeenCalledTimes(1);
  expect(commit).toHaveBeenCalledWith(
    {
      ...data,
      slides: [
        { ...first, layout: "evidence", treatment: "sectionDark" },
        data.slides[1],
        data.slides[2],
        { ...end, layout: "evidence", treatment: "columns" },
      ],
    },
    0,
  );
  expect(data.slides[0].layout).toBe("brief");
});

it("applies only the chosen slide and discards stale local previews", () => {
  const data = { ...deck, slides: [slide, { ...slide, title: "Section 2" }] };
  const { commit, ui, props } = show(data, null);
  fireEvent.click(screen.getByText("本页返工"));
  fireEvent.click(screen.getByRole("button", { name: "并列三栏" }));
  const updated = { ...data, theme: "midnight" as const };
  ui.rerender(<SlidesInspection {...props} deck={updated} lang="en" />);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(commit).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Auto-layout deck"));
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(screen.getByRole("button", { name: "Dark section" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Apply this slide only" }),
  );
  expect(commit).toHaveBeenCalledWith(
    {
      ...updated,
      slides: [
        slide,
        { ...updated.slides[1], layout: "evidence", treatment: "sectionDark" },
      ],
    },
    1,
  );
});

it("uses the actual master and only offers diagrams supported by the copy", () => {
  const plain = {
    ...slide,
    title: "第一章 上线核验",
    body: ["权限｜核对适用人群", "规则｜检查出处", "验收｜提交核查意见"],
  };
  const doc: SlideDeck = { ...deck, theme: "midnight", brand, slides: [plain] };
  for (const audience of ["delivery", "engineering"] as const) {
    const result = directSlide(doc, 0, "zh", audience)!;
    expect(result.suggested.id).toBe("sectionLight");
    expect(result.suggested.reason).toContain("浅色母版");
    expect(result.choices[1]).toBe(result.suggested);
    expect(result.choices.map((c) => c.id)).not.toContain("journey");
    expect(result.choices.map((c) => c.id)).not.toContain("layers");
  }
  const choose = (patch: Partial<Slide>) =>
    directSlide({ ...doc, slides: [{ ...plain, ...patch }] }, 0, "zh", "auto");
  expect(choose({ title: "核查清单" })!.suggested.slide.layout).toBe("action");
  expect(choose({ title: "交付流程" })!.suggested.id).toBe("journey");
  expect(
    choose({ layout: "evidence", treatment: "sectionDark" })!.suggested.id,
  ).toBe("keep");
  expect(
    choose({ body: ["一", "二"] })!.choices.some((c) =>
      c.id.startsWith("section"),
    ),
  ).toBe(false);
  expect(
    choose({ body: ["一\n".repeat(50), "二", "三"] })!.choices.some(
      (c) => c.id === "columns",
    ),
  ).toBe(false);
  expect(choose({ locked: true })).toBeUndefined();
  expect(choose({ image: "attached" })).toBeUndefined();
  expect(choose({ layout: "cover" })).toBeUndefined();
  expect(
    choose({
      chart: {
        kind: "line",
        series: "t",
        unit: "m",
        points: [
          { value: 0, label: "A" },
          { value: 1, label: "B" },
        ],
      },
    }),
  ).toBeUndefined();
});

it("reviews only the current icon and title and clears advice on replacement or navigation", async () => {
  const current = {
    ...slide,
    image: "data:image/png;base64,AAAA",
    title: "客服回访",
  };
  const data = { ...deck, slides: [current, { ...current, locked: true }] };
  const { ui, props, commit, send } = show(data, {
    status: "conflict",
    observed: "chip",
    intent: "headset",
    issues: [
      "text_icon_mismatch",
      "flat_shading",
      "palette_shift",
      "low_resolution",
    ],
  });
  expect(screen.queryByText("核对图标")).toBeNull();
  const renderAt = (index: number, page = current) =>
    ui.rerender(
      <SlidesInspection
        {...props}
        index={index}
        iconReview
        deck={{ ...data, slides: [page, data.slides[1]] }}
      />,
    );
  for (const edit of [
    { title: "身份认证" },
    { image: "data:image/jpeg;base64,BBBB" },
  ]) {
    renderAt(0);
    fireEvent.click(screen.getByText("核对图标"));
    expect(await screen.findByText("图标与标题可能不符")).toBeVisible();
    expect(screen.getByText(/请在「配图」中更换图标/)).toBeVisible();
    expect(screen.getAllByRole("listitem")).toHaveLength(4);
    expect(send).toHaveBeenLastCalledWith(
      "icon-review",
      { title: current.title, image: current.image },
      expect.any(AbortSignal),
    );
    renderAt(0, { ...current, ...edit });
    expect(screen.queryByRole("status")).toBeNull();
  }
  renderAt(0);
  fireEvent.click(screen.getByText("核对图标"));
  await screen.findByRole("status");
  renderAt(1);
  expect(screen.queryByRole("status")).toBeNull();
  renderAt(0);
  expect(screen.queryByRole("status")).toBeNull();
  expect(commit).not.toHaveBeenCalled();
});

it("offers a session-only projection preset and preserves manual choices across toggles", () => {
  const first: Slide = {
    ...slide,
    title: "第一章 试点",
    body: ["范围｜仅两家门店", "对象｜受邀员工", "周期｜两周"],
  };
  const second = { ...first, title: "检查清单" };
  const data: SlideDeck = {
    ...deck,
    theme: "midnight",
    slides: [first, second],
  };
  const { commit, send } = show(data, null);
  fireEvent.click(screen.getByText("整稿自动选版"));
  const sheet = within(screen.getByRole("dialog"));
  const toggle = sheet.getByRole("checkbox", { name: "投影阅读" });
  const option = (name: string) => sheet.getByRole("button", { name });
  expect(toggle).not.toBeChecked();
  expect(option("深色章节")).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(toggle);
  expect(option("浅色章节")).toHaveAttribute("aria-pressed", "true");
  expect(sheet.getByText(/正文和母版配色保持不变/)).toBeVisible();
  fireEvent.click(option("深色章节"));
  fireEvent.click(option("下一候选页"));
  expect(option("并列三栏")).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(toggle);
  expect(option("横向逐条")).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(option("左图右文"));
  fireEvent.click(toggle);
  expect(option("左图右文")).toHaveAttribute("aria-pressed", "true");
  expect(sheet.getByText(/保留手选构图/)).toBeVisible();
  fireEvent.click(option("上一候选页"));
  expect(option("深色章节")).toHaveAttribute("aria-pressed", "true");
  expect(send).not.toHaveBeenCalled();
  expect(commit).not.toHaveBeenCalled();
  fireEvent.click(option("采用整稿选版"));
  expect(commit).toHaveBeenCalledWith(
    {
      ...data,
      slides: [
        { ...first, layout: "evidence", treatment: "sectionDark" },
        { ...second, layout: "evidence", treatment: "focus" },
      ],
    },
    0,
  );
  fireEvent.click(screen.getByText("本页返工"));
  expect(screen.getByRole("checkbox", { name: "投影阅读" })).toBeChecked();
});

it("only promotes short static labelled checks and leaves logical relationships intact", () => {
  const body = [
    "账号｜核对使用者与所属门店",
    "范围｜不得跨店读取订单",
    "时限｜当天收回临时授权",
  ];
  const original: Slide = { ...slide, title: "核查清单", body };
  const project = (update: Partial<Slide>, projection = true) =>
    directSlide(
      { ...deck, slides: [{ ...original, ...update }] },
      0,
      "en",
      "auto",
      "",
      undefined,
      projection,
    )!.suggested;
  expect(project({}, false).id).toBe("rows");
  expect(project({}).id).toBe("columns");
  expect(
    project({
      title: "Inspection checklist",
      body: ["Site: New York", "Scope: Internal", "Deadline: Friday"],
    }).id,
  ).toBe("columns");
  expect(
    project({ body: ["名称｜" + "甲".repeat(17), ...body.slice(1)] }).id,
  ).toBe("columns");
  expect(
    project({ body: ["名称｜" + "甲".repeat(18), ...body.slice(1)] }).id,
  ).toBe("rows");
  expect(project({ body: ["范围｜内容", ...body.slice(1)] }).id).toBe("rows");
  expect(project({ body: ["无标签", ...body.slice(1)] }).id).toBe("rows");
  const nouns = [
    "施工条件｜登记施工环境",
    "时间｜确认最后一班车",
    "备注｜列出异常原因",
  ];
  expect(project({ body: nouns }).id).toBe("columns");
  expect(project({ title: "第一章 场地", body: nouns }).id).toBe(
    "sectionLight",
  );
  expect(
    project({
      body: [
        "支持｜与现场人员逐一核实试运行环境的使用条件和可用时段",
        ...nouns.slice(1),
      ],
    }).id,
  ).toBe("rows");
  for (const update of [
    { layout: "journey" as const },
    { layout: "layers" as const },
    { layout: "evidence" as const, treatment: "focus" as const },
    { title: "检查流程" },
    { title: "架构核验" },
    { title: "满足条件后才能申请" },
    ...[
      "条件｜如果不足请补交",
      "复核｜未通过时退回登记",
      "门槛｜达到指标后方可送审",
      "决策｜上线取决于复核结果",
      "原因｜设备故障",
      "步骤｜先申请再核验",
      "State: If denied, stop",
    ].map((item) => ({ body: [item, ...body.slice(1)] })),
  ])
    expect(project(update).id).toBe("keep");
});
