"use client";

import { useMemo, useState } from "react";
import { audiences, type Audience } from "./slides-audience";
import { directSlide, type Direction } from "./slides-director";
import { SlidePreview } from "./slides-editor";
import type { LocalStyle } from "./slides-learning";
import type { Slide, SlideDeck } from "./slides-types";
import css from "./slides-inspection.module.css";

type Props = {
  deck: SlideDeck;
  index: number;
  lang: "zh" | "en";
  audience: Audience;
  goal?: string;
  style?: LocalStyle;
  single: boolean;
  projection: boolean;
  setProjection: (enabled: boolean) => void;
  apply: (deck: SlideDeck, index: number) => void;
  dismiss: () => void;
};

// SlidesInspection dismisses the sheet if its source document or index changes.
// All page-specific choices are transient until a single history commit.
export function DirectorReview({
  deck,
  index,
  lang,
  audience,
  goal,
  style,
  single,
  projection,
  setProjection,
  apply,
  dismiss,
}: Props) {
  const t = (zh: string, en: string) => (lang === "zh" ? zh : en);
  const pages = useMemo(
    () =>
      deck.slides.flatMap((_, i) => {
        if (single && index !== i) return [];
        const plan = directSlide(
          deck,
          i,
          lang,
          audience,
          goal,
          style,
          projection,
        );
        return plan ? [plan] : [];
      }),
    [deck, index, lang, audience, goal, style, single, projection],
  );
  const [manual, setManual] = useState(new Map<number, string>());
  const selected = pages.map((page) => {
    const choice = manual.get(page.index);
    if (!choice) return page.suggested;
    return (
      page.choices.find((option) => option.id === choice) ?? page.choices[0]
    );
  });
  const [at, setAt] = useState(() =>
    Math.max(
      0,
      pages.findIndex((page) => page.index === index),
    ),
  );
  if (!pages.length) return null;
  const page = pages[at];
  const original = deck.slides[page.index];
  const chosen = selected[at];
  const originalAt = (i: number) => deck.slides[pages[i].index];
  const changes = selected.filter(
    ({ slide }, i) => slide !== originalAt(i),
  ).length;
  const preview = (slide: Slide) => (
    <SlidePreview
      slide={slide}
      lang={lang}
      brand={deck.brand}
      theme={deck.theme}
      index={page.index}
      total={deck.slides.length}
    />
  );
  function select(option: Direction) {
    setManual((previous) => new Map(previous).set(page.index, option.id));
  }
  function accept(onlyHere: boolean) {
    const slides = [...deck.slides];
    pages.forEach(({ index }, i) => {
      if (!onlyHere || at === i) slides[index] = selected[i].slide;
    });
    apply({ ...deck, slides }, page.index);
  }
  return (
    <>
      <div className={css.scroller}>
        <div className={css.switcher}>
          {!single && (
            <select
              aria-label={t("切换选版页面", "Slide under review")}
              value={at}
              onChange={(e) => setAt(Number(e.target.value))}
            >
              {pages.map(({ index }, i) => (
                <option key={index} value={i}>
                  {String(index + 1).padStart(2, "0")} ·{" "}
                  {deck.slides[index].title}
                  {selected[i].slide === originalAt(i)
                    ? ""
                    : t(" 〔已改〕", " (changed)")}
                </option>
              ))}
            </select>
          )}
          {single && (
            <strong>
              {t("第 " + (index + 1) + " 页", "Slide " + (index + 1))}
            </strong>
          )}
          {pages.length > 1 && (
            <>
              <button
                type="button"
                disabled={at === 0}
                onClick={() => setAt(at - 1)}
              >
                {t("上一候选页", "Previous")}
              </button>
              <button
                type="button"
                disabled={at + 1 === pages.length}
                onClick={() => setAt(at + 1)}
              >
                {t("下一候选页", "Next")}
              </button>
            </>
          )}
          <label className={css.inherit}>
            <input
              type="checkbox"
              checked={projection}
              onChange={(e) => setProjection(e.target.checked)}
            />
            {t("投影阅读", "Projection mode")}
          </label>
          <small aria-live="polite">
            {audiences[audience][lang === "zh" ? 0 : 1]}
            {style && t(" · 本地风格", " · Local style")}
            {!single &&
              t(
                " · 拟改 " +
                  changes +
                  " 页，保留 " +
                  (deck.slides.length - changes) +
                  " 页",
                " · " +
                  changes +
                  " changed, " +
                  (deck.slides.length - changes) +
                  " unchanged",
              )}
          </small>
        </div>
        <div className={css.pair + " " + css.compare}>
          <div>
            <h4>{t("当前稿", "Current")}</h4>
            {preview(original)}
          </div>
          <div>
            <h4>
              {t("预览", "Preview")} · {chosen.label}
            </h4>
            {preview(chosen.slide)}
          </div>
        </div>
        <p aria-live="polite">
          {manual.has(page.index)
            ? t(
                "保留手选构图，切换预设不会覆盖本页。",
                "Manual choice preserved. Switching presets will not override this slide.",
              )
            : chosen.reason}
        </p>
        <div
          role="group"
          aria-label={t("本页候选构图", "Layout choices")}
          className={css.variants}
        >
          {page.choices.map((option) => (
            <button
              type="button"
              key={option.id}
              aria-pressed={chosen === option}
              aria-label={option.label}
              onClick={() => select(option)}
            >
              <span aria-hidden="true">{preview(option.slide)}</span>
              {option.label}
              {option === page.suggested && <b>{t("推荐", "Suggested")}</b>}
            </button>
          ))}
        </div>
        {projection && (
          <small>
            {t(
              "本次编辑中，章节采用浅色标题，三项短清单优先并列。手选构图不变，取消勾选可恢复默认推荐。",
              "For this session, use light section headings and columns for three short checks. Manual choices stay. Uncheck to restore default recommendations.",
            )}
          </small>
        )}
        <small>
          {t(
            "按内容和文字容量在本机选版，只改构图。封面、锁定页、图表、配图和空白页保持原样。可用逐页复审核对实际渲染。",
            "Local choices use content and text fit. Covers, locks, charts, images and empty pages stay unchanged. Use Review renders to verify the exported layout.",
          )}
        </small>
      </div>
      <footer>
        <button type="button" onClick={dismiss}>
          {t("取消", "Cancel")}
        </button>
        <button
          type="button"
          className={single ? css.apply : undefined}
          disabled={chosen.slide === original}
          onClick={() => accept(true)}
        >
          {t("仅采用本页", "Apply this slide only")}
        </button>
        {!single && (
          <button
            type="button"
            className={css.apply}
            disabled={!changes}
            onClick={() => accept(false)}
          >
            {t("采用整稿选版", "Apply to deck")}
          </button>
        )}
      </footer>
    </>
  );
}
