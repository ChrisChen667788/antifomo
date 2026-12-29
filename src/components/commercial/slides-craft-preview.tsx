"use client";

import type { Slide, SlideTheme } from "./slides-types";
import recipes from "./slides-scenes.json";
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
  tint: "var(--faint)",
  accent: "var(--key)",
  ink: "var(--ink)",
  dim: "var(--secondary)",
  rule: "var(--rule)",
};
const pad = (n: number) => String(n).padStart(2, "0");
function splitPanel(line: string) {
  const chars = Array.from(line),
    n = chars.length;
  if (n < 36 || n > 132 || line.includes("\n")) return;
  for (const stops of ["。；", "，"]) {
    let best = -1;
    for (let i = 1; i < n; i++) {
      if (
        stops.includes(chars[i - 1]) &&
        i >= n * 0.32 &&
        i <= n * 0.73 &&
        !/\s/u.test(chars[i]) &&
        Math.max(i, n - i) <= 77 &&
        (best < 0 || Math.abs(i * 100 - n * 54) < Math.abs(best * 100 - n * 54))
      )
        best = i;
    }
    if (best > 0)
      return [chars.slice(0, best).join(""), chars.slice(best).join("")];
  }
}
function fields({ slide, index, total }: Props) {
  const lines = slide.body.map((x) => x.trim()).filter(Boolean);
  const full = lines.length >= 4;
  const items = full ? lines.slice(1, -1) : lines;
  const values: Record<string, string> = {
    title: slide.title,
    source: slide.source,
    folio: pad(index + 1) + " / " + pad(total),
    lead: lines[0],
    decision: lines[lines.length - 1],
  };
  items.forEach((item, i) => {
    const j = item.indexOf("｜"),
      label = item.slice(0, j);
    const both =
      j > 0 &&
      label.trim() &&
      Array.from(label.trim()).length <= 18 &&
      item.slice(j + 1).trim();
    values["num" + i] = pad(i + 1);
    values["head" + i] = both ? label : "";
    values["text" + i] = both ? item.slice(j + 1) : "";
    values["plain" + i] = both ? "" : item;
  });
  let layout: string = slide.layout;
  if (
    layout === "layers" &&
    full &&
    items.length >= 3 &&
    items.reduce((s, x) => s + Array.from(x).length, 0) >= 54 * items.length
  ) {
    const pairs = items.map((_, i) => splitPanel(values["text" + i]));
    if (pairs.every(Boolean)) {
      layout = "blueprint";
      pairs.forEach((pair, i) => {
        if (pair) {
          values["text" + i] = pair[0];
          values["tail" + i] = pair[1];
        }
      });
    }
  }
  const raw = lines.join(" ");
  const ordered = [
    ...new Set(
      Array.from(
        raw.matchAll(/(?<![0-9])([0-9]{1,2}) *月 *([0-9]{1,2}) *日/g),
        (m) => Number(m[1]) * 100 + Number(m[2]),
      ),
    ),
  ].sort((a, b) => a - b);
  const dates =
    slide.layout === "evidence" &&
    raw.includes("同年") &&
    !/跨年|次年|翌年|明年|上年|去年|[0-9]{4}年/.test(raw) &&
    ordered.length === 3 &&
    ordered.every(
      (d) =>
        d >= 101 &&
        d <= 1231 &&
        d % 100 > 0 &&
        d % 100 <=
          [0, 31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][
            Math.floor(d / 100)
          ],
    );
  if (dates)
    ordered.forEach((d, i) => {
      values["date" + i] = Math.floor(d / 100) + " 月 " + (d % 100) + " 日";
    });
  return {
    values,
    key: [dates ? "dates" : layout, items.length, Number(full)].join("-"),
  };
}
function measure(text: string, width: number, height: number, limit: number) {
  const lengths = text
    .split("\n")
    .map((line) =>
      Array.from(line).reduce(
        (v, c) =>
          v +
          (/[\u2e80-\u9fff\uac00-\ud7ff\uff01-\uff60MW@%]/.test(c) ||
          c.length > 1
            ? 1.04
            : ".,:;! iljtfr".includes(c)
              ? 0.38
              : 0.75),
        0,
      ),
    );
  const max = Math.max(...lengths);
  if (limit >= 16 && max * limit >= width * 0.95 && max * limit <= width * 1.2)
    limit = Math.max(14, Math.floor((0.94 * width) / max));
  for (let pt = limit; pt >= 10; pt--) {
    const rows = lengths.reduce(
      (s, x) => s + 1 + Math.floor((x * pt) / (width * 0.93)),
      0,
    );
    if (rows * pt * 1.32 <= height) return pt;
  }
  return 0;
}

// Native PowerPoint and this preview consume the same drawing operations.
// Values are inserted only as text, never as SVG or user-provided CSS.
export function CraftPreview(props: Props) {
  const { slide, theme, lang, index } = props;
  const { values, key } = fields(props);
  const ops = recipes[key as keyof typeof recipes] as
    (string | number)[][] | undefined;
  const fallback = () => (
    <SlidePreview {...props} slide={{ ...slide, layout: "brief" }} />
  );
  if (!ops) return fallback();
  const sizes = new Map<string, number>();
  for (const op of ops) {
    if (op[0] !== "text") continue;
    const name = String(op[6]),
      text = values[name]?.trim();
    if (!text) continue;
    const family = name.replace(/\d+$/, "");
    const size = measure(text, Number(op[4]), Number(op[5]), Number(op[7]));
    if (!size) return fallback();
    sizes.set(family, Math.min(sizes.get(family) ?? size, size));
  }
  const art = [],
    copy = [];
  for (const [id, op] of ops.entries()) {
    const [type, role] = op;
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
    } else if (type === "path")
      art.push(<polygon key={id} fill={fill} points={op.slice(2).join(" ")} />);
    else if (type === "oval")
      art.push(
        <ellipse
          key={id}
          fill={fill}
          cx={x + w / 2}
          cy={y + h / 2}
          rx={w / 2}
          ry={h / 2}
        />,
      );
    else
      art.push(<rect key={id} fill={fill} x={x} y={y} width={w} height={h} />);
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
