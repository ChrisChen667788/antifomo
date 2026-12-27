import { useState, type FormEvent } from "react";
import type { Panel } from "./wave-coach";
import { buttonClass } from "./ui";
import styles from "./wave-lab.module.css";

export type Card = {
  method: string;
  revision: number;
  stage: string;
  region: string;
  job: string;
  independent: boolean;
  state: string;
};
type Result = {
  reviewed: boolean;
  fingerprint: string;
  fields: Record<string, string> | null;
  redactions: { field: string; category: string; start: number; end: number }[];
  blockers: string[];
  trace: { reason: string; revision: string; record: string }[];
};
const industries = ["digital", "public", "finance", "health", "other"];
const scales = ["small", "medium", "large"];
const jobs = ["sales", "sa", "delivery", "service"];
const situations = ["discovery", "quote", "handoff", "acceptance", "support"];
const categories = ["person", "customer", "quote", "project"];
const words: Record<string, string[]> = {
  sales: ["销售", "Sales"],
  sa: ["售前", "Presales"],
  delivery: ["交付", "Delivery"],
  service: ["服务", "Service"],
  digital: ["数字化", "Digital"],
  public: ["公共服务", "Public sector"],
  finance: ["金融", "Finance"],
  health: ["医疗", "Health"],
  other: ["其他", "Other"],
  small: ["小型", "Small"],
  medium: ["中型", "Medium"],
  large: ["大型", "Large"],
  discovery: ["调研", "Discovery"],
  quote: ["报价", "Quotation"],
  handoff: ["交接", "Handoff"],
  acceptance: ["验收", "Acceptance"],
  support: ["支持", "Support"],
  person: ["人员", "People"],
  customer: ["客户", "Customer"],
  project: ["项目代号", "Project codes"],
  unclassified: ["需人工排查", "Manual check"],
  separation: ["须由独立的项目主管复核", "Independent manager required"],
  industry: ["行业不匹配", "Different industry"],
  scale: ["规模不匹配", "Scale differs"],
  job: ["岗位不匹配", "Different role"],
  forbidden: ["属于禁用情形", "Excluded situation"],
  rewrite: [
    "需返回原方法改写敏感内容",
    "Rewrite the source to remove sensitive material",
  ],
  rework: ["存在返工记录", "Rework reported"],
  counterexample: ["反例阻止复用", "Counterexample blocks reuse"],
  unresolved_revision: ["版本待核", "Unresolved version"],
  condition: ["适用范围", "Scope"],
  question: ["提问", "Question"],
  stop: ["停止条件", "Stop"],
  verify: ["复核", "Verify"],
  failed: ["未达预期", "Failed"],
  unsafe: ["存在风险", "Unsafe"],
  no_longer_applies: ["不再适用", "Outdated"],
  draft: ["草稿", "Draft"],
  published: ["已发布", "Published"],
};

export function CaseReview({ en, run, busy, pool }: Panel & { pool: Card[] }) {
  const [method, setMethod] = useState(pool[0]?.method);
  const [result, setResult] = useState<Result | null>(null);
  const [checked, setChecked] = useState<string[]>([]);
  const row = pool.find((item) => item.method === method);
  const label = (value: string) => words[value]?.[en ? 1 : 0] || value;
  const pick = (
    title: string,
    name: string,
    options: string[],
    initial?: string,
  ) => (
    <label>
      {title}
      <select defaultValue={initial} name={name}>
        {options.map((o) => (
          <option key={o} value={o}>
            {label(o)}
          </option>
        ))}
      </select>
    </label>
  );
  if (!row)
    return (
      <p className={styles.card}>
        {en
          ? "No visible current method. Save a method draft against an approved project lesson first."
          : "暂无可查看的有效方法。请先从通过复核的项目经验创建方法草稿。"}
      </p>
    );
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const payload: Record<string, unknown> = { action: "check", method };
    for (const key of [
      "industry",
      "scale",
      "target_industry",
      "target_scale",
      "target_job",
      "situation",
    ])
      payload[key] = form.get(key);
    payload.forbidden = form.getAll("forbidden");
    payload.aliases = Object.fromEntries(
      categories.map((k) => [
        k,
        String(form.get(k))
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
      ]),
    );
    const reason = form.get("failure");
    if (reason)
      payload.failures = [{ revision: method, record: "local1", reason }];
    if (result && !result.blockers.length && !result.reviewed) {
      payload.confirm = result.fingerprint;
      payload.checked = checked;
    }
    setResult(await run<Result>(payload));
  }
  const confirming = !!result && !result.reviewed && !result.blockers.length;
  return (
    <form onSubmit={submit} className={styles.stack}>
      <fieldset
        key={method}
        disabled={busy}
        style={{ padding: 0, border: 0, margin: 0, minInlineSize: 0 }}
        className={styles.stack}
        onChange={() => {
          setResult(null);
          setChecked([]);
        }}
      >
        <label>
          {en ? "Method and revision" : "经验方法及版本"}
          <select value={method} onChange={(e) => setMethod(e.target.value)}>
            {pool.map((p) => (
              <option key={p.method} value={p.method}>
                {label(p.job)} · {p.region} · {label(p.state)} · v{p.revision} ·{" "}
                {p.method.slice(0, 8)}
              </option>
            ))}
          </select>
        </label>
        <p className={styles.muted}>
          {en
            ? "Check the original method. Enter applicability for this trial only."
            : "对照原方法填写本次适用条件。条件仅供此次核对。"}
        </p>
        <div className={styles.fields} key={method}>
          {pick(en ? "Source industry" : "原行业", "industry", industries)}
          {pick(en ? "Source scale" : "原规模", "scale", scales)}
          {pick(
            en ? "Target industry" : "目标行业",
            "target_industry",
            industries,
          )}
          {pick(en ? "Target scale" : "目标规模", "target_scale", scales)}
          {pick(en ? "Target role" : "目标岗位", "target_job", jobs, row.job)}
          {pick(en ? "Target situation" : "本次情形", "situation", situations)}
        </div>
        <div className={styles.card}>
          <b>
            {en
              ? "Excluded situations · select at least one"
              : "禁用情形 · 至少选一项"}
          </b>
          <div className={styles.actions}>
            {situations.map((key) => (
              <label key={key}>
                <input type="checkbox" name="forbidden" value={key} />
                {label(key)}
              </label>
            ))}
          </div>
        </div>
        <details>
          <summary>
            {en ? "Additional aliases · one per line" : "补充别名 · 每行一条"}
          </summary>
          <div className={styles.fields}>
            {categories.map((k) => (
              <label key={k}>
                {label(k)}
                <textarea name={k} rows={2} maxLength={800} />
              </label>
            ))}
          </div>
        </details>
        <label>
          {en ? "Counterexample for this version" : "当前版本的反例"}
          <select name="failure">
            <option value="">{en ? "None supplied" : "未提供"}</option>
            {["failed", "unsafe", "no_longer_applies"].map((reason) => (
              <option value={reason} key={reason}>
                {label(reason)}
              </option>
            ))}
          </select>
        </label>
      </fieldset>
      {result && (
        <div className={styles.card} role="status">
          <b>
            {en ? "Review" : "核对"} · {method.slice(0, 10)} ·{" "}
            {result.redactions.length} {en ? "flags" : "处标记"}
          </b>
          {result.redactions.map((r, i) => (
            <p key={i}>
              {label(r.field)} · {label(r.category)} · [{r.start}, {r.end})
            </p>
          ))}
          {result.trace.map((r, i) => (
            <p key={i}>
              {label(r.reason)} · {r.revision.slice(0, 10)} /{" "}
              {r.record.slice(0, 10)}
            </p>
          ))}
          {!!result.blockers.length && (
            <p className={styles.warn}>
              {result.blockers.map(label).join(" · ")}
            </p>
          )}
          {result.fields &&
            Object.entries(result.fields).map(([k, v]) => (
              <p key={k}>
                {label(k)} · {v}
              </p>
            ))}
        </div>
      )}
      {confirming && (
        <>
          <p>
            {en
              ? "Check all four categories against the original, even if no flags were found."
              : "请逐项对照原件，未标记的内容也须核对。"}
          </p>
          <div className={styles.actions}>
            {categories.map((k) => (
              <label key={k}>
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={checked.includes(k)}
                  onChange={(e) =>
                    setChecked(
                      e.target.checked
                        ? [...checked, k]
                        : checked.filter((x) => x !== k),
                    )
                  }
                />
                {label(k)}
              </label>
            ))}
          </div>
        </>
      )}
      {!result?.reviewed && (
        <button
          className={buttonClass}
          disabled={busy || (confirming && checked.length !== 4)}
        >
          {confirming
            ? en
              ? "Show checked local copy"
              : "查看核对后的本地副本"
            : en
              ? "Check scope and redactions"
              : "检查范围与去标识标记"}
        </button>
      )}
    </form>
  );
}
