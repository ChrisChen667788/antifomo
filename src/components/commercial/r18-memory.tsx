"use client";
import { useState } from "react";
import type { MethodMode, RecallResult } from "@/lib/api/commercial-memory";
import styles from "./r18-memory.module.css";

const prompts = {
  销售: [
    "同一采购主体下有多个标包，怎样核对线索归属？",
    "首访时，如何分别核实业务负责人和预算审批人？",
  ],
  售前: [
    "经销商提交了证明，怎么核对授权期限与标包范围？",
    "实测值和招标参数有差异，如何逐项写明技术偏离？",
  ],
  交付: [
    "演示时提出的额外需求，怎么核实签发范围再移交实施？",
    "验收样本复测前，如何确认环境与脚本版本一致？",
  ],
  服务: [
    "首次响应遇到节假日，怎样核对服务日历和暂停条款？",
    "计划停机前要核对哪些维护授权和回退条件？",
  ],
};
type Role = keyof typeof prompts;
type Assist = Exclude<MethodMode, "baseline">;

export function MethodTools({
  busy,
  project,
  query,
  run,
  fill,
  recall,
}: {
  busy: boolean;
  project: boolean;
  query: string;
  run: (mode: Assist) => void;
  fill: (query: string) => void;
  recall: RecallResult | null;
}) {
  const [role, setRole] = useState<Role>("销售");
  return (
    <section className={styles.tools} aria-label="按任务找方法">
      <div className={styles.bar}>
        <div className={styles.actions}>
          <button
            type="button"
            disabled={busy || !query.trim()}
            onClick={() => run("task")}
          >
            按任务找方法
          </button>
          {project && (
            <button
              type="button"
              disabled={busy || !query.trim()}
              onClick={() => run("hybrid")}
            >
              用本机向量复核
            </button>
          )}
        </div>
        <span className={styles.help}>试用 · 仅这一次 · 不调用外部提供者</span>
      </div>
      <p className={styles.help}>
        只查当前{project ? "项目" : "空间"}已审核的本地团队方法。
        {project ? "本机向量仅在任务候选中调整顺序。" : ""}
        上方主按钮沿用原检索。
      </p>
      {recall?.method_mode && recall.method_mode !== "baseline" && (
        <p role="status">
          {recall.method_mode === "task"
            ? "本次按任务匹配"
            : recall.semantic_status === "matched"
              ? "本次已用本机向量复核"
              : recall.items.length
                ? "本次保留本地任务顺序"
                : "本次没有可复核的候选"}
        </p>
      )}
      {recall && <MethodComparison result={recall} />}
      <details className={styles.guide}>
        <summary>按岗位选择示例问法</summary>
        <div role="group" aria-label="选择岗位" className={styles.actions}>
          {(Object.keys(prompts) as Role[]).map((name) => (
            <button
              type="button"
              key={name}
              disabled={busy}
              aria-pressed={role === name}
              onClick={() => setRole(name)}
            >
              {name}
            </button>
          ))}
        </div>
        <p className={styles.help}>
          将示例填入问题框，按当前项目情况改写后再检索。无需填写客户名称或敏感数据。
        </p>
        {prompts[role].map((q) => (
          <div key={q} className={styles.bar}>
            <span className={styles.prompt}>{q}</span>
            <button type="button" disabled={busy} onClick={() => fill(q)}>
              {query.trim() ? "替换问题" : "填入问题"}
            </button>
          </div>
        ))}
      </details>
    </section>
  );
}

export function MatchReview({ item }: { item: RecallResult["items"][number] }) {
  const hit = item.method_evidence;
  const [completed, tick] = useState<number[]>([]);
  if (!hit) return null;
  const fields = item.skill_fields;
  const checks = [
    hit.question,
    "已核对下方引用的来源与适用版本",
    fields
      ? "已确认没有触发暂停条件，或已转交责任人"
      : "未单列暂停条件，已请责任人确认适用性",
    ...(fields?.handoff ? ["已确认交接物和接收人"] : []),
  ];
  return (
    <div className={styles.why}>
      <div className={styles.bar}>
        <strong>{hit.topic}</strong>
        <span className={styles.help}>
          第 {item.revision} 版 · {item.source_refs.length} 条来源
        </span>
      </div>
      <p className={styles.help}>
        依据{hit.section}匹配
        {hit.tokens.length > 0
          ? "，共同用词包括" + hit.tokens.join("、")
          : "，按相同任务归类"}
        。
      </p>
      <details className={styles.guide}>
        <summary>
          采用前自查 · 已核 {completed.length}/{checks.length} 项
        </summary>
        {checks.map((check, i) => (
          <label key={i}>
            <input
              type="checkbox"
              checked={completed.includes(i)}
              onChange={(e) =>
                tick(
                  e.target.checked
                    ? [...completed, i]
                    : completed.filter((x) => x !== i),
                )
              }
            />
            {check}
          </label>
        ))}
        <p className={styles.help}>
          只在本次阅读保留。勾选不代表采纳、审批或客户确认。
        </p>
      </details>
    </div>
  );
}

export function MethodComparison({ result }: { result: RecallResult }) {
  if (result.method_mode !== "hybrid" && result.method_mode !== "task")
    return null;
  const pair = result.items.slice(0, 2);
  if (
    pair.length < 2 ||
    pair.some((item) => !item.method_evidence || !item.skill_fields)
  )
    return null;
  return (
    <details className={styles.guide}>
      <summary>对照前两条方法的适用条件</summary>
      <div className={styles.pair}>
        {pair.map((item, i) => {
          const fields = item.skill_fields!;
          return (
            <div className={styles.why} key={item.id}>
              <div className={styles.help}>
                方法 {i + 1} · {fields.role} · 第 {item.revision} 版
              </div>
              <strong>{fields.applies}</strong>
              <dl className={styles.fields}>
                <dt>何时暂停</dt>
                <dd>{fields.stop}</dd>
                <dt>交接产物</dt>
                <dd>{fields.handoff}</dd>
              </dl>
            </div>
          );
        })}
      </div>
      <p className={styles.help}>
        先核对适用条件和暂停条件，再展开原文核对依据。排序不代表已获授权。
      </p>
    </details>
  );
}
