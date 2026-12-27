"use client";
import { useState } from "react";
import type { ProjectProps } from "./project-tools";
import {
  Field,
  Notice,
  fieldClass,
  secondaryClass,
  buttonClass,
  canReview,
  canEdit,
} from "./ui";
import { EvidenceReader } from "./evidence-reader";
import { CommercialApiError, commercialResponse } from "@/lib/api/commercial";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { useIdempotency } from "./use-commercial-action";
import { Disclosure, useAuthorizedRead, post } from "./r8-radar-ui";

import { PackageFollowup, ResearchRevisions } from "./r9-intake";

type Pin = { signal_id: string; revision_id: string; span_id: string };
interface Source extends Pin {
  title: string;
  version: number;
  paragraph: number;
  quote: string;
}
interface Claim extends Partial<Pin> {
  claim_id?: string;
  statement: string;
}
interface Brief {
  revision: number;
  data: {
    title: string;
    claims: Claim[];
    status: string;
    author_id: string;
    review: { reason: string } | null;
  };
}
interface BriefState {
  revision: number;
  brief: Brief | null;
  sources_changed: boolean;
  sources: Source[];
}
function scopeOfProject(props: ProjectProps) {
  return JSON.stringify([
    props.space.space_id,
    props.token,
    props.userId,
    props.space.role,
    props.persona,
    props.opportunity.id,
    props.opportunity.revision,
  ]);
}
function briefBasis(state: BriefState) {
  const pins = state.sources
    .map((s) => JSON.stringify([s.signal_id, s.revision_id, s.span_id]))
    .sort();
  return JSON.stringify([state.revision, state.sources_changed, pins]);
}
const statuses: Record<string, string> = {
  draft: "待复核",
  approved: "复核通过",
  returned: "已退回",
};
export function ResearchBrief(props: ProjectProps) {
  return (
    <Disclosure title="项目调研简报">
      <BriefPanel key={scopeOfProject(props)} {...props} />
    </Disclosure>
  );
}
function BriefPanel(props: ProjectProps) {
  const path =
    "/api/commercial/opportunities/" + props.opportunity.id + "/research-brief";
  const read = useAuthorizedRead<BriefState>(
    path,
    props.token,
    props,
    briefBasis,
  );
  return (
    <>
      <Notice error={read.error} />
      {read.basis !== null && (
        <BriefEditor
          key={read.basis}
          {...props}
          state={read.data}
          path={path}
          reload={read.reload}
        />
      )}
      {!read.data && !read.error && <p role="status">正在核对项目依据…</p>}
    </>
  );
}
function BriefEditor({
  state,
  path,
  reload,
  ...props
}: ProjectProps & {
  state: BriefState | null;
  path: string;
  reload: (discardDraft?: boolean) => Promise<void>;
}) {
  const initial = state?.brief?.data;
  const [title, setTitle] = useState(initial?.title || "");
  const [claims, changeClaims] = useState<Claim[]>(
    initial?.claims || [{ statement: "" }],
  );
  const [reason, setReason] = useState("");
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const idem = useIdempotency();
  const edit = canReview(props.space.role);
  const [savedForm] = useState(() => JSON.stringify([title, claims]));
  useWorkspaceUnsaved(
    JSON.stringify([title, claims]) !== savedForm || Boolean(reason.trim()),
  );
  const modify = (i: number, v: Claim) =>
    changeClaims((rows) => rows.map((c, k) => (i === k ? v : c)));
  async function send(action: string, body: object) {
    if (!state) return;
    const value = { ...body, expected_revision: state.revision };
    try {
      setBusy(true);
      setError("");
      await post(path + action, props.token, {
        ...value,
        idempotency_key: idem({ action, ...value }),
      });
      await reload(true);
    } catch (failure) {
      setError("未能保存。请核对来源、权限与当前修订。");
      if (failure instanceof CommercialApiError && failure.status === 401)
        props.onExpired();
      else if (
        failure instanceof CommercialApiError &&
        [403, 409].includes(failure.status)
      )
        await reload(true);
    } finally {
      setBusy(false);
    }
  }
  async function download() {
    try {
      setBusy(true);
      const data = await commercialResponse(path + "/export", props.token);
      const url = URL.createObjectURL(await data.blob()),
        a = document.createElement("a");
      a.href = url;
      a.download = "项目调研简报.txt";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) {
      setError("导出失败，请重新核对当前来源及复核状态。");
      if (failure instanceof CommercialApiError && failure.status === 401)
        props.onExpired();
      else if (
        failure instanceof CommercialApiError &&
        [403, 409].includes(failure.status)
      )
        await reload(true);
    } finally {
      setBusy(false);
    }
  }
  if (!state) return null;
  return (
    <div className="grid gap-3">
      <Notice error={error} />
      {state.sources_changed && (
        <p>已有简报的来源已变更。请重新选择可读依据，提交新草稿。</p>
      )}
      {initial && (
        <p role="status">
          {statuses[initial.status]} · 简报第 {state.revision} 版{" "}
          {initial.review?.reason}
        </p>
      )}
      <Field label="简报题目">
        <input
          className={fieldClass}
          disabled={!edit}
          maxLength={400}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>
      {claims.map((c, i) => {
        const pin = state.sources.find((s) => s.span_id === c.span_id);
        return (
          <fieldset key={i} className="grid gap-2 border-b py-2">
            <legend>判断 {i + 1}</legend>
            <Field label={"判断内容 " + (i + 1)}>
              <textarea
                maxLength={400}
                className={fieldClass}
                disabled={!edit}
                value={c.statement}
                onChange={(e) => modify(i, { ...c, statement: e.target.value })}
              />
            </Field>
            <Field label={"引用依据 " + (i + 1)}>
              <select
                className={fieldClass}
                value={c.span_id || ""}
                disabled={!edit}
                onChange={(e) => {
                  const s = state.sources.find(
                    (v) => v.span_id === e.target.value,
                  );
                  modify(
                    i,
                    s
                      ? {
                          claim_id: c.claim_id,
                          statement: c.statement,
                          signal_id: s.signal_id,
                          revision_id: s.revision_id,
                          span_id: s.span_id,
                        }
                      : { claim_id: c.claim_id, statement: c.statement },
                  );
                }}
              >
                <option value="">待核实（尚无引文）</option>
                {state.sources.map((s) => (
                  <option key={s.span_id} value={s.span_id}>
                    {s.title} · 第{s.version}版第{s.paragraph}段 ·{" "}
                    {s.quote.slice(0, 45)}
                  </option>
                ))}
              </select>
            </Field>
            {pin && <blockquote>{pin.quote}</blockquote>}
            {edit && claims.length > 1 && (
              <button
                className="cu-text-action justify-self-start"
                onClick={() =>
                  changeClaims((rows) => rows.filter((_, k) => k !== i))
                }
              >
                移除判断 {i + 1}
              </button>
            )}
          </fieldset>
        );
      })}
      {edit && (
        <div>
          <button
            className={secondaryClass}
            disabled={claims.length >= 30}
            onClick={() => changeClaims([...claims, { statement: "" }])}
          >
            增加判断
          </button>{" "}
          <button
            className={buttonClass}
            disabled={
              busy || !title.trim() || claims.some((c) => !c.statement.trim())
            }
            onClick={() => void send("", { title, claims })}
          >
            保存简报草稿
          </button>
        </div>
      )}
      {initial?.status === "draft" &&
        canEdit(props.space.role) &&
        props.userId !== initial.author_id && (
          <div className="grid gap-2">
            <Field label="简报复核意见">
              <input
                className={fieldClass}
                value={reason}
                maxLength={400}
                onChange={(e) => setReason(e.target.value)}
              />
            </Field>
            <div>
              {[
                ["approved", "通过简报复核"],
                ["returned", "退回简报补证"],
              ].map(([decision, l]) => (
                <button
                  key={decision}
                  className={secondaryClass}
                  disabled={
                    busy ||
                    !reason.trim() ||
                    title !== initial.title ||
                    JSON.stringify(claims) !== JSON.stringify(initial.claims)
                  }
                  onClick={() => void send("/review", { decision, reason })}
                >
                  {l}
                </button>
              ))}
            </div>
          </div>
        )}
      <ResearchRevisions
        {...props}
        path={path}
        state={state}
        reload={reload}
        draftDirty={
          JSON.stringify([title, claims]) !== savedForm ||
          Boolean(reason.trim())
        }
      />
      {initial?.status === "approved" && (
        <button
          className={secondaryClass}
          disabled={busy}
          onClick={() => void download()}
        >
          下载已复核版本
        </button>
      )}
    </div>
  );
}

const kinds: Record<string, string> = {
  submission: "投标截止",
  opening: "开标",
  bond: "纸质保函",
  technical: "技术要求",
  format: "投标文件格式",
  qualification: "资格条件",
  deposit: "保证金",
  question: "澄清截止",
  registration: "报名截止",
};
const outcomes: Record<string, string> = {
  pending: "待核",
  adjusted: "已调整",
  unaffected: "确认无影响",
};
interface Impact extends Pin {
  impact_key: string;
  package: string;
  bid_revision: number;
  title: string;
  version: number;
  paragraph: number;
  kind: string;
  excerpt: string;
  old: string | null;
  new: string | null;
  action_current: boolean;
  action: {
    revision: number;
    data: { role: string; disposition: string; next_step: string };
  } | null;
}
type ImpactState = { items: Impact[] };
function impactBasis(state: ImpactState) {
  return JSON.stringify(
    state.items
      .map((r) =>
        JSON.stringify([
          r.impact_key,
          r.signal_id,
          r.revision_id,
          r.span_id,
          r.bid_revision,
          r.action?.revision ?? 0,
        ]),
      )
      .sort(),
  );
}
export function ChangeImpacts(props: ProjectProps) {
  return (
    <Disclosure title="本商机标包更正处置">
      <ImpactList key={scopeOfProject(props)} {...props} />
    </Disclosure>
  );
}
function ImpactList(props: ProjectProps) {
  const path =
    "/api/commercial/opportunities/" + props.opportunity.id + "/change-impacts";
  const read = useAuthorizedRead<ImpactState>(
    path,
    props.token,
    props,
    impactBasis,
  );
  const [selected, setSelected] = useState("");
  const row = read.data?.items.find((r) => r.impact_key === selected);
  return (
    <>
      <Notice error={read.error} />
      {read.data && (
        <p>
          {read.data.items.length
            ? "适用于当前标包的义务 " + read.data.items.length + " 项"
            : "当前可读公告中，没有可确认属于本商机标包的更正义务。"}
        </p>
      )}
      {read.data && <PackageFollowup {...props} path={path} key={read.basis} />}
      {read.data?.items.map((r) => (
        <div key={r.impact_key} className="border-b py-2">
          <button
            aria-pressed={r.impact_key === selected}
            className="cu-object-link"
            onClick={() => setSelected(r.impact_key)}
          >
            {r.package} 包 · {kinds[r.kind] || r.kind} · 第 {r.paragraph} 段
          </button>
          <p>
            {r.old || "原安排待核"} → {r.new || "核对更正原文"} ·{" "}
            {r.action_current && r.action
              ? outcomes[r.action.data.disposition]
              : "待核对"}
          </p>
        </div>
      ))}
      {read.basis !== null && selected && (row || !read.data) && (
        <ImpactEditor
          key={JSON.stringify([read.basis, selected])}
          row={row}
          {...props}
          path={path}
          reload={read.reload}
        />
      )}
    </>
  );
}
function ImpactEditor({
  row,
  path,
  reload,
  ...props
}: ProjectProps & {
  row: Impact | undefined;
  path: string;
  reload: (discardDraft?: boolean) => Promise<void>;
}) {
  const [note, setNote] = useState(row?.action?.data.next_step || "");
  const [status, setStatus] = useState(
    row?.action?.data.disposition || "pending",
  );
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const idem = useIdempotency();
  const [savedForm] = useState(() => JSON.stringify([status, note]));
  useWorkspaceUnsaved(JSON.stringify([status, note]) !== savedForm);
  if (!row) return null;
  const submit = async () => {
    const payload = {
      impact_key: row.impact_key,
      bid_revision: row.bid_revision,
      expected_revision: row.action?.revision ?? 0,
      disposition: status,
      next_step: note,
    };
    try {
      setBusy(true);
      await post(path, props.token, {
        ...payload,
        idempotency_key: idem(payload),
      });
      await reload(true);
    } catch (failure) {
      setError("处置未保存，请重新核对本包的当前版本。");
      if (failure instanceof CommercialApiError && failure.status === 401)
        props.onExpired();
      else if (
        failure instanceof CommercialApiError &&
        [403, 409].includes(failure.status)
      )
        await reload(true);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="grid gap-2">
      <p>
        {row.title} · 第 {row.version} 版第 {row.paragraph} 段
      </p>
      <blockquote>{row.excerpt}</blockquote>
      <EvidenceReader
        {...props}
        spaceId={props.space.space_id}
        context={row.title}
        signalId={row.signal_id}
        revisionId={row.revision_id}
        spanId={row.span_id}
        label="查本项依据"
      />
      {row.action && (
        <p role="status">
          {row.action_current ? "已登记" : "原处置需复核"} ·{" "}
          {row.action.data.role === "sa" ? "售前" : "销售"} ·{" "}
          {outcomes[row.action.data.disposition]} · {row.action.data.next_step}
        </p>
      )}
      {["sales", "sa"].includes(props.persona || "") &&
        canReview(props.space.role) && (
          <>
            <Field label="处置结论">
              <select
                className={fieldClass}
                value={status}
                onChange={(e) => setStatus(e.target.value)}
              >
                {Object.entries(outcomes).map(([k, l]) => (
                  <option value={k} key={k}>
                    {l}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="处置依据或下一步">
              <input
                className={fieldClass}
                maxLength={400}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </Field>
            <button
              className={buttonClass}
              disabled={busy || !note.trim()}
              onClick={() => void submit()}
            >
              登记本项处置
            </button>
          </>
        )}
      <Notice error={error} />
    </div>
  );
}
