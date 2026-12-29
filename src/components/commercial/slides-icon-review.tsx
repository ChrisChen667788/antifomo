"use client";

import { useState } from "react";
import type { Slide } from "./slides-types";
import css from "./slides-inspection.module.css";

const marks = {
  chip: ["芯片与算力", "Chip / computing"],
  vault: ["档案与凭证", "Vault / records"],
  gate: ["访问权限", "Gate / access"],
  headset: ["客服与坐席", "Headset / support"],
} as const;
const states = {
  pass: ["图标与标题相符", "Icon matches the title"],
  review: ["图标需人工复核", "Review the icon"],
  conflict: ["图标与标题可能不符", "Possible mismatch"],
} as const;
const tips = {
  unrecognized: [
    "未识别出独立图标，请人工判断。可换用主体完整、背景干净的图片。",
    "Unrecognized icon. Check manually or try a complete icon on a plain background.",
  ],
  unclear_intent: [
    "标题未指明单一主题。可写明业务对象，再核对图标。",
    "The title is ambiguous. Name the subject before checking again.",
  ],
  text_icon_mismatch: [
    "核对图标是否表达了标题中的对象。若标题准确，请在「配图」中更换图标。",
    "Check the subject. If the title is accurate, replace the icon in Image.",
  ],
  flat_shading: [
    "明暗层次较弱。若需要立体效果，可换用轮廓和投影更清晰的版本。",
    "Shading is subtle. For a 3D effect, try clearer contours and shadows.",
  ],
  palette_shift: [
    "配色偏离参考样式。请对照当前品牌色，确认是否需要替换。",
    "Colors differ from the reference. Check the brand palette before replacing the image.",
  ],
  low_resolution: [
    "清晰度不足。请使用分辨率更高的原图，避免放大截图。",
    "Try a higher-resolution original instead of enlarging a screenshot.",
  ],
} as const;
type Mark = keyof typeof marks | null;
export interface IconReview {
  status: keyof typeof states;
  observed: Mark;
  intent: Mark;
  issues: (keyof typeof tips)[];
}

export function IconCheck({
  slide,
  lang,
  check,
}: {
  slide: Slide;
  lang: "zh" | "en";
  check: (done: (result: IconReview) => void) => void;
}) {
  const [review, show] = useState<{ slide: Slide; result: IconReview }>();
  const result = review?.slide === slide ? review.result : undefined;
  const zh = lang === "zh";
  const k = zh ? 0 : 1;
  const label = (id: Mark) =>
    id && Object.hasOwn(marks, id) ? marks[id][k] : zh ? "未确定" : "Unknown";
  function start() {
    show(undefined);
    check((result) => {
      if (
        !Object.hasOwn(states, result.status) ||
        !Array.isArray(result.issues) ||
        result.issues.some((issue) => !Object.hasOwn(tips, issue))
      )
        throw Error("Invalid icon review");
      show({ slide, result });
    });
  }
  return (
    <div className={css.profile}>
      <button type="button" disabled={!slide.title.trim()} onClick={start}>
        {zh ? "核对图标" : "Check icon"}
      </button>
      <div className={css.profileText}>
        <small>
          {zh
            ? "仅向工作台发送本页配图和标题，核对芯片、档案、权限、客服四类独立图标。其他图片请人工判断。"
            : "Only this image and title go to the studio. Checks cover standalone chip, vault, gate and headset icons. Review other images manually."}
        </small>
        {!slide.title.trim() && (
          <small>{zh ? "请先补齐本页标题。" : "Add a title first."}</small>
        )}
        {result && (
          <div role="status" className={css.iconResult}>
            <strong>{states[result.status][k]}</strong>
            <span>
              {zh ? "图中对象" : "Image"} · {label(result.observed)}
            </span>
            <span>
              {zh ? "标题主题" : "Title"} · {label(result.intent)}
            </span>
            {!!result.issues.length && (
              <ul>
                {result.issues.map((issue) => (
                  <li key={issue}>{tips[issue][k]}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
