import { localStyleWeights, type LocalStyle } from "./slides-learning";
import { rankDesigns, type DesignLayout } from "./slides-design";
import type {
  RenderReview,
  Slide,
  SlideDeck,
  SlideLayout,
} from "./slides-types";

export const audiences = {
  auto: ["按内容", "Automatic"],
  leadership: ["管理决策", "Executive"],
  engineering: ["技术评审", "Technical"],
  bid: ["投标核验", "Bid review"],
  delivery: ["交付执行", "Delivery"],
} as const;
export type Audience = keyof typeof audiences;
const priority: Record<Audience, Partial<Record<DesignLayout, number>>> = {
  auto: {},
  leadership: { brief: 15, compare: 10, evidence: 4 },
  engineering: { layers: 16, journey: 4 },
  bid: { evidence: 16, compare: 6 },
  delivery: { journey: 16, evidence: 6 },
};

export function audienceOptions(
  slide: Slide,
  lang: "zh" | "en",
  audience: Audience,
  goal = "",
  style?: LocalStyle,
) {
  if (
    !slide.body.some((s) => s.trim()) ||
    slide.chart ||
    slide.locked ||
    slide.image ||
    slide.layout === "cover"
  )
    return [];
  const adjust = style && localStyleWeights(style, slide.body);
  const options = rankDesigns(slide, lang, goal)
    .filter((option) => option.available)
    .map((option) => ({
      ...option,
      weight:
        option.weight +
        (priority[audience][option.id] ?? 0) +
        (adjust?.(option.id) ?? 0),
    }))
    .sort((a, b) => b.weight - a.weight);
  // Always keep one readable baseline and at least one explanatory diagram.
  const top = options.slice(0, 3);
  if (
    top.length === 3 &&
    !top.some((o) => o.id === "brief" || o.id === "compare")
  ) {
    const simple = options.find((o) => o.id === "brief" || o.id === "compare");
    if (simple) top[2] = simple;
  }
  return top;
}

export function proofInput(
  deck: SlideDeck,
  index: number,
  options?: ReturnType<typeof audienceOptions>,
): SlideDeck {
  // One export for all candidates. Lock them to measure each layout as supplied.
  const pages = options
    ? options.map((option) => ({
        ...deck.slides[index],
        layout: option.id,
        treatment:
          option.id === deck.slides[index].layout
            ? deck.slides[index].treatment
            : undefined,
        locked: true,
      }))
    : deck.slides;
  return {
    ...deck,
    warnings: [],
    slides: pages.map((p) => ({ ...p, notes: "" })),
  };
}

export function rankRendered(
  options: ReturnType<typeof audienceOptions>,
  report: RenderReview,
) {
  // Risk of overlapping text outweighs any editorial preference. Under normal
  // conditions a 10-point rendering improvement can offset 8 intent points.
  if (!report.available || report.pages.length !== options.length) return [];
  return options
    .map((option, i) => {
      const page = report.pages[i];
      if (page?.index !== i || page.layout !== option.id)
        throw new Error("Unexpected proof order");
      const quality = page.before;
      return {
        ...option,
        page,
        merit:
          option.weight +
          0.8 * (quality.score - 100) -
          (quality.blocked ||
          quality.effectiveLayout !== option.id ||
          quality.collisions > 0
            ? 1000
            : 0),
      };
    })
    .sort((a, b) => b.merit - a.merit);
}

export function applyReflow(
  deck: SlideDeck,
  edits: Map<number, SlideLayout>,
): SlideDeck {
  const slides = deck.slides.map((s, i) => {
    const next = edits.get(i);
    if (
      !next ||
      next === s.layout ||
      s.locked ||
      s.image ||
      s.chart ||
      s.layout === "cover"
    )
      return s;
    const updated = { ...s, layout: next };
    delete updated.treatment;
    return updated;
  });
  return { ...deck, slides };
}
