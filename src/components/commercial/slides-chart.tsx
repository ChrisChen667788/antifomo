"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import type { Slide, SlideChart } from "./slides-types";
import { chartAxis } from "./slides-scale";
import { CommercialIcon } from "./icons";
import editor from "./slides-editor.module.css";
import styles from "./slides-chart.module.css";

type Row = { label: string; value: string };
type Props = {
  slide: Slide;
  lang: "zh" | "en";
  disabled: boolean;
  dense: boolean;
  onApply: (chart: SlideChart | null) => void;
  preview: (chart: SlideChart) => ReactNode;
};
const blank = (): Row => ({ label: "", value: "" });
const width = (text: string) => Array.from(text).length;
const validName = (text: string, limit: number) =>
  !!text.trim() &&
  width(text.trim()) <= limit &&
  !/^[=+@-]/.test(text.trim()) &&
  !/[\p{C}\p{Z}]/u.test(text.replaceAll(" ", ""));
const validNumber = (text: string) =>
  /^-?(?:\d+|\d*\.\d{1,4})$/.test(text.trim()) && Math.abs(Number(text)) <= 1e9;
const decimals = (value: number) => String(value).split(".")[1]?.length ?? 0;
export function chartTitle(chart: SlideChart) {
  return chart.series + (chart.unit ? "（" + chart.unit + "）" : "");
}

export function ChartPlot({ chart }: { chart: SlideChart }) {
  const { kind, points } = chart;
  const values = points.map((p) => p.value);
  const [low, high, major] = chartAxis(values, chart.unit);
  const ticks = Array.from(
    { length: Math.round((high - low) / major) + 1 },
    (_, i) => low + i * major,
  );
  const y = (value: number) => 284 - (257 * (value - low)) / (high - low);
  const digits = Math.max(...values.map(decimals));
  const tickLabels = ticks.map((n) => String(Number(n.toFixed(7))));
  const start = Math.max(36, Math.max(...tickLabels.map(width)) * 6 + 12);
  const step = (566 - start) / points.length;
  const x = (i: number) => start + step * (i + 0.5);
  const zero = y(0);
  const col = step / 1.7;
  return (
    <svg
      className={styles.plot}
      viewBox="0 0 574 331"
      aria-hidden="true"
      data-chart={kind}
    >
      {ticks.map((v, i) => (
        <g key={i}>
          <line
            x1={start}
            y1={y(v)}
            x2={566}
            y2={y(v)}
            stroke={v === 0 ? "var(--secondary)" : "var(--rule)"}
            strokeWidth={v === 0 ? 1 : 0.7}
          />
          <text
            x={start - 8}
            y={y(v) + 3}
            fontSize="10"
            textAnchor="end"
            fill="var(--secondary)"
          >
            {tickLabels[i]}
          </text>
        </g>
      ))}
      {kind === "line" && (
        <polyline
          fill="none"
          stroke="var(--key)"
          strokeWidth="2.8"
          strokeLinejoin="round"
          points={values.map((value, i) => x(i) + "," + y(value)).join(" ")}
        />
      )}
      {points.map(({ label, value }, i) => {
        const valueText = value.toFixed(digits);
        const lines =
          width(label) * 11 > step - 6
            ? [
                Array.from(label)
                  .slice(0, Math.ceil(width(label) / 2))
                  .join(""),
                Array.from(label)
                  .slice(Math.ceil(width(label) / 2))
                  .join(""),
              ]
            : [label];
        return (
          <g key={i} textAnchor="middle" fill="var(--ink)">
            {kind === "line" ? (
              <circle
                cx={x(i)}
                cy={y(value)}
                r="4"
                fill="var(--key)"
                stroke="var(--paper)"
              />
            ) : (
              <rect
                x={x(i) - col / 2}
                width={col}
                y={Math.min(y(value), zero)}
                height={Math.abs(y(value) - zero)}
                fill="var(--key)"
              />
            )}
            <text
              x={x(i)}
              y={y(value) + (kind === "column" && value < 0 ? 15 : -10)}
              fontSize={Math.min(12, (step - 5) / (valueText.length * 0.6))}
              fontWeight="bold"
              paintOrder="stroke"
              stroke="var(--paper)"
              strokeWidth="2.5"
            >
              {valueText}
            </text>
            {lines.map((line, j) => (
              <text key={j} x={x(i)} y={306 + j * 14} fontSize={11}>
                {line}
              </text>
            ))}
          </g>
        );
      })}
    </svg>
  );
}

function parseTable(input: string) {
  const entries = input.replace(/\r\n?/g, "\n").replace(/\n+$/, "").split("\n");
  if (entries.length < 2 || entries.length > 6) return null;
  const rows: Row[] = [];
  for (const entry of entries) {
    const cells = entry.includes("\t")
      ? entry.split("\t")
      : entry.split(/[,，]/);
    if (cells.length !== 2) return null;
    const [label, value] = cells.map((s) => s.trim());
    rows.push({ label, value });
  }
  return rows;
}

function ChartDialog({
  dense,
  slide,
  lang,
  preview,
  onApply,
  close,
}: Props & { close: () => void }) {
  const current = slide.chart;
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();
  const t = (zh: string, en: string) => (lang === "zh" ? zh : en);
  const [series, setSeries] = useState(current?.series ?? "");
  const [unit, setUnit] = useState(current?.unit ?? "");
  const [kind, setKind] = useState<SlideChart["kind"]>(
    current?.kind ?? "column",
  );
  const [rows, setRows] = useState<Row[]>(
    () =>
      current?.points.map((p) => ({
        label: p.label,
        value: String(p.value),
      })) ?? [blank(), blank()],
  );
  const [table, setTable] = useState<string | null>(null);
  const [attempted, check] = useState(false);
  const labels = rows.map((row) => row.label.trim());
  const duplicate = labels.findIndex(
    (label, i) => !!label && labels.indexOf(label) !== i,
  );
  const badLabel = rows.findIndex((r) => !validName(r.label, 12));
  const badNumber = rows.findIndex((r) => !validNumber(r.value));
  const badName = !validName(series, 28);
  const badUnit = !!unit && !validName(unit, 8);
  const error = badName
    ? t(
        "请填写 1–28 个字符的系列名称。",
        "Enter a series name of 1–28 characters.",
      )
    : badUnit
      ? t("单位不超过 8 个字符。", "Use up to 8 characters for the unit.")
      : badLabel >= 0
        ? t(
            "第 " + (badLabel + 1) + " 行需要 1–12 个字符的标签。",
            "Row " + (badLabel + 1) + " needs a label of 1–12 characters.",
          )
        : duplicate >= 0
          ? t(
              "第 " + (duplicate + 1) + " 行标签重复。",
              "Duplicate label in row " + (duplicate + 1) + ".",
            )
          : badNumber >= 0
            ? t(
                "第 " +
                  (badNumber + 1) +
                  " 行需填入 ±10 亿以内的数字，最多 4 位小数。",
                "Row " +
                  (badNumber + 1) +
                  " needs a number within ±1 billion with up to 4 decimal places.",
              )
            : "";
  const chart: SlideChart | null = error
    ? null
    : {
        kind,
        series: series.trim(),
        unit: unit.trim(),
        points: rows.map((r, i) => ({
          label: labels[i],
          value: Number(r.value),
        })),
      };
  const parsed = table === null ? null : parseTable(table);
  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (node.showModal) node.showModal();
    else node.setAttribute("open", "");
    node.querySelector("input")?.focus({ preventScroll: true });
    return () => node.close?.();
  }, []);
  const focus = (selector: string) =>
    queueMicrotask(() =>
      dialog.current?.querySelector<HTMLElement>(selector)?.focus(),
    );
  const replaceRows = (next: Row[]) => {
    setRows(next);
    setTable(null);
    check(true);
    focus(badName ? "input" : '[data-label="0"]');
  };
  const edit = (i: number, cell: keyof Row, value: string) =>
    setRows(rows.map((row, n) => (i === n ? { ...row, [cell]: value } : row)));
  function apply() {
    if (chart) onApply(chart);
    else {
      check(true);
      focus('[aria-invalid="true"]');
    }
  }
  return (
    <dialog
      ref={dialog}
      className={styles.dialog}
      aria-labelledby={heading}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className={styles.head}>
        <h3 id={heading}>
          {current ? t("编辑图表", "Edit chart") : t("添加图表", "Add chart")}
        </h3>
        <button
          type="button"
          aria-label={t("关闭图表编辑器", "Close chart editor")}
          onClick={close}
        >
          <CommercialIcon name="close" size={16} />
        </button>
      </div>
      <div className={styles.body}>
        <div className={styles.controls}>
          <div
            role="group"
            aria-label={t("图表类型", "Chart type")}
            className={styles.kinds}
          >
            <button
              type="button"
              aria-pressed={kind === "column"}
              onClick={() => setKind("column")}
            >
              {t("柱状图", "Column")}
            </button>
            <button
              type="button"
              aria-pressed={kind === "line"}
              onClick={() => setKind("line")}
            >
              {t("折线图", "Line")}
            </button>
          </div>
          <div className={styles.names}>
            <label className={editor.field}>
              {t("系列名称", "Series name")}
              <input
                value={series}
                placeholder={t("要比较的指标", "Metric")}
                onChange={(e) => setSeries(e.target.value)}
                aria-invalid={attempted && badName}
              />
            </label>
            <label className={editor.field}>
              {t("单位", "Unit")}
              <input
                value={unit}
                placeholder={t("可选", "Optional")}
                onChange={(e) => setUnit(e.target.value)}
                aria-invalid={attempted && badUnit}
              />
            </label>
          </div>
          {table === null ? (
            <>
              <div className={editor.row}>
                <strong>
                  {t("数据", "Data")}　{rows.length} / 6
                </strong>
                <button
                  type="button"
                  onClick={() => {
                    setTable("");
                    focus("textarea");
                  }}
                >
                  {t("从表格粘贴", "Paste table")}
                </button>
              </div>
              <div className={styles.grid}>
                <div className={styles.row} aria-hidden="true">
                  <span>{t("标签", "Category")}</span>
                  <span>{t("数值", "Value")}</span>
                </div>
                {rows.map((row, i) => (
                  <div className={styles.row} key={i}>
                    <input
                      aria-label={t("标签 ", "Category ") + (i + 1)}
                      value={row.label}
                      data-label={i}
                      aria-invalid={
                        attempted && (i === badLabel || i === duplicate)
                      }
                      onChange={(e) => edit(i, "label", e.target.value)}
                      onPaste={(e) => {
                        const value = e.clipboardData.getData("text/plain");
                        if (/[\t\r\n]/.test(value)) {
                          e.preventDefault();
                          setTable(value);
                          focus("textarea");
                        }
                      }}
                    />
                    <input
                      aria-label={t("数值 ", "Value ") + (i + 1)}
                      value={row.value}
                      aria-invalid={attempted && badNumber === i}
                      onChange={(e) => edit(i, "value", e.target.value)}
                    />
                    <button
                      type="button"
                      disabled={rows.length <= 2}
                      aria-label={t(
                        "删除第 " + (i + 1) + " 行",
                        "Remove row " + (i + 1),
                      )}
                      onClick={() => {
                        setRows(rows.filter((_, n) => i !== n));
                        focus(
                          '[data-label="' + Math.min(i, rows.length - 2) + '"]',
                        );
                      }}
                    >
                      <CommercialIcon name="close" size={15} />
                    </button>
                  </div>
                ))}
              </div>
              <button
                type="button"
                disabled={rows.length >= 6}
                onClick={() => {
                  setRows([...rows, blank()]);
                  focus('[data-label="' + rows.length + '"]');
                }}
              >
                <CommercialIcon name="plus" size={15} />
                {t("添加一行", "Add row")}
              </button>
              {attempted && error && (
                <span className={editor.error} role="alert">
                  {error}
                </span>
              )}
              <span className={editor.hint}>
                {t(
                  "名称、标签和单位不能以 = + - @ 开头。百分数按显示值录入，单位填 %。",
                  "Names, labels and units cannot begin with = + - @. Enter percentage points as displayed and set the unit to %.",
                )}
              </span>
            </>
          ) : (
            <>
              <label className={editor.field}>
                {t("两列数据", "Two-column data")}
                <textarea
                  rows={6}
                  value={table}
                  onChange={(e) => setTable(e.target.value)}
                  placeholder={t(
                    "每行一组标签和数值，使用制表符或中英文逗号分隔。",
                    "One label and value per row, separated by a tab or comma.",
                  )}
                />
              </label>
              <span className={editor.hint}>
                {t(
                  "粘贴 2–6 行，不含表头、单位和千位分隔符。确认后替换当前数据行。",
                  "Paste 2–6 rows without headers, units or thousands separators. Importing replaces all current rows.",
                )}
              </span>
              {table && !parsed && (
                <span className={editor.error} role="alert">
                  {t(
                    "每行需要两列，请检查分隔符和行数。",
                    "Check row count and separators. Each row needs two columns.",
                  )}
                </span>
              )}
              <div className={editor.row}>
                <button
                  type="button"
                  onClick={() => {
                    setTable(null);
                    focus('[data-label="0"]');
                  }}
                >
                  {t("保留原数据", "Keep rows")}
                </button>
                <button
                  type="button"
                  disabled={!parsed}
                  className={editor.apply}
                  onClick={() => {
                    if (parsed) replaceRows(parsed);
                  }}
                >
                  {t("导入数据行", "Import rows")}
                </button>
              </div>
            </>
          )}
        </div>
        <div className={styles.stage}>
          {dense && (
            <span className={editor.error} role="status">
              {t(
                "本页说明过密，应用后需精简正文或将长段落移入讲稿。",
                "After applying, shorten the text or move long paragraphs to notes.",
              )}
            </span>
          )}
          <strong>
            {table !== null
              ? t("导入前预览", "Before import")
              : t("本页预览", "Slide preview")}
          </strong>
          <div className={styles.proof}>
            {chart ? (
              preview(chart)
            ) : (
              <div className={styles.empty}>
                <CommercialIcon name="slides" size={32} />
                {t(
                  "填写系列名称和至少两行有效数据后预览。",
                  "Enter a series name and at least two valid rows to preview.",
                )}
              </div>
            )}
          </div>
          <span>
            {kind === "line"
              ? t(
                  "适合按时间看变化。按录入顺序连线，不自动排序。",
                  "Use for trends. Points connect in the order entered.",
                )
              : t(
                  "适合比较不同对象。纵轴包含零点。",
                  "Use for comparisons. The value axis includes zero.",
                )}
          </span>
          <span className={editor.hint}>
            {t(
              "图表在本机生成。导出后可在 PowerPoint 中编辑图表数据。",
              "The chart is built locally and stays editable in PowerPoint.",
            )}
          </span>
        </div>
      </div>
      <div className={styles.foot}>
        {current && (
          <button
            type="button"
            className={editor.danger}
            onClick={() => onApply(null)}
          >
            {t("移除图表", "Remove chart")}
          </button>
        )}
        <button type="button" onClick={close}>
          {t("取消", "Cancel")}
        </button>
        <button
          type="button"
          className={editor.apply}
          disabled={table !== null}
          onClick={apply}
        >
          {t("应用图表", "Apply chart")}
        </button>
      </div>
    </dialog>
  );
}

export function ChartPicker(props: Props) {
  const { lang, slide, disabled, onApply } = props;
  const button = useRef<HTMLButtonElement>(null);
  const [target, setTarget] = useState<Slide | null>(null);
  const unavailable = !!slide.image || slide.locked || disabled;
  const close = () => {
    setTarget(null);
    queueMicrotask(() => button.current?.focus({ preventScroll: true }));
  };
  return (
    <>
      <button
        type="button"
        aria-haspopup="dialog"
        ref={button}
        disabled={unavailable}
        onClick={() => setTarget(slide)}
      >
        <CommercialIcon name="slides" size={16} />
        {slide.chart
          ? lang === "zh"
            ? "编辑图表"
            : "Edit chart"
          : lang === "zh"
            ? "添加图表"
            : "Add chart"}
      </button>
      {target === slide && !unavailable && (
        <ChartDialog
          {...props}
          close={close}
          onApply={(chart) => {
            close();
            onApply(chart);
          }}
        />
      )}
    </>
  );
}
