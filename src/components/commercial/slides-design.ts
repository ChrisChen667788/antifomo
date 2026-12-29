import { designReason, prepareCraft } from "./slides-design-fit";
import { isCraftLayout, type CraftLayout, type Slide } from "./slides-types";

export type DesignLayout = CraftLayout | "brief" | "compare";
type Locale = "zh" | "en";
type Advice = {
  id: DesignLayout;
  reason: string;
  tradeoff: string;
  available: boolean;
  weight: number;
};

export const directionLabels = {
  evidence: ["证据对照", "Evidence"],
  journey: ["流程推演", "Process"],
  layers: ["分层架构", "Layers"],
  brief: ["要点", "Brief"],
  compare: ["双栏对照", "Two columns"],
} as const;

// Match the purpose, then check how the actual copy will sit on each page.
// No generated copy, confidential notes or hidden slide fields enter a model.
const intent = {
  evidence:
    /授权|标书|投标|续约|证据|核验|凭证|截止|更正|到期|合规|条款|\b(?:evidence|expiry|compliance|verification|proof|tender|deadline|renewal)\b/iu,
  journey:
    /流程|操作步骤|指引|排期|首访|顺序|交接|分步|历程|先后|办理|\b(?:workflow|process|steps?|handoff|walkthrough|interview|sequence|journey)\b/iu,
  layers:
    /架构|分层|依赖|系统设计|数据流|拓扑|技术方案|\b(?:architecture|layers?|stack|dependencies|pipeline|integration)\b/iu,
  brief:
    /速览|概要|要点|总结|提纲|摘要|概览|汇总|\b(?:summary|overview|brief|outline|highlights)\b/iu,
  compare:
    /双栏|横向对比|优劣|对比|二选一|差异|前后对照|两种方案|\b(?:compare|contrast|versus|vs|alternatives|differences|before and after)\b/iu,
};
const action =
  /提问|确认|转交|办理|复核|收集|登记|提交|核对|补充|补件|执行|检查|审批|随后|最后|首先|签发|交付|试用|\b(?:ask|submit|confirm|collect|check|assign|verify|test|approve|first|next|then|finally)\b/iu;
const component =
  /服务台|接口|引擎|模块|权限|网关|数据库|存储|检索|接入|终端|数据源|规则库|客户端|后端|\b(?:service|api|gateway|store|model|retrieval|database|source|client|server)\b/iu;
// Section titles identify the structure more reliably than repeated terms
// in the descriptions (e.g. every system handles the same policy clause).
const componentHeading =
  /(?:服务台|数据库|制度库|规则库|服务|客户端|门户|后端|引擎|网关|模块|接口|应用层|数据层|模型层|检索层|知识库|中台|\b(?:service|gateway|module|layer|database|repository|client|server|API|desk|engine|portal))$/iu;
const isDate =
  /(?:\d{1,2}\s*月\s*\d{1,2}\s*[日号]|\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}\b)/iu;

export function rankDesigns(slide: Slide, lang: Locale, goal = ""): Advice[] {
  const t = (zh: string, en: string) => (lang === "zh" ? zh : en);
  const rows = slide.body.map((line) => line.trim()).filter(Boolean);
  const count = rows.length;
  const items = count >= 4 ? rows.slice(1, -1) : rows;
  const headed = items.filter((s) => /^[^｜\n]{1,18}｜\S/u.test(s)).length;
  const lengths = rows.map((s) => Array.from(s).length);
  const dense =
    lengths.some((n) => n > 88) || lengths.reduce((a, b) => a + b, 0) > 260;
  const actions = items.filter((s) => action.test(s)).length;
  const components = items.filter((s) => component.test(s)).length;
  const layerLabels = items.filter((line) => {
    const sep = line.indexOf("｜");
    return sep > 0 && componentHeading.test(line.slice(0, sep).trim());
  }).length;
  const dated = rows.some((s) => isDate.test(s));
  const numeric = rows.filter((s) => /\d/u.test(s)).length;
  const paired = count >= 2 && count % 2 === 0;
  function advice(
    id: DesignLayout,
    base: number,
    reason: string,
    tradeoff: string,
  ): Advice {
    const frame = isCraftLayout(id)
      ? prepareCraft({ slide: { ...slide, layout: id }, index: 0, total: 1 })
      : undefined;
    if (isCraftLayout(id) && !frame) {
      return {
        id,
        weight: -2,
        available: false,
        reason: t("当前按要点预览", "Showing the brief fallback"),
        tradeoff: count
          ? t(
              "本页文字无法放进该版式。请缩短较长的行或拆页后再试。",
              "This layout cannot fit the copy. Shorten the longest lines or split the slide.",
            )
          : t(
              "先添加正文，再比较图示结构。",
              "Add body text to compare diagram layouts.",
            ),
      };
    }
    if (id === "compare" && count < 2) {
      return {
        id,
        weight: -1,
        available: false,
        reason: t("还没有两组内容", "Two groups needed"),
        tradeoff: t(
          "至少需要两项正文才能分成左右两栏。",
          "Add at least two points to divide the copy into columns.",
        ),
      };
    }
    if (frame?.key.startsWith("retrieval-"))
      reason = t(
        "按答复、检索与原文来源分别核对。",
        "Trace the answer, lookup and source independently.",
      );
    if (frame?.key.startsWith("cycle-"))
      reason = t(
        "最后一步明确回到起点，适合画出回路。",
        "Show the explicit return to the first step.",
      );
    if (frame?.key.startsWith("gate-"))
      reason = t(
        "突出办理过程中的人工核验环节。",
        "Highlight the verification step.",
      );
    if (frame?.key.startsWith("timeline-"))
      reason = t(
        "时间线逐行对齐日期与对应事件。",
        "Each event aligns with its own date.",
      );
    if (frame?.key.startsWith("dates-"))
      reason = t(
        "三处同年日期可放在时间线上。",
        "Three same-year dates fit a timeline.",
      );
    if (frame?.key.startsWith("blueprint-"))
      reason = t(
        "分层呈现长段说明，按标点分栏。",
        "Break long layer descriptions at punctuation.",
      );
    const specific = frame && designReason(frame.key, lang);
    if (specific) {
      reason = specific;
      tradeoff = t(
        "更换标题或删去一项后，版式会重新匹配。",
        "Changing a label or removing an item may switch the layout.",
      );
    }
    const matched = intent[id];
    const goalHit = matched.test(goal);
    const topic = matched.test(slide.title);
    const weight =
      base +
      (specific ? 22 : 0) +
      (goalHit ? 24 : 0) +
      (topic ? 12 : 0) +
      Math.min(4, rows.filter((s) => matched.test(s)).length) * 2;
    const small =
      frame &&
      [...frame.sizes.entries()].some(
        ([role, pt]) =>
          ["head", "text", "tail", "plain", "decision"].includes(role) &&
          pt <= 11,
      );
    if (small)
      tradeoff = t(
        "正文预计仅有 10–11 磅。建议精简后投影。",
        "Some copy is estimated at 10–11 pt. Shorten it before projecting.",
      );
    return {
      id,
      weight: weight - (small ? 6 : 0),
      available: true,
      reason,
      tradeoff,
    };
  }
  const options = [
    advice(
      "evidence",
      (dated ? 10 : 0) + (numeric >= 2 ? 4 : 0) + Math.min(3, headed),
      dated
        ? t("逐项核对日期和适用条件。", "Check dates against conditions.")
        : numeric >= 2
          ? t("不同条目的数字可逐项核验。", "Verify figures row by row.")
          : t(
              "把判断和相关说明放在同一行。",
              "Pair each claim with its basis.",
            ),
      count >= 4
        ? t(
            "首尾会突出为导语和结论。请确认结尾有原文支持。",
            "The first and last lines become the lead and conclusion. Verify the closing claim.",
          )
        : t(
            "适合逐条核对，先后关系不明显。",
            "Good for checks, but the order is less obvious.",
          ),
    ),
    advice(
      "journey",
      Math.min(4, actions) * 3 + (items.length >= 2 ? 2 : -8) - (dense ? 3 : 0),
      actions >= 2
        ? t("多项操作适合按先后讲解。", "Walk through the actions in order.")
        : t("用箭头串起步骤和交接人。", "Connect steps and handoffs."),
      items.length < 2
        ? t("单项无法展示先后关系。", "One step cannot show a sequence.")
        : t(
            "箭头会暗示先后顺序。请确认各项并非并行办理。",
            "Arrows imply a sequence. Check that the steps are not parallel.",
          ),
    ),
    advice(
      "layers",
      Math.min(4, components) * 4 +
        (layerLabels >= 2 && layerLabels * 2 >= items.length ? 6 : 0) +
        (dense && headed >= 3 ? 5 : 0) +
        (items.length >= 2 ? 1 : -8),
      components >= 2 || layerLabels >= 2
        ? t(
            "可将系统组件和各自职责放在一起。",
            "Show each component beside its role.",
          )
        : t("并排查看层级与职责说明。", "Read each layer alongside its role."),
      t(
        "层级从上向下排列。上下相邻不一定表示调用关系。",
        "Read from the top down. Adjacent layers need not call each other.",
      ),
    ),
    advice(
      "brief",
      (headed ? 1 : 5) + (dense ? 5 : 0) + (count < 2 ? 8 : 0),
      count > 3
        ? t("较多条目可分两栏编号。", "Number the points across two columns.")
        : t("按原文顺序快速扫读。", "Scan the points in the original order."),
      headed
        ? t(
            "短标题与说明合并显示，保留原分隔符。",
            "Headings and details share a line with the original separator.",
          )
        : t(
            "所有条目同级，行动结论不单独突出。",
            "Points have equal weight. The next action is not singled out.",
          ),
    ),
    advice(
      "compare",
      paired ? 4 : -4,
      t("左右分组，突出两组内容的差异。", "Contrast two groups side by side."),
      t(
        "前 " +
          Math.ceil(count / 2) +
          " 项在左，其余在右。请检查两组是否可比。",
        "The first " +
          Math.ceil(count / 2) +
          " point" +
          (count > 2 ? "s go" : " goes") +
          " on the left. Check that the groups are comparable.",
      ),
    ),
  ];
  // The stable order also resolves exact ties without a random reshuffle.
  return options.sort((a, b) => b.weight - a.weight);
}
