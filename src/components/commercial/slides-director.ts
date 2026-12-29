import { audienceOptions, type Audience } from "./slides-audience";
import { directionLabels } from "./slides-design";
import {
  designReason,
  prepareCraft,
  structuredFrame,
} from "./slides-design-fit";
import { relativeLuminance, type LocalStyle } from "./slides-learning";
import type { Slide, SlideDeck } from "./slides-types";

type Lang = "zh" | "en";
export type Direction = {
  slide: Slide;
  label: string;
  reason: string;
  id: string;
};

export function canDirect(slide: Slide) {
  return (
    !slide.locked &&
    !slide.image &&
    !slide.chart &&
    slide.layout !== "cover" &&
    slide.body.some((line) => line.trim())
  );
}

// Alternative designs can change two layout fields only. Explicit choices
// stay on the source page until the author reviews and accepts the new one.
function compose(
  original: Slide,
  layout: Slide["layout"],
  treatment?: Slide["treatment"],
) {
  if (original.layout === layout && original.treatment === treatment)
    return original;
  const page = { ...original, layout };
  if (treatment) page.treatment = treatment;
  else delete page.treatment;
  return page;
}

export const variants = {
  columns: ["并列三栏", "Three columns"],
  sectionLight: ["浅色章节", "Light section"],
  sectionDark: ["深色章节", "Dark section"],
  focus: ["左图右文", "Illustrated list"],
} as const;

// The projection preset is opt-in. Count the entire row (including its
// label and separator) in half-width units so the limit works in both scripts.
function shortLabels(lines: string[]) {
  const labels = new Set<string>();
  for (const line of lines) {
    const pair = /^([^｜：:\n]{1,18})(?:｜|：|:)\s*(\S[^\n]*)$/u.exec(line);
    const width = Array.from(line).reduce(
      (sum, c) => sum + (/[ -~]/.test(c) ? 1 : 2),
      0,
    );
    if (!pair?.[1].trim() || width > 40) return false;
    labels.add(pair[1].trim().toLowerCase());
  }
  return labels.size === 3;
}

function hasRelation(slide: Slide, lines: string[]) {
  if (["flow", "journey", "layers", "compare"].includes(slide.layout))
    return true;
  // Test each statement separately. A noun naming a check (e.g. site
  // conditions) or a time reference is not itself an if/then dependency.
  const sequence =
    /步骤|流程|顺序|第[一二三四五六七八九十\d]+步|首先|随后|接着|先.{1,40}再|然后|下一步|依次|退回|返回(?:至|到)|(?:^|[｜：:，,；;。])最后(?:[，,、]|再|由|将|执行|完成)|\b(?:steps?|process|sequence|then|next step|finally|workflow)\b/iu;
  const condition =
    /如果|若|否则|仅当|当(?!天|日|前|月|年)[^｜：: ]{1,18}时(?!间|段|长|限)|才可|才能|一旦|(?:满足|符合|达到)[^，。；]{0,14}(?:后|方可|再)|(?:条件|前提)是|取决于|依赖于|\b(?:if|unless|when|otherwise|depends? on|only after)\b/iu;
  const cause =
    /因果|因为|所以|导致|造成|因此|由于|(?:原因|后果)是|^(?:原因|后果|前提|依赖)[｜：:]|\b(?:because|therefore|caused by|results? in|due to)\b/iu;
  const architecture =
    /架构|分层|数据流|输入.{1,40}输出|\b(?:architecture|layers?)\b/iu;
  if (
    [slide.title, ...lines].some(
      (text) =>
        sequence.test(text) ||
        condition.test(text) ||
        cause.test(text) ||
        architecture.test(text),
    )
  )
    return true;
  return ["journey", "layers", "evidence"].some((layout) => {
    const relation = structuredFrame(layout, lines);
    return relation && relation.name !== "indicators";
  });
}

// Match the declared purpose first. Never infer an ordering or a diagram
// from the mere fact that there are three lines. This is a local heuristic,
// separate from the optional proof renderer and model-based copywriting.
export function directSlide(
  deck: SlideDeck,
  index: number,
  lang: Lang,
  audience: Audience,
  goal?: string,
  style?: LocalStyle,
  projection = false,
) {
  const slide = deck.slides[index];
  if (!canDirect(slide)) return;
  const zh = lang === "zh";
  const locale = zh ? 0 : 1;
  const lines = slide.body.map((s) => s.trim()).filter(Boolean);
  const intent = slide.title.trim();
  const structuralHint = [intent, goal].join(" ");
  const parallel =
    /并列|并行|三栏|横向对照|独立核查|不分先后|\b(?:independent|parallel|columns)\b/iu.test(
      intent,
    );
  const ordered =
    /流程|先后顺序|步骤|(?:办事|操作)指引|交接顺序|\b(?:steps?|process|workflow|sequence)\b/iu.test(
      structuralHint,
    ) ||
    lines.every(
      (line, i) =>
        line.startsWith(String(i + 1) + ". ") ||
        line.startsWith("第" + (i + 1) + "步"),
    );
  const layered =
    /分层|架构|系统设计|\b(?:architecture|layers?|stack)\b/iu.test(
      structuralHint,
    ) || lines.every((line) => /^[^｜：:]{1,16}层[｜：:]/u.test(line));
  const noSequence =
    parallel ||
    /不按顺序|无需排序|不是流程|无先后|无顺序|unordered|no sequence/iu.test(
      structuralHint,
    );
  const basic = compose(slide, slide.layout);
  const options = audienceOptions(basic, lang, audience, goal, style);
  const choices: Direction[] = [];
  const frame = (slide: Slide) =>
    prepareCraft({ slide, index, total: deck.slides.length });
  for (const option of options) {
    const candidate = compose(slide, option.id);
    // A preferred audience cannot establish a dependency or sequence.
    if (
      option.id === "journey" &&
      (noSequence ||
        (!ordered &&
          !/^(?:cycle|gate|inference|returnBranch|exceptionRow|conditionList)-/.test(
            frame(candidate)?.key ?? "",
          )))
    )
      continue;
    if (
      option.id === "layers" &&
      !layered &&
      !/^(?:retrieval|retrievalUp|planes|inference)-/.test(
        frame(candidate)?.key ?? "",
      )
    )
      continue;
    if (
      option.id === "compare" &&
      lines.length % 2 &&
      !/对比|对照|差异|compare|contrast/iu.test(intent)
    )
      continue;
    choices.push({
      id: option.id,
      slide: candidate,
      label: directionLabels[option.id][locale],
      reason: option.reason,
    });
  }
  if (!choices.length) {
    choices.push({
      id: "brief",
      slide: compose(slide, "brief"),
      label: directionLabels.brief[locale],
      reason: zh
        ? "原文未说明先后或层级，按原顺序保留要点。"
        : "The source gives no order or hierarchy. Keep the items in source order.",
    });
  }
  const evidence = compose(slide, "evidence");
  const rows = frame(evidence);
  if (rows && !choices.some(({ id }) => id === "evidence")) {
    choices.push({
      id: "evidence",
      slide: evidence,
      label: directionLabels.evidence[locale],
      reason:
        designReason(rows.key, lang) ??
        (zh ? "逐行核对各项说明。" : "Check the items row by row."),
    });
  }
  if (lines.length === 3) {
    choices.push({
      id: "rows",
      label: zh ? "横向逐条" : "Three rows",
      slide: compose(slide, "action"),
      reason: zh
        ? "三项依原文顺序编号，保留整行宽度。"
        : "Three full-width rows, numbered in source order.",
    });
  }
  for (const kind of Object.keys(variants) as (keyof typeof variants)[]) {
    if (kind !== "focus" && lines.length !== 3) continue;
    const candidate = compose(slide, "evidence", kind);
    const drawn = frame(candidate);
    if (!drawn?.key.startsWith(kind)) continue;
    choices.push({
      id: kind,
      slide: candidate,
      label: variants[kind][locale],
      reason: designReason(drawn.key, lang)!,
    });
  }
  // Plain 2–3 item evidence and its focus treatment share the same
  // drawing operations. Show that composition only once in the comparison.
  if (rows && /^evidence-[23]-0$/.test(rows.key)) {
    const index = choices.findIndex(({ id }) => id === "evidence");
    const focus = choices.findIndex(({ id }) => id === "focus");
    if (index >= 0 && focus > index) {
      choices[index] = choices[focus];
      choices.splice(focus, 1);
    }
  }
  const keep: Direction = {
    slide,
    label: zh ? "保留本页原版" : "Keep current slide",
    reason: zh
      ? "原版不动，其他页可继续选版。"
      : "Keep this page while reviewing the others.",
    id: "keep",
  };
  const dark = deck.brand
    ? relativeLuminance(deck.brand.paper) < relativeLuminance(deck.brand.ink)
    : deck.theme === "midnight";
  const choose = (id: string) =>
    choices.find((candidate) => candidate.id === id);
  let suggested = choices[0] ?? keep;
  const chapter =
    /^(?:第[一二三四五六七八九十百\d]+(?:章|节|部分)|章节|篇章|chapter\b|section\b)/iu.test(
      intent,
    );
  if (lines.length === 3) {
    if (chapter) {
      // A section follows its master by default. Both polarities remain
      // available, with no universal preference for a dark header.
      const section = choose(dark ? "sectionDark" : "sectionLight");
      if (section) {
        suggested = section;
        section.reason = zh
          ? "标题标明章节，标题区沿用" +
            (dark ? "深色" : "浅色") +
            (deck.brand ? "母版" : "主题") +
            "，下方逐项列出三条正文。"
          : "The heading opens a section. Its " +
            (dark ? "dark" : "light") +
            " band follows the deck colors above three items.";
      }
    } else if (parallel) {
      suggested = choose("columns") ?? choose("rows") ?? suggested;
    } else if (/核查|核验|清单|\bchecklist\b/iu.test(intent)) {
      suggested = choose("rows") ?? suggested;
      suggested.reason = zh
        ? "标题要求逐项核查。三项分行编号，保留原文顺序和完整条件。"
        : "A checklist calls for three numbered rows in source order, keeping each condition intact.";
    } else if (/主题介绍|专题导读|主题概览|\btopic overview\b/iu.test(intent)) {
      suggested = choose("focus") ?? suggested;
    }
  }
  if (projection && !slide.treatment) {
    const checklist =
      /核查|核验|清单|检查|\b(?:checks?|checklist|verification|inspection)\b/iu.test(
        intent,
      );
    if (ordered || layered || hasRelation(slide, lines)) {
      suggested = keep;
      keep.reason = zh
        ? "本页涉及步骤、条件、因果、对照或架构，投影阅读保留原构图。"
        : "The slide describes an order, condition, cause, comparison or architecture. Projection mode keeps its structure.";
    } else if (lines.length === 3 && chapter) {
      const light = choose("sectionLight");
      if (light) {
        suggested = light;
        light.reason = zh
          ? "投影阅读采用浅色章节标题区，正文和母版配色保持不变。"
          : "Projection mode uses a light section heading and keeps the body and master colors.";
      }
    } else if (lines.length === 3 && checklist) {
      const columns = shortLabels(lines) && choose("columns");
      suggested = columns || choose("rows") || keep;
      suggested.reason = columns
        ? zh
          ? "三项各有短标题，整行均不超过约 20 个全宽字符，投影时可并排阅读。"
          : "Each item has a distinct label and fits within 20 full-width characters. Show three columns for projection."
        : zh
          ? "条目较长、标签不完整或分栏空间不足，逐条展示可保留行宽。"
          : "Long rows, incomplete labels or limited column space call for full-width rows.";
    }
  }
  if (projection && slide.treatment)
    keep.reason = zh
      ? "本页已有指定构图，投影阅读保留原版。"
      : "Projection mode keeps the existing custom layout.";
  // An explicit treatment is an earlier editorial choice. Re-opening the
  // director must not undo it just because adjacent pages were replaced.
  if (
    slide.treatment ||
    (slide.layout === "evidence" &&
      suggested.id === "focus" &&
      rows &&
      /^evidence-[23]-0$/.test(rows.key))
  )
    suggested = keep;
  const orderedChoices = [keep];
  if (suggested !== keep) orderedChoices.push(suggested);
  orderedChoices.push(
    ...choices.filter((item) => item !== suggested && item.slide !== slide),
  );
  return { index, choices: orderedChoices, suggested };
}
