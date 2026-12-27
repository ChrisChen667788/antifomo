import Image from "next/image";
import { useState } from "react";
import type { Copy } from "./wave-bid-net";
import styles from "./wave-lab.module.css";
type Entry = {
  block: number;
  kind: string;
  column: number;
  raw: string;
  rect: number[];
  candidates: { candidate: string }[];
  target_sha256: string;
  decision: string;
  votes: { reviewer: string; choice: string }[];
};
type Page = {
  order: number;
  physical: number;
  part: number;
  sha256: string;
  document: string;
  clockwise: number;
  exif_orientation: number;
  result_size: number[];
  preview_jpeg: string;
  before_jpeg: string | null;
  regions: {
    seal: number;
    target_sha256: string;
    red_pixels: number;
    rescan: null | { red_pixels: number };
    text_hits: { intersection: number[] }[];
  }[];
  layout: { reading: Entry[]; margin_notes: Entry[] };
};
type Row = {
  cells: string[];
  fragments: { page: number; line: number; raw: string[] }[];
  issues: string[];
  expected_uppercase: string | null;
};
export type Report = {
  binding: string;
  input_order: number[];
  pages: Page[];
  table: {
    rows: Row[];
    sum_fen: number | string | null;
    agrees: boolean | null;
  };
  assessment: {
    quality: {
      dpi: string;
      noise: string;
      pages: number;
      truth_chars: number;
      errors: number;
      cer: number | null;
      unlabelled: number;
    }[];
    pairs: number;
    disagreements: number;
    needs_third: unknown[];
  };
};
function Block({ entry: b, t }: { entry: Entry; t: Copy }) {
  return (
    <div className={styles.item}>
      <strong>
        {t("栏", "Column")} {b.column} · {b.raw}
      </strong>
      {b.candidates.length > 0 && (
        <small>
          {t("易混候选", "Similar codes")} ·{" "}
          {b.candidates.map((c) => c.candidate).join(" / ")}
        </small>
      )}
      {b.votes.length > 0 && (
        <span>
          {b.decision === "needs_third"
            ? t("两人分歧，待第三人判定", "Conflict, awaiting third reviewer")
            : b.decision === "agreed"
              ? t("两人一致", "Pair agrees")
              : b.decision === "adjudicated"
                ? t("第三人已判定", "Adjudication recorded")
                : t("等待第二人", "Awaiting second reviewer")}{" "}
          ·{" "}
          {b.votes
            .map(
              (v) =>
                v.reviewer +
                " " +
                (v.choice === "accept"
                  ? t("认可", "accept")
                  : t("退回", "reject")),
            )
            .join(" / ")}
        </span>
      )}
      <details>
        <summary>
          {t("坐标与复核对象", "Coordinates and review ID")} ·{" "}
          {b.rect.join(", ")}
        </summary>
        <small>{b.target_sha256}</small>
      </details>
    </div>
  );
}
function SourcePage({ page: p, t }: { page: Page; t: Copy }) {
  const [before, setBefore] = useState(false);
  return (
    <div className={styles.stack}>
      <div className={styles.line}>
        <strong>
          {t("原卷页", "Source page")} {p.physical} · {t("分卷", "Part")}{" "}
          {p.part}
        </strong>
        <small>
          EXIF {p.exif_orientation} · +{p.clockwise}° ·{" "}
          {p.result_size.join(" × ")}
        </small>
      </div>
      <details open>
        <summary>{t("核对页图", "View image")}</summary>
        {p.before_jpeg && (
          <button
            type="button"
            className="cu-button cu-button-secondary"
            onClick={() => setBefore(!before)}
          >
            {before
              ? t("切回局部补扫", "Show rescan")
              : t("查看补扫前", "Show original")}
          </button>
        )}
        <Image
          alt={t(
            "校正后第 " + p.physical + " 页",
            "Corrected page " + p.physical,
          )}
          src={
            "data:image/jpeg;base64," +
            (before ? p.before_jpeg : p.preview_jpeg)
          }
          width={p.result_size[0]}
          height={p.result_size[1]}
          style={{ maxWidth: "100%", height: "auto" }}
          unoptimized
        />
      </details>
      {p.regions.map((r) => (
        <div className={styles.card} key={r.seal}>
          <strong>
            {t("印章", "Seal")} {r.seal} · {t("遮挡区域", "Overlaps")}{" "}
            {r.text_hits.length}
          </strong>
          <small>
            {t("偏红像素", "Red pixels")} {r.red_pixels}{" "}
            {r.rescan && "→ " + r.rescan.red_pixels}
          </small>
          {r.text_hits.map((h, i) => (
            <small key={i}>{h.intersection.join(", ")}</small>
          ))}
          <details>
            <summary>{t("补扫定位摘要", "Rescan target hash")}</summary>
            <small>{r.target_sha256}</small>
          </details>
        </div>
      ))}
      {p.layout.reading.map((b) => (
        <Block entry={b} key={b.block} t={t} />
      ))}
      {!!p.layout.margin_notes.length && (
        <details>
          <summary>
            {t("手写批注，独立于正文", "Handwritten notes, excluded from body")}{" "}
            · {p.layout.margin_notes.length}
          </summary>
          {p.layout.margin_notes.map((b) => (
            <Block entry={b} key={b.block} t={t} />
          ))}
        </details>
      )}
      <details>
        <summary>{t("原卷及页图摘要", "Volume and image hashes")}</summary>
        <small>{p.document}</small>
        <br />
        <small>{p.sha256}</small>
      </details>
    </div>
  );
}

function amount(cents: number | string) {
  const raw = String(cents).padStart(3, "0");
  return raw.slice(0, -2) + "." + raw.slice(-2);
}
export function ScanResults({ data, t }: { data: Report; t: Copy }) {
  const [page, select] = useState(0);
  const [limit, more] = useState(10);
  const issues: Record<string, string> = {
    invalid_start: t("开始日无效", "Invalid start"),
    invalid_end: t("结束日无效", "Invalid end"),
    reversed_interval: t("区间倒置", "Reversed interval"),
    invalid_amount: t("金额无效", "Invalid amount"),
    missing_item: t("事项缺失", "Item missing"),
    uppercase_review: t("大写待核", "Review Chinese amount"),
  };
  const { pages, table, assessment: a } = data;
  const quality = (v: string) => (v === "unknown" ? t("未知", "Unknown") : v);
  return (
    <div className={styles.stack}>
      <strong role="status">
        {pages.length} {t("页", "pages")} ·{" "}
        {table.rows.filter((r) => r.issues.length).length}{" "}
        {t("行待核", "flagged rows")} · {a.needs_third.length}{" "}
        {t("项待第三人判定", "need a third reviewer")}
      </strong>
      {table.rows.length > 0 && (
        <div className={styles.card}>
          <h3>
            {t("复算合计", "Computed sum")} ·{" "}
            {table.sum_fen === null
              ? t("金额不全", "Incomplete")
              : "¥ " + amount(table.sum_fen)}
          </h3>
          {table.agrees !== null && (
            <small>
              {table.agrees
                ? t(
                    "明细合计与申报一致，仍需核对单行。",
                    "Total matches. Review individual rows.",
                  )
                : t("申报金额存在差异。", "Declared total differs.")}
            </small>
          )}
          {table.rows.slice(0, limit).map((r, i) => (
            <div key={i} className={styles.item}>
              <strong>{r.cells.join(" · ")}</strong>
              {r.issues.length > 0 && (
                <p className={styles.warn}>
                  {r.issues.map((k) => issues[k]).join(" / ")}{" "}
                  {r.issues.includes("uppercase_review") &&
                    r.expected_uppercase}
                </p>
              )}
              <details>
                <summary>
                  {t("原始分行", "Original fragments")} · {r.fragments.length}
                </summary>
                {r.fragments.map((f) => (
                  <div className={styles.item} key={f.page + "-" + f.line}>
                    <button
                      type="button"
                      className="cu-button cu-button-secondary"
                      onClick={() => select(f.page - 1)}
                    >
                      {t("查看原卷页", "Source page")}{" "}
                      {pages[f.page - 1].physical} · {t("行", "row")} {f.line}
                    </button>
                    <small>{f.raw.join(" | ")}</small>
                  </div>
                ))}
              </details>
            </div>
          ))}
          {limit < table.rows.length && (
            <button
              className="cu-button cu-button-secondary"
              type="button"
              onClick={() => more(limit + 20)}
            >
              {t("更多明细", "More rows")}
            </button>
          )}
        </div>
      )}
      <details>
        <summary>
          {t("字符错误率与复核分歧", "Character error rate and disagreements")}
        </summary>
        {a.quality.map((q, i) => (
          <div className={styles.item} key={i}>
            <span>
              DPI {quality(q.dpi)} · {t("噪声", "Noise")} {quality(q.noise)} ·{" "}
              {q.pages} {t("页", "pages")}
            </span>
            <small>
              {q.cer === null
                ? t("缺少参考原文", "No reference")
                : "CER " +
                  (100 * q.cer).toFixed(1) +
                  "% (" +
                  q.errors +
                  "/" +
                  q.truth_chars +
                  ")"}{" "}
              · {t("未标注", "Unlabelled")} {q.unlabelled}
            </small>
          </div>
        ))}
        <p>
          {t("分歧 / 成对复核", "Disagreements / pairs")} · {a.disagreements}/
          {a.pairs}
        </p>
        <small>
          {t(
            "意见来自提交的清单，未验证人员身份。",
            "Opinions come from the manifest. Reviewer identities are unverified.",
          )}
        </small>
      </details>
      <label>
        {t("校读页", "Page to inspect")} · {t("原序", "Input order")}{" "}
        {data.input_order.join(" → ")}
        <select value={page} onChange={(e) => select(Number(e.target.value))}>
          {pages.map((p, i) => (
            <option key={p.order} value={i}>
              {t("页", "Page")} {p.physical} · {p.result_size.join(" × ")}
            </option>
          ))}
        </select>
      </label>
      <SourcePage key={page} t={t} page={pages[page]} />
      <small>
        {t("核对批次", "Inspection reference")} · {data.binding}
      </small>
    </div>
  );
}
