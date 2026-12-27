import type { Board } from "./r21-promises";
import styles from "./r21-promises.module.css";

export type Policy = Record<string, string[]>;
export function reviewImpact(b: Board, changes: string[]) {
  const roles = Object.keys(b.review_fields ?? {});
  const refresh = roles.filter((role) =>
    b.review_fields?.[role].some((key) => changes.includes(key)),
  );
  const kept = roles.filter(
    (role) =>
      !refresh.includes(role) && b.reviews[role]?.decision === "approve",
  );
  const unresolved = roles.filter(
    (role) => !refresh.includes(role) && b.reviews[role]?.decision === "return",
  );
  const returned =
    b.handoff?.status === "returned" ? b.handoff.field : undefined;
  return {
    refresh,
    kept,
    unresolved,
    required: returned && !changes.includes(returned) ? returned : null,
  };
}
export function RevisionReview({
  b,
  en,
  changes,
  label,
  focus,
}: {
  b: Board;
  en: boolean;
  changes: string[];
  label: (key: string) => string;
  focus: (key: string) => void;
}) {
  const tr = (z: string, e: string) => (en ? e : z);
  if (!b.proposal || !b.review_fields) return null;
  const { refresh, kept, unresolved, required } = reviewImpact(b, changes);
  const list = (keys: string[]) => keys.map(label).join(en ? ", " : "、");
  const names: Record<string, string> = {
    contract: tr("合同版本", "Contract revision"),
    quote: tr("引文", "Quotation"),
    span_id: tr("依据段落", "Source passage"),
    author: tr("起草人", "Author"),
    expiry: tr("有效期", "Expiry"),
    currency: tr("币种", "Currency"),
    signal_revision: tr("依据版本", "Source version"),
    account_id: tr("项目主体", "Account"),
  };
  return (
    <div
      className={styles.continuity}
      data-warning={!!required || unresolved.length > 0}
    >
      <strong>{tr("提交前核对", "Before resubmission")}</strong>
      <div role="status">
        {required && (
          <p>
            {tr("交付已退回此项，请先修订", "Delivery requires a correction")} ·{" "}
            {label(required)}
          </p>
        )}
        {changes.length === 0 && (
          <p>{tr("尚未修改已提交内容。", "No changes to the saved terms.")}</p>
        )}
        {!!refresh.length && (
          <p>
            {tr("需重新核对", "Review required")} · {list(refresh)}
          </p>
        )}
        {!!kept.length && (
          <p>
            {tr("预计保留已通过意见", "Expected to retain approval")} ·{" "}
            {list(kept)}
          </p>
        )}
        {!!unresolved.length && (
          <p>
            {tr(
              "以下部门的退回意见仍未解决",
              "Returned reviews that would remain open",
            )}{" "}
            · {list(unresolved)}
          </p>
        )}
        {!!changes.length && b.usable && (
          <p>
            {tr(
              "修订后原签发失效，需经理重新签发。",
              "Submitting invalidates the current sign-off. A manager must issue it again.",
            )}
          </p>
        )}
      </div>
      {required && (
        <button
          type="button"
          className={styles.noteJump}
          onClick={() => focus(required)}
        >
          {tr("定位退回项", "Find returned field")}
        </button>
      )}
      {!!changes.length && (
        <details>
          <summary>
            {tr("检查改动项", "Inspect changes")} · {changes.length}
          </summary>
          <div className={styles.actions}>
            {changes.map((key) =>
              ["author", "account_id", "signal_revision"].includes(key) ? (
                <span key={key}>{names[key]}</span>
              ) : (
                <button type="button" key={key} onClick={() => focus(key)}>
                  {names[key] ?? label(key)}
                </button>
              ),
            )}
          </div>
        </details>
      )}
      <small>
        {tr(
          "仅预览本次修改的影响，提交时会重新检查原文版本、合同和岗位授权。",
          "Preview only. Evidence, contract and role grants are rechecked on submission.",
        )}
      </small>
    </div>
  );
}
