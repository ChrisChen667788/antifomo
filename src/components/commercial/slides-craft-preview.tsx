"use client";

import type { Slide, SlideTheme } from "./slides-types";
import { prepareCraft } from "./slides-design-fit";
import scenes from "./slides-scenes.json";
import styles from "./slides-editor.module.css";
import { SlidePreview } from "./slides-editor";

type Props = {
  slide: Slide;
  theme: SlideTheme;
  index: number;
  total: number;
  lang: "en" | "zh";
};
const colors: Record<string, string> = {
  bg: "var(--paper)",
  light: "var(--light)",
  dark: "var(--dark)",
  tint: "var(--faint)",
  accent: "var(--key)",
  ink: "var(--ink)",
  dim: "var(--secondary)",
  rule: "var(--rule)",
};
// Native PowerPoint and this preview consume the same drawing operations.
// Values are inserted only as text, never as SVG or user-provided CSS.
export function CraftPreview(props: Props) {
  const { slide, theme, lang, index } = props;
  const frame = prepareCraft(props);
  const fallback = () => (
    <SlidePreview {...props} slide={{ ...slide, layout: "brief" }} />
  );
  if (!frame) return fallback();
  const { values, ops, sizes } = frame;
  const art = [],
    copy = [];
  for (const [id, op] of ops.entries()) {
    const [type, role] = op;
    if (type === "symbol" || type === "end") continue;
    const [x, y, w, h] = op.slice(2, 6).map(Number),
      fill = colors[role];
    if (type === "text") {
      const name = String(op[6]),
        content = values[name]?.trim();
      if (!content) continue;
      const size = sizes.get(name.replace(/\d+$/, ""));
      if (!size) return fallback();
      const center = Boolean(op[9]);
      copy.push(
        <span
          key={id}
          data-slot={name}
          style={{
            display: "flex",
            position: "absolute",
            alignItems: "center",
            justifyContent: center ? "center" : "flex-start",
            textAlign: center ? "center" : "left",
            left: x / 9.6 + "%",
            top: y / 5.4 + "%",
            width: w / 9.6 + "%",
            height: h / 5.4 + "%",
            fontSize: size / 9.6 + "cqw",
            fontWeight: op[8] ? 700 : 400,
            color: fill,
            lineHeight: 1.21,
            wordBreak: "normal",
          }}
        >
          {content}
        </span>,
      );
    } else art.push(drawMark(op, id));
  }
  return (
    <span
      className={styles.preview}
      role="img"
      aria-label={[
        lang === "zh" ? "第 " + (index + 1) + " 页" : "Slide " + (index + 1),
        slide.title,
        ...slide.body,
        slide.source,
      ]
        .filter(Boolean)
        .join(" · ")}
      data-theme={theme}
      data-layout={slide.layout}
      data-scene={frame.key}
    >
      <svg
        aria-hidden="true"
        style={{
          display: "block",
          width: "100%",
          height: "100%",
          position: "absolute",
          inset: 0,
        }}
        viewBox="0 0 960 540"
      >
        {art}
      </svg>
      {copy}
    </span>
  );
}

function drawMark(op: (number | string)[], id: number) {
  const [kind, role] = op;
  const [x, y, w, h] = op.slice(2, 6).map(Number);
  const fill = colors[role];
  if (kind === "path")
    return <polygon key={id} fill={fill} points={op.slice(2).join(" ")} />;
  if (kind === "oval")
    return (
      <ellipse
        key={id}
        fill={fill}
        cx={x + w / 2}
        cy={y + h / 2}
        rx={w / 2}
        ry={h / 2}
      />
    );
  return <rect key={id} fill={fill} x={x} y={y} width={w} height={h} />;
}
export function CoverIllustration() {
  return (
    <svg
      aria-hidden="true"
      style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}
      viewBox="0 0 960 540"
    >
      {scenes.cover.map(drawMark)}
    </svg>
  );
}
