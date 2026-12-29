"use client";

import { useEffect, useRef, useState, type CSSProperties } from "react";
import { isCraftLayout, type Slide, type SlideDeck } from "./slides-types";
import { designReason, prepareCraft } from "./slides-design-fit";
import { relativeLuminance } from "./slides-learning";
import { variants } from "./slides-director";
import { CoverIllustration, CraftPreview } from "./slides-craft-preview";
import { CompositionPicker, CompositionRows } from "./slides-composition";
import { ChartPicker, ChartPlot, chartTitle } from "./slides-chart";
import chartStyles from "./slides-chart.module.css";
import { CommercialIcon } from "./icons";
import styles from "./slides-editor.module.css";

type Lang = "zh" | "en";
type Preview = {
  brand?: SlideDeck["brand"];
  slide: Slide;
  theme: SlideDeck["theme"];
  index: number;
  total: number;
  lang: Lang;
};
type Props = {
  deck: SlideDeck;
  index: number;
  lang: Lang;
  disabled: boolean;
  onChange: (deck: SlideDeck, index?: number) => void;
  onSelect: (index: number) => void;
  onRevise: (instruction: string) => void;
  onInstructionChange?: () => void;
  designGoal?: string;
};
const layouts = {
  cover: ["封面", "Cover"],
  brief: ["要点", "Brief"],
  flow: ["流程", "Flow"],
  compare: ["对照", "Compare"],
  action: ["行动", "Actions"],
};
const layoutKeys = Object.keys(layouts) as (keyof typeof layouts)[];
const num = (n: number) => String(n).padStart(2, "0");
const imageLimit = 1_500_000;
const totalLimit = 6_000_000;
const imageURL = /^data:image\/(?:png|jpeg);base64,/;
function imageSize(image: string) {
  if (!image) return 0;
  const padding = image.endsWith("==") ? 2 : image.endsWith("=") ? 1 : 0;
  return Math.floor((image.length - image.indexOf(",") - 1) * 0.75) - padding;
}

// Match the native exporter's geometry and line budget. Office fonts can reflow text.
function fontPoints(
  text: string,
  width: number,
  height: number,
  limit: number,
) {
  const widths = text
    .split("\n")
    .map((line) =>
      Array.from(line).reduce(
        (sum, c) =>
          sum +
          (/[\u2e80-\u9fff\uac00-\ud7ff\uff01-\uff60MW@%]/.test(c) ||
          c.length > 1
            ? 1.04
            : ".,:;! iljtfr".includes(c)
              ? 0.38
              : 0.75),
        0,
      ),
    );
  const length = Math.max(...widths);
  let pt = limit;
  if (length * pt >= 0.95 * width && length * pt <= 1.2 * width && pt >= 16)
    pt = Math.max(14, Math.floor((0.94 * width) / length));
  while (
    pt > 7 &&
    widths.reduce(
      (sum, w) => sum + 1 + Math.floor((w * pt) / (width * 0.93)),
      0,
    ) *
      pt *
      1.32 >
      height
  )
    pt--;
  return pt;
}
function sizeFor(text: string, width: number, height: number, limit: number) {
  return (fontPoints(text, width, height, limit) / 9.6).toFixed(3) + "cqw";
}
export function chartNotesFont(body: string[]) {
  const lines = body.filter((line) => line.trim());
  return Math.min(
    16,
    ...lines.map((line) => fontPoints(line, 254, 351 / lines.length - 10, 16)),
  );
}
function bounds(x: number, y: number, w: number, h: number) {
  return {
    left: x / 9.6 + "%",
    top: y / 5.4 + "%",
    width: w / 9.6 + "%",
    height: h / 5.4 + "%",
  };
}
function clean(text: string) {
  return text
    .split(/[\r\n]+/)
    .map((line) => line.trim())
    .filter(Boolean)
    .join("\n");
}

/** Same in-memory content for full slides, comparison cards, and thumbnails. */
export function SlidePreview({ brand, ...props }: Preview) {
  if (!brand) return <SlideCanvas {...props} />;
  const { paper, ink, accent, graphics = [] } = brand;
  const logo =
    brand.logo && imageURL.test(brand.logo.image) ? brand.logo : null;
  const dark = relativeLuminance(paper) < relativeLuminance(ink);
  const blend = (other: string, weight: number) =>
    "#" +
    [0, 2, 4]
      .map((k) => {
        const a = parseInt(paper.slice(k, k + 2), 16),
          b = parseInt(other.slice(k, k + 2), 16);
        return Math.round((a * (100 - weight) + b * weight) / 100)
          .toString(16)
          .padStart(2, "0");
      })
      .join("");
  function contrast(a: string, b: string) {
    const first = relativeLuminance(a) + 0.05,
      second = relativeLuminance(b) + 0.05;
    return Math.max(first, second) / Math.min(first, second);
  }
  const secondary = blend(ink, 69).slice(1);
  const tint = blend(accent, 10).slice(1);
  const font = (latin: string, ea: string) =>
    [latin, ea].map((s) => JSON.stringify(s)).join(",") + ",sans-serif";
  const tokens = {
    "--bp": "#" + paper,
    "--b-light": "#" + (dark ? ink : paper),
    "--b-dark": "#" + (dark ? paper : ink),
    "--bi": "#" + ink,
    "--ba": "#" + accent,
    "--bf":
      "#" +
      (contrast(ink, tint) >= 4.5 && contrast(accent, tint) >= 4.5
        ? tint
        : paper),
    "--br": blend(ink, 24),
    "--bs": "#" + (contrast(paper, secondary) >= 4.5 ? secondary : ink),
    "--b-heading": font(brand.headingLatin, brand.heading),
    "--b-body": font(brand.bodyLatin, brand.body),
  } as CSSProperties;
  return (
    <span
      className={styles.branded}
      data-logo={!!logo}
      data-graphics={graphics.length > 0}
      style={tokens}
    >
      {graphics.length > 0 && (
        <svg
          aria-hidden="true"
          className={styles.masterGraphics}
          viewBox="0 0 960 540"
        >
          {graphics.map(({ x, y, w, h, color, shape, layer }, i) =>
            shape === "ellipse" ? (
              <ellipse
                key={i}
                data-layer={layer}
                fill={"#" + color}
                cx={x + w / 2}
                cy={y + h / 2}
                rx={w / 2}
                ry={h / 2}
              />
            ) : (
              <rect
                key={i}
                data-layer={layer}
                fill={"#" + color}
                x={x}
                y={y}
                width={w}
                height={h}
                rx={shape === "roundRect" ? Math.min(w, h) / 6 : 0}
              />
            ),
          )}
        </svg>
      )}
      <SlideCanvas {...props} />
      {logo && (
        <span
          aria-hidden="true"
          className={styles.masterSymbol}
          style={{
            ...bounds(logo.x, logo.y, logo.w, logo.h),
            backgroundImage: 'url("' + logo.image + '")',
          }}
        />
      )}
    </span>
  );
}
function SlideCanvas({ slide, theme, index, total, lang }: Preview) {
  const image = imageURL.test(slide.image) ? slide.image : "";
  if (slide.chart) {
    const chart = slide.chart;
    const title = clean(slide.title);
    const caption = chartTitle(chart);
    const noteFont = chartNotesFont(slide.body);
    const notes = slide.body.map(clean).filter(Boolean);
    const source = clean(slide.source);
    return (
      <span
        className={styles.preview}
        data-theme={theme}
        data-layout="chart"
        role="img"
        aria-label={[
          lang === "zh" ? "第 " + (index + 1) + " 页" : "Slide " + (index + 1),
          title,
          caption,
          ...chart.points.map((p) => p.label + " " + p.value),
          ...notes,
          source,
        ]
          .filter(Boolean)
          .join(" · ")}
      >
        <span
          style={{
            position: "absolute",
            ...bounds(36, 27, 5, 30),
            background: "var(--key)",
          }}
        />
        <span
          className={styles.heading}
          style={{
            ...bounds(53, 14, 868, 56),
            fontSize: sizeFor(title, 868, 56, 30),
          }}
        >
          {title}
        </span>
        <span
          className={styles.heading}
          style={{
            ...bounds(40, 69, 572, 40),
            fontSize: sizeFor(caption, 572, 40, 17),
          }}
        >
          {caption}
        </span>
        <ChartPlot chart={chart} />
        {notes.length > 0 && (
          <span
            className={chartStyles.aside}
            style={bounds(640, 95, 284, 371)}
          />
        )}
        {notes.map((line, i) => {
          const row = 351 / notes.length;
          return (
            <span
              key={i}
              className={chartStyles.note}
              style={{
                ...bounds(655, 105 + i * row, 254, row),
                fontSize: (noteFont / 9.6).toFixed(3) + "cqw",
              }}
            >
              {line}
            </span>
          );
        })}
        <span className={styles.folio} style={bounds(36, 491, 888, 46)}>
          <span style={{ fontSize: sizeFor(source, 786, 40, 11) }}>
            {source}
          </span>
          <span style={{ color: "var(--key)", fontWeight: 700 }}>
            {num(index + 1)} / {num(total)}
          </span>
        </span>
      </span>
    );
  }
  if (
    !image &&
    (isCraftLayout(slide.layout) ||
      (slide.layout === "compare" && prepareCraft({ slide, index, total })))
  ) {
    return (
      <CraftPreview
        slide={slide}
        theme={theme}
        index={index}
        total={total}
        lang={lang}
      />
    );
  }
  const cover = slide.layout === "cover";
  const flow = slide.layout === "flow" && !image;
  const numbered = !image && slide.layout === "action";
  const lines = slide.body.map(clean).filter(Boolean);
  const count = lines.length;
  const double =
    !image &&
    ((slide.layout === "compare" && count > 1) ||
      (slide.layout === "brief" && count > 3));
  const title = clean(slide.title);
  const source = clean(slide.source);
  const titleW = cover ? (image ? 450 : 612) : 864;
  const titleH = cover ? 110 : 80;
  function rows(
    items: string[],
    x: number,
    y: number,
    w: number,
    h: number,
    start = 0,
    compare = false,
  ) {
    const height = h / items.length;
    const offset = compare ? 0 : numbered ? 80 : 43;
    return (
      <span
        className={styles.lines}
        data-inverse={compare && start > 0}
        style={bounds(x, y, w, h)}
      >
        {items.map((item, i) => (
          <span className={styles.point} key={i}>
            {!compare && (
              <span className={numbered ? styles.number : styles.dot}>
                {num(start + i + 1)}
              </span>
            )}
            <span
              style={{ fontSize: sizeFor(item, w - offset, height - 1, 23) }}
            >
              {item}
            </span>
          </span>
        ))}
      </span>
    );
  }
  function steps() {
    const cols = Math.min(3, count);
    const w = (864 - (cols - 1) * 32) / cols;
    const h = count > 3 ? 149 : 331;
    return lines.map((item, i) => {
      const col = i < 3 ? i : 5 - i;
      const x = 48 + col * (w + 32);
      const y = i < 3 ? 141 : 322;
      const arrow =
        i === count - 1 ? "" : i < 2 ? "right" : i === 2 ? "down" : "left";
      return (
        <span
          key={i}
          className={styles.step}
          data-arrow={arrow}
          style={bounds(x, y, w, h)}
        >
          <span>{num(i + 1)}</span>
          <span style={{ fontSize: sizeFor(item, w - 26, h - 52, 21) }}>
            {item}
          </span>
        </span>
      );
    });
  }
  function content() {
    if (!count) return null;
    if (cover)
      return lines.map((item, i) => {
        const height = lines.every((x) => x.length < 25)
          ? Math.min(58, 238 / count)
          : 238 / count;
        return (
          <span
            key={i}
            className={i === 0 ? styles.subtitle : styles.coverLine}
            style={{
              ...bounds(48, 226 + i * height, titleW, height),
              fontSize: sizeFor(item, titleW, height, i === 0 ? 24 : 20),
            }}
          >
            {item}
          </span>
        );
      });
    if (flow) return steps();
    if (double) {
      const split = Math.ceil(count / 2);
      return (
        <>
          {slide.layout === "compare" && (
            <>
              <span
                className={styles.compareLeft}
                style={bounds(48, 141, 419, 331)}
              />
              <span
                className={styles.compareRight}
                style={bounds(493, 141, 419, 331)}
              />
            </>
          )}
          {slide.layout === "compare"
            ? rows(lines.slice(0, split), 68, 156, 379, 301, 0, true)
            : rows(lines.slice(0, split), 48, 141, 419, 331)}
          {slide.layout === "compare"
            ? rows(lines.slice(split), 513, 156, 379, 301, split, true)
            : rows(lines.slice(split), 493, 141, 419, 331, split)}
        </>
      );
    }
    return rows(lines, 48, 141, image ? 460 : 864, 331);
  }
  return (
    <span
      className={styles.preview}
      data-theme={theme}
      data-layout={slide.layout}
      role="img"
      aria-label={[
        lang === "zh" ? "第 " + (index + 1) + " 页" : "Slide " + (index + 1),
        title,
        ...lines,
        source,
      ]
        .filter(Boolean)
        .join(" · ")}
    >
      <span className={styles.rule} />
      {cover && !image && <CoverIllustration />}
      <span
        className={styles.heading}
        style={{
          ...bounds(48, cover ? (image ? 65 : 100) : 52, titleW, titleH),
          fontSize: sizeFor(title, titleW, titleH, cover ? 44 : 34),
        }}
      >
        {title}
      </span>
      {content()}
      {image && (
        // In-memory PNG/JPEG only. The original image is never sent to an image optimizer.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          className={styles.visual}
          alt=""
          src={image}
          style={bounds(
            534,
            slide.layout === "cover" ? 65 : 141,
            378,
            slide.layout === "cover" ? 407 : 331,
          )}
        />
      )}
      <span className={styles.folio}>
        <span style={{ fontSize: sizeFor(source, 768, 42, 12) }}>{source}</span>
        <span>
          {num(index + 1)} / {num(total)}
        </span>
      </span>
    </span>
  );
}

function ImagePicker({ deck, index, lang, disabled, onChange }: Props) {
  const slide = deck.slides[index];
  const zh = lang === "zh";
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const request = useRef<AbortController | null>(null);
  // Reordering, undo and locking must invalidate an outstanding image read.
  useEffect(() => {
    const control = new AbortController();
    request.current = control;
    return () => control.abort();
  }, [deck, index, disabled]);
  async function attach(file: File) {
    const control = request.current;
    if (!control || control.signal.aborted) return;
    setError("");
    if (
      !["image/png", "image/jpeg"].includes(file.type) ||
      !file.size ||
      file.size > imageLimit
    ) {
      setError(
        zh
          ? "请使用不超过 1.5 MB 的 PNG 或 JPEG。"
          : "Choose a PNG or JPEG up to 1.5 MB.",
      );
      return;
    }
    if (
      deck.slides.reduce(
        (n, s, i) => (i === index ? n : n + imageSize(s.image)),
        file.size,
      ) > totalLimit
    ) {
      setError(
        zh ? "所有图片合计不能超过 6 MB。" : "The deck image limit is 6 MB.",
      );
      return;
    }
    setLoading(true);
    try {
      const url = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = reader.onabort = () => reject();
        reader.onload = () => resolve(String(reader.result));
        reader.readAsDataURL(file);
      });
      if (control.signal.aborted) return;
      // file.type may be inferred solely from the extension. Check the encoded
      // PNG/JPEG signature before decoding. The server also verifies the whole file.
      if (
        !url.startsWith(
          file.type === "image/png"
            ? "data:image/png;base64,iVBORw0KGgo"
            : "data:image/jpeg;base64,/9j/",
        )
      )
        throw new Error();
      const img = new Image();
      img.src = url;
      await img.decode();
      if (control.signal.aborted) return;
      const { naturalWidth: w, naturalHeight: h } = img;
      if (!w || !h || Math.max(w, h) > 8192 || w * h > 16_000_000) {
        setError(
          zh
            ? "请将图片缩小至 1600 万像素以内，长边不超过 8192 像素。"
            : "Resize to at most 16 MP and 8,192 pixels on the longest edge.",
        );
        return;
      }
      onChange({
        ...deck,
        slides: deck.slides.map((s, i) =>
          i === index ? { ...s, image: url } : s,
        ),
      });
    } catch {
      if (!control.signal.aborted)
        setError(
          zh
            ? "无法读取这张图片，原图已保留。"
            : "Unable to read this image. The original is unchanged.",
        );
    } finally {
      setLoading(false);
    }
  }
  return (
    <>
      <label className={styles.field}>
        {slide.image
          ? zh
            ? "替换配图"
            : "Replace image"
          : zh
            ? "添加配图"
            : "Add image"}
        <input
          type="file"
          disabled={disabled || loading || slide.locked}
          accept="image/png,image/jpeg"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) void attach(file);
          }}
        />
      </label>
      <span className={styles.hint}>
        {zh
          ? "PNG 或 JPEG，单图 ≤ 1.5 MB。加入图片后自动切换到左文右图，移除后恢复原版式。"
          : "PNG or JPEG up to 1.5 MB. Adding an image moves text to the left. Remove the image to restore the layout."}
      </span>
      {loading && (
        <span role="status">{zh ? "读取中…" : "Reading image…"}</span>
      )}
      {error && (
        <span className={styles.error} role="alert">
          {error}
        </span>
      )}
      {slide.image && (
        <button
          type="button"
          disabled={disabled || loading || slide.locked}
          onClick={() => {
            setError("");
            onChange({
              ...deck,
              slides: deck.slides.map((s, i) =>
                i === index ? { ...s, image: "" } : s,
              ),
            });
          }}
        >
          {zh ? "移除配图" : "Remove image"}
        </button>
      )}
    </>
  );
}

function EditFields(props: Props) {
  const { deck, index, lang, disabled, onChange } = props;
  const [panel, setPanel] = useState<"copy" | "notes" | "image">("copy");
  const slide = deck.slides[index];
  const t = (zh: string, en: string) => (lang === "zh" ? zh : en);
  const patch = (changes: Partial<Slide>) => {
    if (!disabled && !slide.locked)
      onChange({
        ...deck,
        slides: deck.slides.map((s, i) =>
          i === index ? { ...s, ...changes } : s,
        ),
      });
  };
  const craft =
    !slide.chart && !slide.image && isCraftLayout(slide.layout)
      ? slide.layout
      : null;
  const frame =
    craft && prepareCraft({ slide, index, total: deck.slides.length });
  const reason = frame && designReason(frame.key, lang);
  const treatments: ("auto" | keyof typeof variants)[] = ["auto", "focus"];
  if (
    craft === "evidence" &&
    slide.body.filter((row) => row.trim()).length === 3
  ) {
    treatments.push("columns", "sectionLight", "sectionDark");
  }
  const addPoint = () => {
    const body = [...slide.body];
    const filled = body.flatMap((row, i) => (row.trim() ? [i] : []));
    const at =
      craft && filled.length >= 4 && !frame?.key.endsWith("-4-0")
        ? filled.at(-1)!
        : body.length;
    body.splice(at, 0, "");
    patch({ body });
  };
  const fields = [
    ["copy", t("内容", "Content")],
    ["notes", t("讲稿与依据", "Notes & sources")],
    ["image", t("配图", "Image")],
  ] as const;
  return (
    <div className={styles.inspector}>
      <div
        className={styles.tabs}
        role="group"
        aria-label={t("编辑区域", "Editing tools")}
      >
        {fields.map(([id, label]) => (
          <button
            type="button"
            key={id}
            aria-pressed={panel === id}
            onClick={() => setPanel(id)}
          >
            {label}
          </button>
        ))}
      </div>
      <fieldset className={styles.fields} disabled={disabled || slide.locked}>
        {slide.locked && (
          <span className={styles.hint}>
            {t(
              "本页已锁定。解锁后可编辑。",
              "This slide is locked. Unlock to edit.",
            )}
          </span>
        )}
        {panel === "copy" && (
          <>
            <label className={styles.field}>
              {t("本页标题", "Slide title")}
              <textarea
                rows={2}
                maxLength={96}
                value={slide.title}
                onChange={(e) => patch({ title: e.target.value })}
              />
            </label>
            <div className={styles.row}>
              <span>
                {slide.chart
                  ? t("图旁说明", "Chart notes")
                  : t("正文", "Points")}{" "}
                <small>{slide.body.length} / 6</small>
              </span>
              <button
                type="button"
                disabled={slide.body.length >= 6}
                onClick={addPoint}
              >
                <CommercialIcon name="plus" size={15} />
                {t("添加要点", "Add point")}
              </button>
            </div>
            {((craft === "journey" &&
              frame &&
              /^(returnBranch|exceptionRow|conditionList)-/.test(frame.key)) ||
              (craft === "evidence" &&
                (slide.treatment ||
                  prepareCraft({
                    slide: { ...slide, treatment: "focus" },
                    index,
                    total: deck.slides.length,
                  })?.key.startsWith("focus-")))) && (
              <div
                role="group"
                className={styles.tabs}
                aria-label={t("页面构图", "Composition")}
              >
                {treatments.map((style) => (
                  <button
                    type="button"
                    key={style}
                    aria-label={
                      style !== "auto" && craft === "evidence"
                        ? t(
                            "切换至" + variants[style][0],
                            "Switch to " + variants[style][1],
                          )
                        : undefined
                    }
                    disabled={
                      style !== "auto" &&
                      craft === "evidence" &&
                      !prepareCraft({
                        slide: { ...slide, treatment: style },
                        index,
                        total: deck.slides.length,
                      })
                    }
                    aria-pressed={(slide.treatment ?? "auto") === style}
                    onClick={() =>
                      patch({
                        treatment: style === "auto" ? undefined : style,
                      })
                    }
                  >
                    {style === "auto"
                      ? t("按内容排版", "Automatic")
                      : craft === "journey"
                        ? t("步骤清单", "Step list")
                        : variants[style][lang === "zh" ? 0 : 1]}
                  </button>
                ))}
              </div>
            )}
            {slide.treatment &&
              !treatments.includes(slide.treatment) &&
              craft === "evidence" && (
                <span className={styles.hint}>
                  {t(
                    "此构图需要三条非空正文，当前按内容排版。",
                    "This layout needs three nonempty items. Using automatic layout for now.",
                  )}
                </span>
              )}
            {craft && !frame && (
              <span className={styles.hint}>
                {t(
                  "当前内容无法放入所选构图，已按普通要点预览。请精简长行或拆页。",
                  "This composition does not fit. Showing a brief instead. Shorten long lines or split the slide.",
                )}
              </span>
            )}
            {reason && <span className={styles.hint}>{reason}</span>}
            {craft ? (
              <CompositionRows
                lang={lang}
                body={slide.body}
                layout={craft}
                onChange={(body) => patch({ body })}
              />
            ) : (
              slide.body.map((line, i) => {
                const label =
                  !slide.chart && slide.layout === "cover" && i === 0
                    ? t("副标题", "Subtitle")
                    : t("要点 ", "Point ") + (i + 1);
                return (
                  <div key={i} className={styles.pointRow}>
                    <textarea
                      aria-label={label}
                      placeholder={label}
                      rows={2}
                      maxLength={140}
                      value={line}
                      onChange={(e) =>
                        patch({
                          body: slide.body.map((x, j) =>
                            i === j ? e.target.value : x,
                          ),
                        })
                      }
                    />
                    <button
                      type="button"
                      aria-label={t("删除", "Remove ") + label}
                      title={t("删除", "Remove ") + label}
                      onClick={() =>
                        patch({ body: slide.body.filter((_, j) => i !== j) })
                      }
                    >
                      <CommercialIcon name="close" size={15} />
                    </button>
                  </div>
                );
              })
            )}
            {slide.layout === "compare" && !slide.image && !slide.chart && (
              <span className={styles.hint}>
                {t(
                  "要点依次填入左栏和右栏，奇数项时左栏多一条。",
                  "Points fill the left column first, then the right.",
                )}
              </span>
            )}
          </>
        )}
        {panel === "notes" && (
          <>
            <label className={styles.field}>
              {t("演讲备注", "Speaker notes")}
              <textarea
                rows={7}
                maxLength={1800}
                value={slide.notes}
                placeholder={t(
                  "这页要讲清什么？听众可能追问什么？",
                  "What matters here? What might they ask?",
                )}
                onChange={(e) => patch({ notes: e.target.value })}
              />
            </label>
            <label className={styles.field}>
              {t("页脚依据", "Source in footer")}
              <textarea
                rows={3}
                maxLength={280}
                value={slide.source}
                placeholder={t(
                  "可回查的文件名、页码或链接",
                  "Document title, page number or link",
                )}
                onChange={(e) => patch({ source: e.target.value })}
              />
            </label>
            <span className={styles.hint}>
              {t(
                "备注按需导出，出处随页面展示，请在对外分享前复核。",
                "Notes are optional on export. Sources appear on the slide. Review both before sharing.",
              )}
            </span>
          </>
        )}
        {panel === "image" &&
          (slide.chart ? (
            <span className={styles.hint}>
              {t(
                "本页正在使用图表。在「编辑图表」中移除后即可添加图片。",
                "Remove the chart in Edit chart before adding an image.",
              )}
            </span>
          ) : (
            <ImagePicker key={index} {...props} />
          ))}
      </fieldset>
    </div>
  );
}

function PagePrompt({
  lang,
  disabled,
  onRevise,
  onInstructionChange,
}: Pick<Props, "lang" | "disabled" | "onRevise" | "onInstructionChange">) {
  const [instruction, set] = useState("");
  const zh = lang === "zh";
  const apply = () => {
    if (instruction.trim() && !disabled) onRevise(instruction.trim());
  };
  return (
    <div className={styles.request}>
      <textarea
        rows={2}
        disabled={disabled}
        maxLength={1600}
        value={instruction}
        aria-label={zh ? "单页修改意见" : "Revision for this slide"}
        placeholder={
          zh
            ? "例如，将本页改成三步流程，保留原文中的数字"
            : "Try “Turn this slide into a three-step flow and keep all figures”"
        }
        onChange={(e) => {
          onInstructionChange?.();
          set(e.target.value);
        }}
        onKeyDown={(e) => {
          if (
            (e.metaKey || e.ctrlKey) &&
            e.key === "Enter" &&
            !e.nativeEvent.isComposing
          ) {
            e.preventDefault();
            apply();
          }
        }}
      />
      <button
        className={styles.apply}
        type="button"
        disabled={disabled || !instruction.trim()}
        onClick={apply}
      >
        <CommercialIcon name="spark" size={16} />
        {zh ? "只改本页" : "Revise slide"}
      </button>
    </div>
  );
}

export function SlidesEditor(props: Props) {
  const { deck, index, lang, disabled, onChange, onSelect, onRevise } = props;
  const [remove, setRemove] = useState<Slide | null>(null);
  const strip = useRef<HTMLDivElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const t = (zh: string, en: string) => (lang === "zh" ? zh : en);
  const total = deck.slides.length;
  const slide = deck.slides[index];
  const theme = deck.theme;
  useEffect(() => {
    const bar = strip.current;
    const tab = bar?.querySelector<HTMLButtonElement>(
      'button[aria-current="page"]',
    );
    // Scroll only the filmstrip, never the surrounding project.
    if (!bar || !tab) return;
    const left = tab.offsetLeft;
    if (
      left < bar.scrollLeft ||
      left + tab.offsetWidth > bar.scrollLeft + bar.clientWidth
    )
      bar.scrollLeft = Math.max(
        0,
        left - (bar.clientWidth - tab.offsetWidth) / 2,
      );
  }, [index, total]);
  if (!slide) return null;
  const preview = { theme, slide, index, total, lang, brand: deck.brand };
  const full = total >= 32;
  const copyOverflow =
    deck.slides.reduce(
      (n, s) => n + imageSize(s.image),
      imageSize(slide.image),
    ) > totalLimit;
  const patch = (updates: Partial<Slide>) =>
    onChange({
      ...deck,
      slides: deck.slides.map((s, i) =>
        i === index ? { ...s, ...updates } : s,
      ),
    });
  const select = (i: number) => {
    if (!disabled && i >= 0 && i < total) {
      setRemove(null);
      onSelect(i);
    }
  };
  function insert(duplicate: boolean) {
    if (full || disabled || (duplicate && copyOverflow)) return;
    const created: Slide = duplicate
      ? { ...slide, body: [...slide.body], locked: false }
      : {
          title: t("新页面", "New slide"),
          layout: "brief",
          body: [""],
          notes: "",
          source: "",
          locked: false,
          image: "",
        };
    const slides = [...deck.slides];
    slides.splice(index + 1, 0, created);
    setRemove(null);
    onChange({ ...deck, slides }, index + 1);
  }
  function move(by: number) {
    if (disabled || index + by < 0 || index + by >= total) return;
    const slides = [...deck.slides];
    slides.splice(index, 1);
    slides.splice(index + by, 0, slide);
    setRemove(null);
    onChange({ ...deck, slides }, index + by);
  }
  function confirmDelete() {
    if (total <= 1 || disabled || slide.locked || remove !== slide) return;
    setRemove(null);
    onChange(
      { ...deck, slides: deck.slides.filter((_, i) => i !== index) },
      Math.min(index, total - 2),
    );
  }
  const buttons = (
    <>
      <button
        type="button"
        aria-label={t("上一页", "Previous slide")}
        disabled={disabled || index === 0}
        onClick={() => select(index - 1)}
      >
        <CommercialIcon
          name="chevron"
          size={17}
          style={{ transform: "rotate(180deg)" }}
        />
      </button>
      <span aria-live="polite">
        {num(index + 1)} / {num(total)}
      </span>
      <button
        type="button"
        aria-label={t("下一页", "Next slide")}
        disabled={disabled || index === total - 1}
        onClick={() => select(index + 1)}
      >
        <CommercialIcon name="chevron" size={17} />
      </button>
    </>
  );
  return (
    <section
      className={styles.editor}
      aria-label={t("逐页编辑", "Slide editor")}
    >
      <div className={styles.tools}>
        <div className={styles.nav}>
          {buttons}
          <button
            type="button"
            className={styles.expand}
            onClick={() => dialog.current?.showModal()}
            aria-label={t("放大预览", "Enlarge preview")}
            title={t("放大预览", "Enlarge preview")}
          >
            <CommercialIcon name="focus" size={17} />
          </button>
        </div>
        <div className={styles.actions}>
          <button
            type="button"
            disabled={disabled || full}
            onClick={() => insert(false)}
          >
            <CommercialIcon name="plus" size={15} />
            {t("加页", "Add")}
          </button>
          <button
            type="button"
            disabled={disabled || full || copyOverflow}
            onClick={() => insert(true)}
          >
            <CommercialIcon name="copy" size={15} />
            {t("复制", "Duplicate")}
          </button>
          <button
            type="button"
            disabled={disabled || index === 0}
            onClick={() => move(-1)}
          >
            {t("前移", "Move back")}
          </button>
          <button
            type="button"
            disabled={disabled || index === total - 1}
            onClick={() => move(1)}
          >
            {t("后移", "Move forward")}
          </button>
          <button
            type="button"
            disabled={disabled}
            aria-pressed={slide.locked}
            onClick={() => {
              setRemove(null);
              patch({ locked: !slide.locked });
            }}
          >
            <CommercialIcon name="quality" size={15} />
            {slide.locked ? t("解锁", "Unlock") : t("锁定", "Lock")}
          </button>
          <button
            type="button"
            disabled={disabled || slide.locked || total === 1}
            onClick={() => setRemove(slide)}
          >
            {t("删页", "Delete")}
          </button>
        </div>
      </div>
      {remove === slide && !slide.locked && (
        <div
          className={styles.confirm}
          role="group"
          aria-label={t("删除此页", "Delete slide")}
        >
          <span>
            {t(
              "确认删除第 " + (index + 1) + " 页？",
              "Delete slide " + (index + 1) + "?",
            )}
          </span>
          <button type="button" onClick={() => setRemove(null)}>
            {t("取消", "Cancel")}
          </button>
          <button
            type="button"
            disabled={disabled}
            className={styles.danger}
            onClick={confirmDelete}
          >
            {t("确认删除", "Confirm deletion")}
          </button>
        </div>
      )}
      {full && (
        <span className={styles.hint}>
          {t("已达 32 页上限。", "Maximum of 32 slides reached.")}
        </span>
      )}
      {copyOverflow && !full && (
        <span className={styles.hint}>
          {t(
            "复制本页会超过图片总量 6 MB。",
            "Duplicating this slide would exceed 6 MB of images.",
          )}
        </span>
      )}
      <div
        className={styles.strip}
        ref={strip}
        role="group"
        aria-label={t("页面缩略图", "Slide thumbnails")}
      >
        {deck.slides.map((s, i) => {
          const label = [
            t("第 " + (i + 1) + " 页", "Slide " + (i + 1)),
            s.title,
            s.locked ? t("已锁定", "Locked") : "",
          ]
            .filter(Boolean)
            .join(" · ");
          return (
            <button
              key={i}
              type="button"
              disabled={disabled}
              title={label}
              aria-label={label}
              aria-current={index === i ? "page" : undefined}
              tabIndex={index === i ? 0 : -1}
              onClick={() => select(i)}
              onKeyDown={(e) => {
                const target = (
                  {
                    ArrowLeft: i - 1,
                    ArrowRight: i + 1,
                    Home: 0,
                    End: total - 1,
                  } as Record<string, number>
                )[e.key];
                if (
                  typeof target === "number" &&
                  target >= 0 &&
                  target < total
                ) {
                  e.preventDefault();
                  select(target);
                  strip.current
                    ?.querySelectorAll("button")
                    [target]?.focus({ preventScroll: true });
                }
              }}
            >
              <SlidePreview {...preview} slide={s} index={i} />
              <span className={styles.slideNumber}>
                {num(i + 1)}
                {s.locked && <CommercialIcon name="quality" size={13} />}
              </span>
            </button>
          );
        })}
      </div>

      <div className={styles.work}>
        <div className={styles.stage}>
          <div className={styles.previewBar}>
            {slide.chart ? (
              <strong>
                {slide.chart.kind === "line"
                  ? t("折线图", "Line chart")
                  : t("柱状图", "Column chart")}
              </strong>
            ) : (
              <>
                <div
                  className={styles.tabs}
                  role="group"
                  aria-label={t("页面版式", "Layout")}
                >
                  {layoutKeys.map((key) => (
                    <button
                      key={key}
                      type="button"
                      aria-pressed={slide.layout === key}
                      disabled={disabled || slide.locked}
                      onClick={() =>
                        patch({ layout: key, treatment: undefined })
                      }
                    >
                      {layouts[key][lang === "zh" ? 0 : 1]}
                    </button>
                  ))}
                </div>
                <CompositionPicker
                  key={index}
                  designGoal={props.designGoal}
                  slide={slide}
                  index={index}
                  lang={lang}
                  disabled={disabled}
                  preview={(candidate) => (
                    <SlidePreview {...preview} slide={candidate} />
                  )}
                  onApply={(layout) => patch({ layout, treatment: undefined })}
                />
              </>
            )}
            <ChartPicker
              key={"chart-" + index}
              slide={slide}
              lang={lang}
              disabled={disabled}
              dense={chartNotesFont(slide.body) < 10}
              onApply={(chart) => patch({ chart })}
              preview={(chart) => (
                <SlidePreview {...preview} slide={{ ...slide, chart }} />
              )}
            />
          </div>
          <div className={styles.canvas}>
            <SlidePreview {...preview} />
          </div>
          <span className={styles.hint}>
            {slide.chart
              ? t(
                  "图表数据单独编辑。移除图表后恢复原版式。",
                  "Edit chart data separately. Remove the chart to restore the previous layout.",
                )
              : slide.image
                ? t(
                    "当前使用图文版式，移除配图后可添加图表或恢复所选版式。",
                    "Remove the image to add a chart or restore the selected layout.",
                  )
                : t(
                    "版式预览 · 导出后请在演示软件中确认换行。",
                    "Layout preview · Check line breaks in your presentation app.",
                  )}
          </span>
          {slide.chart && chartNotesFont(slide.body) < 10 && (
            <span role="alert" className={styles.error}>
              {t(
                "图旁说明过密，导出前请精简长段落或将部分内容移入讲稿。",
                "Shorten chart notes or move longer text to speaker notes before export.",
              )}
            </span>
          )}
          <PagePrompt
            key={index + "-" + total}
            lang={lang}
            disabled={disabled || slide.locked}
            onRevise={onRevise}
            onInstructionChange={props.onInstructionChange}
          />
        </div>
        <EditFields {...props} />
      </div>
      <dialog
        ref={dialog}
        className={styles.dialog}
        aria-label={t("放大预览", "Enlarged preview")}
        onKeyDown={(e) => {
          if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
            e.preventDefault();
            select(index + (e.key === "ArrowLeft" ? -1 : 1));
          }
        }}
      >
        <div className={styles.row}>
          <div className={styles.nav}>{buttons}</div>
          <button
            type="button"
            aria-label={t("关闭预览", "Close preview")}
            onClick={() => dialog.current?.close()}
          >
            <CommercialIcon name="close" size={18} />
          </button>
        </div>
        <div className={styles.zoom}>
          <SlidePreview {...preview} />
        </div>
      </dialog>
    </section>
  );
}
