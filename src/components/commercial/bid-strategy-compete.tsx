"use client";
import { useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { Picker, type Book } from "./r12-bid-editor";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { ProjectForm } from "./project-form";
import {
  buttonClass,
  secondaryClass,
  Field,
  fieldClass,
  canReview,
} from "./ui";
import { beijing } from "./bid-meeting-logic";
import styles from "./bid-meeting.module.css";
import layout from "./bid-strategy.module.css";

type Claim = {
  id: string;
  revision: number;
  subject: string;
  title: string;
  body: string;
  product_version: string;
  scope: string;
  limitations: string;
  quotes: string[];
  kind: string;
  terms: string[];
  expires_at: string;
  expires_soon: boolean;
  conflicts: {
    title: string;
    body: string;
    warnings: string[];
    expires_at?: string;
  }[];
};
type Role = { id: string; label: string; question: string; advice: string };
type Match = {
  bid_id: string;
  target: string;
  revision: number;
  bid_revision: number;
  stamp: string;
  limited: boolean;
  items: Claim[];
  roles: Role[];
};
type Props = { book: Book; url: string; project: ProjectProps; bidId: string };
const labels: Record<string, string> = {
  tested: "测试记录",
  customer_confirmed: "客户确认",
  public_fact: "公开事实",
};
const coaching: Record<string, [RegExp, string]> = {
  sales: [/影响|成本|优先|预算|业务/, "追问业务影响和优先级。"],
  sa: [/采样|同一|并发|测量|指标|数据集|延时|环境/, "明确复测环境或验收指标。"],
  delivery: [/验收|回退|责任|交接|依赖/, "补充交付责任、依赖或回退条件。"],
};
export function coach(
  role: string,
  answer: string,
  terms: string[],
  conflict: boolean,
) {
  const feedback: string[] = [];
  const [rule, note] = coaching[role] ?? coaching.sales;
  if (!rule.test(answer)) feedback.push(note);
  if (!terms.some((word) => answer.toLowerCase().includes(word)))
    feedback.push("对照原句，点出正在讨论的具体能力。");
  if (!/[?？]/.test(answer)) feedback.push("给采购方一个可以具体回答的问题。");
  if (!/核对|复测|确认|验证|报告|原文|依据|样本/.test(answer))
    feedback.push("约定需要查看的证据或下一步验证动作。");
  if (/保证|一定|绝对|全面领先|完全不支持|百分之百|肯定/.test(answer))
    feedback.push("把绝对承诺改成可核实的条件。");
  if (conflict && !/待核|冲突|不同|不一致|矛盾|待确认/.test(answer))
    feedback.push("依据存在分歧，先说明待核范围。");
  return feedback;
}
export function CompetitivePractice(props: Props) {
  const candidates = props.book.criteria.filter(
    (c) => !["changed", "retired"].includes(c.status),
  );
  const [target, pick] = useState(candidates[0]?.id ?? "");
  const current = candidates.find((c) => c.id === target);
  if (!current) return <p>请先登记能够定位采购原文的验收子项。</p>;
  return (
    <>
      <h4>从这一项采购要求准备异议应答</h4>
      <Picker
        label="对应验收子项"
        value={target}
        options={candidates.map((c) => [c.id, c.check])}
        onChange={pick}
      />
      <blockquote className={styles.quote}>{current.pin.quote}</blockquote>
      <MatchView key={target} {...props} target={target} />
    </>
  );
}
function MatchView({
  book,
  url,
  bidId,
  project,
  target,
}: Props & { target: string }) {
  const [result, show] = useState<Match>();
  const [selected, choose] = useState("");
  const { perform, busy, error, setError } = useCommercialAction(project);
  const seq = useRef(0);
  useEffect(() => {
    function clear() {
      seq.current++;
      show(undefined);
    }
    window.addEventListener("pagehide", clear);
    document.addEventListener("visibilitychange", clear);
    return () => {
      window.removeEventListener("pagehide", clear);
      document.removeEventListener("visibilitychange", clear);
    };
  }, []);
  useEffect(() => {
    if (!result?.items.length) return;
    const until = Math.min(
      ...result.items.flatMap((c) => [
        Date.parse(c.expires_at),
        ...c.conflicts.map((other) =>
          Date.parse(other.expires_at ?? c.expires_at),
        ),
      ]),
    );
    const timer = window.setTimeout(
      () => show(undefined),
      Math.min(15 * 60000, Math.max(0, until - Date.now())),
    );
    return () => clearTimeout(timer);
  }, [result]);
  async function load() {
    const turn = ++seq.current;
    show(undefined);
    const res = await perform(() =>
      commercialRequest<Match>(
        url + "?brief=compete&criterion_id=" + encodeURIComponent(target),
        project.token,
      ),
    );
    if (!res || seq.current !== turn || document.hidden) return;
    const data = res.value;
    if (
      data.bid_id !== bidId ||
      data.target !== target ||
      data.revision !== book.revision ||
      data.bid_revision !== book.bid_revision
    ) {
      setError("标包或原句已更新，请刷新后重试。");
      return;
    }
    choose(data.items[0]?.id ?? "");
    show(data);
  }
  const active = result?.items.find((r) => r.id === selected);
  if (!result)
    return (
      <>
        <p className={styles.hint}>
          仅查本人有权查看、已审核且未过期的竞品资料。切换浏览器标签或达到时限时，练习内容清空。
        </p>
        <div>
          <button
            type="button"
            className={buttonClass}
            disabled={busy}
            onClick={load}
          >
            {busy ? "正在匹配…" : "匹配已审竞品依据"}
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
      </>
    );
  return (
    <>
      {result.limited && (
        <p className={styles.warning}>
          仅核对前 200 条可见候选，最多展示 12 项，其他资料需回知识库核查。
        </p>
      )}
      {!active ? (
        <p>没有匹配的可用原句。先补齐场景和一手证据，避免猜测竞品结论。</p>
      ) : (
        <>
          <Picker
            label="可核实的竞品资料"
            options={result.items.map((c) => [
              c.id,
              c.subject + " · " + c.title + " · " + c.product_version,
            ])}
            value={selected}
            onChange={choose}
          />
          <article className={styles.record}>
            <div className={styles.line}>
              <strong>
                {active.title} · 第 {active.revision} 版
              </strong>
              <span>
                {labels[active.kind] ?? "已审资料"}　{active.scope}
              </span>
              <span className={styles.hint}>
                命中 {active.terms.join("、")}
              </span>
            </div>
            <p>{active.body}</p>
            {active.quotes.map((q, i) => (
              <blockquote key={i} className={styles.quote}>
                依据原句　{q}
              </blockquote>
            ))}
            <p className={active.expires_soon ? styles.warning : styles.hint}>
              {active.expires_soon ? "14 天内到期 · " : ""}有效至{" "}
              {beijing(active.expires_at)}（北京时间）　
              {active.limitations || "适用限制待确认"}
            </p>
            {active.conflicts.map((c, i) => (
              <div key={i} className={styles.notice}>
                <strong>待复测 · {c.warnings.join("、")}</strong>
                <p>
                  {c.title}　{c.body}
                </p>
              </div>
            ))}
          </article>
          <Practice
            key={selected}
            match={result}
            claim={active}
            project={project}
            locked={book.blockers.some((b) =>
              ["closed", "lot_inactive"].includes(b.code),
            )}
          />
        </>
      )}
    </>
  );
}
function Practice({
  match,
  claim,
  project,
  locked,
}: {
  match: Match;
  claim: Claim;
  project: ProjectProps;
  locked: boolean;
}) {
  const [id, select] = useState(match.roles[0].id);
  const role = match.roles.find((r) => r.id === id)!;
  return (
    <>
      <div className={styles.line}>
        <Picker
          label="练习岗位"
          value={id}
          options={match.roles.map((r) => [r.id, r.label])}
          onChange={select}
        />
        <span className={styles.hint}>{role.advice}</span>
      </div>
      <Interview
        key={id}
        role={role}
        project={project}
        claim={claim}
        match={match}
        locked={locked}
      />
    </>
  );
}
function Interview({
  role,
  claim,
  project,
  match,
  locked,
}: {
  role: Role;
  claim: Claim;
  match: Match;
  project: ProjectProps;
  locked: boolean;
}) {
  const [text, change] = useState("");
  const [checked, evaluate] = useState(false);
  const [done, finish] = useState(false);
  const { perform, busy, error, setError } = useCommercialAction(project);
  const idem = useIdempotency();
  const advice = coach(role.id, text, claim.terms, !!claim.conflicts.length);
  useWorkspaceUnsaved(!!text && !done);
  return (
    <>
      <p className={styles.quote}>参考问法　{role.question}</p>
      <Field label="我准备怎么问">
        <textarea
          className={fieldClass}
          rows={3}
          value={text}
          maxLength={1200}
          disabled={busy || done}
          onChange={(e) => {
            change(e.target.value);
            evaluate(false);
          }}
        />
      </Field>
      {!done && (
        <div className={styles.line}>
          <button
            type="button"
            className={secondaryClass}
            disabled={busy || !text.trim()}
            onClick={() => evaluate(true)}
          >
            检查问法
          </button>
          <span className={styles.hint}>
            仅按关键词提示，不代表事实通过审核。
          </span>
        </div>
      )}
      {checked && advice.length > 0 && (
        <ul className={layout.tips} role="status">
          {advice.map((a) => (
            <li key={a}>{a}</li>
          ))}
        </ul>
      )}
      {done ? (
        <p role="status" className={styles.notice}>
          核查问题已留在本项目「竞品异议」，可交产品同事继续验证。
        </p>
      ) : (
        checked &&
        !advice.length && (
          <>
            <p className={styles.notice}>
              已覆盖岗位问题、具体能力和验证动作。请人工核对问法，再记录未决事项。
            </p>
            {canReview(project.space.role) && !locked && (
              <ProjectForm
                busy={busy}
                fields={[
                  {
                    key: "unresolved",
                    label: "还需谁提供什么反证",
                    kind: "textarea",
                    required: true,
                    placeholder:
                      "例如请产品工程师提供同版本断网运行记录和复测报告。",
                  },
                ]}
                submit="保存到项目竞品异议"
                send={async (fields) => {
                  const input = {
                    objection: text.trim(),
                    unresolved: fields.unresolved,
                    entry_id: claim.id,
                    entry_revision: claim.revision,
                    bid_focus: {
                      bid_id: match.bid_id,
                      target: match.target,
                      stamp: match.stamp,
                      role: role.id,
                    },
                  };
                  const api =
                    projectPath(project.opportunity.id) +
                    "/sales-development/objections";
                  const saved = await perform(() =>
                    commercialRequest<{ data: { state: string } }>(
                      api,
                      project.token,
                      sendJSON({
                        ...input,
                        idempotency_key: idem({ ...input, api }),
                      }),
                    ),
                  );
                  if (!saved) return false;
                  if (saved.value.data.state !== "supported") {
                    setError("依据已变化，请返回项目复核。");
                    return false;
                  }
                  finish(true);
                  return true;
                }}
              />
            )}
            {error && <p role="alert">{error}</p>}
          </>
        )
      )}
    </>
  );
}
