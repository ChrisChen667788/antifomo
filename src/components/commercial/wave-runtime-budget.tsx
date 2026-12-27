import { useState, type FormEvent } from "react";
import { buttonClass, secondaryClass } from "./ui";
import styles from "./wave-lab.module.css";

export type Lot = { lot: string; count: number; revision: string };
type Source = {
  document: string;
  ref: string;
  text_digest: string;
  text: string;
  page: number;
};
type Plan = {
  estimated_seconds: number;
  batches: { lines: number[]; upper_bound: number }[];
  skipped: { line: number; reason: string }[];
  count: number;
  offset: number;
  sources: Source[];
};
type Judgement = { review: { state: string }[] };
type Props = {
  en: boolean;
  lots: Lot[];
  capacity: number;
  busy: boolean;
  run: <T>(input: Record<string, unknown>) => Promise<T | null>;
};
const labels: Record<string, [string, string]> = {
  excerpt_only: [
    "金额与原文片段一致，待核条款语境与授权。",
    "Exact excerpt only. Check context and authority.",
  ],
  invalid_schema: ["金额或来源格式无效。", "Invalid amount or citation."],
  amount_mismatch: ["金额与原文不一致。", "Amount mismatch."],
  unverified_source: [
    "缺少当前可读出处，暂不采纳。",
    "No current readable source. Hold for review.",
  ],
};

export function BudgetPanel({ en, lots, capacity, busy, run }: Props) {
  const [selected, setSelected] = useState(lots[0]?.lot);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [settings, setSettings] = useState<Record<string, unknown>>({});
  const [row, setRow] = useState(0);
  const [judgement, setJudgement] = useState("");
  const lot = lots.find((v) => v.lot === selected);
  const source = plan?.sources[row];
  const title = en ? "Section budget and amount check" : "切片预算与金额核对";
  if (!lot)
    return (
      <div className={styles.card}>
        <h3>{title}</h3>
        <p>
          {en
            ? "No readable lot. Load a current tender volume in the bid room first."
            : "暂无可读标包，请先在标书工作区载入有效材料。"}
        </p>
      </div>
    );
  async function calculate(input: Record<string, unknown>, offset: number) {
    setJudgement("");
    setRow(0);
    setSettings(input);
    setPlan(await run<Plan>({ ...input, offset }));
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    await calculate(
      {
        action: "budget",
        lot: selected,
        revision: lot?.revision,
        capacity: Number(form.get("capacity")),
        limit: Number(form.get("limit")),
        seconds_per_slice: Number(form.get("seconds")),
      },
      0,
    );
  }
  async function verify(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!source) return;
    const form = new FormData(e.currentTarget);
    const amount = String(form.get("amount"));
    const currency = String(form.get("currency"));
    const claim = currency + " " + amount;
    const offset = source.text.indexOf(claim);
    if (offset < 0) {
      setJudgement("amount_mismatch");
      return;
    }
    const start = Array.from(source.text.slice(0, offset)).length;
    const item = {
      document: source.document,
      ref: source.ref,
      text_digest: source.text_digest,
      currency,
      amount_minor: Number(amount.replace(".", "")),
      start,
      end: start + claim.length,
    };
    setJudgement("");
    const result = await run<Judgement>({
      action: "verify",
      lot: selected,
      revision: lot?.revision,
      items: [item],
    });
    if (result) setJudgement(result.review[0].state);
  }
  return (
    <section className={styles.stack}>
      <h3>{title}</h3>
      <p className={styles.muted}>
        {en
          ? "Estimate from authorized lines and UTF-8 upper bounds. Time per batch is an assumption."
          : "按可见行和 UTF-8 上界试算，每批耗时为人工假设。"}
      </p>
      <form
        className={styles.stack}
        onSubmit={submit}
        onChange={() => {
          setPlan(null);
          setJudgement("");
        }}
      >
        <div className={styles.fields}>
          <label>
            {en ? "Lot" : "标包"}
            <select
              value={selected}
              disabled={busy}
              onChange={(e) => setSelected(e.target.value)}
            >
              {lots.map((v) => (
                <option key={v.lot} value={v.lot}>
                  {v.lot} · {v.count} {en ? "lines" : "行"}
                </option>
              ))}
            </select>
          </label>
          <label>
            {en ? "Context limit" : "上下文上限"}
            <input
              type="number"
              name="capacity"
              defaultValue={capacity}
              min={1}
              max={capacity}
              required
              disabled={busy}
            />
          </label>
          <label>
            {en ? "Batch limit" : "最多批数"}
            <input
              type="number"
              name="limit"
              defaultValue={10}
              min={1}
              max={500}
              required
              disabled={busy}
            />
          </label>
          <label>
            {en ? "Seconds per batch" : "每批秒数"}
            <input
              type="number"
              name="seconds"
              defaultValue={15}
              min={1}
              max={3600}
              required
              disabled={busy}
            />
          </label>
        </div>
        <button className={secondaryClass} disabled={busy}>
          {en ? "Estimate batches" : "估算批次"}
        </button>
      </form>
      {plan && (
        <>
          <div className={styles.card}>
            <b role="status">
              {plan.batches.length} {en ? "batches" : "批"} ·{" "}
              {plan.estimated_seconds} {en ? "s estimate" : "秒预估"} ·{" "}
              {en ? "Excluded" : "排除"} {plan.skipped.length}
            </b>
            <details>
              <summary>
                {en ? "Included lines and upper bounds" : "入选行与上界"}
              </summary>
              {plan.batches.map((batch, i) => (
                <p key={i}>
                  {i + 1}. {batch.lines.join(", ")} · {batch.upper_bound}
                </p>
              ))}
            </details>
            {!!plan.skipped.length && (
              <details>
                <summary>{en ? "Excluded lines" : "排除行"}</summary>
                {["oversize", "limit"].map((key) => (
                  <p key={key}>
                    {key === "limit"
                      ? en
                        ? "Batch limit"
                        : "批次上限"
                      : en
                        ? "Too long"
                        : "单行过长"}{" "}
                    ·{" "}
                    {plan.skipped
                      .filter((s) => s.reason === key)
                      .map((s) => s.line)
                      .join(", ") || "—"}
                  </p>
                ))}
              </details>
            )}
          </div>
          <div className={styles.actions}>
            <button
              type="button"
              className={secondaryClass}
              disabled={busy || plan.offset === 0}
              onClick={() => void calculate(settings, plan.offset - 10)}
            >
              {en ? "Previous" : "上一组"}
            </button>
            <span>
              {plan.offset + 1}–{plan.offset + plan.sources.length} /{" "}
              {plan.count}
            </span>
            <button
              type="button"
              className={secondaryClass}
              disabled={busy || plan.offset + 10 >= plan.count}
              onClick={() => void calculate(settings, plan.offset + 10)}
            >
              {en ? "Next" : "下一组"}
            </button>
          </div>
          {source && (
            <form
              onSubmit={verify}
              onChange={() => setJudgement("")}
              className={styles.stack}
            >
              <label>
                {en ? "Citation" : "核对出处"}
                <select
                  value={row}
                  disabled={busy}
                  onChange={(e) => setRow(Number(e.target.value))}
                >
                  {plan.sources.map((s, i) => (
                    <option value={i} key={i}>
                      {plan.offset + i + 1}. {en ? "Page" : "原文页"} {s.page} ·{" "}
                      {s.ref.slice(0, 8)}
                    </option>
                  ))}
                </select>
              </label>
              <blockquote
                style={{
                  whiteSpace: "pre-wrap",
                  margin: 0,
                  overflowWrap: "anywhere",
                }}
                className={styles.card}
              >
                {source.text}
              </blockquote>
              <p className={styles.muted}>
                {en
                  ? "Enter the exact first occurrence in the form CNY 120.00. Matching a number does not approve a quote."
                  : "按原文首个匹配位置核对，格式如 CNY 120.00。金额命中仍须人工核查报价授权。"}
              </p>
              <div className={styles.fields}>
                <label>
                  {en ? "Currency" : "币种"}
                  <select name="currency" disabled={busy}>
                    {["CNY", "USD", "EUR", "GBP"].map((currency) => (
                      <option key={currency}>{currency}</option>
                    ))}
                  </select>
                </label>
                <label>
                  {en ? "Amount · two decimals" : "金额 · 两位小数"}
                  <input
                    name="amount"
                    inputMode="decimal"
                    maxLength={16}
                    required
                    pattern="(0|[1-9][0-9]{0,12})[.][0-9]{2}"
                    placeholder="120.00"
                    disabled={busy}
                  />
                </label>
              </div>
              <button className={buttonClass} disabled={busy}>
                {en ? "Check against source" : "核对原文金额"}
              </button>
              {judgement && (
                <p className={styles.warn} role="status">
                  {labels[judgement]?.[en ? 1 : 0]}
                </p>
              )}
            </form>
          )}
        </>
      )}
    </section>
  );
}
