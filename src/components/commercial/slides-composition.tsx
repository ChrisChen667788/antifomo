"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ambiguousMetrics, structuredFrame } from "./slides-design-fit";
import { CommercialIcon } from "./icons";
import { isCraftLayout, type CraftLayout, type Slide } from "./slides-types";
import styles from "./slides-editor.module.css";
import design from "./slides-design.module.css";
import {
  directionLabels,
  rankDesigns,
  type DesignLayout,
} from "./slides-design";

const rowLabels = {
  evidence: ["证据", "Evidence"],
  journey: ["步骤", "Step"],
  layers: ["层级", "Layer"],
} as const;

type CompositionProps = {
  slide: Slide;
  index: number;
  lang: "zh" | "en";
  disabled: boolean;
  preview: (slide: Slide) => ReactNode;
  designGoal?: string;
  onApply: (layout: DesignLayout) => void;
};

function LayoutReview({
  slide,
  index,
  lang,
  preview,
  designGoal,
  onApply,
  onDismiss,
}: CompositionProps & { onDismiss: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();
  const zh = lang === "zh";
  const locale = zh ? 0 : 1;
  const directions = rankDesigns(slide, lang, designGoal);
  const [chosen, choose] = useState<DesignLayout>(
    isCraftLayout(slide.layout) ? slide.layout : directions[0].id,
  );
  const [original, showOriginal] = useState(false);
  const current = directions.find((item) => item.id === chosen)!;
  const recommendation = zh ? "推荐" : "Top pick";
  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (node.showModal) node.showModal();
    else node.setAttribute("open", "");
    node
      .querySelector<HTMLButtonElement>('[aria-checked="true"]')
      ?.focus({ preventScroll: true });
    return () => node.close?.();
  }, []);
  const select = (layout: DesignLayout) => {
    choose(layout);
    showOriginal(false);
  };
  return (
    <dialog
      className={styles.composition}
      ref={dialog}
      aria-labelledby={heading}
      onCancel={(e) => {
        e.preventDefault();
        onDismiss();
      }}
    >
      <div className={styles.reviewHead}>
        <div>
          <span>
            {zh ? "第 " + (index + 1) + " 页" : "Slide " + (index + 1)}
          </span>
          <h3 id={heading}>{zh ? "比较版式" : "Compare layouts"}</h3>
        </div>
        <button
          type="button"
          onClick={onDismiss}
          aria-label={zh ? "关闭版式对比" : "Close layout comparison"}
        >
          <CommercialIcon name="close" size={17} />
        </button>
      </div>
      <div className={styles.reviewBody + " " + design.review}>
        <div
          className={styles.choices + " " + design.options}
          role="radiogroup"
          aria-label={zh ? "版式方向" : "Layout options"}
        >
          {directions.map(({ id, reason, available }, i) => (
            <button
              key={id}
              type="button"
              role="radio"
              className={design.option}
              data-fit={available}
              aria-checked={id === chosen}
              aria-label={directionLabels[id][locale]}
              aria-describedby={heading + "-" + id}
              tabIndex={id === chosen ? 0 : -1}
              onClick={() => select(id)}
              onKeyDown={(event) => {
                const n = directions.length;
                const next = (
                  {
                    ArrowRight: (i + 1) % n,
                    ArrowDown: (i + 1) % n,
                    ArrowLeft: (i + n - 1) % n,
                    ArrowUp: (i + n - 1) % n,
                    Home: 0,
                    End: n - 1,
                  } as Record<string, number>
                )[event.key];
                if (typeof next !== "number") return;
                event.preventDefault();
                select(directions[next].id);
                event.currentTarget.parentElement
                  ?.querySelectorAll<HTMLButtonElement>('[role="radio"]')
                  [next]?.focus();
              }}
            >
              <span
                className={styles.mini + " " + design.mini}
                aria-hidden="true"
              >
                {preview({ ...slide, layout: id })}
              </span>
              <span className={styles.choiceText + " " + design.description}>
                <strong>
                  {directionLabels[id][locale]}
                  {id === chosen && <CommercialIcon name="check" size={14} />}
                </strong>
                <span id={heading + "-" + id} className={design.reason}>
                  {i === 0 && <b>{recommendation}</b>}
                  {reason}
                </span>
              </span>
            </button>
          ))}
        </div>
        <div className={styles.proof + " " + design.proof}>
          <div className={styles.proofFrame}>
            {preview(original ? slide : { ...slide, layout: chosen })}
          </div>
          <div className={styles.row}>
            <strong aria-live="polite">
              {original
                ? zh
                  ? "原稿"
                  : "Original"
                : directionLabels[chosen][locale]}
              {!original && directions[0].id === chosen && (
                <span className={design.top}>{recommendation}</span>
              )}
            </strong>
            <button
              type="button"
              onClick={() => showOriginal(!original)}
              disabled={chosen === slide.layout && !original}
            >
              {original
                ? zh
                  ? "返回预览"
                  : "Back to preview"
                : zh
                  ? "查看原稿"
                  : "View original"}
            </button>
          </div>
          <div className={design.advice} aria-live="polite" aria-atomic="true">
            {original ? (
              zh ? (
                "原稿未改动。返回预览后可应用新布局。"
              ) : (
                "The original is unchanged. Return to the preview to apply a layout."
              )
            ) : (
              <>
                <span className={design.compactReason}>{current.reason}</span>
                {current.tradeoff}
              </>
            )}
          </div>
        </div>
      </div>
      <div className={styles.reviewFoot}>
        <span className={styles.hint}>
          {zh
            ? "只调整本页排版，保留文字、出处与讲稿。"
            : "Only the layout of this slide will change."}
        </span>
        <div>
          <button type="button" onClick={onDismiss}>
            {zh ? "保留原稿" : "Keep original"}
          </button>
          <button
            type="button"
            className={styles.apply}
            disabled={original || !current.available || chosen === slide.layout}
            onClick={() => onApply(chosen)}
          >
            {zh ? "应用到本页" : "Apply to slide"}
          </button>
        </div>
      </div>
    </dialog>
  );
}

export function CompositionPicker(props: CompositionProps) {
  const [target, setTarget] = useState<Slide | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const { slide, disabled, lang } = props;
  const zh = lang === "zh";
  const active = isCraftLayout(slide.layout)
    ? directionLabels[slide.layout]
    : null;
  const unavailable =
    disabled || slide.locked || !!slide.image || !!slide.chart;
  const dismiss = () => {
    setTarget(null);
    queueMicrotask(() => trigger.current?.focus({ preventScroll: true }));
  };
  return (
    <>
      <button
        type="button"
        className={styles.compareTrigger}
        aria-haspopup="dialog"
        aria-label={zh ? "比较版式" : "Compare layouts"}
        data-active={!!active && !slide.image && !slide.chart}
        ref={trigger}
        disabled={unavailable}
        onClick={() => setTarget(slide)}
      >
        <CommercialIcon name="board" size={16} />
        {active && !slide.image && !slide.chart && (
          <strong>{active[zh ? 0 : 1]}</strong>
        )}
        {zh ? "比较版式" : "Compare layouts"}
      </button>
      {target === slide && !unavailable && (
        <LayoutReview
          {...props}
          onDismiss={dismiss}
          onApply={(layout) => {
            dismiss();
            if (!unavailable && slide.layout !== layout) props.onApply(layout);
          }}
        />
      )}
    </>
  );
}

type PointProps = {
  body: string[];
  lang: "zh" | "en";
  layout: CraftLayout;
  onChange: (body: string[]) => void;
};

function parts(value: string) {
  const at = value.indexOf("｜");
  if (at > 0) {
    const heading = value.slice(0, at);
    const detail = value.slice(at + 1);
    if (
      heading.trim() &&
      detail.trim() &&
      Array.from(heading.trim()).length <= 18
    ) {
      return { heading, detail };
    }
  }
  return { heading: "", detail: value };
}

export function CompositionRows({ body, lang, layout, onChange }: PointProps) {
  // Keep the active field available while the author clears it to retype.
  // The exported row never contains a dangling separator.
  const [partial, setPartial] = useState<{
    at: number;
    value: string;
    missing: "heading" | "detail";
    sep?: string;
  }>();
  const zh = lang === "zh";
  const label = rowLabels[layout][zh ? 0 : 1];
  // Export uses non-empty rows. Keep a blank row editable without changing
  // which existing facts count as the introduction or conclusion.
  const filled = body.flatMap((row, i) => (row.trim() ? [i] : []));
  const four =
    filled.length === 4 &&
    !!structuredFrame(
      layout,
      filled.map((i) => body[i].trim()),
    );
  const rows = filled.map((i) => body[i].trim());
  const ambiguous = ambiguousMetrics(rows);
  const framed = filled.length >= 4 && !four && !ambiguous;
  const separator = (i: number) => {
    const m = body[i].match(/^([^：:｜]{1,18})(：|: )\S/u);
    return (
      (!body[i].includes("｜") && m?.[2]) ||
      (partial?.at === i && partial?.value === body[i] && partial?.sep) ||
      "｜"
    );
  };
  const first = framed ? filled[0] : -1;
  const last = framed ? filled.at(-1)! : -1;
  const update = (i: number, v: string) =>
    onChange(body.map((row, j) => (i === j ? v : row)));
  const writePair = (i: number, heading: string, detail: string) => {
    const missing = !heading.trim()
      ? "heading"
      : !detail.trim()
        ? "detail"
        : null;
    const value =
      missing === "heading"
        ? detail
        : missing === "detail"
          ? heading
          : heading + separator(i) + detail;
    setPartial(
      missing ? { at: i, value, missing, sep: separator(i) } : undefined,
    );
    update(i, value);
  };
  return (
    <>
      <span className={styles.hint}>
        {ambiguous
          ? zh
            ? "请给指标使用不同名称，每页最多展示四个。已按普通要点显示。"
            : "Use distinct labels and up to four metrics. Showing plain text."
          : four && layout !== "evidence"
            ? zh
              ? "保留四项完整信息，每项可独立编辑。"
              : "All four items remain editable."
            : four
              ? zh
                ? "四项指标会并排保留各自的单位。"
                : "All four values keep their own units."
              : framed
                ? zh
                  ? "首尾分别作导语和结论。中间每项可用「短标题｜说明」分开。"
                  : "First and last rows frame the slide. Use Heading｜Detail between them."
                : zh
                  ? "每项可写成「短标题｜说明」。满四项时首尾转为导语和结论。"
                  : "Use Heading｜Detail for each item. With four or more, the first and last become the lead and conclusion."}
      </span>
      {body.map((line, i) => {
        const num = i + 1 - (framed && i > first ? 1 : 0);
        const role =
          i === first
            ? zh
              ? "导语"
              : "Lead"
            : i === last
              ? zh
                ? "结论与行动"
                : "Decision"
              : label + " " + num;
        const middle = i !== first && i !== last;
        const missing =
          middle && partial?.at === i && partial.value === line
            ? partial.missing
            : null;
        const { heading, detail } =
          missing === "detail"
            ? { heading: line, detail: "" }
            : !middle || missing === "heading"
              ? { heading: "", detail: line }
              : separator(i) !== "｜"
                ? {
                    heading: line.slice(0, line.indexOf(separator(i))),
                    detail: line.slice(
                      line.indexOf(separator(i)) + separator(i).length,
                    ),
                  }
                : parts(line);
        const split = !!heading || !!missing;
        const remove = zh ? "删除" + role : "Remove " + role;
        const details = split
          ? zh
            ? role + " 说明"
            : role + " details"
          : role;
        return (
          <div
            className={styles.structuredPoint}
            key={i}
            role="group"
            aria-label={role}
            onBlur={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget)) {
                setPartial(undefined);
              }
            }}
          >
            <div className={styles.row}>
              <span>{role}</span>
              {middle && !split && !!detail.trim() && detail.length < 139 && (
                <button
                  type="button"
                  className={styles.addHeading}
                  aria-label={
                    zh ? "为" + role + "添加短标题" : "Add heading to " + role
                  }
                  onClick={(event) => {
                    const row = event.currentTarget.closest('[role="group"]');
                    setPartial({ at: i, value: line, missing: "heading" });
                    queueMicrotask(() =>
                      row?.querySelector("textarea")?.focus(),
                    );
                  }}
                >
                  {zh ? "加短标题" : "Add heading"}
                </button>
              )}
              <button
                type="button"
                aria-label={remove}
                title={remove}
                onClick={() => onChange(body.filter((_, j) => i !== j))}
              >
                <CommercialIcon name="close" size={14} />
              </button>
            </div>
            {split && (
              <textarea
                rows={1}
                placeholder={zh ? "短标题" : "Short heading"}
                aria-label={zh ? role + " 短标题" : role + " heading"}
                className={styles.topic}
                value={heading}
                maxLength={Math.max(
                  heading.length,
                  Math.min(18, 140 - separator(i).length - detail.length),
                )}
                onChange={(e) => writePair(i, e.target.value, detail)}
              />
            )}
            <textarea
              key="detail"
              rows={2}
              aria-label={details}
              placeholder={
                i === first || i === last
                  ? role
                  : zh
                    ? "短标题｜说明"
                    : "Heading｜Detail"
              }
              value={detail}
              maxLength={
                split ? 140 - separator(i).length - heading.length : 140
              }
              onChange={(e) =>
                split
                  ? writePair(i, heading, e.target.value)
                  : update(i, e.target.value)
              }
            />
          </div>
        );
      })}
    </>
  );
}
