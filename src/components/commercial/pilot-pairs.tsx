"use client";
import { PairedCosts } from "./pilot-paired-costs";
import { useState } from "react";
import { Disclosure, post, useAuthorizedRead } from "./r8-radar-ui";
import { ProjectForm, type ProjectField } from "./project-form";
import { Field, fieldClass, Notice, secondaryClass } from "./ui";
import {
  type AuthBoundary,
  useCommercialAction,
  useIdempotency,
} from "./use-commercial-action";

const roles = { sales: "销售", sa: "售前", delivery: "交付", service: "服务" };
const views = { author: "本人办理", judge: "独立盲评", receiver: "接手复述" };
const verdicts = {
  pass: "合格",
  fail: "缺项",
  wrong_lot: "错包",
  wrong_version: "错版",
  false_signature: "误签",
  proxy: "代签",
  scope: "超出授权",
};
const outcomes = {
  completed: "完成",
  failed: "失败",
  abandoned: "放弃",
  returned: "退回",
};
type Task = {
  task_ref: string;
  view: keyof typeof views;
  outcome: string;
  deliverable: string;
  done: boolean;
  product?: string;
  brief?: string;
  lot?: string;
  pair_id?: string;
  arm?: "baseline" | "local";
  opportunity_id?: string;
  standard?: string[];
  reviews?: { verdict: keyof typeof verdicts; reason: string }[];
  disputed?: boolean;
  matches?: Record<string, boolean>;
};
type Audit = {
  blockers:string[];incidents:Record<string,number>;
  novice:Record<string,{people:number;qualified:number;meets:boolean}>;
  handoffs:{receiver:keyof typeof roles;arm:string;submitted:number;complete:number;assigned:number}[];
  groups:{role:keyof typeof roles;arm:string;experience:string;qualified:number;assigned:number;first:number;assisted:number;overtime:number;no_time:number;repeated:number}[];
};
type Summary = {
  audit?:Audit;
  assigned: number;
  completed: number;
  failed: number;
  abandoned: number;
  disputed: number;
  qualified: number;
  pairs: number;
  unjudged: number;
  people: number;
  paired_people: number;
  returned: number;
  help_count: number;
  novices: Record<string, { qualified: number; people: number }>;
};
type Panel = {
  revision: number;
  cohort_id: string | null;
  paused: boolean;
  can_assign: boolean;
  items: Task[];
  summary: Summary | null;
};
type Props = AuthBoundary & {
  path: string;
  token: string;
  projects: [string, string][];
  manager: boolean;
  confirmed: boolean;
  active: boolean;
  editable: boolean;
};
type Submit = {
  busy: boolean;
  send: (v: Record<string, unknown>) => Promise<boolean>;
};
const text = (key: string, label: string): ProjectField => ({
  key,
  label,
  required: true,
});
function rate(n: number, d: number) {
  return d > 0
    ? n + " / " + d + "（" + ((n / d) * 100).toFixed(1) + "%）"
    : "暂无分母";
}
export function TrialAudit({audit:a}:{audit:Audit}){
 const arm=(id:string)=>id==="local"?"原生":"旧流程";
 return <section aria-label="配对质量核查" className="space-y-2">
 <h5 className="font-semibold">限定任务 · 合成演练</h5>
 {Object.entries(a.novice).map(([k,g])=><p key={k}>{roles[k as keyof typeof roles]}　{g.qualified}/{g.people} 人 · {g.meets?"模拟达标":"样本不足或未达标"}</p>)}
 <p>严重错误 {Object.values(a.incidents).reduce((s,n)=>s+n,0)} 起 · {a.blockers.join("、")||"分配与题面一致"}。真人试用尚无结论。</p>
 <details><summary>分岗查看先后顺序、超时与求助</summary>
 {a.groups.map(g=><p key={g.role+g.experience+g.arm}>{roles[g.role]} · {g.experience==="new"?"新人":"熟手"} · {arm(g.arm)} · 合格 {g.qualified}/{g.assigned} · 先做 {g.first} · 求助 {g.assisted} · 超时 {g.overtime} · 缺工时 {g.no_time} · 重交 {g.repeated}</p>)}</details>
 <details><summary>按接手岗位核对四项复述</summary>
 {a.handoffs.map(h=><p key={h.receiver+h.arm}>{roles[h.receiver]} · {arm(h.arm)} · 完整 {h.complete}/{h.assigned} · 已复述 {h.submitted}</p>)}</details></section>
}
function Results({ d }: { d: Summary }) {
  return (
    <section className="cu-project-card space-y-2 p-3" aria-label="演练汇总">
      <h4>
        按全部分配任务统计 · {d.assigned} 件 · 独立参与 {d.people} 人
      </h4>
      <p>
        完成 {rate(d.completed, d.assigned)} · 放弃{" "}
        {rate(d.abandoned, d.assigned)} · 失败 {d.failed}
      </p>
      <p>
        已判合格 {d.qualified} · 合格配对 {d.pairs} · 未判 {d.unjudged} · 有争议{" "}
        {d.disputed}
      </p>
      <p>
        配对人数 {d.paired_people} · 退回 {d.returned} 次 · 求助 {d.help_count}{" "}
        次
      </p>
      {d.audit && <TrialAudit audit={d.audit}/>}
      <table className="cu-ledger" aria-label="合成新人合格情况">
        <thead>
          <tr>
            <th scope="col">模拟岗位</th>
            <th scope="col">合格新人 / 独立新人</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(roles).map(([k, label]) => {
            const group = d.novices[k];
            return (
              <tr key={k}>
                <th scope="row">{label}</th>
                <td data-label="合格新人 / 独立新人">
                  {group ? rate(group.qualified, group.people) : "暂无分母"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p>
        模拟新人每项本地任务均须合格、无求助且本人工时不超过五分钟。熟手另记。真人通过数
        0。
      </p>
    </section>
  );
}
function Allocate({ busy, send }: Submit) {
  return (
    <ProjectForm
      fields={[
        {
          ...text("cohort_id", "演练组编号"),
          placeholder:
            "同组使用同一编号，可用字母、数字、汉字、点、短横线和下划线",
        },
        ...Object.entries(roles).map(([key, label]) => ({
          key,
          label: label + "熟练度",
          required: true,
          options: [
            ["new", "新人"],
            ["experienced", "熟手"],
          ] as const,
        })),
      ]}
      submit="分配双题"
      busy={busy}
      send={({ cohort_id, ...experience }) =>
        send({ action: "assign", cohort_id, experience })
      }
    />
  );
}
function Work({
  task,
  projects,
  busy,
  send,
  canWrite,
}: { task: Task; projects: Props["projects"]; canWrite: boolean } & Submit) {
  const [outcome, choose] = useState("completed");
  const pending = !task.done || task.outcome === "returned";
  return (
    <>
      <p className="break-all">
        办理编号 {task.task_ref} · 对照组编号 {task.pair_id} ·{" "}
        {task.arm === "baseline" ? "原流程" : "本地方案"} · 项目{" "}
        {projects.find(([id]) => id === task.opportunity_id)?.[1] ??
          "请核实项目范围"}
      </p>
      <p>按上方编号在工时表登记本人各阶段时间。求助计次数，等待单列。</p>
      {task.brief && (
        <blockquote className="border-l-2 pl-3">{task.brief}</blockquote>
      )}
      {task.product && (
        <p className="whitespace-pre-wrap break-words">
          本人产物 · {task.product}
        </p>
      )}
      {task.outcome === "returned" && <p>已退回，请核对原题后重新提交。</p>}
      {canWrite && pending && (
        <>
          <Field label="办理结果">
            <select
              className={fieldClass}
              value={outcome}
              onChange={(e) => choose(e.target.value)}
            >
              {Object.entries(outcomes).map(([key, label]) => (
                <option value={key} key={key}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <ProjectForm
            fields={[
              text("lot", "本次标包编号"),
              {
                key: "product",
                kind: "textarea",
                label: "提交产物",
                required: outcome === "completed",
              },
              {
                key: "help_count",
                kind: "number",
                min: 0,
                max: 500,
                step: 1,
                label: "求助次数",
                required: true,
              },
              {
                key: "reason",
                label: "异常或退回原因",
                required: outcome !== "completed",
              },
            ]}
            submit={
              task.outcome === "returned" ? "再次提交本题" : "提交办理结果"
            }
            busy={busy}
            send={(f) =>
              send({
                action: "submit",
                task_ref: task.task_ref,
                outcome,
                lot: f.lot,
                product: f.product || undefined,
                help_count: Number(f.help_count),
                reason: f.reason || undefined,
              })
            }
          />
        </>
      )}
    </>
  );
}
function Blind({
  task,
  busy,
  send,
  canWrite,
}: { task: Task; canWrite: boolean } & Submit) {
  const judge = task.view === "judge";
  const both = judge && task.done && task.reviews?.length === 2;
  return (
    <>
      <blockquote className="whitespace-pre-wrap break-words border-l-2 pl-3">
        {task.product}
      </blockquote>
      {judge && task.standard?.length ? (
        <ul className="list-disc pl-4">
          {task.standard.map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ul>
      ) : null}
      {task.done && judge && !both && <p>本人已评分，待两人独立提交后对照。</p>}
      {!task.done && canWrite && task.product && (
        <ProjectForm
          fields={
            judge
              ? [
                  {
                    key: "verdict",
                    label: "评审结论",
                    options: Object.entries(verdicts),
                    required: true,
                  },
                  { ...text("reason", "独立评分依据"), kind: "textarea" },
                ]
              : [
                  text("next_action", "下一动作"),
                  text("stop_condition", "必须停下的条件"),
                  text("owner", "经办人"),
                  { ...text("due_on", "办理日期"), kind: "date" },
                ]
          }
          submit={judge ? "提交独立评分" : "提交接手复述"}
          busy={busy}
          send={(v) =>
            send({
              ...v,
              action: judge ? "score" : "retell",
              task_ref: task.task_ref,
            })
          }
        />
      )}
    </>
  );
}
function Feedback({ task }: { task: Task }) {
  if (!task.done) return null;
  const both = task.view !== "receiver" && task.reviews?.length === 2;
  const criteria = {
    next_action: "下一动作",
    stop_condition: "停止条件",
    owner: "经办人",
    due_on: "办理日期",
  };
  return (
    <>
      {both &&
        task.reviews?.map((r, i) => (
          <p key={i}>
            评审 {i + 1} · {verdicts[r.verdict]} · {r.reason}
          </p>
        ))}
      {both && task.disputed && (
        <p role="status">两份评分不一致，转评审负责人逐项核对。暂不计合格。</p>
      )}

      {task.view !== "judge" && task.matches && (
        <div>
          <h5>接手复述与冻结答案逐项对照</h5>
          <p>按原文精确匹配，换种说法可能需要人工复核。</p>
          {Object.entries(criteria).map(([k, v]) => (
            <p key={k}>
              {v} · {task.matches?.[k] === true ? "一致" : "待核"}
            </p>
          ))}
        </div>
      )}
    </>
  );
}
function available(tasks: Task[]) {
  const blocked = new Set<string>();
  return tasks.filter((t) => {
    if (t.view !== "author" || !t.pair_id) return true;
    if (blocked.has(t.pair_id)) return false;
    if (!t.done || t.outcome === "returned") blocked.add(t.pair_id);
    return true;
  });
}
function PanelBody(props: Props) {
  const path = props.path + "/paired-tasks";
  const read = useAuthorizedRead<Panel>(path, props.token, props);
  const submit = useCommercialAction(props),
    key = useIdempotency();
  const [view, show] = useState<Task["view"]>("author");
  const board = read.data;
  if (!board)
    return (
      <Notice
        error={read.error}
        message={read.busy ? "正在核对演练范围…" : undefined}
      />
    );
  const canWrite = props.editable && props.active && !board.paused;
  const busy = read.busy || submit.busy;
  const send = async (cmd: Record<string, unknown>) => {
    const body = { ...cmd, expected_revision: board.revision };
    const done = await submit.perform(() =>
      post<Panel>(path, props.token, {
        ...body,
        idempotency_key: key([path, body]),
      }),
    );
    if (done) {
      submit.setMessage("已登记本次操作。");
      await read.reload();
    }
    return !!done;
  };
  const items = available(board.items);
  const tasks = items.filter((t) => t.view === view);
  return (
    <>
      <p>
        合成演练 · {board.cohort_id ?? "尚未分组"} · 第 {board.revision} 版 ·
        原流程与本地方案交叉办理
      </p>
      {!props.editable && <p>演练已停止写入，可核对历史结果。</p>}
      {board.paused && props.editable && (
        <p role="alert">
          本组已暂停，请先核清错包、代签或授权问题。当前结果不得用于收益判断。
        </p>
      )}
      <button
        className={secondaryClass}
        type="button"
        disabled={busy}
        onClick={() => read.reload()}
      >
        重新核对任务
      </button>
      {props.manager && board.summary && <Results d={board.summary} />}
      {props.manager && board.cohort_id && board.revision > 0 && (
        <PairedCosts
          token={props.token}
          path={props.path}
          cohort={board.cohort_id}
          onExpired={props.onExpired}
          onForbidden={props.onForbidden}
        />
      )}
      {props.manager && board.can_assign && canWrite && (
        <Allocate busy={busy} send={send} />
      )}
      {board.revision === 0 && !board.can_assign && canWrite && (
        <p>等待负责人分配演练任务。</p>
      )}
      {props.confirmed && board.revision > 0 && (
        <>
          <nav aria-label="本人演练事项" className="flex flex-wrap gap-2">
            {Object.entries(views).map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={secondaryClass}
                aria-pressed={view === id}
                disabled={busy}
                onClick={() => show(id as Task["view"])}
              >
                {label} · {items.filter((t) => t.view === id && !t.done).length}
              </button>
            ))}
          </nav>
          {view === "receiver" && <p>仅依据交接产物复述，不接受口头补答。</p>}
          {!tasks.length && <p>当前没有可见事项。</p>}
          {tasks.map((task, i) => (
            <details
              className="cu-project-card p-3"
              key={view + "-" + task.task_ref}
            >
              <summary>
                {i + 1} · {task.deliverable} ·{" "}
                {task.view === "author"
                  ? (outcomes[task.outcome as keyof typeof outcomes] ??
                    "待办理")
                  : task.done
                    ? "已提交"
                    : "待提交"}
              </summary>
              <Feedback task={task} />
              {view === "author" ? (
                <Work
                  task={task}
                  projects={props.projects}
                  canWrite={canWrite}
                  busy={busy}
                  send={send}
                />
              ) : (
                <Blind
                  task={task}
                  canWrite={canWrite}
                  busy={busy}
                  send={send}
                />
              )}
            </details>
          ))}
        </>
      )}
      <Notice error={submit.error} message={submit.message} />
    </>
  );
}
export function PilotPairs(props: Props) {
  return (
    <Disclosure title="双题演练与独立复核">
      {!props.active && props.editable ? (
        <p>请先由四个账号分别确认本人范围。</p>
      ) : (
        <PanelBody {...props} />
      )}
    </Disclosure>
  );
}
