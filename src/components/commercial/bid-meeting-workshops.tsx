"use client";
import { useState } from "react";
import { Field, fieldClass, secondaryClass } from "./ui";
import { ProjectForm } from "./project-form";
import { Picker, type Book, type Send } from "./r12-bid-editor";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import {
  type Trial,
  comparison,
  prompts,
  questionDraft,
  preread,
} from "./bid-meeting-logic";
import styles from "./bid-meeting.module.css";

type Open = (page: string, target?: string) => void;
const protocols = [
  "使用相同数据集",
  "软硬件配置一致",
  "并发量一致",
  "采样窗口一致",
];
export function CompetitorTrial() {
  const [metric, setMetric] = useState<"p95" | "throughput">("p95");
  return (
    <>
      <h4>竞品复测 · 单项指标对照</h4>
      <Picker
        label="比较指标"
        value={metric}
        onChange={(value) => setMetric(value as typeof metric)}
        options={[
          ["p95", "P95 延时，越低越好"],
          ["throughput", "吞吐量，越高越好"],
        ]}
      />
      <TrialForm key={metric} metric={metric} />
    </>
  );
}
function TrialForm({ metric }: { metric: "p95" | "throughput" }) {
  const units =
    metric === "p95"
      ? [
          ["ms", "毫秒"],
          ["s", "秒"],
        ]
      : [
          ["rps", "请求/秒"],
          ["rpm", "请求/分"],
        ];
  const [trials, setTrials] = useState<Trial[]>(
    [0, 1].map(() => ({ ref: "", value: "", unit: units[0][0] })),
  );
  const [flags, confirm] = useState(protocols.map(() => false));
  useWorkspaceUnsaved(trials.some((t) => !!t.ref || !!t.value));
  function update(i: number, next: Partial<Trial>) {
    setTrials((rows) =>
      rows.map((row, k) => (k === i ? { ...row, ...next } : row)),
    );
    confirm(protocols.map(() => false));
  }
  const outcome = comparison(metric, trials[0], trials[1], flags);
  const format = (v: number) => Number(v.toPrecision(5)).toString();
  return (
    <>
      <div className={styles.columns}>
        {trials.map((row, i) => {
          const name = i ? "竞品" : "本方案";
          return (
            <fieldset key={name} className={styles.tile}>
              <legend>{name}</legend>
              <Field label={name + "报告与页码"}>
                <input
                  autoComplete="off"
                  className={fieldClass}
                  placeholder="例：报告 A，第 3 页"
                  value={row.ref}
                  maxLength={160}
                  onChange={(event) => update(i, { ref: event.target.value })}
                />
              </Field>
              <div className={styles.split}>
                <Field label={name + "实测值"}>
                  <input
                    autoComplete="off"
                    className={fieldClass}
                    inputMode="decimal"
                    value={row.value}
                    maxLength={24}
                    onChange={(event) =>
                      update(i, { value: event.target.value })
                    }
                  />
                </Field>
                <Field label={name + "单位"}>
                  <select
                    className={fieldClass}
                    value={row.unit}
                    onChange={(event) =>
                      update(i, { unit: event.target.value })
                    }
                  >
                    {units.map(([key, text]) => (
                      <option key={key} value={key}>
                        {text}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
            </fieldset>
          );
        })}
      </div>
      <fieldset className={styles.line}>
        <legend>逐项核对报告条件</legend>
        {protocols.map((title, i) => (
          <label key={title}>
            <input
              type="checkbox"
              checked={flags[i]}
              onChange={() => confirm(flags.map((v, k) => (k === i ? !v : v)))}
            />{" "}
            {title}
          </label>
        ))}
      </fieldset>
      <div className={styles.notice} role="status">
        {"error" in outcome ? (
          outcome.error
        ) : (
          <>
            <strong>{outcome.preferred}</strong>　{format(outcome.x)} 对{" "}
            {format(outcome.y)} {outcome.unit}。本方案较竞品
            {outcome.pct === 0
              ? "无差异"
              : (outcome.pct > 0 ? "高 " : "低 ") +
                format(Math.abs(outcome.pct)) +
                "%"}
          </>
        )}
      </div>
      <p className={styles.hint}>
        仅用于会中复算。填写报告位置即可，请勿输入客户原始数据。切换前请自行留存，结果不写入响应正文。
      </p>
    </>
  );
}
const topics = [
  ["authorization", "授权范围"],
  ["performance", "测评条件"],
  ["cutoff", "截标更正"],
  ["acceptance", "验收责任"],
] as const;
export function Ask({
  book,
  lot,
  send,
  busy,
  edit,
  open,
}: {
  book: Book;
  lot: string;
  send: Send;
  busy: boolean;
  edit: boolean;
  open: Open;
}) {
  const candidates = book.criteria.filter(
    (c) => !["changed", "retired"].includes(c.status),
  );
  const [id, select] = useState(candidates[0]?.id ?? "");
  const [topic, choose] = useState<keyof typeof prompts>("authorization");
  const c = candidates.find((c) => c.id === id);
  const locked =
    book.impact?.manual ||
    book.impact?.terminated ||
    book.receipts.some((r) => r.valid) ||
    book.blockers.some((b) =>
      ["closed", "lot_inactive", "unmapped_amendment"].includes(b.code),
    );
  if (!c || locked)
    return (
      <p>
        {book.receipts.some((r) => r.valid)
          ? "当前正文已签发。如有新更正，请按原流程复核签发状态。"
          : "没有可登记问题的子项，请核对原句、标包状态及更正。"}
      </p>
    );
  const related = book.questions.filter(
    (q) => !q.superseded && q.target === id,
  );
  const draft = questionDraft(lot, c, topic);
  return (
    <>
      <h4>把疑问写成采购方能答复的问题</h4>
      <Picker
        label="澄清子项"
        disabled={busy}
        options={candidates.map((item) => [item.id, item.check])}
        value={id}
        onChange={select}
      />
      <blockquote className={styles.quote}>采购原句　{c.pin.quote}</blockquote>
      {related.length > 0 && (
        <div className={styles.record}>
          <strong>已登记 {related.length} 问</strong>
          {related.map((q) => (
            <p key={q.id}>{q.question}</p>
          ))}
          <button
            type="button"
            className={secondaryClass}
            disabled={busy}
            onClick={() => open("evidence", c.id)}
          >
            查看或补录正式答复
          </button>
        </div>
      )}
      <Picker
        label="需要确认"
        disabled={busy}
        options={topics}
        value={topic}
        onChange={(value) => choose(value as typeof topic)}
      />
      <p className={styles.hint}>
        删去原文已说明的内容。登记仅留在本标包，收到正式答复并关联前会阻止签发。
      </p>
      {edit ? (
        <ProjectForm
          key={id + ":" + topic}
          busy={busy}
          fields={[
            {
              key: "question",
              label: "澄清问题草稿",
              initial: draft,
              required: true,
              kind: "textarea",
            },
          ]}
          submit="登记到当前标包"
          send={(fields) => send({ ...fields, action: "ask", target: id })}
        />
      ) : (
        <p>{draft}（只读）</p>
      )}
    </>
  );
}
export function Reading({ book, open }: { book: Book; open: Open }) {
  const { sections, missing } = preread(book);
  const [read, setRead] = useState<string[]>([]);
  return (
    <>
      <h4>把承诺逐段对回原句</h4>
      <div className={styles.line}>
        <progress
          max={sections.length || 1}
          value={read.length}
          aria-label="个人核读进度"
        />
        已核读 {read.length} / {sections.length} 段　服务端待处理{" "}
        {book.blockers.length} 项
      </div>
      <p className={styles.hint}>
        勾选只记录本页阅读进度，离开即清空。用词提示来自固定词表，签发仍须重新校验本版正文。
      </p>
      {missing.length > 0 && (
        <p className={styles.notice}>
          已复核，尚未编入正文　{missing.map((c) => c.check).join("、")}
        </p>
      )}
      {sections.map(({ s, cited, flags }) => (
        <article key={s.id} className={styles.record}>
          <label>
            <input
              type="checkbox"
              checked={read.includes(s.id)}
              onChange={(e) =>
                setRead(
                  e.target.checked
                    ? [...read, s.id]
                    : read.filter((id) => id !== s.id),
                )
              }
            />{" "}
            已核读「{s.heading}」
          </label>
          {flags.length > 0 && (
            <p className={styles.warning}>{flags.join(" · ")}</p>
          )}
          <p>{s.wording}</p>
          {cited.map((c, i) =>
            c ? (
              <div key={c.id} className={styles.quote}>
                <button
                  type="button"
                  className={styles.link}
                  onClick={() =>
                    open(c.status === "changed" ? "clauses" : "evidence", c.id)
                  }
                >
                  {c.check}
                </button>
                　{c.pin.quote}
              </div>
            ) : (
              <p key={i} className={styles.warning}>
                子项失联，需重编正文。
              </p>
            ),
          )}
        </article>
      ))}
      <div className={styles.line}>
        <button
          type="button"
          className={secondaryClass}
          onClick={() => open("draft")}
        >
          编辑响应正文
        </button>
        <button
          type="button"
          className={secondaryClass}
          onClick={() => open("sign")}
        >
          前往签发检查
        </button>
      </div>
    </>
  );
}
