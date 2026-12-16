"use client";
import { DealCouncil } from "./deal-council";
import { BoundQuestion, PocStart, type Binding } from "./poc-start";
import { AdviceRuns } from "./r8-advice-runs";
import { useEffect, useState } from "react";
import { intelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { libraryApi, LibraryEntry } from "@/lib/api/commercial-library";
import { commercialRequest } from "@/lib/api/commercial";
import { projectApi, projectPath, ProjectRecord, sendJSON, MeetingRow } from "@/lib/api/commercial-project";
import { ProjectProps } from "./project-tools";
import { ProjectForm, ProjectField } from "./project-form";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { canEdit, canReview, Field, fieldClass, Notice, Panel } from "./ui";
import { VisitCardEvidence } from "./opportunity-first-visit";
import { Disclosure } from "./r8-radar-ui";
import { FirstVisitSheet } from "./first-visit-sheet";
import { useCommercialRedesign } from "./workbench-edition";
import { CoachingClause } from "./r7-radar";
import { EvidenceReader } from "./evidence-reader";
import { useWorkspaceNavigation } from "./workspace-navigation";

type ReviewProps=ProjectProps & {mode?:"coaching"|"review"};
const roleLabels: Record<string, string> = {
  sales: "销售",
  sa: "售前",
  product: "产品",
  manager: "主管",
  delivery: "交付",
  service: "服务",
};
const positions: Record<string, string> = {
  support: "支持",
  oppose: "反对",
  defer: "待核实",
};
const choices: Record<string, string> = {
  adopt: "采纳",
  defer: "暂缓",
  decline: "不采纳",
};
interface ReviewData extends Binding {
  question: string;
  requested_roles: string[];
  independent_round?: boolean;
  waiting_for_opinions?: boolean;
  withheld_opinions?: number;
  decision_owner_id: string;
  status: string;
  opinions: {
    role: string;
    position: string;
    reason: string;
    gap?: string;
    counter_evidence?: string;
    evidence_excerpts?: { label: string; quote: string; usable?: boolean }[];
    next_action?: string;
  }[];
  decision?: {
    choice: string;
    reason: string;
    next_action: string;
    draft_id?: string;
    assignment_id?: string;
    action_owner_id?: string;
    current_owner_id?: string;
    current_acknowledged?: boolean;
    assignment_status?: string;
    current_due_at?: string;
    due_at?: string;
    dissent_resolution?: string;
  };
  show_discussion: boolean;
}
type Review = ProjectRecord<ReviewData>;
interface Guide {
  bid_context_ref?: {id:string;revision:number;row_id?:string}|null;
  next_action?: string;
  targets: { key: string; question: string }[];
  materials: unknown[];
  manager_comments: { field: string; comment: string }[];
}
type Session = ProjectRecord<
  Guide & {
    role: string;
    scenario: string;
    gaps: { key: string; question: string }[];
    answers: Record<string, string>;
    trainee_id?: string;
    debriefs?: {
      gap_key: string;
      reflection: string;
      next_action: string;
      owner_id: string;
      due_at: string;
    }[];
  }
>;
const scenarioLabel: Record<string, string> = {
  first_meeting: "首次会议",
  objection: "客户质疑",
};
function CoachSession({
  session,
  onSaved,
  ...props
}: ProjectProps & { session: Session; onSaved: (r: Session) => void }) {
  const { perform, busy, error } = useCommercialAction(props);
  const idem = useIdempotency();
  return (
    <details className="mt-2">
      <summary>
        {roleLabels[session.data.role]} · {scenarioLabel[session.data.scenario]} · {session.data.gaps.length}{" "}
        个待补问题
      </summary>
      <Notice error={error} />
      {session.data.next_action && <p>下一步 · {session.data.next_action}</p>}
      {session.data.gaps.map((g) => (
        <p key={g.key}>{g.question}</p>
      ))}
      {Object.entries(session.data.answers ?? {})
        .filter(([, v]) => v.trim())
        .map(([k, v]) => (
          <p key={k}>
            {session.data.targets?.find((t) => t.key === k)?.question ?? k} · {v}
          </p>
        ))}
      {session.data.manager_comments?.map((c, i) => (
        <p key={i}>
          批注 · {c.field} · {c.comment}
        </p>
      ))}
      {session.data.debriefs?.map((note) => (
        <div key={note.gap_key} className="my-2">
          <strong>{session.data.targets.find((t) => t.key === note.gap_key)?.question}</strong>
          <p>{note.reflection}</p>
          <p>
            跟进 · {note.next_action} ·{" "}
            {props.assignees.find((p) => p.user_id === note.owner_id)?.name ?? "已分派"} ·{" "}
            {new Date(note.due_at).toLocaleString("zh-CN")}
          </p>
        </div>
      ))}
      {canReview(props.space.role) &&
        (canEdit(props.space.role) || props.userId === session.data.trainee_id) &&
        session.data.gaps.some((g) => !session.data.debriefs?.some((n) => n.gap_key === g.key)) && (
          <ProjectForm key={"debrief-"+session.revision}
            busy={busy}
            submit="保存复盘并分派待办"
            fields={[
              {
                key: "gap_key",
                label: "本次漏问的问题",
                required: true,
                options: session.data.gaps
                  .filter((g) => !session.data.debriefs?.some((n) => n.gap_key === g.key))
                  .map((g) => [g.key, g.question]),
              },
              { key: "reflection", label: "当时漏问了什么，如何改问", kind: "textarea", required: true },
              { key: "next_action", label: "下次向谁核实什么", required: true },
              {
                key: "owner_id",
                label: "跟进责任人",
                required: true,
                options: props.assignees.map((p) => [p.user_id, p.name]),
              },
              { key: "due_at", label: "跟进期限", kind: "datetime-local", required: true },
            ]}
            send={async (fields) => {
              const data = {
                ...fields,
                due_at: new Date(fields.due_at).toISOString(),
                expected_revision: session.revision,
              };
              const url =
                projectPath(props.opportunity.id) + "/sales-development/coaching/" + session.id + "/debrief";
              const res = await perform(() =>
                commercialRequest<Session>(
                  url,
                  props.token,
                  sendJSON({ ...data, idempotency_key: idem({ url, ...data }) }),
                ),
              );
              if (res) onSaved(res.value);
              return !!res;
            }}
          />
        )}
      {canEdit(props.space.role) && (
        <ProjectForm key={"comment-"+session.revision}
          busy={busy}
          submit="保存演练批注"
          fields={[
            {
              key: "field",
              label: "批注问题",
              required: true,
              options: (session.data.targets ?? session.data.gaps).map((t) => [t.key, t.question]),
            },
            { key: "comment", label: "主管建议", required: true },
          ]}
          send={async (fields) => {
            const data = { ...fields, expected_revision: session.revision };
            const res = await perform(() =>
              commercialRequest<Session>(
                projectPath(props.opportunity.id) +
                  "/coaching/" +
                  encodeURIComponent(session.id) +
                  "/comments",
                props.token,
                sendJSON({ ...data, idempotency_key: idem(data) }),
              ),
            );
            if (res) onSaved(res.value);
            return !!res;
          }}
        />
      )}
    </details>
  );
}
function Coach({ meetings, ...props }: ProjectProps & { meetings: MeetingRow[] }) {
  const { token, opportunity: o, space } = props;
  const nav=useWorkspaceNavigation();
  const bidId=nav.modern?nav.route.bidId:undefined, rowId=nav.modern?nav.route.rowId:undefined;
  const [role, setRole] = useState(props.persona === "sa" ? "sa" : "sales"),
    [scenario, setScenario] = useState("first_meeting"),
    [meeting, setMeeting] = useState("");
  const [guide, setGuide] = useState<Guide | null>(null),
    [sessions, setSessions] = useState<Session[]>([]);
  const { perform, error, busy } = useCommercialAction(props),
    idem = useIdempotency();
  const path = projectPath(o.id) + "/coaching";
  useEffect(() => {
    let active = true;
    const query = new URLSearchParams({
      role,
      scenario,
      ...(meeting ? { meeting_id: meeting } : {}),
      ...(bidId ? {bid_id:bidId}:{}), ...(rowId?{row_id:rowId}:{}),
    });
    void perform(() =>
      Promise.all([
        commercialRequest<Guide>(path + "?" + query, token),
        commercialRequest<{ items: Session[] }>(path + "/sessions", token),
      ]),
    ).then((res) => {
      if (active && res) {
        setGuide(res.value[0]);
        setSessions(bidId || rowId ? res.value[1].items.filter(s=>s.data.bid_context_ref?.id===bidId && s.data.bid_context_ref?.row_id===rowId) : res.value[1].items);
      }
    });
    return () => {
      active = false;
    };
  }, [role, scenario, meeting, bidId, rowId, path, token, perform]);
  function changed() {
    setGuide(null);
  }
  const fields: ProjectField[] =
    guide?.targets.map((t) => ({
      key: t.key,
      label: t.question,
      kind: "textarea",
    })) ?? [];
  function add(row: Session) {
    setSessions((prev) => [row, ...prev.filter((x) => x.id !== row.id)]);
  }
  return (
    <Panel title="新人演练">
      <Notice error={error} />
      {nav.modern && (nav.route.bidId && nav.route.rowId ? <CoachingClause {...props}/> :
        <CoachSource {...props}/>)}
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="演练角色">
          <select
            className={fieldClass}
            value={role}
            onChange={(e) => {
              changed();
              setRole(e.target.value);
            }}
          >
            <option value="sales">销售</option>
            <option value="sa">售前</option>
          </select>
        </Field>
        <Field label="演练场景">
          <select
            className={fieldClass}
            value={scenario}
            onChange={(e) => {
              changed();
              setScenario(e.target.value);
            }}
          >
            {Object.entries(scenarioLabel).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </Field>
        <Field label="关联拜访">
          <select
            className={fieldClass}
            value={meeting}
            onChange={(e) => {
              changed();
              setMeeting(e.target.value);
            }}
          >
            <option value="">商机通用</option>
            {meetings.map((m) => (
              <option key={m.id} value={m.id}>
                {m.data.customer_facts}
              </option>
            ))}
          </select>
        </Field>
      </div>
      {guide && (
        <>
          {guide.next_action && <p>下一步 · {guide.next_action}</p>}
          <ul className="my-3">
            {guide.materials.map((m, i) => (
              <li key={i}>
                {typeof m === "string"
                  ? m
                  : typeof m === "object" && m && "title" in m
                    ? String(m.title)
                    : ""}
              </li>
            ))}
          </ul>
          {guide.manager_comments?.map((c, i) => (
            <p key={i}>主管批注 · {c.comment}</p>
          ))}
          {canReview(space.role) && (!props.persona || props.persona === role) ? (
            <ProjectForm
              key={[role, scenario, meeting].join("/")}
              fields={fields}
              busy={busy}
              submit="检查演练遗漏"
              send={async (answers) => {
                const data = {
                  role,
                  scenario,
                  answers,
                  ...(bidId && rowId ? {bid_id:bidId,row_id:rowId,bid_revision:guide.bid_context_ref?.revision}:{}),
                  ...(meeting ? { meeting_id: meeting } : {}),
                };
                const res = await perform(() =>
                  commercialRequest<Session>(path, token, sendJSON({ ...data, idempotency_key: idem(data) })),
                );
                if (res) add(res.value);
                return !!res;
              }}
            />
          ) : (
            guide.targets.map((t) => <p key={t.key}>{t.question}</p>)
          )}
        </>
      )}
      {sessions.map((s) => (
        <CoachSession key={s.id} {...props} session={s} onSaved={add} />
      ))}
    </Panel>
  );
}
function CoachSource(props:ProjectProps) {
  const [signal,setSignal]=useState<IntelligenceSignal|null>(null);
  const {perform,error}=useCommercialAction(props);
  useEffect(()=>{
    let live=true;
    void perform(()=>intelligenceApi.signal(props.token,props.opportunity.signal_id)).then(r=>{
      if(live && r?.value.id===props.opportunity.signal_id && r.value.space_id===props.space.space_id)setSignal(r.value);
    });
    return ()=>{live=false;};
  },[perform,props.token,props.opportunity.signal_id,props.space.space_id]);
  return <section aria-label="本次首访的依据" className="my-3 space-y-2 border-l-2 pl-3"><h3 className="font-semibold">本次首访的依据</h3>
    {signal?<><p>{signal.title} · 第 {signal.version} 版</p><EvidenceReader {...props} spaceId={props.space.space_id} context={signal.title} signalId={signal.id} revisionId={signal.revision_id} label="核对公告原文"/></>:<p>{error || "正在核对公告…"}</p>}
  </section>;
}
function DedicatedCoach(props:ProjectProps) {
  const [meetings,setMeetings]=useState<MeetingRow[]>([]);
  const {perform,error}=useCommercialAction(props);
  useEffect(()=>{let active=true;void perform(()=>projectApi.meetings(props.token,props.opportunity.id)).then(r=>{if(active && r)setMeetings(r.value.items);});return ()=>{active=false;};},[perform,props.token,props.opportunity.id]);
  return <><Notice error={error}/><Coach {...props} meetings={meetings}/></>;
}
export function ProjectReview(props: ReviewProps) {
  const nav=useWorkspaceNavigation();
  const redesign = useCommercialRedesign();
  const mode=props.mode??(nav.modern?nav.route.tool:undefined);
  const [practice, setPractice] = useState(false);
  if (redesign && mode === "coaching" && nav.route.bidId && nav.route.rowId) return <>
    <FirstVisitSheet key={[props.token,props.space.space_id,props.opportunity.id,nav.route.bidId,nav.route.rowId].join("/")}
      {...props} bidId={nav.route.bidId} rowId={nav.route.rowId}/>
    <Disclosure title="六卡与行动依据"><VisitCardEvidence {...props}/></Disclosure>
    <details onToggle={event => setPractice(event.currentTarget.open)}>
      <summary>演练与历史复盘</summary>
      {practice && <DedicatedCoach {...props}/>}
    </details>
  </>;
  if(mode==="coaching")return <DedicatedCoach key={[props.token,props.space.space_id,props.opportunity.id,nav.route.bidId,nav.route.rowId].join("/")} {...props}/>;
  return (
    <><ProjectReviewView
      key={JSON.stringify([props.token, props.space.space_id, props.space.role, props.userId, props.opportunity.id, props.opportunity.revision, props.persona])}
      {...props}
    /><AdviceRuns {...props}/></>
  );
}

function ProjectReviewView(props: ReviewProps) {
  const { token, space, opportunity: o, assignees } = props;
  const {modern,route}=useWorkspaceNavigation();
  const base = projectPath(o.id) + "/decision-reviews";
  const [rows, setRows] = useState<Review[]>([]),
    [id, setId] = useState(""),
    [roles, setRoles] = useState(["sales", "sa"]),
    [independent, setIndependent] = useState(true),
    [meetings, setMeetings] = useState<MeetingRow[]>([]);
  const [refresh, setRefresh] = useState(0);
  const [source, setSource] = useState<IntelligenceSignal | null>(null);
  const [answers, setAnswers] = useState<LibraryEntry[]>([]);
  const [drafts, setDrafts] = useState<
    ProjectRecord<{
      title?: string;
      next_action?: string;
      reason?: string;
      question?: string;
    }>[]
  >([]);
  const [versions, setVersions] = useState<{ id: string; revision: number }[]>([]);
  const [versionAfter, setVersionAfter] = useState<string | null>(null);
  const { perform, busy, error, message, setMessage } = useCommercialAction(props),
    idem = useIdempotency();
  const row = rows.find((r) => r.id === id) ?? rows[0];
  const editable = canReview(space.role);
  useEffect(() => {
    let active = true;
    void perform(() =>
      Promise.all([
        commercialRequest<{ items: Review[] }>(base, token),
        projectApi.meetings(token, o.id),
        projectApi.playbooks(token, o.id, {}),
        commercialRequest<{ items: typeof drafts }>(projectPath(o.id) + "/decision-drafts", token),
        intelligenceApi.signal(token, o.signal_id),
        libraryApi.list(token, "knowledge-entries", space.space_id, o.id, ""),
      ]),
    ).then((res) => {
      if (!active) return;
      if (res) {
        setRows(res.value[0].items);
        setMeetings(res.value[1].items);
        setVersions(res.value[2].items);
        setVersionAfter(res.value[2].next_cursor ?? null);
        setDrafts(res.value[3].items);
        setSource(res.value[4]);
        setAnswers(res.value[5].items.filter((a) => a.usable));
      } else {
        setRows([]);
        setDrafts([]);
        setSource(null);
        setAnswers([]);
        setVersions([]);
        setVersionAfter(null);
        setMeetings([]);
      }
    });
    return () => {
      active = false;
    };
  }, [perform, base, token, o.id, o.signal_id, space.space_id, refresh]);
  async function moreVersions() {
    if (!versionAfter) return;
    const res = await perform(() => projectApi.playbooks(token, o.id, {after: versionAfter}));
    if (!res) {
      setVersions([]);
      setVersionAfter(null);
      return;
    }
    setVersions(current => [...current, ...res.value.items.filter(item => !current.some(v => v.id === item.id))]);
    setVersionAfter(res.value.next_cursor ?? null);
  }
  function update(item: Review) {
    setRows((prev) => [item, ...prev.filter((x) => x.id !== item.id)]);
    setId(item.id);
  }
  async function write(path: string, data: Record<string, unknown>) {
    const res = await perform(() =>
      commercialRequest<Review>(path, token, sendJSON({ ...data, idempotency_key: idem({ path, ...data }) })),
    );
    if (res) update(res.value);
    return !!res;
  }
  return (
    <div className="space-y-4">
      <Panel title="项目会审">
        <button
          type="button"
          className="cu-button cu-button-secondary"
          disabled={busy}
          onClick={() => setRefresh((n) => n + 1)}
        >
          刷新岗位意见
        </button>
        <Notice error={error} message={message} />
        {editable && (
          <details open={route.verificationId ? true : undefined}>
            <summary>提出议题</summary>
            <BoundQuestion key={route.verificationId} props={props} source={route.verificationId} open={fields=>write(base,fields)}/>
            <label className="my-2 block">
              <input
                type="checkbox"
                checked={independent}
                onChange={(event) => setIndependent(event.target.checked)}
              />{" "}
              各岗先独立判断，收齐后展开讨论
            </label>
            <fieldset className="my-2 flex flex-wrap gap-3">
              <legend>邀请岗位</legend>
              {Object.entries(roleLabels).map(([k, v]) => (
                <label key={k}>
                  <input
                    type="checkbox"
                    checked={roles.includes(k)}
                    onChange={(e) =>
                      setRoles(e.target.checked ? [...roles, k] : roles.filter((x) => x !== k))
                    }
                  />{" "}
                  {v}
                </label>
              ))}
            </fieldset>
            {versionAfter && <button type="button" className="cu-button cu-button-secondary" disabled={busy} onClick={()=>void moreVersions()}>查找更早的行动版本</button>}
            <ProjectForm
              busy={busy || !roles.length || (independent && roles.length < 2)}
              submit="发起会审"
              fields={[
                {
                  key: "question",
                  label: "待决策问题",
                  required: true,
                  kind: "textarea",
                },
                {
                  key: "decision_owner_id",
                  label: "决策人",
                  options: assignees.map((m) => [m.user_id, m.name]),
                },
                {
                  key: "base_playbook_id",
                  label: "依据的行动版本",
                  options: versions.map((v) => [v.id, "第 " + v.revision + " 版"]),
                },
              ]}
              send={async (fields) => {
                if (fields.base_playbook_id && !versions.some(v => v.id === fields.base_playbook_id)) {
                  setMessage("行动依据已失效，请刷新后重新选择。");
                  return false;
                }
                return write(base, {
                  question: fields.question,
                  requested_roles: roles,
                  ...(independent ? { independent_round: true } : {}),
                  ...(fields.decision_owner_id ? { decision_owner_id: fields.decision_owner_id } : {}),
                  ...(fields.base_playbook_id ? { base_playbook_id: fields.base_playbook_id } : {}),
                });
              }}
            />
          </details>
        )}
        <ul>
          {rows.map((r) => (
            <li key={r.id}>
              <button className="cu-exploration" aria-pressed={r === row} onClick={() => setId(r.id)}>
                <strong>{r.data.question}</strong>
                <small>{r.data.status === "decided" ? "已决策" : "待会审"}</small>
              </button>
            </li>
          ))}
        </ul>
        {row && (
          <article key={row.id + ":" + row.revision} className="my-3 space-y-3">
            <h3 className="font-semibold">{row.data.question}</h3>
            <p>
              {row.data.requested_roles.map((k) => roleLabels[k] ?? k).join("、")} · 决策人{" "}
              {assignees.find((m) => m.user_id === row.data.decision_owner_id)?.name ?? "已指定"}
            </p>
            {row.data.council && <DealCouncil plan={row.data.council}/>}
            {row.data.basis && <><p>{row.data.review_preview}</p><strong>{row.data.prohibition}</strong>
              <p>已收 {row.data.opinion_count} / 4 份 · 内部裁决不等同实测或签发</p>
              {editable && row.data.decision?.choice==="adopt" && <PocStart props={props} review={row}/>}</>}
            {row.data.waiting_for_opinions && <p>正在收集独立意见。各岗提交后可查看完整讨论。</p>}
            {!!row.data.withheld_opinions && <p>部分岗位意见引用了超出你当前可读范围的资料。</p>}
            {row.data.opinions.length > 0 && (
              <details open={row.data.show_discussion}>
                <summary>查看 {row.data.opinions.length} 条岗位意见</summary>
                {row.data.opinions.map((v, i) => (
                  <div key={i} className="my-2">
                    <p>
                      {roleLabels[v.role]} · {positions[v.position]} · {v.reason}
                      {v.gap && " · 待核 " + v.gap}
                      {v.counter_evidence && " · 反证 " + v.counter_evidence}
                      {v.next_action && " · " + v.next_action}
                    </p>
                    {v.evidence_excerpts?.map((source, index) => (
                      <blockquote className="my-1 border-l-2 pl-2" key={index}>
                        <strong>
                          {source.label}
                          {source.usable === false ? " · 需重新复核" : ""}
                        </strong>
                        <p>{source.quote}</p>
                      </blockquote>
                    ))}
                  </div>
                ))}
              </details>
            )}
            {row.data.status === "open" && editable && (
              <>
                <details>
                  <summary>记录岗位意见</summary>
                  <ProjectForm
                    fields={[
                      {
                        key: "role",
                        label: "意见岗位",
                        options: row.data.requested_roles
                          .filter((k) =>
                            k === "manager" ? space.role === "owner" : !props.persona || props.persona === k,
                          )
                          .filter(
                            (k) =>
                              !row.data.independent_round || !row.data.opinions.some((v) => v.role === k),
                          )
                          .map((k) => [k, roleLabels[k]]),
                        required: true,
                      },
                      {
                        key: "position",
                        label: "建议",
                        options: Object.entries(positions),
                        required: true,
                      },
                      {
                        key: "reason",
                        label: "意见依据",
                        kind: "textarea",
                        required: true,
                      },
                      { key: "gap", label: "缺少的证据" },
                      { key: "counter_evidence", label: "反证" },
                      { key: "next_action", label: "建议动作" },
                      {
                        key: "meeting",
                        label: "引用拜访记录",
                        options: meetings.map((m) => [m.id, m.data.customer_facts]),
                      },
                      {
                        key: "span",
                        label: "引用商机原文",
                        options: (source?.spans ?? []).map((s) => [s.id, s.text.slice(0, 120)]),
                      },
                      {
                        key: "answer",
                        label: "引用已审答案版本",
                        options: answers.map((a) => [a.id, a.data.title + " · 第 " + a.revision + " 版"]),
                      },
                    ]}
                    busy={busy}
                    submit="提交岗位意见"
                    send={async (fields) => {
                      const m = meetings.find((v) => v.id === fields.meeting);
                      const span = source?.spans.find((v) => v.id === fields.span),
                        answer = answers.find((a) => a.id === fields.answer);
                      const references = [
                        ...(m ? [{ meeting_id: m.id, meeting_revision: m.revision }] : []),
                        ...(span && source
                          ? [
                              {
                                signal_id: source.id,
                                revision_id: source.revision_id,
                                span_id: span.id,
                                quote: span.text.slice(0, 2000),
                              },
                            ]
                          : []),
                        ...(answer
                          ? [
                              {
                                entry_id: answer.id,
                                entry_revision: answer.revision,
                              },
                            ]
                          : []),
                      ];
                      return write(base + "/" + row.id + "/opinions", {
                        role: fields.role,
                        position: fields.position,
                        reason: fields.reason,
                        gap: fields.gap,
                        counter_evidence: fields.counter_evidence,
                        next_action: fields.next_action,
                        references,
                        expected_revision: row.revision,
                      });
                    }}
                  />
                </details>
                {(!props.userId || props.userId === row.data.decision_owner_id) &&
                  !row.data.waiting_for_opinions &&
                  !row.data.withheld_opinions && (
                    <details>
                      <summary>登记决策</summary>
                      <ProjectForm
                        fields={[
                          {
                            key: "choice",
                            label: "决定",
                            options: Object.entries(choices),
                            required: true,
                          },
                          { key: "reason", label: "决策依据", required: true },
                          ...(row.data.independent_round
                            ? [
                                {
                                  key: "dissent_resolution",
                                  label: "不同意见如何取舍",
                                  required: new Set(row.data.opinions.map((v) => v.position)).size > 1,
                                },
                                {
                                  key: "action_owner_id",
                                  label: "行动承接人",
                                  required: true,
                                  options: assignees.map((m) => [m.user_id, m.name] as const),
                                },
                                {
                                  key: "due_at",
                                  label: "行动期限",
                                  kind: "datetime-local" as const,
                                  required: true,
                                },
                              ]
                            : []),
                          {
                            key: "next_action",
                            label: "执行动作",
                            required: true,
                          },
                        ]}
                        busy={busy}
                        submit="确认决策"
                        send={async (fields) => {
                          const ok = await write(base + "/" + row.id + "/decision", {
                            ...fields,
                            ...(fields.due_at ? { due_at: new Date(fields.due_at).toISOString() } : {}),
                            expected_revision: row.revision,
                          });
                          if (ok) {
                            const fresh = await perform(() =>
                              commercialRequest<{ items: typeof drafts }>(
                                projectPath(o.id) + "/decision-drafts",
                                token,
                              ),
                            );
                            if (fresh) setDrafts(fresh.value.items);
                            setMessage("已记录决策。");
                          }
                          return ok;
                        }}
                      />
                    </details>
                  )}
              </>
            )}
            {row.data.decision?.assignment_id && (
              <div>
                {row.data.decision.dissent_resolution && (
                  <p>分歧处理 · {row.data.decision.dissent_resolution}</p>
                )}
                <p>
                  {assignees.find((m) => m.user_id === row.data.decision?.current_owner_id)?.name ??
                    "行动承接人"}{" "}
                  ·{" "}
                  {row.data.decision.assignment_status === "completed"
                    ? "已完成"
                    : row.data.decision.assignment_status === "returned"
                      ? "已退回"
                      : row.data.decision.current_acknowledged
                        ? "已确认承接"
                        : "待本人确认"}{" "}
                  ·{" "}
                  {row.data.decision.current_due_at &&
                    new Date(row.data.decision.current_due_at).toLocaleString("zh-CN")}
                </p>
                {editable &&
                  row.data.decision.assignment_status === "open" &&
                  !row.data.decision.current_acknowledged &&
                  props.userId === row.data.decision.current_owner_id && (
                    <button
                      type="button"
                      className="cu-exploration"
                      disabled={busy}
                      onClick={() =>
                        void write(
                          projectPath(o.id) + "/sales-development/reviews/" + row.id + "/acknowledge",
                          { expected_revision: row.revision },
                        )
                      }
                    >
                      确认承接行动
                    </button>
                  )}
              </div>
            )}
            {row.data.decision && (
              <p>
                已定 · {choices[row.data.decision.choice]} · {row.data.decision.reason} ·{" "}
                {row.data.decision.next_action}
              </p>
            )}
          </article>
        )}
        {drafts.map((d) => (
          <p key={d.id}>
            待办计划草稿 · {d.data.title ?? d.data.question ?? d.data.next_action} · {d.data.reason}
          </p>
        ))}
      </Panel>
      {!modern && !props.mode && <Coach {...props} meetings={meetings} />}
    </div>
  );
}
