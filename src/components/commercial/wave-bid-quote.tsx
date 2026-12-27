import { useState } from "react";
import type { Panel } from "./wave-bid";
import styles from "./wave-lab.module.css";
type Amounts = { net: string; tax: string; gross: string };
type Quote = {
  issues: string[];
  total_delta_minor?: string;
  currency: string;
  totals?: Amounts;
  sheet_digest: string;
  rows: {
    id: string;
    issues: string[];
    expected_subtotal?: string;
    subtotal_delta_minor?: string;
    tax_delta_minor?: string;
    base_delta_minor?: string;
  }[];
};
const currencies = ["CNY", "USD", "EUR", "GBP", "SGD", "JPY", "KWD"];
export function Quotation({ t, run, clear }: Panel) {
  const [lines, setLines] = useState([1]);
  const [report, show] = useState<Quote>();
  const reset = () => {
    clear();
    show(undefined);
  };
  const fields = {
    quantity: t("数量", "Quantity"),
    unit_price: t("单价", "Unit price"),
    subtotal: t("小计", "Subtotal"),
    tax_base: t("税基（未税）", "Tax base (net)"),
    tax_rate_pct: t("税率 %", "Rate %"),
    declared_tax: t("票面税额（选填）", "Tax (optional)"),
  };
  const words: Record<string, string> = {
    quantity: t("检查数量", "Check quantity"),
    unit_price: t("检查单价", "Check unit price"),
    subtotal_precision_or_missing: t(
      "小计缺失或精度错误",
      "Check subtotal precision",
    ),
    currency_mismatch: t("币种不符", "Currency mismatch"),
    subtotal_mismatch: t("小计不符", "Subtotal mismatch"),
    tax_flag_required: t("请选择是否含税", "Select tax treatment"),
    tax_base_required: t("检查税基", "Check tax base"),
    tax_rate_required: t("检查税率", "Check tax rate"),
    tax_precision: t("检查税额精度", "Check tax precision"),
    tax_base_mismatch: t("税基不符", "Tax base mismatch"),
    tax_mismatch: t("税额不符", "Tax mismatch"),
    unresolved_rows: t("请先核对异常行", "Resolve flagged rows first"),
    declared_total_precision: t("检查合计精度", "Check total precision"),
    total_mismatch: t("合计不符", "Total mismatch"),
  };
  return (
    <form
      className={styles.stack}
      onChange={reset}
      onSubmit={(e) => {
        e.preventDefault();
        reset();
        const data = new FormData(e.currentTarget);
        const read = (name: string) =>
          String(data.get(name) ?? "").trim() || undefined;
        const rows = lines.map((n) => {
          const get = (key: string) => read(key + n);
          return {
            id: get("id"),
            currency: get("currency") ?? read("currency"),
            tax_included: get("treatment")
              ? get("treatment") === "inclusive"
              : undefined,
            ...Object.fromEntries(
              Object.keys(fields).map((key) => [key, get(key)]),
            ),
          };
        });
        run<Quote>(
          {
            action: "quote",
            quote_sheet: {
              schema: "quote-check-1",
              currency: read("currency"),
              rounding: read("rounding"),
              inclusive_split: read("split"),
              declared_total: read("total"),
              rows,
            },
          },
          (out) => show(out.result),
        );
      }}
    >
      <small>
        {t(
          "录入同一份报价单。行号需唯一，金额用小数点，差异以原币最小单位表示。",
          "Use one quote, unique line IDs and decimal points. Differences are in the original currency’s minor units.",
        )}
      </small>
      <div className={styles.fields}>
        <label>
          {t("报价币种", "Quote currency")}
          <select name="currency">
            {currencies.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label>
          {t("舍入", "Rounding")}
          <select name="rounding">
            <option value="half_up">{t("四舍五入", "Half up")}</option>
            <option value="half_even">{t("五成双", "Half even")}</option>
          </select>
        </label>
        <label>
          {t("含税拆分", "Inclusive prices")}
          <select name="split">
            <option value="tax_first">{t("先算税额", "Tax first")}</option>
            <option value="net_first">{t("先算净额", "Net first")}</option>
          </select>
        </label>
        <label>
          {t("含税合计（选填）", "Gross (optional)")}
          <input name="total" inputMode="decimal" />
        </label>
      </div>
      {lines.map((n, i) => (
        <div className={styles.card} key={n}>
          <div className={styles.line}>
            <strong>
              {t("报价行", "Line")} {i + 1}
            </strong>
            {lines.length > 1 && (
              <button
                type="button"
                className="cu-button cu-button-secondary"
                onClick={() => {
                  reset();
                  setLines(lines.filter((k) => k !== n));
                }}
              >
                {t("移除", "Remove")}
              </button>
            )}
          </div>
          <div className={styles.fields}>
            <label>
              {t("行号", "Line ID")}
              <input
                name={"id" + n}
                required
                maxLength={64}
                placeholder="Q-1"
              />
            </label>
            <label>
              {t("原币", "Original currency")}
              <select name={"currency" + n}>
                <option value="">{t("同报价币种", "Same as quote")}</option>
                {currencies.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            <label>
              {t("单价口径", "Price basis")}
              <select name={"treatment" + n}>
                <option value="">{t("待核实", "Unknown")}</option>
                <option value="inclusive">{t("含税", "Gross")}</option>
                <option value="exclusive">{t("未税", "Net")}</option>
              </select>
            </label>
            {Object.entries(fields).map(([key, label]) => (
              <label key={key}>
                {label}
                <input name={key + n} inputMode="decimal" maxLength={43} />
              </label>
            ))}
          </div>
        </div>
      ))}
      <div className={styles.actions}>
        <button
          type="button"
          className="cu-button cu-button-secondary"
          disabled={lines.length >= 500}
          onClick={() => {
            reset();
            setLines([...lines, lines[lines.length - 1] + 1]);
          }}
        >
          {t("增加一行", "Add line")}
        </button>
        <button type="submit" className="cu-button">
          {t("逐行核算", "Check lines")}
        </button>
      </div>
      {report && (
        <div className={styles.card} role="status">
          {report.totals ? (
            <>
              <strong>
                {t("含税合计", "Gross")} · {report.currency}{" "}
                {report.totals.gross}
              </strong>
              <span>
                {t("净额", "Net")} {report.totals.net} · {t("税额", "Tax")}{" "}
                {report.totals.tax}
              </span>
            </>
          ) : (
            <strong>
              {report.issues.map((s) => words[s]).join(" · ")}{" "}
              {report.total_delta_minor}
            </strong>
          )}
          {report.rows.map((r) => (
            <div key={r.id} className={styles.item}>
              <span>
                {r.id} ·{" "}
                {r.issues.map((s) => words[s]).join(" · ") ||
                  t("算术一致", "Arithmetic matches")}
              </span>
              {r.expected_subtotal && (
                <small>
                  {t("应计小计", "Expected")} {r.expected_subtotal} ·{" "}
                  {t("小计差额", "Subtotal delta")} {r.subtotal_delta_minor}
                </small>
              )}
              {r.tax_delta_minor && (
                <small>
                  {t("税额差", "Tax delta")} {r.tax_delta_minor}
                </small>
              )}
              {r.base_delta_minor && (
                <small>
                  {t("税基差", "Base delta")} {r.base_delta_minor}
                </small>
              )}
            </div>
          ))}
          <small>
            {t("本次输入摘要", "Input hash")} {report.sheet_digest}
          </small>
        </div>
      )}
    </form>
  );
}
