"use client";
import { projectPath } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { Disclosure, useAuthorizedRead } from "./r8-radar-ui";
import { Notice, secondaryClass } from "./ui";
type Run = {
  run_id: string;
  trace_id: string;
  conditions_digest: string;
  author: string;
  kind: string;
  passed: number;
  tested: number;
  repair?: string;
  repair_owner?: string;
  meets: boolean;
  independent_pass: boolean;
  at: string;
};
export type Trace = {
  signing: null | { receipt_id: string; book_revision: number; criterion_id: string };
  current: boolean;
  direct_tests: number;
  changes: number;
  expansions: number;
  batches: { id: string; title: string; revision: number; runs: Run[]; verifier_id?: string }[];
  applies: boolean;
  charged_minutes: number | null;
  periods: {
    period_start: string;
    period_end: string;
    notice_on?: string;
    issues: string[];
    choice: "pending" | "adjust" | "renew" | "lost";
    read_back: boolean;
  }[];
  product: {
    id: string;
    issue: string;
    callback?: {
      verify: string;
      alternative: string;
      review_on: string;
      result?: { status: "verified" | "reopen" };
    };
  }[];
};
type Props = { auth: ProjectProps; oid: string; cid: string; revision: number };
const outcome = { pending: "待谈", renew: "已签原范围", adjust: "已签调整", lost: "不续约" };
export function TraceBody({ d, members }: { d: Trace; members: ProjectProps["assignees"] }) {
  const name = (id?: string) => members.find((x) => x.user_id === id)?.name ?? "回原记录核对";
  return (
    <section className="grid gap-3 text-sm" aria-label="本单履约核查">
      <div>
        <h4 className="font-semibold">交付范围 · {d.current ? "当前冻结版" : "历史冻结版"}</h4>
        {d.signing ? (
          <p>
            签发回执 {d.signing.receipt_id} · 应标稿第 {d.signing.book_revision} 版 · 条款{" "}
            {d.signing.criterion_id}
          </p>
        ) : (
          <p>未关联应标签发回执，按交付原件核对范围。</p>
        )}
        <p>
          现场测试 {d.direct_tests} 次 · 范围变更 {d.changes} 项 · 工单扩展 {d.expansions}{" "}
          项。新增需求单独估工。
        </p>
      </div>
      {!d.batches.length && <p>当前范围内暂无可核对的验收批次。</p>}
      {d.batches.map((b) => (
        <div key={b.id}>
          <h4 className="font-semibold">
            {b.title} · 第 {b.revision} 版
          </h4>
          {b.verifier_id && <p>待复验 · {name(b.verifier_id)}</p>}
          <ol>
            {b.runs.map((r) => (
              <li key={r.run_id} className="my-2 border-l-2 pl-3">
                <strong>
                  {r.kind === "verify_sample" ? "独立复验" : r.kind === "sample" ? "初验" : "重跑"}{" "}
                  {r.passed}/{r.tested}
                </strong>
                　{name(r.author)} · {r.independent_pass ? "复验通过" : !r.meets ? "不达标" : "尚不能封卷"}
                {r.repair && (
                  <p>
                    整改 · {name(r.repair_owner)} · {r.repair}
                  </p>
                )}
                <details>
                  <summary>样本与运行记录</summary>
                  {r.at} · 追踪号 {r.trace_id} · 条件摘要 {r.conditions_digest}
                </details>
              </li>
            ))}
          </ol>
        </div>
      ))}
      <div>
        <h4 className="font-semibold">服务与合同通知期</h4>
        <p>
          {!d.applies
            ? "未匹配正式合同，不计算合同 SLA"
            : d.charged_minutes === null
              ? "计时依据待复核"
              : `累计计时 ${d.charged_minutes} 分钟`}
        </p>
        {!d.periods.length && <p>暂无本单可核验的续约交接。</p>}
        {d.periods.map((p) => (
          <div key={p.period_start + p.period_end} className="my-2 border-l-2 pl-3">
            <p>
              {p.period_start} 至 {p.period_end}（不含） · 通知截止 {p.notice_on || "待补"} ·{" "}
              {outcome[p.choice]} · {p.read_back ? "服务已读回" : "待服务读回"}
            </p>
            <p>未履约或待核　{p.issues.join("、") || "未列出"}</p>
          </div>
        ))}
        <p>续约建议与签署记录均不自动确认收入。</p>
      </div>
      {d.product.length > 0 && (
        <div>
          <h4 className="font-semibold">我提报的产品问题</h4>
          {d.product.map((x) => (
            <div key={x.id}>
              <p>
                {x.issue} ·{" "}
                {!x.callback
                  ? "待产品答复或重新核对原件"
                  : x.callback.result?.status === "reopen"
                    ? "已重开"
                    : x.callback.result?.status === "verified"
                      ? "复验解决"
                      : "待本人复验"}
              </p>
              {x.callback && (
                <p>
                  {x.callback.alternative} · {x.callback.verify} · {x.callback.review_on}
                  ，回到产品反馈登记复验结果。
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
function Read({ auth, oid, cid, revision }: Props) {
  const { data, busy, error, reload } = useAuthorizedRead<Trace>(
    projectPath(oid) + "/service-cases/" + cid + "?trace_revision=" + revision,
    auth.token,
    auth,
  );
  return (
    <>
      <button type="button" className={secondaryClass} disabled={busy} onClick={() => void reload(true)}>
        {busy ? "核对中…" : "重新核对依据"}
      </button>
      <Notice error={error} message="" />
      {data && <TraceBody d={data} members={auth.assignees} />}
    </>
  );
}
export function CommitmentTrace(p: Props) {
  return (
    <Disclosure title="核对签发条款、复验与续约缺口">
      <Read {...p} />
    </Disclosure>
  );
}
