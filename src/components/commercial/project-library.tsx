"use client";
import { ResearchBrief } from "./r8-project-research";
import { useEffect, useEffectEvent, useRef, useState } from "react";
import { Citation, LibraryEntry, LibraryKind, libraryApi, ProductGap } from "@/lib/api/commercial-library";
import { intelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { ProjectProps } from "./project-tools";
import { ProjectField, ProjectForm } from "./project-form";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { canEdit, canReview, Field, fieldClass, Notice, Panel, secondaryClass } from "./ui";
import { formatTime } from "./source-panels";
import { CommercialIcon } from "./icons";
import styles from "./project-library.module.css";

const reviewStates: Record<string, string> = {
  draft: "待审",
  approved: "已批准",
  expired: "已过期",
  revoked: "已撤销",
  rejected: "已退回",
  superseded: "旧版本",
  source_changed: "来源已更正",
  scheduled: "尚未生效",
};
const claimTypes = [
  ["unknown", "待核实"],
  ["public_fact", "公开资料"],
  ["tested", "实测"],
  ["candidate", "候选"],
  ["customer_confirmed", "客户确认"],
] as const;
const subjects = [
  ["own", "我方"],
  ["competitor", "竞品"],
  ["partner", "伙伴"],
] as const;

function localDate(value?: string | null) {
  if (!value) return "";
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}
function EntryEditor({
  kind,
  entry,
  onSave,
  ...props
}: ProjectProps & {
  kind: LibraryKind;
  entry?: LibraryEntry;
  onSave: (entry: LibraryEntry) => void;
}) {
  const { token, space, opportunity: o, assignees } = props;
  const [signals, setSignals] = useState<IntelligenceSignal[]>([]);
  const [signal, setSignal] = useState("");
  const { perform, busy, error } = useCommercialAction(props);
  const idem = useIdempotency();
  useEffect(() => {
    void perform(() => intelligenceApi.signals(token, space.space_id)).then((res) => {
      if (res) setSignals(res.value);
    });
  }, [perform, token, space.space_id]);
  const selected = signals.find((s) => s.id === signal);
  const old = entry?.data;
  const fields: ProjectField[] = [
    { key: "title", label: "条目名称", required: true, initial: old?.title },
    {
      key: "scenario",
      label: "适用场景",
      required: true,
      initial: old?.scenario,
    },
    {
      key: "body",
      label: "可引用答复",
      kind: "textarea",
      required: true,
      initial: old?.body,
    },
    {
      key: "product_version",
      label: "适用产品版本",
      required: true,
      initial: old?.product_version,
    },
    {
      key: "owner_id",
      label: "维护人",
      options: assignees.map((a) => [a.user_id, a.name]),
      initial: old?.owner_id,
    },
    {
      key: "usage_scope",
      label: "使用范围",
      options: [
        ["project", "此项目"],
        ["space", "当前空间"],
        ["owner", "本人"],
      ],
      required: true,
      initial: old?.usage_scope ?? "project",
    },
    {
      key: "expires_at",
      label: "复核日期",
      kind: "date",
      required: true,
      initial: localDate(old?.expires_at).slice(0, 10),
    },
    {
      key: "evidence_type",
      label: "依据类型",
      required: true,
      initial: old?.evidence_type ?? "source_statement",
      options: [
        ["source_statement", "来源陈述"],
        ["case", "案例"],
        ["credential", "资格证明"],
        ["measurement", "实测结果"],
        ["customer_confirmation", "客户确认"],
      ],
    },
    {
      key: "effective_at",
      label: "起效时间",
      kind: "datetime-local",
      initial: localDate(old?.effective_at),
    },
    ...(selected
      ? [
          {
            key: "span-" + signal,
            label: "引用原文",
            required: true,
            options: selected.spans
              .filter((v) => v.text.trim())
              .map((v) => [v.id, v.text.slice(0, 130)] as const),
          },
        ]
      : []),
  ];
  if (kind === "capability-claims")
    fields.push(
      {
        key: "subject_name",
        label: "产品／伙伴名称",
        required: true,
        initial: old?.subject_name,
      },
      {
        key: "subject_type",
        label: "主体类别",
        options: subjects,
        initial: old?.subject_type ?? "own",
        required: true,
      },
      {
        key: "claim_type",
        label: "证据程度",
        options: claimTypes,
        initial: old?.claim_type ?? "unknown",
        required: true,
      },
      {
        key: "partner_responsibility",
        label: "伙伴负责环节",
        initial: old?.partner_responsibility,
      },
      { key: "limitations", label: "限制条件", initial: old?.limitations },
      {
        key: "verification_step",
        label: "待核查动作",
        initial: old?.verification_step,
      },
    );
  async function send(data: Record<string, string>) {
    const span = selected?.spans.find((x) => x.id === data["span-" + signal]);
    const sources =
      span && selected
        ? [
            {
              signal_id: selected.id,
              revision_id: selected.revision_id,
              span_id: span.id,
              quote: span.text.slice(0, 2000),
            },
          ]
        : old?.sources;
    if (
      !sources?.length &&
      (kind !== "capability-claims" || !["unknown", "candidate"].includes(data.claim_type))
    )
      return false;
    const input: Record<string, unknown> = {
      ...data,
      sources: sources ?? [],
      opportunity_id: o.id,
      space_id: space.space_id,
      expected_revision: entry?.revision ?? 0,
      expires_at:
        old && data.expires_at === localDate(old.expires_at).slice(0, 10)
          ? old.expires_at
          : new Date(data.expires_at + "T23:59:59").toISOString(),
      effective_at:
        data.effective_at === localDate(old?.effective_at)
          ? (old?.effective_at ?? null)
          : data.effective_at
            ? new Date(data.effective_at).toISOString()
            : null,
    };
    delete input["span-" + signal];
    if (!input.owner_id) delete input.owner_id;
    const res = await perform(() =>
      libraryApi.create(token, kind, entry?.id, {
        ...input,
        idempotency_key: idem(input),
      }),
    );
    if (res) {
      onSave(res.value);
      return true;
    }
    return false;
  }
  return (
    <div>
      <Notice error={error} />
      <Field label="来源公告">
        <select className={fieldClass} value={signal} onChange={(e) => setSignal(e.target.value)}>
          <option value="">{old ? "保留本版本引用" : "选择有权使用的原文"}</option>
          {signals.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title}
            </option>
          ))}
        </select>
      </Field>
      <ProjectForm
        fields={fields}
        submit={entry ? "保存新修订" : "建立条目"}
        busy={busy || (kind === "knowledge-entries" && !selected && !old?.sources?.length)}
        send={send}
      />
    </div>
  );
}
export function ProjectLibrary(props: ProjectProps) {
  return (
    <><ResearchBrief {...props}/><ProjectLibraryView
      key={[props.token, props.space.space_id, props.opportunity.id].join("/")}
      {...props}
    /></>
  );
}

function ProjectLibraryView(props: ProjectProps) {
  const { token, space, opportunity: o, assignees } = props;
  const [kind, setKind] = useState<LibraryKind>("knowledge-entries"),
    [q, setQ] = useState(""),
    [entries, setEntries] = useState<LibraryEntry[]>([]),
    [total, setTotal] = useState(0),
    [citations, setCitations] = useState<Citation[]>([]),
    [gaps, setGaps] = useState<ProductGap[]>([]);
  const [entry, setEntry] = useState<LibraryEntry | null>(null),
    [versions, setVersions] = useState<LibraryEntry[]>([]),
    [editing, setEditing] = useState(false),
    [queue, setQueue] = useState(false),
    [query, setQuery] = useState("");
  const { perform, error, busy, message, setMessage } = useCommercialAction(props);
  const idem = useIdempotency();
  const [editingCitation, setEditingCitation] = useState<Citation | null>(null);
  const [refresh, setRefresh] = useState(0);
  const selection = useRef(0);
  const edit = canEdit(space.role);
  const review = canReview(space.role);
  const members = assignees.map((a) => [a.user_id, a.name] as const);
  useEffect(() => {
    let current = true;
    void perform(() =>
      Promise.all([
        queue
          ? libraryApi.reviewQueue(token, space.space_id, o.id)
          : libraryApi.list(token, kind, space.space_id, o.id, query),
        libraryApi.citations(token, o.id),
        libraryApi.gaps(token, space.space_id),
      ]),
    ).then((res) => {
      if (res && current) {
        setEntries(res.value[0].items);
        setTotal(res.value[0].total);
        const latestCitations = res.value[1].items;
        setCitations(latestCitations);
        setEditingCitation((previous) =>
          previous && latestCitations.some((item) => item.id === previous.id) ? previous : null,
        );
        setGaps(res.value[2].items);
      }
    });
    return () => {
      current = false;
    };
  }, [token, o.id, space.space_id, query, queue, kind, perform, refresh]);
  const [checkingAccess, setCheckingAccess] = useState(false);
  // Read the latest committed selection even if the tab becomes visible
  // immediately after the detail panel painted. Every return supersedes
  // pending reads (including history), even for the same revision.
  const revalidate = useEffectEvent(async (lifetime: AbortSignal) => {
    if (document.visibilityState !== "visible") return;
    const selected = ++selection.current;
    setVersions([]);
    setRefresh((n) => n + 1);
    if (!entry) return;
    setCheckingAccess(true);
    const current = await perform(() =>
      libraryApi.read(token, entry.id, entry.revision, space.space_id, o.id),
    );
    if (lifetime.aborted || selected !== selection.current) return;
    setEntry(current?.value ?? null);
    if (!current) setEditing(false);
    setCheckingAccess(false);
  });
  useEffect(() => {
    const lifetime = new AbortController();
    const onVisibility = () => void revalidate(lifetime.signal);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      lifetime.abort();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);
  function clearSelection() {
    selection.current++;
    setCheckingAccess(false);
    setEntry(null);
    setVersions([]);
  }
  async function selectRow(row: LibraryEntry) {
    clearSelection();
    setEditing(false);
    const selected = selection.current;
    const res = await perform(() => libraryApi.read(token, row.id, row.revision, space.space_id, o.id));
    if (selected !== selection.current) return;
    if (res) setEntry(res.value);
    else setRefresh((n) => n + 1);
  }
  function update(row: LibraryEntry) {
    selection.current++;
    setCheckingAccess(false);
    setEntry(row);
    setVersions([]);
    setEntries((prev) => [row, ...prev.filter((x) => x.id !== row.id)]);
    setEditing(false);
  }
  async function history() {
    if (!entry) return;
    const selected = selection.current;
    const res = await perform(() => libraryApi.versions(token, entry.id, space.space_id, o.id));
    if (selected === selection.current) setVersions(res?.value.items ?? []);
  }
  async function loadMore() {
    const res = await perform(() =>
      queue
        ? libraryApi.reviewQueue(token, space.space_id, o.id, entries.length)
        : libraryApi.list(token, kind, space.space_id, o.id, query, entries.length),
    );
    if (res) {
      setEntries([...entries, ...res.value.items]);
      setTotal(res.value.total);
    }
  }
  const canMaintain =
    entry && edit && (!props.userId || space.role === "owner" || entry.data.owner_id === props.userId);
  const reviewOptions: [string, string][] = [];
  if (entry && review) {
    if (entry.data.approval === "draft" && (!props.userId || entry.data.author_id !== props.userId)) {
      if (!["expired", "source_changed"].includes(entry.review_state))
        reviewOptions.push(["approve", "批准"]);
      reviewOptions.push(["reject", "退回"]);
    }
    if (!props.userId || space.role === "owner" || entry.data.owner_id === props.userId)
      reviewOptions.push(["revoke", "撤销"]);
  }
  return (
    <div className="space-y-4">
      <Notice error={error} message={message} />
      <Panel title="方案资料">
        <div className="flex flex-wrap gap-2">
          {(
            [
              ["knowledge-entries", "答案库"],
              ["capability-claims", "竞品与伙伴"],
            ] as const
          ).map(([k, label]) => (
            <button
              className={secondaryClass}
              aria-pressed={!queue && kind === k}
              key={k}
              onClick={() => {
                setKind(k);
                setQueue(false);
                clearSelection();
                setEditing(false);
              }}
            >
              {label}
            </button>
          ))}
          <button
            className={secondaryClass}
            aria-pressed={queue}
            onClick={() => {
              setQueue(true);
              clearSelection();
              setEditing(false);
            }}
          >
            待复核条目
          </button>
        </div>
        {!queue && (
          <form
            className={styles.search}
            role="search"
            aria-label="方案资料检索"
            onSubmit={(e) => {
              e.preventDefault();
              setQuery(q.trim());
              clearSelection();
            }}
          >
            <input
              className={fieldClass}
              aria-label="检索场景或关键词"
              placeholder="场景或关键词"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            <button type="submit" className={secondaryClass}>
              <CommercialIcon name="search" size={16} />
              检索
            </button>
          </form>
        )}
        {entries.map((x) => (
          <button
            className={"cu-exploration " + styles.result}
            aria-current={entry?.id === x.id ? "true" : undefined}
            key={x.id}
            onClick={() => {
              void selectRow(x);
            }}
          >
            <strong>{x.data.title}</strong>
            <small>
              第 {x.revision} 版 · {reviewStates[x.review_state] ?? x.review_state} · {x.data.scenario}
            </small>
          </button>
        ))}
        {entries.length < total && (
          <button disabled={busy} className={secondaryClass} onClick={() => void loadMore()}>
            更多条目
          </button>
        )}
        {edit && !queue && (
          <button
            className={secondaryClass}
            onClick={() => {
              setEditing(true);
              clearSelection();
            }}
          >
            新增{kind === "knowledge-entries" ? "答案" : "能力声明"}
          </button>
        )}
        {checkingAccess && (
          <p role="status" className={styles.rechecking}>
            <CommercialIcon name="clock" size={16} />
            正在核对条目访问权限…
          </p>
        )}
        {entry && (
          <article className="mt-3 space-y-2" hidden={checkingAccess}>
            <h3 className="font-semibold">{entry.data.title}</h3>
            {!checkingAccess && <p className="whitespace-pre-wrap">{entry.data.body}</p>}
            <p>
              适用版本 · {entry.data.product_version} · 有效至 {formatTime(entry.data.expires_at)} · 维护人{" "}
              {members.find(([id]) => id === entry.data.owner_id)?.[1] ?? "已登记"}
            </p>
            {entry.data.subject_name && (
              <p>
                {entry.data.subject_name} · {claimTypes.find((x) => x[0] === entry.data.claim_type)?.[1]} ·{" "}
                {entry.data.limitations || "限制待核"} · {entry.data.verification_step || "暂无核查安排"}
                {entry.data.partner_responsibility && " · 负责 " + entry.data.partner_responsibility}
              </p>
            )}
            <button className={secondaryClass} onClick={() => void history()} disabled={busy}>
              查看版本记录
            </button>
            {versions.map((v) => (
              <details key={v.revision}>
                <summary>
                  第 {v.revision} 版 · {v.data.title}
                </summary>
                <p>{v.data.body}</p>
              </details>
            ))}
            {canMaintain && (
              <button className={secondaryClass} onClick={() => setEditing(!editing)}>
                修订条目
              </button>
            )}
            {reviewOptions.length > 0 && (
              <details>
                <summary>登记审阅决定</summary>
                <ProjectForm
                  busy={busy}
                  fields={[
                    {
                      key: "decision",
                      label: "审阅决定",
                      required: true,
                      options: reviewOptions,
                    },
                    { key: "reason", label: "审阅依据", required: true },
                  ]}
                  submit="保存审阅"
                  send={async (data) => {
                    const payload = {
                      ...data,
                      space_id: space.space_id,
                      opportunity_id: o.id,
                      expected_revision: entry.revision,
                    };
                    const res = await perform(() =>
                      libraryApi.review(token, entry.id, {
                        ...payload,
                        idempotency_key: idem({ entry: entry.id, ...payload }),
                      }),
                    );
                    if (res) {
                      setRefresh((n) => n + 1);
                      setEditingCitation(null);
                      if (res.value.data) update(res.value);
                      else {
                        setEntries((prev) => prev.filter((x) => x.id !== entry.id));
                        clearSelection();
                        setVersions([]);
                      }
                    }
                    return !!res;
                  }}
                />
              </details>
            )}
          </article>
        )}
        {editing && (
          <div hidden={checkingAccess}>
            <EntryEditor
              {...props}
              key={entry?.id ?? "new"}
              entry={entry ?? undefined}
              kind={entry ? (entry.data.claim_type ? "capability-claims" : "knowledge-entries") : kind}
              onSave={(row) => {
                update(row);
                setRefresh((n) => n + 1);
              }}
            />
          </div>
        )}
      </Panel>
      <Panel title="方案字段引用">
        {citations.map((c) => (
          <article className="my-2" key={c.id}>
            <strong>{c.data.field}</strong> · {c.data.reason}
            {c.data.entry_revision ? " · 来源第 " + c.data.entry_revision + " 版" : ""}
            {c.source && (
              <p>
                {c.source.data.title} · {reviewStates[c.source.review_state] ?? c.source.review_state}
              </p>
            )}
            {"source_kind" in c.data ? <p>请从原业务事件补充产品缺口。</p> : review && (
              <button
                className={secondaryClass}
                onClick={() => {
                  setEditingCitation(c);
                  clearSelection();
                }}
              >
                修订字段结论
              </button>
            )}
          </article>
        ))}
        {editingCitation && (
          <button className={secondaryClass} onClick={() => setEditingCitation(null)}>
            取消修订
          </button>
        )}
        {review && (
          <ProjectForm
            key={editingCitation ? editingCitation.id + "-" + editingCitation.revision : "new"}
            busy={busy}
            fields={[
              {
                key: "field",
                label: "方案中的具体字段",
                required: true,
                initial: editingCitation?.data.field,
              },
              {
                key: "disposition",
                label: "处理结论",
                options: [
                  ...(entry?.usable || editingCitation?.source?.usable
                    ? [["adopted", entry?.usable ? "采用当前选中版本" : "保留已引用版本"] as const]
                    : []),
                  ["missing", "缺少资料"],
                  ["not_applicable", "不适用"],
                ],
                initial:
                  editingCitation?.data.disposition === "adopted" &&
                  !editingCitation.source?.usable &&
                  !entry?.usable
                    ? ""
                    : editingCitation?.data.disposition,
                required: true,
              },
              {
                key: "reason",
                label: "业务问题与理由",
                required: true,
                initial: editingCitation?.data.reason,
              },
              {
                key: "owner_id",
                label: "跟进人",
                required: true,
                options: members,
                initial: editingCitation?.data.owner_id,
              },
            ]}
            submit={editingCitation ? "保存字段修订" : "保存字段结论"}
            send={async (data) => {
              const pin =
                data.disposition === "adopted" && !entry?.usable
                  ? editingCitation?.source
                  : (entry ?? editingCitation?.source);
              const payload = {
                ...data,
                ...(data.disposition !== "missing" && pin
                  ? { entry_id: pin.id, entry_revision: pin.revision }
                  : {}),
              };
              const input = {
                ...payload,
                ...(editingCitation ? { expected_revision: editingCitation.revision } : {}),
                idempotency_key: idem({
                  oid: o.id,
                  row: editingCitation?.id,
                  revision: editingCitation?.revision,
                  ...payload,
                }),
              };
              const res = await perform(() =>
                editingCitation
                  ? libraryApi.reviseCitation(token, o.id, editingCitation.id, input)
                  : libraryApi.cite(token, o.id, input),
              );
              if (res) {
                setEditingCitation(null);
                setCitations((prev) => [res.value, ...prev.filter((x) => x.id !== res.value.id)]);
                const fresh = await perform(() => libraryApi.gaps(token, space.space_id));
                if (fresh) setGaps(fresh.value.items);
                setMessage("已记录字段结论。");
              }
              return !!res;
            }}
          />
        )}
      </Panel>
      <Panel title="产品缺口">
        {gaps.map((g) => (
          <article className="my-3" key={g.question}>
            <h3 className="font-semibold">
              {g.question} · {g.count} 项
            </h3>
            {g.items.map((item) => (
              <details key={item.citation_id}>
                <summary>
                  {item.follow_up || "待安排回访"} ·{" "}
                  {members.find((x) => x[0] === item.owner_id)?.[1] ?? "责任人已记录"}
                </summary>
                {edit && (
                  <ProjectForm
                    busy={busy}
                    fields={[
                      {
                        key: "group",
                        label: "归并到的问题",
                        required: true,
                        initial: g.question,
                      },
                      {
                        key: "follow_up",
                        label: "回访安排",
                        required: true,
                        initial: item.follow_up,
                      },
                      {
                        key: "owner_id",
                        label: "回访负责人",
                        options: members,
                        required: true,
                        initial: item.owner_id,
                      },
                    ]}
                    submit="更新回访"
                    send={async (data) => {
                      const payload = {
                        ...data,
                        expected_revision: item.revision,
                      };
                      const res = await perform(() =>
                        libraryApi.reviewGap(token, item.opportunity_id, item.citation_id, {
                          ...payload,
                          idempotency_key: idem({
                            id: item.citation_id,
                            ...payload,
                          }),
                        }),
                      );
                      if (res) {
                        const fresh = await perform(() => libraryApi.gaps(token, space.space_id));
                        if (fresh) setGaps(fresh.value.items);
                      }
                      return !!res;
                    }}
                  />
                )}
              </details>
            ))}
          </article>
        ))}
      </Panel>
    </div>
  );
}
