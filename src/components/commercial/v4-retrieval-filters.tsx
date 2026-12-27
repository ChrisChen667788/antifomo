import type { Copy } from "./v3-volumes-data";
import type { Retrieval } from "./v4-retrieval";
import styles from "./v4-retrieval.module.css";

export type FilterDetails = {
  issue?: string;
  fixes?: { code: string; query: string }[];
  accessible?: number;
  eligible?: number;
  facets?: {
    kind: string;
    currency: string;
    value: string;
    assumed: boolean;
    without: string;
  }[];
};

export function SearchFilters({
  t,
  search,
  replace,
  focus,
}: {
  t: Copy;
  search: NonNullable<Retrieval["search"]>;
  replace: (query: string) => void;
  focus: (name: "query" | "volume" | "at") => void;
}) {
  const reasons: Record<string, string> = {
    invalid_date: t(
      "日期不明确，请使用有效的年-月-日。",
      "Use a valid YYYY-MM-DD date without a time.",
    ),
    invalid_amount: t(
      "金额格式有误，请核对千位分隔符和小数位。",
      "Check thousands separators and decimal places.",
    ),
    mixed_currency: t(
      "请统一金额上下限的币种。检索不会自动换汇。",
      "Use one currency for both bounds. No conversion is applied.",
    ),
    unknown_currency: t(
      "请明确写出 CNY、USD、GBP、SGD 或 EUR。",
      "Specify CNY, USD, GBP, SGD or EUR.",
    ),
    currency_needed: t(
      "这笔金额使用哪种币种？",
      "Which currency applies to this amount?",
    ),
    ambiguous_range: t(
      "请拆开备选条件，每次只指定一个上限和一个下限。",
      "Separate alternatives. Use at most one lower and one upper bound.",
    ),
    empty_range: t(
      "条件没有交集，请核对上下限和是否包含边界。",
      "These bounds cannot overlap. Check values and inclusive limits.",
    ),
  };
  const operators: Record<string, string> = {
    below: "<",
    at_most: "≤",
    above: ">",
    at_least: "≥",
    before: t("早于", "Before"),
    through: t("截至", "Through"),
    since: t("自", "From"),
    after: t("晚于", "After"),
  };
  const empty = search.groups.every((group) => group.count === 0);
  const message = search.issue
    ? (reasons[search.issue] ??
      t("请核对检索条件。", "Check the search conditions."))
    : !empty
      ? null
      : search.accessible === 0
        ? t(
            "所选范围内暂无可读原文，请核对标包或历史时点。",
            "No readable evidence in this scope. Check the lot or historical view.",
          )
        : search.eligible === 0
          ? t(
              "没有原文能明确满足全部条件。可移除一项条件重查。",
              "No line unambiguously meets all limits. Remove a limit to retry.",
            )
          : t(
              "未命中关键词或精确编号，请核对原词。",
              "Check your keywords or exact identifier.",
            );
  if (!message && !search.facets?.length) return null;
  return (
    <section
      className={styles.filters}
      aria-label={t("检索条件", "Search conditions")}
    >
      {message && <strong role="status">{message}</strong>}
      {!!search.facets?.length && (
        <>
          <div className={styles.actions}>
            {search.facets.map((facet) => {
              const label = [
                operators[facet.kind] ?? facet.kind,
                facet.currency,
                facet.value,
                facet.assumed ? t("（默认）", "(default)") : "",
              ]
                .filter(Boolean)
                .join(" ");
              return (
                <button
                  type="button"
                  key={facet.kind}
                  aria-label={t("移除 ", "Remove ") + label}
                  onClick={() => replace(facet.without)}
                >
                  {label} <span aria-hidden="true">×</span>
                </button>
              );
            })}
          </div>
          <small>
            {t("符合条件的可读原文", "Readable lines within limits")} ·{" "}
            {search.eligible} / {search.accessible}
          </small>
        </>
      )}
      {message && (
        <div className={styles.actions}>
          {search.fixes?.map((fix) => (
            <button
              key={fix.code}
              type="button"
              onClick={() => replace(fix.query)}
            >
              {fix.code}
            </button>
          ))}
          <button type="button" onClick={() => focus("query")}>
            {t("修改问法", "Edit query")}
          </button>
          {!search.issue && (
            <button type="button" onClick={() => focus("volume")}>
              {t("核对标包", "Review lot")}
            </button>
          )}
          {!search.issue && search.historical && (
            <button type="button" onClick={() => focus("at")}>
              {t("核对时点", "Review date")}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
