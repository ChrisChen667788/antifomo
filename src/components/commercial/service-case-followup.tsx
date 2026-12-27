"use client";
import { useState } from "react";
import { intelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { caseStates, reviewStates } from "@/lib/api/commercial-service-cases";
import { makeEvidence } from "./project-delivery-data";
import { Field, fieldClass } from "./ui";
import type { CaseDetailProps } from "./service-case-events";
import { ProjectForm } from "./project-form";

export function CaseReviews({
  row,
  assignees,
  userId,
  busy,
  save,
  token,
  space,
  onTransfer,
}: CaseDetailProps & { onTransfer?: (id: string) => void }) {
  const [signals, setSignals] = useState<IntelligenceSignal[]>([]);
  const [refSignal, setRefSignal] = useState(""),
    [refSpan, setRefSpan] = useState("");
  const target = signals.find((s) => s.id === refSignal);
  const [selected, setSelected] = useState(""),
    [validation, setValidation] = useState("");
  const edits = row.data.reviews.filter(
    (r) => r.author_id === userId && ["draft", "returned"].includes(r.status),
  );
  const draft = edits.find((r) => r.id === selected);
  return (
    <details
      onToggle={(e) => {
        if (e.target === e.currentTarget && e.currentTarget.open)
          void intelligenceApi
            .signals(token, space.space_id)
            .then(setSignals)
            .catch(() => {
              setSignals([]);
              setValidation("回访原文暂不可读，请刷新。");
            });
      }}
    >
      <summary>回访复盘与经验审阅</summary>
      {row.data.reviews.map((r) => (
        <article key={r.id} className="my-3 border-l-2 pl-3">
          <strong>
            {r.cause || "未填原因"} · {reviewStates[r.status]}
          </strong>
          <p>
            措施 · {r.measure}　验证 · {r.verification}
          </p>
          <p>
            遗留 · {r.remaining}　适用条件 · {r.conditions}
          </p>
          {r.decision && <p>审阅意见 · {r.decision}</p>}
          {r.evidence && <blockquote>回访原文 · {r.evidence.quote}</blockquote>}
          {r.evidence &&
            r.status === "approved" &&
            r.scope === "team" &&
            onTransfer && (
              <button type="button" onClick={() => onTransfer(r.id)}>
                凭本次回访交销售
              </button>
            )}
          {r.reviewer_id === userId && r.status === "submitted" && (
            <ProjectForm
              busy={busy}
              submit="保存经验审阅"
              fields={[
                {
                  key: "action",
                  label: "审阅决定",
                  options: [
                    ["approve", "同意团队复用"],
                    ["return", "退回修改"],
                  ],
                  required: true,
                },
                { key: "reason", label: "审阅依据", required: true },
              ]}
              send={(f) => save("reviews", { ...f, review_id: r.id })}
            />
          )}
        </article>
      ))}
      <Field label="回访补充材料">
        <select
          className={fieldClass}
          value={refSignal}
          onChange={(e) => {
            setRefSignal(e.target.value);
            setRefSpan("");
          }}
        >
          <option value="">选择已授权来源</option>
          {signals.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title}
            </option>
          ))}
        </select>
      </Field>
      {target && (
        <Field label="回访原文位置">
          <select
            className={fieldClass}
            value={refSpan}
            onChange={(e) => setRefSpan(e.target.value)}
          >
            <option value="">选择原文</option>
            {target.spans.map((span) => (
              <option key={span.id} value={span.id}>
                {span.text.slice(0, 110)}
              </option>
            ))}
          </select>
        </Field>
      )}
      <Field label="续写复盘">
        <select
          className={fieldClass}
          value={selected}
          onChange={(e) => setSelected(e.target.value)}
        >
          <option value="">新增复盘</option>
          {edits.map((r) => (
            <option key={r.id} value={r.id}>
              {r.cause || "未完成草稿"}
            </option>
          ))}
        </select>
      </Field>
      {draft?.scope === "private" && (
        <p>
          这份草稿含个人材料。共享团队经验时，请选择“新增复盘”并仅填写已获授权的内容。
        </p>
      )}
      {validation && <p role="alert">{validation}</p>}
      <ProjectForm
        key={(draft?.id ?? "new") + ":" + row.revision}
        busy={busy}
        submit="保存复盘"
        fields={[
          {
            key: "cause",
            label: "故障原因",
            initial: draft?.cause,
            required: true,
          },
          { key: "measure", label: "处置措施", initial: draft?.measure },
          {
            key: "verification",
            label: "验证方法和结果",
            initial: draft?.verification,
          },
          { key: "remaining", label: "遗留问题", initial: draft?.remaining },
          {
            key: "conditions",
            label: "经验适用条件",
            initial: draft?.conditions,
          },
          {
            key: "action",
            label: "复盘处理",
            initial: "draft",
            options: [
              ["draft", "暂存草稿"],
              ...(draft?.scope === "private"
                ? []
                : ([["submit", "提交同事审阅"]] as [string, string][])),
            ],
            required: true,
          },
          {
            key: "scope",
            label: "材料使用范围",
            initial: draft?.scope ?? "private",
            options: [
              ["private", "仅本人"],
              ...(draft?.scope === "private"
                ? []
                : ([["team", "材料获准用于团队复盘"]] as [string, string][])),
            ],
            required: true,
          },
          {
            key: "reviewer_id",
            label: "独立审阅人",
            initial: draft?.reviewer_id,
            options: assignees
              .filter((a) => a.user_id !== userId)
              .map((a) => [a.user_id, a.name]),
          },
        ]}
        send={async (f) => {
          if (
            f.action === "submit" &&
            (!f.measure ||
              !f.verification ||
              !f.remaining ||
              !f.conditions ||
              !f.reviewer_id ||
              f.scope !== "team")
          ) {
            setValidation(
              "提交团队审阅前，请补齐原因、措施、验证、遗留问题、适用条件，并选择独立审阅人和团队范围。",
            );
            return false;
          }
          setValidation("");
          return save("reviews", {
            ...f,
            reviewer_id: f.reviewer_id || null,
            ...(target && refSpan
              ? { evidence: makeEvidence(target, refSpan) }
              : {}),
            ...(draft ? { review_id: draft.id } : {}),
          });
        }}
      />
    </details>
  );
}

export function CaseExpansions({
  row,
  assignees,
  token,
  space,
  persona,
  userId,
  busy,
  save,
  selectedReview,
  onClear,
  showReceipts = true,
}: CaseDetailProps & { selectedReview?: string; onClear?: () => void; showReceipts?: boolean }) {
  const [signals, setSignals] = useState<IntelligenceSignal[]>([]),
    [signal, setSignal] = useState(""),
    [error, setError] = useState("");
  const source = signals.find((s) => s.id === signal);
  const visibleCandidates = showReceipts ? row.data.expansions : row.data.expansions.filter(
    (candidate) => candidate.status === "proposed" && persona === "sales" && candidate.owner_id === userId,
  );
  const review = row.data.reviews.find(
    (r) =>
      r.id === selectedReview &&
      r.scope === "team" &&
      r.status === "approved" &&
      r.evidence,
  );
  async function load() {
    try {
      setSignals(await intelligenceApi.signals(token, space.space_id));
      setError("");
    } catch {
      setSignals([]);
      setSignal("");
      setError("读取线索依据失败，请刷新工单权限。");
    }
  }
  return (
    <details
      open={review ? true : undefined}
      onToggle={(e) => {
        if (e.currentTarget.open && !signals.length) void load();
      }}
    >
      <summary>续约与扩展线索</summary>
      {visibleCandidates.map((c) => (
        <article key={c.id} className="my-3 border-l-2 pl-3">
          <strong>
            {c.department} ·{" "}
            {
              {
                proposed: "待销售决定",
                accepted: "已转商机",
                returned: "已退回",
              }[c.status]
            }
          </strong>
          {showReceipts && (
            <>
              <p>{c.value}</p>
              <p>合同到期 · {c.contract_end || "待核"}　反证 · {c.counterevidence}</p>
              <p>下次验证 · {c.next_step}</p>
              {c.decision_reason && <p>{c.decision_reason}</p>}
              {c.opportunity_id && <p>商机编号 · {c.opportunity_id}</p>}
            </>
          )}
          {c.status === "proposed" &&
            persona === "sales" &&
            userId === c.owner_id && (
              <ProjectForm
                busy={busy}
                submit="保存销售决定"
                fields={[
                  {
                    key: "action",
                    label: "销售决定",
                    options: [
                      ["accept", "接受并转商机"],
                      ["return", "退回"],
                    ],
                    required: true,
                  },
                  {
                    key: "decision_reason",
                    label: "转商机或退回依据",
                    required: true,
                  },
                ]}
                send={(f) => save("expansions", { ...f, candidate_id: c.id })}
              />
            )}
        </article>
      ))}
      {review ? (
        <div>
          <p>来自本次回访 · {review.cause}</p>
          <blockquote>{review.evidence?.quote}</blockquote>
          <button type="button" onClick={onClear}>
            改选其他来源
          </button>
        </div>
      ) : (
        <Field label="新增需求的原始信号">
          <select
            value={signal}
            className={fieldClass}
            onChange={(e) => setSignal(e.target.value)}
          >
            <option value="">选择新增信号</option>
            {signals.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
        </Field>
      )}
      {error && <p role="alert">{error}</p>}
      {(source || review) && (
        <ProjectForm
          key={review?.id ?? source?.id}
          busy={busy}
          submit="提交销售判断"
          fields={[
            {
              key: "kind",
              label: "线索类型",
              options: [
                ["expansion", "部门扩展"],
                ["renewal", "续约"],
              ],
              initial: "expansion",
              required: true,
            },
            ...(review
              ? []
              : [
                  {
                    key: "span",
                    label: "原文位置",
                    options: source!.spans.map(
                      (s) => [s.id, s.text.slice(0, 95)] as [string, string],
                    ),
                    required: true,
                  },
                ]),
            { key: "department", label: "涉及部门", required: true },
            { key: "value", label: "已经证实的价值", required: true },
            {
              key: "counterevidence",
              label: "反证或仍待核实的问题",
              required: true,
            },
            { key: "next_step", label: "下一项验证", required: true },
            {
              key: "owner_id",
              label: "接收线索的销售",
              options: assignees
                .filter((a) => !a.persona || a.persona === "sales")
                .map((a) => [a.user_id, a.name]),
              required: true,
            },
            {
              key: "contract_end",
              label: "合同到期（未知留空）",
              kind: "date",
            },
          ]}
          send={(f) => {
            const { span, ...fields } = f;
            return save("expansions", {
              ...fields,
              action: "suggest",
              contract_end: f.contract_end || null,
              ...(review
                ? { review_id: review.id }
                : { evidence: makeEvidence(source, span) }),
            });
          }}
        />
      )}
    </details>
  );
}

export function CaseCrm({
  row,
  space,
  userId,
  busy,
  save,
  enabled,
  assignees,
}: CaseDetailProps & { enabled: boolean }) {
  const crm = row.data.crm;
  const status = crm.intent?.status;
  const manager = space.role === "owner";
  const [sending,setSending]=useState(false);
  const active=!!status&&["proposed","approved","unknown"].includes(status);
  const current=crm.intent?.external_revision===crm.external_revision;
  const confirmed=status==="applied"&&crm.synced&&current&&crm.intent?.protocol===2&&
    crm.intent.complete_lookup&&crm.intent.last_lookup?.status==="matched";
  const who=(id?:string)=>assignees.find(a=>a.user_id===id)?.name??"空间成员";
  const actions: [string, string][] = [];
  if (manager && (status === "unknown" || status === "applied"))
    actions.push(["reconcile", "按原请求号查询外部回执"]);
  if ((manager || userId === row.data.owner_id) && !crm.conflict && !active &&
      !((status==="rejected"||status==="applied") && (current||!crm.intent?.external_revision)))
    actions.push(["propose", "提出状态写回"]);
  if (manager && status === "proposed" && crm.intent?.proposer !== userId &&
    crm.intent?.protocol===2 && (crm.intent.local_revision??-2)+1===row.revision) actions.push(["approve", "独立批准"]);
  if (manager && status === "approved" && !crm.conflict && current && crm.intent?.protocol===2 &&
    crm.intent.approved_revision===row.revision && crm.intent.value === row.data.state)
    actions.push(["send", "执行已批准写回"]);
  if (manager && (status === "proposed" || status === "approved"))
    actions.push(["cancel", "取消未发送意图"]);
  return (
    <details>
      <summary>外部工单与 CRM 对照</summary>
      {crm.external_id && (
        <article>
          <p>
            {crm.external_id} · 外部版本 {crm.external_revision}
          </p>
          <p>
            本地处置状态 · {caseStates[row.data.state]}　外部记录 ·{" "}
            {crm.remote_status}
          </p>
          <p>
            本地影响 · {row.data.impact}　外部记录 · {crm.remote_impact}
          </p>
          <p>
            {crm.conflict
              ? "双方均有变更，请人工核实"
              : crm.status_diff || crm.impact_diff
                ? "字段有差异"
                : "字段一致"}
          </p>
        </article>
      )}
      <p>
        工单处置以本地为准，外部编号与版本以 CRM 为准。
        {enabled ? "已配置审批写回。" : "当前仅导入外部快照。"}
      </p>
      {!active&&<ProjectForm
        busy={busy}
        submit="导入只读快照"
        fields={[
          { key: "external_id", label: "外部记录编号", required: true },
          { key: "external_revision", label: "外部版本", required: true },
          { key: "remote_status", label: "外部状态代码", required: true },
          { key: "remote_impact", label: "外部影响范围", required: true },
        ]}
        send={(f) => save("crm", f)}
      />}
      {sending&&<p role="status">正在发送已批准的工单状态，请勿重复提交。</p>}
      {crm.intent && <>
        <p>原值 {crm.intent.old_value??crm.remote_status} · 拟写值 {crm.intent.value} · 依据外部第 {crm.intent.external_revision??"待核"} 版</p>
        <p>提议人 {who(crm.intent.proposer)} · 审批人 {crm.intent.approver?who(crm.intent.approver):"待异人批准"}</p>
        <p className="break-all">请求号 {crm.intent.request_id??"历史记录待核"}</p>
        {status==="rejected"&&<p role="alert">外部冲突 · 对方当前值 {crm.intent.remote_conflict?.current_status??"待核"}（第 {crm.intent.remote_conflict?.current_revision??"待核"} 版）。请重新导入快照并复核差异。</p>}
        {confirmed&&<p>已独立核销 · 扣除提议、审批、发送、查证与纠错后净节省 {crm.intent.costs?.net_seconds==null?"待补录":crm.intent.costs.net_seconds+" 秒"}</p>}
      </>}
      {crm.intent && (
        <p>
          写回状态 ·{" "}
          {
            (
              {
                proposed: "待批准",
                approved: "已批准",
                unknown: "结果未知，等待对账",
                rejected: "外部拒绝",
                applied: "已取得外部回执",
                cancelled: "已取消",
              } as Record<string, string>
            )[crm.intent.status]
          }{" "}
          <span className="break-all">{crm.intent.receipt_id}</span>
          {crm.intent.last_lookup?.status === "unverified"
            ? " · 本次查账尚未取得匹配回执"
            : confirmed ? " · 已按原请求号对账" : status==="applied"?" · 尚未取得当前版本的完整证明":""}
        </p>
      )}
      {enabled && crm.external_id && actions.length > 0 && (
        <ProjectForm
          busy={busy}
          key={row.id + ":" + row.revision}
          submit="保存写回处理"
          fields={[
            {
              key: "action",
              label: "处理动作",
              options: actions,
              initial: actions[0][0],
              required: true,
            },
            { key: "note", label: "处理依据", required: true },
            ...actions.some(([k])=>k==="propose")?[{key:"entry_seconds",kind:"number" as const,label:"原手工录入耗时（秒，可选）",min:0,max:86400,step:1}]:[],
            {key:"effort_seconds",kind:"number",label:"本次办理耗时（秒，可选）",min:0,max:86400,step:1},
            ...actions.some(([k])=>k==="reconcile")?[{key:"correction_seconds",kind:"number" as const,label:"另计纠错耗时（秒，无则填 0）",min:0,max:86400,step:1}]:[],
          ]}
          send={async ({action,note,entry_seconds,correction_seconds,effort_seconds})=>{
            setSending(action==="send");
            try{return await save("crm",{action,note,...(entry_seconds&&action==="propose"?{entry_seconds:Number(entry_seconds)}:{}),
              ...(effort_seconds?{effort_seconds:Number(effort_seconds)}:{}),...(correction_seconds&&action==="reconcile"?{correction_seconds:Number(correction_seconds)}:{})})}
            finally{setSending(false)}
          }}
        />
      )}
    </details>
  );
}
