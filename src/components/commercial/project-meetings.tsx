"use client";
import { JointDiscovery } from "./r19-pursuit";
import { ProductVerification } from "./product-verification";
import {useSkillField} from "./skill-field";
import {useVisitBrief,VisitReceipt} from "./visit-brief";
import { DealReview } from "./r9-deal-review";
import { TeamWork } from "./r8-team-work";
import { FormEvent, useEffect, useState } from "react";
import {
  BidChoice,
  DecisionView,
  Guide,
  MeetingRow,
  projectApi,
  Qualification,
  VisitRole,
} from "@/lib/api/commercial-project";
import { ProjectProps } from "./project-tools";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  buttonClass,
  canEdit,
  canReview,
  Field,
  fieldClass,
  Notice,
  Panel,
  secondaryClass,
} from "./ui";
import { formatTime } from "./source-panels";
import { formatProductDateTime } from "@/lib/date-time";

const meetingFields = {
  customer_facts: "客户确认的事实",
  unconfirmed: "待核事项",
  next_contact: "下一位联系人",
  next_action: "下一步",
};
function CommentEditor({
  meeting,
  onSaved,
  ...props
}: ProjectProps & { meeting: MeetingRow; onSaved: (row: MeetingRow) => void }) {
  const [field, setField] = useState("customer_facts");
  const [comment, setComment] = useState("");
  const action = useCommercialAction(props);
  const idem = useIdempotency();
  async function submit(event: FormEvent) {
    event.preventDefault();
    const data = { field, comment: comment.trim(), expected_revision: meeting.revision };
    const res = await action.perform(() =>
      projectApi.comment(props.token, props.opportunity.id, meeting.id, {
        ...data,
        idempotency_key: idem(data),
      }),
    );
    if (res) {
      onSaved(res.value);
      setComment("");
    }
  }
  return (
    <form className="mt-3 space-y-2" onSubmit={submit}>
      <Notice error={action.error} />
      <Field label="批注字段">
        <select className={fieldClass} value={field} onChange={(e) => setField(e.target.value)}>
          {Object.entries(meetingFields).map(([key, label]) => (
            <option value={key} key={key}>
              {label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="主管批注">
        <textarea
          className={fieldClass}
          required
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
      </Field>
      <button className={secondaryClass} disabled={action.busy || !comment.trim()}>
        添加批注
      </button>
    </form>
  );
}
function GuideSources({ guide }: { guide: Guide }) {
  if (guide.guide_mode === "generic") {
    return <p className="text-sm text-slate-600 dark:text-slate-300">当前账号无法查看商机来源，已显示通用提纲。</p>;
  }
  const quotes = new Set<string>();
  for (const ref of guide.source_refs ?? []) {
    const quote = ref.quote?.trim();
    if (quote) quotes.add(quote);
  }
  if (!quotes.size) return null;
  return (
    <details className="text-sm sm:col-span-2">
      <summary className="cursor-pointer font-medium">查看提问依据</summary>
      <ul className="mt-2 space-y-2">
        {Array.from(quotes, (quote) => (
          <li key={quote}>
            <blockquote className="whitespace-pre-wrap border-l-2 border-slate-300 pl-3 dark:border-slate-600">
              {quote}
            </blockquote>
          </li>
        ))}
      </ul>
    </details>
  );
}

function RoleGuide({ role, ...props }: ProjectProps & { role: VisitRole }) {
  const [guide, setGuide] = useState<Guide | null>(null);
  const [refresh, setRefresh] = useState(0);
  const { perform, busy, error } = useCommercialAction(props);
  useEffect(() => {
    void perform(() => projectApi.guide(props.token, props.opportunity.id, role)).then((res) => {
      setGuide(res?.value ?? null);
    });
  }, [role, props.token, props.opportunity.id, perform, refresh]);
  return (
    <div>
      <Notice error={error} />
      <button type="button" disabled={busy} className={secondaryClass} onClick={() => {
        setGuide(null);
        setRefresh(n => n + 1);
      }}>刷新会前依据</button>
      {guide && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {(["people", "questions", "materials", "completion"] as const).map((k, index) => (
            <section key={k} className="rounded-lg border border-slate-200 p-3">
              <h3 className="font-semibold">
                {["拜访对象", "三个发现问题", "随身材料", "完成标准"][index]}
              </h3>
              <ul className="ml-4 list-disc">
                {guide[k].map((q) => (
                  <li key={q}>{q}</li>
                ))}
              </ul>
            </section>
          ))}
          {guide.preparation && <section className="space-y-2 rounded-lg border p-3 sm:col-span-2">
            <h3 className="font-semibold">本项目的会前依据</h3>
            {guide.preparation.lot && <div><h4>当前标包动态</h4><p>{guide.preparation.lot.status === "ended" ? "本轮采购已结束" : guide.preparation.lot.submission_at ? "有效提交时间 · " + formatProductDateTime(guide.preparation.lot.submission_at) + "（北京时间）" : "有效提交时间待核"}</p>
              {guide.preparation.lot.qualification_changed && <p>后续公告涉及资格，重新核对现行条件。</p>}
              {guide.preparation.lot.sources.map(s => <p key={s.revision_id}><a href={s.url} target="_blank" rel="noreferrer">{s.title}</a> · 来源修订 {s.revision_id.slice(0,8)}</p>)}</div>}
            {guide.preparation.verified.map((item) => <details key={item.citation_id || item.topic + item.title}>
              <summary>{item.topic} · {item.subject || item.title} · {item.category === "partner" ? "伙伴" : item.category === "competitor" ? "竞品" : "已审答案"}</summary>
              <p>{item.statement}</p><p>第 {item.revision} 版 · 有效至 {formatTime(item.valid_until)}</p>
              {item.limit && <p>适用边界 · {item.limit}</p>}
              {item.partner_responsibility && <p>约定的伙伴分工 · {item.partner_responsibility}</p>}
              {item.product_version && <p>适用产品版本 · {item.product_version}</p>}
              {item.claim_type && <p>依据类型 · {({public_fact:"公开资料陈述",tested:"实测记录",customer_confirmed:"客户确认"} as Record<string,string>)[item.claim_type] ?? item.claim_type}</p>}
              {item.source_refs?.length ? item.source_refs.map(ref => <div key={ref.span_id}><a href={ref.url} target="_blank" rel="noreferrer">{ref.title}</a> · 来源修订 {ref.revision_id.slice(0,8)} · 段落 {ref.span_id.slice(0,8)}<blockquote>{ref.quote}</blockquote></div>) : item.evidence.map((quote,i) => <blockquote key={i}>{quote}</blockquote>)}
            </details>)}
            {!guide.preparation.verified.length && <p>尚无已核实的项目引用，可在知识与伙伴页选用依据。</p>}
            {guide.preparation.pending.map((item,i) => <p key={i}>待核 · {item.topic} · {item.reason && item.reason + " · "}{item.question}</p>)}
            <p>条款字段已核 {guide.preparation.field_checks.confirmed} 项，待补证 {guide.preparation.field_checks.needs_evidence} 项，已变更待复核 {guide.preparation.field_checks.stale} 项。</p>
          </section>}
          <GuideSources guide={guide} />
        </div>
      )}
    </div>
  );
}
export function ProjectMeetings(props: ProjectProps) {
  const { token, space, userId, opportunity }=props;
  return <MeetingPanel key={JSON.stringify([token,space.space_id,space.role,userId,opportunity.id])} {...props} />;
}

function MeetingPanel(props: ProjectProps) {
  const { token, opportunity, assignees, space } = props;
  const [role, setRole] = useState<VisitRole>("sales");
  const [records, setRecords] = useState<MeetingRow[]>([]);
  const brief=useVisitBrief(assignees);
  const adoption=useSkillField({project:props,opportunity:opportunity.id,target:[role,opportunity.revision].join("/"),field:"next_action",label:"会谈下一步"});
  const [facts, setFacts] = useState("");
  const [unknown, setUnknown] = useState("");
  const [contact, setContact] = useState("");
  const [next, setNext] = useState("");
  const [owner, setOwner] = useState("");
  const [due, setDue] = useState("");
  const { perform, busy, error, message, setMessage } = useCommercialAction(props);
  const idem = useIdempotency();
  useEffect(() => {
    void perform(() => projectApi.meetings(token, opportunity.id)).then((res) => {
      if (res) setRecords(res.value.items);
    });
  }, [token, opportunity.id, perform]);
  function update(row: MeetingRow) {
    setRecords((prev) => [row, ...prev.filter((r) => r.id !== row.id)]);
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    if(!adoption.allowSave())return;
    const plan=brief.command(owner);
    if(!plan)return;
    const data = {
      role,
      ...plan,
      ...(adoption.pin?{skill_ref:adoption.pin}:{}),
      customer_facts: facts.trim(),
      unconfirmed: unknown.trim(),
      next_contact: contact.trim(),
      next_action: (adoption.text??next).trim(),
      owner_id: owner,
      ...(due ? { due_at: new Date(due).toISOString() } : {}),
    };
    const res = await perform(() =>
      projectApi.visit(token, opportunity.id, { ...data, idempotency_key: idem(data) }),
    );
    if (res) {
      update(res.value);
      adoption.reset();
      brief.reset();
      setFacts("");
      setUnknown("");
      setContact("");
      setNext("");
      setDue("");
      setMessage("拜访和下一步任务已保存。");
    }else if(adoption.pin) adoption.hide();
  }
  return (
    <div className="space-y-4">
      <JointDiscovery project={props} />
      <TeamWork {...props} domain="agenda" />
      <DealReview {...props} domain="stakeholders" />
      <Panel title="会前准备">
        <Field label="拜访角色">
          <select
            className={fieldClass}
            value={role}
            onChange={(e) => setRole(e.target.value as VisitRole)}
          >
            <option value="sales">销售</option>
            <option value="sa">售前</option>
          </select>
        </Field>
        <RoleGuide key={`${token}:${opportunity.id}:${role}`} role={role} {...props} />
      </Panel>
      <Panel title="会后记录">
        <Notice error={error} message={message} />
        {canReview(space.role) && (
          <form className="space-y-3" onSubmit={submit}>
            {brief.fields}
            <Field label={meetingFields.customer_facts}>
              <textarea
                required
                className={fieldClass}
                value={facts}
                onChange={(e) => setFacts(e.target.value)}
              />
            </Field>
            <Field label={meetingFields.unconfirmed}>
              <textarea
                className={fieldClass}
                value={unknown}
                onChange={(e) => setUnknown(e.target.value)}
              />
            </Field>
            <Field label={meetingFields.next_contact}>
              <input
                className={fieldClass}
                value={contact}
                onChange={(e) => setContact(e.target.value)}
              />
            </Field>
            <Field label={meetingFields.next_action}>
              <textarea
                required
                className={fieldClass}
                value={adoption.text??next}
                disabled={adoption.masked || busy}
                onChange={(e) => adoption.pin ? adoption.edit(e.target.value):setNext(e.target.value)}
              />
            </Field>
            <fieldset disabled={busy}>{adoption.controls(next)}</fieldset>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="行动负责人">
                <select
                  required
                  className={fieldClass}
                  value={owner}
                  onChange={(e) => setOwner(e.target.value)}
                >
                  <option value="">选择成员</option>
                  {assignees.map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="复访期限（本地时间）">
                <input
                  type="datetime-local"
                  className={fieldClass}
                  value={due}
                  onChange={(e) => setDue(e.target.value)}
                />
              </Field>
            </div>
            <button
              className={buttonClass}
              disabled={busy || adoption.blocked || !facts.trim() || !(adoption.text??next).trim() || !owner}
            >
              保存拜访并分派
            </button>
          </form>
        )}
        {records.map((row) => (
          <article className="mt-4 border-t border-slate-200 pt-3" key={row.id}>
            <h3 className="font-semibold">
              {row.data.role === "sales" ? "销售" : "售前"}拜访 · {formatTime(row.created_at)}
            </h3>
            {Object.entries(meetingFields).map(([k, name]) => (
              <p key={k}>
                {name} · {row.data[k as keyof typeof meetingFields] || "待确认"}
              </p>
            ))}
            <p>
              负责人 ·{" "}
              {assignees.find((m) => m.user_id === row.data.owner_id)?.name ?? row.data.owner_id} ·{" "}
              {formatTime(row.data.due_at)}
            </p>
            <VisitReceipt data={row.data} members={assignees}/>
            {canReview(space.role) && <ProductVerification key={row.revision} {...props} origin="meeting" sourceId={row.id}
              revision={row.revision} question={row.data.unconfirmed||row.data.next_action}/>}
            {row.data.comments?.map((c, i) => (
              <p key={i}>
                批注 · {meetingFields[c.field as keyof typeof meetingFields] ?? c.field} ·{" "}
                {c.comment}
              </p>
            ))}
            {canEdit(space.role) && (
              <details>
                <summary>批注会后记录</summary>
                <CommentEditor {...props} meeting={row} onSaved={update} />
              </details>
            )}
          </article>
        ))}
      </Panel>
    </div>
  );
}

const choices: Record<BidChoice, string> = {
  continue: "继续跟进",
  partner: "找伙伴",
  defer: "暂缓",
  verify: "补证核实",
};
const eligibility: Record<Qualification, string> = {
  met: "硬条件已满足",
  unknown: "资格待核",
  failed: "违反硬条件",
};
export function ProjectBidDecision(props: ProjectProps) {
  const { token, opportunity, space } = props;
  const [view, setView] = useState<DecisionView | null>(null);
  const [choice, setChoice] = useState<BidChoice>("verify");
  const [qual, setQual] = useState<Qualification>("unknown");
  const [buyer, setBuyer] = useState("");
  const [gaps, setGaps] = useState("");
  const [reason, setReason] = useState("");
  const { perform, error, message, setMessage, busy } = useCommercialAction(props);
  const idem = useIdempotency();
  useEffect(() => {
    void perform(() => projectApi.decision(token, opportunity.id)).then((res) => {
      if (!res) return;
      setView(res.value);
      const data = res.value.current?.data;
      if (data) {
        setChoice(data.choice);
        setQual(data.qualification);
        setBuyer(data.buyer_role);
        setGaps(data.gaps);
        setReason(data.reason);
      }
    });
  }, [perform, token, opportunity.id]);
  const deadlines = [...(view?.procurement.deadlines ?? []), ...(view?.procurement.notice_deadlines ?? [])];
  const ended = view?.procurement.deadline_status === "ended";
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!view) return;
    const data = {
      expected_revision: view.current?.revision ?? 0,
      choice,
      qualification: qual,
      buyer_role: buyer.trim(),
      gaps: gaps.trim(),
      reason: reason.trim(),
    };
    const res = await perform(() =>
      projectApi.saveDecision(token, opportunity.id, { ...data, idempotency_key: idem(data) }),
    );
    if (res) {
      setView({ ...view, current: res.value });
      setMessage(res.value.data.assignment_id ? "已保存判断，商机负责人可在今日待办查看资格补证任务。" : "已保存投标判断。");
    }
  }
  const valid = (value: BidChoice) =>
    ended || qual === "failed" ? value === "defer" : qual !== "unknown" || value !== "continue";
  return (
    <Panel title="基础投标决策单">
      <Notice error={error} message={message} />
      {view && (
        <>
          <section>
            <h3 className="font-semibold">公告截止</h3>
            {deadlines.length ? (
              deadlines.map((d) => (
                <p key={d.id}>
                  {(
                    {
                      submission: "投标",
                      clarification: "澄清",
                      question: "澄清",
                      registration: "报名",
                      opening: "开标",
                    } as Record<string, string>
                  )[d.kind] ?? d.kind}{" "}
                  · {d.raw_text} · {formatTime(d.at)}
                </p>
              ))
            ) : (
              <p>缺少已确认的截止日期。</p>
            )}
          </section>
          <section className="my-3">
            <h3 className="font-semibold">内部分工</h3>
            {ended && <p>采购已结束，后续安排以新公告为准。</p>}
            {view.schedule.map((s) => (
              <p key={s.offset_days}>
                T+{s.offset_days} · {s.role} · {s.task} ·{" "}
                {s.requires_reschedule ? "需提前到公告截止前" : formatTime(s.suggested_at)}
              </p>
            ))}
          </section>
          <form className="space-y-3" onSubmit={submit}>
            <fieldset className="space-y-3" disabled={!canReview(space.role) || busy}>
              <Field label="买方角色">
                <input
                  required
                  className={fieldClass}
                  value={buyer}
                  onChange={(e) => setBuyer(e.target.value)}
                />
              </Field>
              <Field label="资格状态">
                <select
                  className={fieldClass}
                  value={qual}
                  onChange={(e) => setQual(e.target.value as Qualification)}
                >
                  {Object.entries(eligibility).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="投标判断">
                <select
                  className={fieldClass}
                  value={choice}
                  onChange={(e) => setChoice(e.target.value as BidChoice)}
                >
                  {Object.entries(choices).map(([k, v]) => (
                    <option disabled={!valid(k as BidChoice)} key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="资格缺口">
                <textarea
                  className={fieldClass}
                  value={gaps}
                  required={qual === "unknown"}
                  onChange={(e) => setGaps(e.target.value)}
                />
              </Field>
              <Field label="判断依据">
                <textarea
                  required
                  className={fieldClass}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </Field>
              {canReview(space.role) && (
                <button
                  className={buttonClass}
                  disabled={
                    !valid(choice) ||
                    !buyer.trim() ||
                    !reason.trim() ||
                    (qual === "unknown" && !gaps.trim())
                  }
                >
                  保存投标判断
                </button>
              )}
            </fieldset>
          </form>
        </>
      )}
    </Panel>
  );
}
