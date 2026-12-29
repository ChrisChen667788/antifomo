"use client";

import type { CraftLayout, Slide, SlideTheme } from "./slides-types";
import { SlidePreview } from "./slides-editor";
import styles from "./slides-brief.module.css";

const directions = {
  auto: ["自动选择", "Auto"],
  evidence: ["证据对照", "Evidence"],
  journey: ["流程推演", "Process"],
  layers: ["分层架构", "Layers"],
} as const;
export type Composition = keyof typeof directions;
type Structure = CraftLayout;
type Input = { prompt: string; material: string };

const examples = {
  evidence: {
    zh: {
      name: "试用投标案例",
      prompt:
        "给投标负责人做一页《延期后，原授权还有效吗？》。对照日期，明确补件责任，保留尚未签发的状态。",
      material: [
        "第 02 包要求授权覆盖更正后的投标截止日。",
        "原公告｜原截止日为 6 月 28 日，授权有效至 6 月 30 日。",
        "更正公告｜同年截止日改至 7 月 5 日，原授权未覆盖新日期。",
        "请渠道补交原件，售前核验后交授权人决定。当前尚未签发。",
      ],
    },
    en: {
      name: "Try a bid review",
      prompt:
        "Brief the bid manager on “Does the authorization cover the new deadline?” Compare both dates and name who must act. Approval is pending.",
      material: [
        "Lot 02 requires authorization through the revised deadline.",
        "Original notice｜The deadline was June 28. Authorization ends June 30.",
        "Amendment｜The deadline moved to July 5 of the same year, beyond the current coverage.",
        "The partner must supply the original for presales review. Signature is pending.",
      ],
    },
  },
  journey: {
    zh: {
      name: "试用复验案例",
      prompt:
        "给店长和交付经理做一页《同一道退款题，怎样复验？》。说明复测流程和退回条件。",
      material: [
        "原答复引用了过期的退款制度，须用原题复验。",
        "还原问题｜保留原订单条件，删除顾客身份信息。",
        "核对原文｜附上当时生效的制度条款，逐项核对答复。",
        "确认适用性｜请店长确认条款适用，交付经理记录结果。",
        "缺少原文或订单条件改变时，退回补证。单题通过只适用于本题。",
      ],
    },
    en: {
      name: "Try a retest",
      prompt:
        "Show the store and delivery leads “How should we retest a refund?” Walk through the process and state when to return the case.",
      material: [
        "The first answer cited an expired policy. Retest the original question.",
        "Recreate the case｜Keep the order terms and remove customer identifiers.",
        "Check the clause｜Compare the answer with the policy in force at the time.",
        "Confirm scope｜Ask the store lead to verify the clause. Delivery logs the result.",
        "Return the case if the clause is missing or the order terms changed.",
      ],
    },
  },
  layers: {
    zh: {
      name: "试用架构案例",
      prompt:
        "给技术评审会做一页《门店问答如何追溯到制度原文？》。按系统架构分层说明职责与边界。",
      material: [
        "试点只使用正式发布的制度，回答需保留引用。",
        "应用层｜员工提交脱敏问题，查看答复及引用条款。",
        "检索层｜按门店权限和生效时间筛选可用版本。",
        "资料层｜维护原文、适用范围、生效和失效日期。",
        "没有适用版本时转人工。请运营确认制度负责人和更新频率。",
      ],
    },
    en: {
      name: "Try an architecture review",
      prompt:
        "Explain “How can staff trace an answer to its policy?” Show the system layers and their boundaries to the architecture board.",
      material: [
        "The pilot uses published policies only. Each answer needs a citation.",
        "Application｜Staff submit an anonymized question and review the cited clause.",
        "Retrieval｜Filter versions by store access and effective date.",
        "Sources｜Maintain the policy text, scope and effective dates.",
        "Escalate if no version applies. Ask operations to assign an owner and review cycle.",
      ],
    },
  },
};
export function isSingleExample(input: Input) {
  return Object.values(examples).some((example) =>
    [example.zh, example.en].some(
      (item) =>
        input.prompt === item.prompt &&
        input.material === item.material.join("\n"),
    ),
  );
}
export function singleExample(en: boolean, composition: Composition) {
  const key = composition === "auto" ? "evidence" : composition;
  const example = examples[key][en ? "en" : "zh"];
  return {
    name: example.name,
    prompt: example.prompt,
    material: example.material.join("\n"),
  };
}

function clip(text: string, size: number) {
  const chars = Array.from(text);
  return chars.length > size ? chars.slice(0, size - 1).join("") + "…" : text;
}

// A local sketch uses only the current brief, never project fields or a network request.
export function sketchBrief(
  input: Input,
  composition: Composition,
  en: boolean,
) {
  const empty = !(input.prompt.trim() || input.material.trim());
  const values = empty ? singleExample(en, composition) : input;
  const prompt = values.prompt.trim().replace(/\s+/g, " ");
  const title = prompt.match(/《([^》]+)》|“([^”]+)”|"([^"]+)"/);
  const lines = values.material
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  function route(text: string): Structure | undefined {
    if (
      /架构|分层|接口|数据流|系统设计|技术方案|architect|layers|pipeline|integration/i.test(
        text,
      )
    )
      return "layers";
    if (
      /证据|对比|对照|评审|验收|授权|补件|续约|复验|compare|evidence|decision|renewal|review/i.test(
        text,
      )
    )
      return "evidence";
    if (
      /流程|步骤|试点|路径|首访|操作|流程图|process|step|journey|pilot|workflow/i.test(
        text,
      )
    )
      return "journey";
  }
  const layout: Structure =
    composition === "auto"
      ? (route(prompt) ?? route(values.material) ?? "evidence")
      : composition;
  const body =
    lines.length > 6 ? [...lines.slice(0, 5), lines[lines.length - 1]] : lines;
  const page: Slide = {
    title: clip(
      title?.[1] ||
        title?.[2] ||
        title?.[3] ||
        prompt ||
        (en ? "Your decision" : "本页要讨论的决定"),
      en ? 64 : 30,
    ),
    layout,
    body: (body.length
      ? body
      : en
        ? ["Add evidence", "State the constraints", "Name the next step"]
        : ["补充事实依据", "说明适用条件", "明确下一步"]
    ).map((line) => clip(line, en ? 94 : 48)),
    notes: "",
    locked: false,
    image: "",
    source: empty
      ? en
        ? "Illustrative example"
        : "合成演练"
      : en
        ? "Local sketch"
        : "本地排版预演",
  };
  return { empty, page, layout, count: lines.length };
}

const drawings = {
  auto: "M3 3h5v5H3zM12 3h5v5h-5zM3 12h5v5H3zM12 14.5h5M14.5 12v5",
  evidence: "M2 4h6.5v12H2zM11.5 4H18v12h-6.5zM4.5 7.5H6M14 7.5h1.5",
  journey: "M2 5h4v4H2zM14 11h4v4h-4zM6 7h2q2 0 2 2v2q0 2 2 2h2",
  layers: "M10 2.5 18 7l-8 4.5L2 7zM2 10.5l8 4.5 8-4.5M2 14l8 4 8-4",
};
const purposes = {
  evidence: [
    "并排读依据，核对是否满足条件。",
    "Compare evidence against the criteria.",
  ],
  journey: [
    "按先后顺序讲清每一步由谁做。",
    "Show the actions and who owns each step.",
  ],
  layers: [
    "从上到下厘清各层职责和边界。",
    "Show the responsibilities at each layer.",
  ],
} as const;
export function BriefPreview({
  input,
  composition,
  choose,
  en,
  theme,
}: {
  input: Input;
  composition: Composition;
  choose: (next: Composition) => void;
  en: boolean;
  theme: SlideTheme;
}) {
  const { empty, page, layout, count } = sketchBrief(input, composition, en);
  const pos = en ? 1 : 0;
  return (
    <div className={styles.directions}>
      <div className={styles.heading}>
        <strong>{en ? "Slide structure" : "单页结构"}</strong>
        <span>
          {empty
            ? en
              ? "Sample"
              : "案例示意"
            : en
              ? "Local sketch"
              : "本地预演"}{" "}
          · 16∶9
        </span>
      </div>
      <div
        className={styles.choices}
        role="group"
        aria-label={en ? "Choose a structure" : "选择结构方向"}
      >
        {(Object.keys(directions) as Composition[]).map((key) => (
          <button
            key={key}
            type="button"
            aria-pressed={composition === key}
            onClick={() => choose(key)}
          >
            <svg
              width="18"
              height="18"
              viewBox="0 0 20 20"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinejoin="round"
              strokeLinecap="round"
              aria-hidden="true"
            >
              <path d={drawings[key]} />
            </svg>
            {directions[key][pos]}
          </button>
        ))}
      </div>
      <div className={styles.paper}>
        <SlidePreview
          slide={page}
          theme={theme}
          index={0}
          total={1}
          lang={en ? "en" : "zh"}
        />
      </div>
      <div className={styles.help}>
        <p aria-live="polite">
          {composition === "auto" && (en ? "Previewing " : "暂按")}
          <strong>{directions[layout][pos]}</strong>
          {" · "}
          {purposes[layout][pos]}
        </p>
        <p>
          {empty
            ? en
              ? "Write your brief to replace this example. The sample is not sent."
              : "输入后将用你的内容预演。未选用的案例不会发送。"
            : !count
              ? en
                ? "Add source lines to replace the placeholders."
                : "补充材料后，示意文字会替换为你的原文。"
              : en
                ? `Sketch based on ${count} source lines. Verify citations in the draft.`
                : `共 ${count} 条材料，预演展示节选。起稿后请核对引用。`}
        </p>
      </div>
    </div>
  );
}
