import type { Copy } from "./v3-volumes-data";
import styles from "./v3-volumes.module.css";

export type OcrInspection = {
  flags: string[];
  blocked: string[];
  required: boolean;
  source: string[];
  corrected: string[];
  proof?: string | null;
  needs_resubmit: boolean;
};

export function RiskNotice({
  inspection: r,
  t,
  page,
  open,
}: {
  inspection: OcrInspection;
  t: Copy;
  page: number | null;
  open?: () => void;
}) {
  const labels: Record<string, string> = {
    low: t("低置信度", "Low confidence"),
    position: t("缺少行坐标", "Missing line position"),
    glyph: t("数字与字母易混", "Ambiguous digits"),
    date_invalid: t("日期无效", "Invalid date"),
    changed: t("关键值发生变化", "Critical values changed"),
    amount: t("金额", "Amount"),
    date: t("日期", "Date"),
    reference: t("附件、条款或签章", "Reference or signature"),
  };
  return (
    <div className={styles.stack}>
      <strong>
        {t("原件物理页", "Source page")} {page} ·{" "}
        {r.flags
          .map((flag) => labels[flag])
          .filter(Boolean)
          .join(" · ")}
      </strong>
      {r.required && r.proof && (
        <div>
          <p>
            {t("识别值", "OCR values")} · {r.source.join(" · ") || "—"}
          </p>
          <p>
            {t("修订值", "Proposed values")} · {r.corrected.join(" · ") || "—"}
          </p>
        </div>
      )}
      {!!r.blocked.length && (
        <p role="status">
          {t("请对照原件修正后再提交", "Correct against the source first")} ·{" "}
          {r.blocked.map((flag) => labels[flag]).join(" · ")}
        </p>
      )}
      {r.needs_resubmit && (
        <p role="status">
          {t(
            "上次复核未绑定当前原文，请重新提交修订。",
            "The last review does not match the current source. Submit a new correction.",
          )}
        </p>
      )}
      {open && (
        <button type="button" onClick={open}>
          {t("回到原件核对本页", "Check this page in the source")}
        </button>
      )}
    </div>
  );
}

export function ProofFields({
  inspection: r,
  t,
}: {
  inspection: OcrInspection;
  t: Copy;
}) {
  if (!r.required || !r.proof) return null;
  return (
    <>
      {!!r.corrected.length && (
        <label>
          {t(
            "按原页顺序重录修订值，用空格分隔",
            "Retype proposed values in source order, separated by spaces",
          )}
          <input
            name="checked_facts"
            maxLength={4800}
            required
            autoComplete="off"
            onChange={(e) => {
              const value = e.currentTarget.value.trim().split(/\s+/).join(" ");
              e.currentTarget.setCustomValidity(
                value === r.corrected.join(" ")
                  ? ""
                  : t(
                      "与修订值不一致，请核对原页。",
                      "Values do not match. Check the source page.",
                    ),
              );
            }}
          />
        </label>
      )}
      <label className={styles.check}>
        <input type="checkbox" required name="source_check" value={r.proof} />
        {t(
          "已核对本页原件及全部关键值",
          "Checked this source page and all critical values",
        )}
      </label>
    </>
  );
}
