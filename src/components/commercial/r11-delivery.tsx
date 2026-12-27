"use client";
import { AcceptanceSteps, RunComparison } from "./r17-acceptance";
import { DemandSubmission } from "./demand-events";

import { useCallback, useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { ProjectForm } from "./project-form";
import type { ProjectProps } from "./project-tools";
import { canReview, Field, fieldClass, Notice, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  type Action,
  type Board,
  type Lot,
  type CustomerReport,
  actionLabels,
  lotActions,
  operationBody,
  scopeKey,
  stateLabels,
} from "./r11-delivery-fields";

type Event = {
  revision: number;
  at: string;
  action: string;
  note: string;
  actor_id: string;
};
type Send = (data: Record<string, unknown>, row?: Lot) => Promise<boolean>;

export function R11Delivery(props: ProjectProps) {
  return (
    <Ledger
      key={JSON.stringify([
        props.token,
        props.space.space_id,
        props.space.role,
        props.userId,
        props.persona,
        props.opportunity.id,
      ])}
      {...props}
    />
  );
}

function Ledger(props: ProjectProps) {
  const { perform, busy, error, message, setMessage } =
    useCommercialAction(props);
  const [board, setBoard] = useState<Board | null>(null),
    [selected, select] = useState("");
  const seq = useRef(0),
    idem = useIdempotency();
  const [checking, setChecking] = useState(false);
  const path = projectPath(props.opportunity.id) + "/acceptance-ledger",
    token = props.token;
  const load = useCallback(async () => {
    const version = ++seq.current;
    setChecking(true);
    const result = await perform(() => commercialRequest<Board>(path, token));
    if (seq.current === version) {
      setBoard(result?.value ?? null);
      setChecking(false);
    }
  }, [perform, path, token]);
  const invalidate = useCallback(() => {
    seq.current += 1;
  }, []);
  useEffect(() => {
    let active = true;
    const refresh = () => {
      if (active && document.visibilityState !== "hidden") void load();
    };
    void Promise.resolve().then(refresh);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      active = false;
      invalidate();
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [invalidate, load]);
  const send: Send = async (body, row) => {
    const value = { ...body, expected_revision: row?.revision ?? 0 };
    const key = idem({ row: row?.id ?? null, value });
    const result = await perform(() =>
      commercialRequest<Lot>(
        path + (row ? "/" + row.id : ""),
        token,
        sendJSON({ ...value, idempotency_key: key }),
      ),
    );
    if (!result) return false;
    select(result.value.id);
    await load();
    setMessage("办理记录已保存。");
    return true;
  };
  const current =
    board?.items.find((r) => r.id === selected) ?? board?.items[0];
  const writable = canReview(props.space.role),
    builder = writable && ["sa", "delivery"].includes(props.persona ?? "");
  return (
    <section className="cu-panel space-y-4 p-4">
      <header className="flex items-center justify-between gap-3">
        <h3 className="font-semibold">交付验收台账</h3>
        <button
          className={secondaryClass}
          onClick={() => void load()}
          disabled={busy}
        >
          刷新台账
        </button>
      </header>
      <Notice error={error} message={message} />
      {!board && !error && <p role="status">正在读取项目冻结范围…</p>}
      {board && (
        <div hidden={checking} aria-busy={checking} className="space-y-3">
          <p>
            已登记 {board.items.length} 批 · 待覆盖的冻结条目{" "}
            {board.unmapped.length} 项
          </p>
          {!!board.unmapped.length && (
            <details>
              <summary>待覆盖条目</summary>
              <ul>
                {board.unmapped.map((s) => (
                  <li key={scopeKey(s)}>
                    {s.title} · 第 {s.revision} 版 · {s.criteria}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {builder &&
            (board.choices.length ? (
              <ProjectForm
                fields={[
                  {
                    key: "scope",
                    label: "冻结范围条目",
                    required: true,
                    options: board.choices.map((s) => [
                      scopeKey(s),
                      s.title +
                        " · " +
                        (s.purpose === "service" ? "服务" : "内部") +
                        "第 " +
                        s.revision +
                        " 版",
                    ]),
                  },
                  { key: "title", label: "验收批次", required: true },
                  {
                    key: "boundary",
                    label: "本批边界",
                    kind: "textarea",
                    required: true,
                  },
                ]}
                busy={busy}
                submit="建立验收批次"
                disclosure={board.items.length ? "建立验收批次" : undefined}
                send={async (v) => {
                  const s = board.choices.find((c) => scopeKey(c) === v.scope);
                  return (
                    !!s &&
                    send({
                      title: v.title,
                      boundary: v.boundary,
                      scope: {
                        delivery_id: s.delivery_id,
                        item_id: s.item_id,
                        purpose: s.purpose,
                        revision: s.revision,
                      },
                    })
                  );
                }}
              />
            ) : (
              <p>
                先在本商机的交付项目中冻结内部或服务范围，再按条目建立验收批次。
              </p>
            ))}
          {board.items.length > 0 && (
            <Field label="查看批次">
              <select
                className={fieldClass}
                value={current?.id ?? ""}
                onChange={(e) => select(e.target.value)}
              >
                {board.items.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.data.title} · {stateLabels[row.data.state]}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {current && current.data.samples.some(s => !s.meets) && <DemandSubmission props={props} kind="r11_acceptance_lot" id={current.id} revision={current.revision} />}
          {current && (
            <LotDetail
              key={current.id + ":" + current.revision}
              {...{ row: current, board, props, busy, send }}
              fetchEvents={async () => {
                const result = await perform(() =>
                  commercialRequest<{ items: Event[] }>(
                    path + "/" + current.id,
                    token,
                  ),
                );
                return result?.value.items ?? [];
              }}
            />
          )}
          {!current && !builder && <p>本项目尚未登记验收批次。</p>}
        </div>
      )}
    </section>
  );
}

const runLabels: Record<string, string> = {
  sample: "首测",
  retest: "整改重跑",
  verify_sample: "独立复验",
};
const methods = { process: "流程调整", data: "数据改进", ai: "新增 AI" };

export function publicRecord(report: CustomerReport) {
  return [
    "验收测试记录 · 证据包第 " + report.revision + " 版",
    "SHA-256 " + report.packet_digest,
    "技术合格率要求 " + report.minimum_percent + "%",
    ...report.runs.map(
      (r) =>
        runLabels[r.kind] +
        " · 检查 " +
        r.tested +
        " 项，合格 " +
        r.passed +
        " 项（" +
        r.percent +
        "%） · " +
        (r.meets ? "达标" : "未达标"),
    ),
    "本记录仅列测试结果，签收状态以客户原件及其核对记录为准。",
  ].join("\n");
}

function PacketView({ row }: { row: Lot }) {
  return (
    <div className="space-y-2">
      {row.data.packets.map((packet) => (
        <details key={packet.revision}>
          <summary>
            第 {packet.revision} 版证据包 ·{" "}
            {packet.withdrawn ? "已撤回" : "已封卷"}
          </summary>
          <p>
            {packet.contents.boundary} · {packet.contents.protocol.population}
          </p>
          <p className="break-all">SHA-256 {packet.digest}</p>
          {packet.customer_report && !packet.withdrawn && (
            <a
              className={secondaryClass}
              download={"验收测试记录-" + packet.revision + ".txt"}
              href={
                "data:text/plain;charset=utf-8," +
                encodeURIComponent(publicRecord(packet.customer_report))
              }
            >
              下载对客测试记录
            </a>
          )}
          {packet.contents.samples.map((s, i) => (
            <p key={i}>
              检查 {s.tested}，合格 {s.passed} · {s.proof}
            </p>
          ))}
          {packet.withdrawn && <p>撤回原因 · {packet.withdrawn.reason}</p>}
          {packet.receipt && (
            <>
              <p>
                {packet.receipt.received_on} · {packet.receipt.contact} ·{" "}
                {packet.receipt.decision === "accepted"
                  ? "反馈同意"
                  : "退回整改"}
              </p>
              <p>
                {packet.receipt.note} · {packet.receipt.locator}
              </p>
              <p className="break-all">回执指纹 {packet.receipt.file_hash}</p>
              <p>{packet.receipt.checked?.finding ?? "等待第二人核对回执"}</p>
              {packet.receipt.checked &&
                packet.receipt.decision === "accepted" &&
                !packet.withdrawn &&
                packet.customer_report && (
                  <strong>本版回执已核，客户已签</strong>
                )}
            </>
          )}
        </details>
      ))}
    </div>
  );
}

function LotDetail({
  row,
  board,
  props,
  busy,
  send,
  fetchEvents,
}: {
  row: Lot;
  board: Board;
  props: ProjectProps;
  busy: boolean;
  send: Send;
  fetchEvents: () => Promise<Event[]>;
}) {
  const actionRef = useRef<HTMLSelectElement>(null);
  const [selected, setAction] = useState(""),
    [events, setEvents] = useState<Event[] | null>(null);
  const d = row.data;
  const actions = canReview(props.space.role)
    ? lotActions(
        row,
        board,
        props.persona ?? "",
        props.userId ?? "",
        props.assignees,
        props.space.role === "owner",
      )
    : [];
  const action = actions.find((a) => a.key === selected) ?? actions[0];
  const memberName = (id: string) =>
    props.assignees.find((member) => member.user_id === id)?.name ?? id;
  return (
    <article className="space-y-3 border-t pt-4">
      <h4 className="font-semibold">
        {d.title} ·{" "}
        {d.history_only ? "历史记录，缺基线摘要" : stateLabels[d.state]}
      </h4>
      <p>
        {row.scope_title} · {row.criteria}
      </p>
      <p>本批边界 · {d.boundary}</p>
      <AcceptanceSteps data={d} actions={actions} jump={() => actionRef.current?.focus()} />
      {d.dependencies.map((dep) => (
        <div key={dep.id}>
          <p>
            {dep.proof ? "已核实" : "待核实"} · {dep.requirement} ·{" "}
            {dep.owner_name ?? memberName(dep.owner_id)}
            {dep.proof && ` · ${dep.proof}`}
          </p>
          {dep.reassignments?.map((change) => (
            <p key={change.at} className="text-sm text-muted-foreground">
              {memberName(change.actor_id)} 将核实人从{" "}
              {change.from_owner_name ?? memberName(change.from_owner_id)} 改为{" "}
              {change.to_owner_name ?? memberName(change.to_owner_id)} ·{" "}
              {new Date(change.at).toLocaleString("zh-CN")} · {change.reason}
            </p>
          ))}
        </div>
      ))}
      {d.state === "draft" &&
        board.needs_proposal &&
        !board.proposals?.length && (
          <p role="alert">请先恢复有效的客户验证许可并确认启动版本。</p>
        )}
      {d.protocol?.basis_digest && (
        <div className="rounded-md border p-3">
          <p>
            {d.protocol.route && methods[d.protocol.route]} ·{" "}
            {d.protocol.sample_name} · {d.protocol.environment} · 脚本{" "}
            {d.protocol.script_version}
          </p>
          <p>原方法 {d.protocol.baseline_minutes} 人分钟/件</p>
          {d.protocol.poc ? (
            <p>
              客户验证 · {d.protocol.poc.success} · {d.protocol.poc.acceptance}
            </p>
          ) : (
            <p>直接签约 · 按冻结交付项复核</p>
          )}
          <details>
            <summary>检查原始清单和基线摘要</summary>
            <p className="break-all">{d.protocol.basis_digest}</p>
            <p>{d.protocol.sample_ids?.join("、")}</p>
          </details>
        </div>
      )}
      {d.verifier_id && <p>当前复验人 · {memberName(d.verifier_id)}</p>}
      {d.protocol && (
        <p>
          抽样计划 · {d.protocol.population} · 检查 {d.protocol.sample_size}{" "}
          项，合格率至少 {d.protocol.minimum_percent}%
        </p>
      )}
      <RunComparison data={d} />
      {d.samples.map((s, i) => (
        <p key={i}>
          第 {i + 1} 轮 · {s.kind && runLabels[s.kind]}{" "}
          {s.author && memberName(s.author)} · {s.passed}/{s.tested} 合格（
          {s.percent}%）· {s.meets ? "达标" : "待整改"} · {s.proof}
          {s.workflow_minutes != null && (
            <span className="block">
              全流程 {s.workflow_minutes} 人分钟/件
              {s.minutes_saved != null &&
                (s.minutes_saved > 0
                  ? " · 较原方法减少 " + s.minutes_saved
                  : s.minutes_saved < 0
                    ? " · 较原方法增加 " + Math.abs(s.minutes_saved)
                    : " · 与原方法相同")}
            </span>
          )}
          {s.trace_id && <small className="block">追踪号 {s.trace_id}</small>}
        </p>
      ))}
      {d.correction && (
        <p>
          整改 · {d.correction.cause} · {d.correction.fix}
        </p>
      )}
      <PacketView row={row} />
      {d.drill && (
        <p>
          回退演练 · {d.drill.result === "ready" ? "可切换" : "待重演"} ·{" "}
          {d.drill.rollback_steps} · {d.drill.proof}
        </p>
      )}
      {d.takeover && <p>服务已接管 · {d.takeover.runbook}</p>}
      {d.watches.map((w) => (
        <p key={w.ticket.id}>
          {w.title} · 开单 {new Date(w.opened_at).toLocaleString("zh-CN")} ·
          首响目标 {w.target_minutes} 分钟 ·{" "}
          {w.response
            ? w.response.elapsed_minutes +
              " 分钟 · " +
              (w.response.within_target ? "达标" : "超时") +
              " · " +
              w.response.proof
            : "等待首响记录"}
          {w.case_first_response_minutes != null &&
            " · 关联时工单按原日历计时 " +
              w.case_first_response_minutes +
              " 分钟"}
        </p>
      ))}
      {d.outcome && (
        <div>
          <strong>{d.outcome.metric}</strong>
          <p>
            {d.outcome.baseline_on} 至 {d.outcome.observed_on} ·{" "}
            {d.outcome.before} → {d.outcome.after} {d.outcome.unit} · 改善率{" "}
            {d.outcome.relative_percent === null
              ? "基线为零，无法计算"
              : d.outcome.relative_percent + "%"}
          </p>
          <p>
            {d.outcome.proof} ·{" "}
            {d.outcome.decision === "confirm"
              ? "已复核"
              : d.outcome.decision === "return"
                ? "待重采"
                : "待复核"}{" "}
            {d.outcome.finding}
          </p>
        </div>
      )}
      {d.lesson && (
        <div>
          <strong>项目复述</strong>
          <p>{d.lesson.question}</p>
          {d.lesson.rubric && <p>导师核对要点 · {d.lesson.rubric}</p>}
          {d.lesson.answers.map((a, i) => (
            <p key={i}>
              {props.assignees.find((p) => p.user_id === a.learner_id)?.name ??
                "成员"}{" "}
              · {a.answer} · {a.feedback ?? "待反馈"}
            </p>
          ))}
        </div>
      )}
      {actions.length > 0 && (
        <>
          <Field label="办理事项">
            <select
              className={fieldClass}
              ref={actionRef}
              value={action.key}
              onChange={(e) => setAction(e.target.value)}
            >
              {actions.map((a) => (
                <option key={a.key} value={a.key}>
                  {actionLabels[a.key]}
                </option>
              ))}
            </select>
          </Field>
          <OperationForm
            key={action.key}
            {...{ action, board, row, busy, send }}
          />
        </>
      )}
      <button
        type="button"
        className={secondaryClass}
        onClick={async () => setEvents(events ? null : await fetchEvents())}
      >
        {events ? "收起办理历史" : "查看办理历史"}
      </button>
      {events && (
        <ol className="space-y-2">
          {events.map((e) => (
            <li key={e.revision}>
              第 {e.revision} 版 · {actionLabels[e.action]} ·{" "}
              {new Date(e.at).toLocaleString("zh-CN")} · {e.note}
            </li>
          ))}
        </ol>
      )}
    </article>
  );
}

function OperationForm({
  action,
  board,
  row,
  busy,
  send,
}: {
  action: Action;
  board: Board;
  row: Lot;
  busy: boolean;
  send: Send;
}) {
  const [hash, setHash] = useState(""),
    [problem, setProblem] = useState("");
  const attempts = useRef(0);
  const [values, change] = useState<Record<string, string>>({});
  const plan = row.data.protocol;
  const checking = ["sample", "retest", "verify_sample"].includes(action.key);
  const altered =
    checking &&
    plan &&
    [
      values.environment &&
        values.environment.trim() !== plan.environment &&
        "环境",
      values.script_version &&
        values.script_version.trim() !== plan.script_version &&
        "脚本",
      values.sample_ids &&
        JSON.stringify(
          values.sample_ids
            .split(/\r?\n/)
            .map((s) => s.trim())
            .filter(Boolean)
            .sort(),
        ) !== JSON.stringify([...(plan.sample_ids ?? [])].sort()) &&
        "样本清单",
    ].filter(Boolean);
  async function fingerprint(file?: File) {
    const turn = ++attempts.current;
    setHash("");
    setProblem("");
    if (!file) return;
    if (!file.size || file.size > 32 * 1024 * 1024) {
      setProblem("请选择 32 MiB 以内的非空回执文件。");
      return;
    }
    try {
      const result = await crypto.subtle.digest(
        "SHA-256",
        await file.arrayBuffer(),
      );
      if (turn === attempts.current)
        setHash(
          Array.from(new Uint8Array(result), (b) =>
            b.toString(16).padStart(2, "0"),
          ).join(""),
        );
    } catch {
      if (turn === attempts.current) setProblem("文件无法读取，请重新选择。");
    }
  }
  return (
    <div>
      {action.file && (
        <>
          <Field label="回执原件（本机核对指纹）">
            <input
              type="file"
              onChange={(e) => void fingerprint(e.target.files?.[0])}
            />
          </Field>
          <p className="text-sm break-all">
            {problem ||
              (hash
                ? "SHA-256 " + hash
                : "先在项目来源附件归档含本版证据包 SHA-256 的回执。选择同一原件，在本机计算文件指纹。")}
          </p>
        </>
      )}
      <ProjectForm
        draft={{ values, change }}
        beforeFields={
          altered && altered.length > 0 ? (
            <p role="alert">
              {altered.join("、")}与原基线不一致。核对输入，条件调整请另建批次。
            </p>
          ) : null
        }
        fields={action.fields}
        submit={actionLabels[action.key]}
        busy={busy || Boolean(action.file && !hash)}
        send={(v) => send(operationBody(action, v, board, hash), row)}
      />
    </div>
  );
}
