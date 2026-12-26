"use client";
import { DealReview } from "./r9-deal-review";
import { ChangeImpacts } from "./r8-project-research";
import { EvidenceReader } from "./evidence-reader";
import type { EvidenceRef } from "@/lib/api/commercial-business";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { FieldChecks } from "./field-checks";
import styles from "./r20-project.module.css";
import { useEffect, useRef, useState } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON, ProjectRecord } from "@/lib/api/commercial-project";
import { intelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { libraryApi, LibraryEntry } from "@/lib/api/commercial-library";
import { ProjectProps } from "./project-tools";
import { formatProductDateTime } from "@/lib/date-time";
import { ProjectForm } from "./project-form";
import { R7PolicyAction, R7BidDecision } from "./r7-radar";
import { ProjectPolicy } from "./project-policy";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { canReview, Field, fieldClass, Notice, Panel, secondaryClass } from "./ui";

const categories: Record<string, string> = {
  hard_gate: "资格硬门",
  scoring: "评分项",
  document: "文件义务",
};
const dateTypes: Record<string, string> = {
  question: "澄清截止",
  submission: "投标截止",
  registration: "报名截止",
  opening: "开标时间",
  none: "不关联日期",
};
const states: Record<string, string> = {
  draft: "待起草",
  open: "待起草",
  submitted: "待复核",
  approved: "已复核",
  returned: "需修订",
  needs_review: "待复核",
  unassigned: "待分派",
};
interface Requirement {
  id: string;
  label: string;
  category: string;
  quote: string;
  evidence?: EvidenceRef;
  proof_evidence?: EvidenceRef;
  owner_id: string | null;
  reviewer_id: string | null;
  deadline_kind: string;
  status: string;
  response?: string;
  gap?: string;
  citation_status?: string;
  page_no?: number | null;
}
interface BidData {
  package_key: string;
  title: string;
  rows: Requirement[];
  deadlines: Record<string, { raw_text: string; at?: string | null }>;
  corrections: Record<string, unknown>[];
  approvals: Record<string, { status: string; revision: number }>;
  reminders?: { actor_id: string; kind: string }[];
  terminated: boolean;
}
type Bid = ProjectRecord<BidData>;
const ownerOpts = (props: ProjectProps) => props.assignees.map((x) => [x.user_id, x.name] as const);
function original(signal: IntelligenceSignal | undefined, id: string) {
  const s = signal?.spans.find((x) => x.id === id);
  return s && signal
    ? {
        signal_id: signal.id,
        revision_id: signal.revision_id,
        span_id: s.id,
        quote: s.text.slice(0, 2000),
      }
    : undefined;
}
function rowActions(row: Requirement, props: ProjectProps): [string, string][] {
  const choices: [string, string][] = [];
  if (!row.owner_id || row.owner_id === props.userId || props.space.role === "owner")
    choices.push(["edit", "修改／分派"]);
  if (row.owner_id === props.userId) choices.push(["submit", "提交复核"]);
  if (row.status === "submitted" && row.reviewer_id === props.userId)
    choices.push(["approve", "复核通过"], ["return", "退回"]);
  return choices;
}
function exportJson(object: unknown, name: string) {
  const href = URL.createObjectURL(
    new Blob([JSON.stringify(object, null, 2)], { type: "application/json" }),
  );
  const anchor = document.createElement("a");
  anchor.href = href;
  anchor.download = name;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}
function BidDetail({
  bid,
  signals,
  answers,
  onSave,
  ...props
}: ProjectProps & {
  bid: Bid;
  signals: IntelligenceSignal[];
  answers: LibraryEntry[];
  onSave: (b: Bid) => void;
}) {
  const nav=useWorkspaceNavigation();
  const { token, space, opportunity: o } = props,
    base = projectPath(o.id) + "/bids/" + encodeURIComponent(bid.id);
  const [source, setSource] = useState(
      signals.find((s) => s.id === o.signal_id)?.id ?? signals[0]?.id ?? "",
    ),
    [filter, setFilter] = useState("all"),
    [affected, setAffected] = useState<string[]>([]);
  const [purpose, setPurpose] = useState("internal"),
    [versions, setVersions] = useState<Bid[]>([]),
    [rev, setRev] = useState<number>(bid.revision);
  const [attachments, setAttachments] = useState<
    { id: string; filename: string; version: number; page_no: number | null }[]
  >([]);
  const { perform, busy, error, setError, message, setMessage } = useCommercialAction(props);
  const idem = useIdempotency();
  const edit = canReview(space.role);
  const s = signals.find((x) => x.id === source);
  const memberOpts = ownerOpts(props);
  const spans = (s?.spans ?? []).map((sp) => [sp.id, sp.text.slice(0, 120)] as const);
  const endpoint = (suffix: string) => base + suffix;
  async function command(suffix: string, input: Record<string, unknown>) {
    const data = { ...input, expected_revision: bid.revision };
    const res = await perform(() =>
      commercialRequest<Bid>(
        endpoint(suffix),
        token,
        sendJSON({ ...data, idempotency_key: idem({ suffix, ...data }) }),
      ),
    );
    if (res) {
      onSave(res.value);
      setRev(res.value.revision);
      setMessage("标包已更新。");
    }
    return !!res;
  }
  const exportVersion = rev === bid.revision ? bid : versions.find((v) => v.revision === rev);
  const approval = exportVersion?.data.approvals[purpose];
  const exportable = approval?.status === "frozen" && approval.revision === rev;
  const available = bid.data.rows.filter(
    (r) =>
      (nav.modern && nav.route.bidId===bid.id && nav.route.rowId===r.id) ||
      filter === "all" ||
      (filter === "unassigned"
        ? !r.owner_id
        : filter === "gap"
          ? !!r.gap
          : filter === "needs_review"
            ? r.status === "needs_review" || r.citation_status === "needs_review"
            : r.status === filter && r.citation_status !== "needs_review"),
  );
  return (
    <article className="space-y-4">
      <Notice error={error} message={message} />
      <h3 className="font-semibold">
        {bid.data.title} · {bid.data.package_key} · 第 {bid.revision} 版
        {bid.data.terminated ? " · 已终止" : ""}
      </h3>
      <Field label="办理依据的公告">
        <select
          className={fieldClass}
          value={source}
          onChange={(e) => {
            setSource(e.target.value);
            setAttachments([]);
          }}
        >
          {signals.map((i) => (
            <option value={i.id} key={i.id}>
              {i.title}
            </option>
          ))}
        </select>
      </Field>
      {edit && !bid.data.terminated && (
        <details>
          <summary>新增响应条款</summary>
          <button
            className={secondaryClass}
            disabled={busy || !s}
            onClick={async () => {
              if (!s) return;
              const snapshot = s.id;
              const res = await perform(() =>
                commercialRequest<{ items: typeof attachments }>(
                  "/api/intelligence/signals/" + encodeURIComponent(snapshot) + "/attachments",
                  token,
                ).catch((e: unknown) => {
                  if (
                    e instanceof CommercialApiError &&
                    typeof e.detail === "object" &&
                    e.detail !== null &&
                    "code" in e.detail &&
                    e.detail.code === "source_attachments_not_authorized"
                  )
                    return { items: [], scopeDenied: true };
                  throw e;
                }),
              );
              if (res) {
                setAttachments(res.value.items);
                if ("scopeDenied" in res.value) setMessage("该来源仅授权正文，可选用公告片段。");
              }
            }}
          >
            查看当前公告附件版本
          </button>
          <ProjectForm
            key={source}
            busy={busy}
            submit="新增条款"
            fields={[
              { key: "label", label: "条款名称", required: true },
              {
                key: "category",
                label: "条款性质",
                options: Object.entries(categories),
                required: true,
              },
              { key: "span", label: "公告原文片段", options: spans },
              {
                key: "attachment_id",
                label: "附件版本",
                options: attachments.map((a) => [a.id, a.filename + " · 第 " + a.version + " 版"]),
              },
              { key: "page_no", label: "附件页码", kind: "number", min: 1 },
              { key: "quote", label: "条款原文摘录", required: true, kind: "textarea" },
              { key: "gap", label: "已知缺口" },
              { key: "owner_id", label: "撰写人", options: memberOpts },
              { key: "reviewer_id", label: "复核人", options: memberOpts },
              {
                key: "deadline_kind",
                label: "关联日期类型",
                options: Object.entries(dateTypes),
                initial: "none",
                required: true,
              },
            ]}
            send={async (f) => {
              const evidence = original(s, f.span);
              if (!evidence && !f.attachment_id) {
                setError("请选择公告片段或具体附件版本。");
                return false;
              }
              return command("/requirements", {
                label: f.label,
                category: f.category,
                gap: f.gap,
                quote: f.quote,
                deadline_kind: f.deadline_kind,
                ...(evidence
                  ? { evidence }
                  : {
                      attachment_id: f.attachment_id,
                      ...(f.page_no ? { page_no: Number(f.page_no) } : {}),
                    }),
                ...(f.owner_id ? { owner_id: f.owner_id } : {}),
                ...(f.reviewer_id ? { reviewer_id: f.reviewer_id } : {}),
              });
            }}
          />
        </details>
      )}
      <Field label="响应行筛选">
        <select className={fieldClass} value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="all">所有条款</option>
          <option value="unassigned">尚未分派</option>
          <option value="gap">有待补资料</option>
          <option value="submitted">待首次复核</option>
          <option value="needs_review">需重新复核</option>
          <option value="approved">已复核</option>
        </select>
      </Field>
      {available.map((r) =>
        r.status === "restricted" ? (
          <p key={r.id}>受限条款 · 请联系资料负责人</p>
        ) : (
          <details id={"matrix-"+r.id} key={r.id + ":" + bid.revision} open={nav.modern && nav.route.rowId===r.id || undefined} className="border-t border-slate-200 pt-2">
            <summary>
              {r.label} · {categories[r.category]} ·{" "}
              {r.citation_status === "needs_review"
                ? "引用需重新复核"
                : (states[r.status] ?? r.status)}
            </summary>
            <blockquote>{r.quote}</blockquote>
            {nav.modern && r.evidence && <EvidenceReader token={props.token} onExpired={props.onExpired} onForbidden={props.onForbidden} spaceId={props.space.space_id} context={bid.data.package_key+" · "+r.label} label="查看该项依据" signalId={r.evidence.signal_id} revisionId={r.evidence.revision_id} spanId={r.evidence.span_id}/>}
            <FieldChecks key={token + o.id + bid.id + r.id} {...props} target="bid" recordId={bid.id} clause={r.id} label={r.label} />
            {r.page_no && <p>附件原文第 {r.page_no} 页</p>}
            <p>
              答复 · {r.response || "待填写"} · 缺口 {r.gap || "未记录"}
            </p>
            <p>
              撰写人 · {memberOpts.find((x) => x[0] === r.owner_id)?.[1] ?? "待分派"} · 复核人{" "}
              {memberOpts.find((x) => x[0] === r.reviewer_id)?.[1] ?? "待分派"}
            </p>
            {edit && !bid.data.terminated && rowActions(r, props).length > 0 && (
              <ProjectForm
                busy={busy}
                submit="办理条款"
                fields={[
                  { key: "action", label: "行操作", options: rowActions(r, props), required: true },
                  { key: "response", label: "拟定答复", kind: "textarea", initial: r.response },
                  { key: "gap", label: "待补资料", initial: r.gap },
                  {
                    key: "owner_id",
                    label: "撰写人",
                    options: memberOpts,
                    initial: r.owner_id ?? "",
                  },
                  {
                    key: "reviewer_id",
                    label: "复核人",
                    options: memberOpts,
                    initial: r.reviewer_id ?? "",
                  },
                  { key: "proof", label: "响应证明原文", options: spans },
                  {
                    key: "answer",
                    label: "引用已审答案",
                    options: answers.map((a) => [
                      a.id,
                      a.data.title + " · 第 " + a.revision + " 版",
                    ]),
                  },
                  { key: "reason", label: "办理理由" },
                ]}
                send={async (f) => {
                  const pin = answers.find((a) => a.id === f.answer);
                  return command("/requirements/" + encodeURIComponent(r.id), {
                    action: f.action,
                    ...(["edit", "submit"].includes(f.action)
                      ? {
                          response: f.response,
                          gap: f.gap,
                          ...(f.proof ? { proof_evidence: original(s, f.proof) } : {}),
                          ...(f.owner_id ? { owner_id: f.owner_id } : {}),
                          ...(f.reviewer_id ? { reviewer_id: f.reviewer_id } : {}),
                          ...(pin ? { entry_id: pin.id, entry_revision: pin.revision } : {}),
                        }
                      : {}),
                    reason: f.reason,
                  });
                }}
              />
            )}
          </details>
        ),
      )}
      {edit && !bid.data.terminated && (
        <details>
          <summary>登记公告更正</summary>
          <fieldset className="flex flex-wrap gap-3">
            <legend>明确受影响的条款</legend>
            {bid.data.rows.map((r) => (
              <label key={r.id}>
                <input
                  type="checkbox"
                  checked={affected.includes(r.id)}
                  onChange={(e) =>
                    setAffected(
                      e.target.checked ? [...affected, r.id] : affected.filter((v) => v !== r.id),
                    )
                  }
                />{" "}
                {r.label}
              </label>
            ))}
          </fieldset>
          <ProjectForm
            key={source}
            busy={busy}
            submit="核对并登记更正"
            fields={[
              {
                key: "kind",
                label: "更正类型",
                options: [
                  ...Object.entries(dateTypes).filter(([k]) => k !== "none"),
                  ["requirements", "条款内容"],
                  ["termination", "项目终止"],
                ],
                required: true,
              },
              { key: "span", label: "更正公告原文", options: spans, required: true },
              { key: "raw_text", label: "更正原文", kind: "textarea", required: true },
              { key: "at", label: "更正后的时间（北京时间）", kind: "datetime-local" },
              { key: "reason", label: "影响说明" },
            ]}
            send={async (f) => {
              const evidence = original(s, f.span);
              if (!evidence) return false;
              const ok = await command("/corrections", {
                kind: f.kind,
                evidence,
                affected_row_ids: affected,
                raw_text: f.raw_text,
                reason: f.reason,
                ...(f.at ? { at: f.at + "+08:00" } : {}),
              });
              if (ok) setAffected([]);
              return ok;
            }}
          />
        </details>
      )}
      {Object.entries(bid.data.approvals).map(([p, v]) => (
        <p key={p}>
          {p === "bid_response" ? "投标响应" : "内部核对"} · 第 {v.revision} 版 ·{" "}
          {v.status === "frozen" ? "已冻结" : "需要重新复核"}
        </p>
      ))}
      {bid.data.corrections?.map((c, i) => (
        <p key={i}>
          更正 · {dateTypes[String(c.kind)] ?? String(c.kind)} · {String(c.raw_text ?? "")}
        </p>
      ))}
      {edit && (
        <details>
          <summary>按用途审阅标包</summary>
          <ProjectForm
            busy={busy}
            fields={[
              {
                key: "purpose",
                label: "审阅用途",
                required: true,
                options: [
                  ["internal", "内部核对"],
                  ["bid_response", "投标响应"],
                ],
              },
              {
                key: "decision",
                label: "审阅结果",
                required: true,
                options: [
                  ["freeze", "签核并冻结"],
                  ["defer", "暂缓"],
                  ["partner", "找伙伴"],
                ],
              },
              { key: "reason", label: "审阅理由", required: true },
            ]}
            submit="提交标包决定"
            send={(f) => command("/decision", f)}
          />
        </details>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="导出用途">
          <select
            className={fieldClass}
            value={purpose}
            onChange={(e) => setPurpose(e.target.value)}
          >
            <option value="internal">内部核对</option>
            <option value="bid_response">投标响应</option>
          </select>
        </Field>
        <Field label="导出修订">
          <select
            className={fieldClass}
            value={rev}
            onChange={(e) => setRev(Number(e.target.value))}
          >
            {[...new Set([bid.revision, ...versions.map((v) => v.revision)])].map((v) => (
              <option key={v} value={v}>
                第 {v} 版
              </option>
            ))}
          </select>
        </Field>
      </div>
      <button
        disabled={busy}
        className={secondaryClass}
        onClick={async () => {
          const res = await perform(() =>
            commercialRequest<{ items: Bid[] }>(base + "/revisions", token),
          );
          if (res) setVersions(res.value.items);
        }}
      >
        查看历史修订
      </button>
      {exportVersion && (
        <details key={rev + ":" + purpose}>
          <summary>核对第 {rev} 版导出内容</summary>
          <p>{exportable ? "已按该用途冻结" : "该版尚无此用途的签核"}</p>
          {exportVersion.data.rows.map((row) => (
            <p key={row.id}>
              {row.status === "restricted"
                ? "受限条款"
                : [
                    row.label,
                    row.quote,
                    row.response || "未答复",
                    row.gap,
                    states[row.status] ?? row.status,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
            </p>
          ))}
        </details>
      )}
      <button
        disabled={busy || !exportable}
        className={secondaryClass}
        onClick={async () => {
          const res = await perform(() =>
            commercialRequest(base + "/export?purpose=" + purpose + "&revision=" + rev, token),
          );
          if (res)
            exportJson(res.value, bid.data.package_key + "-r" + rev + "-" + purpose + ".json");
        }}
      >
        导出当前所选修订
      </button>
    </article>
  );
}
export function ProjectBid(props: ProjectProps) {
  const nav=useWorkspaceNavigation();
  const { token, opportunity: o, space } = props;
  const path = projectPath(o.id) + "/bids";
  const [calendar, setCalendar] = useState<
    | {
        package_key: string;
        terminated: boolean;
        deadlines: Record<string, { raw_text: string; at?: string | null }>;
        reminders: { kind?: string }[];
      }[]
    | null
  >(null);
  const [bids, setBids] = useState<Bid[]>([]),
    [signals, setSignals] = useState<IntelligenceSignal[]>([]),
    [answers, setAnswers] = useState<LibraryEntry[]>([]),
    [selected, setSelected] = useState("");
  const { perform, error, busy } = useCommercialAction(props),
    idem = useIdempotency();
  useEffect(() => {
    void perform(() =>
      Promise.all([
        commercialRequest<{ items: Bid[] }>(path, token),
        intelligenceApi.signals(token, space.space_id),
        libraryApi.list(token, "knowledge-entries", space.space_id, o.id, ""),
      ]),
    ).then((res) => {
      if (res) {
        setBids(res.value[0].items);
        setSignals(res.value[1].filter((s) => s.kind === "procurement"));
        setAnswers(res.value[2].items.filter((a) => a.usable));
      }
    });
  }, [perform, path, token, space.space_id, o.id]);
  function update(b: Bid) {
    setCalendar((prev) => {
      if (!prev) return null;
      const saved = {
        package_key: b.data.package_key,
        terminated: b.data.terminated,
        deadlines: b.data.deadlines,
        reminders: (b.data.reminders ?? []).filter((r) => r.actor_id === props.userId),
      };
      return [...prev.filter((pkg) => pkg.package_key !== saved.package_key), saved];
    });
    setBids((prev) => [b, ...prev.filter((x) => x.id !== b.id)]);
    setSelected(b.id);
    if(nav.modern && nav.route.bidId!==b.id)nav.go({bidId:b.id,rowId:undefined},"replace");
  }
  const matrix = useRef<HTMLDivElement>(null);
  const create = useRef<HTMLDetailsElement>(null);
  const canRegister = canReview(space.role) && signals.some((s) => s.id === o.signal_id && s.notice_kind !== "termination");
  const requested=nav.modern?nav.route.bidId:selected;
  const bid=requested?bids.find(b=>b.id===requested):bids[0];
  return (
    <div className="space-y-4">
      {!nav.modern && <><ProjectPolicy {...props} /><R7PolicyAction {...props} /></>}
      {nav.modern && (canRegister || bids.length > 0) && <div className={styles.bidJump}>
        <span>{bids.length ? bids.length+" 个可读标包" : "尚未建立标包"}</span>
        <button type="button" onClick={()=>{
          if(!bids.length && create.current) create.current.open=true;
          const target = !bids.length ? create.current?.querySelector("input") : matrix.current?.querySelector("select");
          (target??matrix.current)?.focus({preventScroll:true});
          matrix.current?.scrollIntoView?.({block:"start"});
        }}>{bids.length ? "跳转至投标响应矩阵" : "去登记首个标包"}</button>
      </div>}
      <R7BidDecision {...props} />
      <ChangeImpacts {...props}/>
      <DealReview {...props} domain="scoring" />
      <div ref={matrix} tabIndex={-1} className={styles.matrix}>
      <Panel title="投标响应矩阵">
        <button
          className={secondaryClass}
          disabled={busy}
          onClick={async () => {
            const res = await perform(() =>
              commercialRequest<{ packages: typeof calendar }>(path + "/calendar", token),
            );
            if (res) setCalendar(res.value.packages);
          }}
        >
          查看标包日历和我的提醒
        </button>
        {calendar?.map((pkg) => (
          <section className="my-2" key={pkg.package_key}>
            <h3>
              {pkg.package_key}
              {pkg.terminated ? " · 已终止" : ""}
            </h3>
            {Object.entries(pkg.deadlines).map(([k, v]) => (
              <div key={k}>
                <p>{dateTypes[k] ?? k} · {v.at
                  ? <time dateTime={v.at}>{formatProductDateTime(v.at)}（北京时间）</time>
                  : "时点待核"}</p>
                <details><summary>查看期限原文</summary><p>{v.raw_text}</p></details>
              </div>
            ))}
            <p>关联到本人的更正提醒 {pkg.reminders.length} 条</p>
          </section>
        ))}
        <Notice error={error} />
        {canRegister && (
            <details ref={create}>
              <summary>建立标包</summary>
              <ProjectForm
                fields={[
                  { key: "package_key", label: "标包编号", required: true },
                  { key: "title", label: "标包名称", required: true },
                ]}
                busy={busy}
                submit="建立响应矩阵"
                send={async (fields) => {
                  const res = await perform(() =>
                    commercialRequest<Bid>(
                      path,
                      token,
                      sendJSON({ ...fields, idempotency_key: idem(fields) }),
                    ),
                  );
                  if (res) update(res.value);
                  return !!res;
                }}
              />
            </details>
          )}
        <Field label="查看标包">
          <select
            className={fieldClass}
            value={bid?.id ?? ""}
            onChange={(e) => nav.modern?nav.go({bidId:e.target.value,rowId:undefined}):setSelected(e.target.value)}
          >
            {requested && !bid && <option value="">指定标包不可读</option>}
            {bids.map((b) => (
              <option value={b.id} key={b.id}>
                {b.data.package_key} · {b.data.title}
              </option>
            ))}
          </select>
        </Field>
        {bid && (
          <BidDetail
            {...props}
            key={bid.id}
            bid={bid}
            signals={signals}
            answers={answers}
            onSave={update}
          />
        )}
      </Panel>
      </div>
      {nav.modern && <details className="rounded-md border p-3"><summary>政策适用与机会研判</summary><ProjectPolicy {...props}/><R7PolicyAction {...props}/></details>}
    </div>
  );
}
