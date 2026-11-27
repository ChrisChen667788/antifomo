"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { migrationApi } from "@/lib/api/commercial-migrations";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { ProjectForm, type ProjectField } from "./project-form";
import { canReview, fieldClass, Notice, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

type Domain = "agenda" | "handoff" | "renewal";
const heading = {
  agenda: "议程与会后落实",
  handoff: "交付材料签收",
  renewal: "续约准备清单",
};
const actions: Record<string, string> = {
  submitted: "待交付签收",
  accepted: "交付已签收",
  returned: "待售前补正",
  accept: "交付签收",
  return: "交付退回",
  resubmit: "售前已补正",
  open: "待办",
  working: "办理中",
  done: "已完成",
  service: "服务",
  sales: "销售",
  confirmed: "已落实",
  investigate: "待查",
};
type Card = {
  action_type: string;
  title: string;
  evidence: string[];
  target_persona: string;
};
type Check = { item: string; ready: boolean; basis: string };
type Choice = {
  id?: string;
  title?: string;
  revision: number;
  cards?: Card[];
  scope?: never;
  delivery_id?: string;
  purpose?: string;
  item_id?: string;
  checks?: Check[];
};
type Entry = {
  id: string;
  revision: number;
  basis: {
    cards?: Card[];
    source_id?: string;
    checks?: Check[];
    title?: string;
    criteria?: string;
    revision?: number;
    current_revision?: number;
  };
  data: {
    author?: string;
    state?: string;
    role?: string;
    scope?: Choice;
    case_revision?: number;
    materials?: string[];
    conditions?: string[];
    results?: Record<
      string,
      {
        disposition: string;
        note: string;
        owner_id: string;
        due_on: string;
        assignment_id?: string;
      }
    >;
    due_on?: string;
    tasks?: Record<string, { state: string; owner: string; result?: string }>;
    history?: {
      actor_id: string;
      action: string;
      note: string;
      at: string;
      materials?: string[];
      conditions?: string[];
    }[];
  };
};
type Board = {
  items: Entry[];
  choices: Choice[];
  has_more: boolean;
  more_choices: boolean;
};
type Fields = Record<string, string>;
type Drafts = Record<string, Record<string, Fields>>;

function choiceIdentity(domain: Domain, c: Choice) {
  if (!Number.isInteger(c.revision) || c.revision < 1) return "";
  if (domain === "handoff") {
    return c.delivery_id &&
      c.item_id &&
      (c.purpose === "internal" || c.purpose === "service")
      ? JSON.stringify([
          domain,
          c.delivery_id,
          c.item_id,
          c.purpose,
          c.revision,
        ])
      : "";
  }
  return c.id ? JSON.stringify([domain, c.id, c.revision]) : "";
}

const choiceScope = (id: string, c: Choice) =>
  JSON.stringify(["choice", id, c]);
const entryScope = (e: Entry) =>
  JSON.stringify(["entry", e.id, e.revision, e.basis]);

function prepareBoard(domain: Domain, board: Board) {
  const byId = new Map<string, Choice>();
  const ambiguous = new Set<string>();
  for (const option of board.choices) {
    const id = choiceIdentity(domain, option);
    if (!id) continue;
    if (byId.has(id)) ambiguous.add(id);
    byId.set(id, option);
  }
  for (const id of ambiguous) byId.delete(id);
  return { ...board, byId };
}
const lines = (s: string) =>
  s
    .split(/\r?\n/)
    .map((t) => t.trim())
    .filter(Boolean);
const textField = (key: string, label: string, initial = ""): ProjectField => ({
  key,
  label,
  initial,
  kind: "textarea",
  required: true,
});

function AgendaSource({ id, ...props }: ProjectProps & { id: string }) {
  const { perform, error, busy } = useCommercialAction(props);
  const [source, setSource] = useState<{
    title: string;
    summary: string;
    content: string;
  } | null>(null);
  const read = async () => {
    const result = await perform(() => migrationApi.item(props.token, id));
    const snap = result?.value.snapshot;
    if (!snap) {
      setSource(null);
      return;
    }
    const report = snap.report_payload as Record<string, unknown> | undefined;
    const sections = Array.isArray(report?.sections)
      ? report.sections.flatMap((s) =>
          s && typeof s === "object" && Array.isArray(s.items)
            ? [s.title, ...s.items].filter((x) => typeof x === "string")
            : [],
        )
      : [];
    setSource({
      title: snap.title,
      summary: String(report?.executive_summary || ""),
      content: sections.join("\n") || String(snap.content || ""),
    });
  };
  return (
    <div>
      <button
        className={secondaryClass}
        disabled={busy}
        onClick={() => (source ? setSource(null) : void read())}
      >
        {source ? "收起报告原文" : "查阅议程来源报告"}
      </button>
      <Notice error={error} />
      {source && (
        <div>
          <strong>{source.title}</strong>
          <blockquote>{source.summary}</blockquote>
          <p className="whitespace-pre-wrap">{source.content}</p>
        </div>
      )}
    </div>
  );
}

export function TeamWork({
  domain,
  ...props
}: ProjectProps & { domain: Domain }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="rounded-lg border border-slate-200 p-3"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary className="cursor-pointer font-semibold">
        {heading[domain]}
      </summary>
      {open && (
        <WorkSheet
          key={JSON.stringify([
            domain,
            props.space.space_id,
            props.space.role,
            props.opportunity.id,
            props.userId,
            props.persona,
            props.token,
          ])}
          domain={domain}
          {...props}
        />
      )}
    </details>
  );
}

function WorkSheet({ domain, ...props }: ProjectProps & { domain: Domain }) {
  const [board, setBoard] = useState<ReturnType<typeof prepareBoard> | null>(
      null,
    ),
    [offset, setOffset] = useState(0),
    [source, setSource] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Drafts>({});
  const [notice, setNotice] = useState("");
  const { busy, perform, error } = useCommercialAction(props);
  const [choiceOffset, setChoiceOffset] = useState(0);
  const serial = useRef<symbol | null>(null),
    idem = useIdempotency();
  const base = projectPath(props.opportunity.id) + "/team-work/" + domain;
  const load = useCallback(async () => {
    const id = Symbol();
    serial.current = id;
    const result = await perform(() =>
      commercialRequest<Board>(
        base + "?offset=" + offset + "&choice_offset=" + choiceOffset,
        props.token,
      ),
    );
    if (id !== serial.current) return;
    const next = result ? prepareBoard(domain, result.value) : null;
    const permitted = new Set(next?.items.map(entryScope));
    next?.byId.forEach((value, key) => permitted.add(choiceScope(key, value)));
    setDrafts((prev) =>
      Object.fromEntries(
        Object.entries(prev).filter(([key]) => permitted.has(key)),
      ),
    );
    setSource((previous) => {
      if (previous === null) return next?.byId.keys().next().value ?? null;
      return next?.byId.has(previous) ? previous : "";
    });
    setBoard(next);
  }, [base, domain, offset, choiceOffset, perform, props.token]);
  useEffect(() => {
    let live = true;
    void Promise.resolve().then(() => {
      if (live) void load();
    });
    const recheck = () => {
      serial.current = null;
      setBoard(null);
      if (!document.hidden) void load();
    };
    window.addEventListener("focus", recheck);
    document.addEventListener("visibilitychange", recheck);
    return () => {
      live = false;
      serial.current = null;
      window.removeEventListener("focus", recheck);
      document.removeEventListener("visibilitychange", recheck);
    };
  }, [load]);
  const save = async (values: Record<string, unknown>, entry?: Entry) => {
    const body = { ...values, expected_revision: entry?.revision || 0 };
    const url = base + (entry ? "/" + entry.id : "");
    const result = await perform(() =>
      commercialRequest<Entry>(
        url,
        props.token,
        sendJSON({ ...body, idempotency_key: idem({ url, ...body }) }),
      ),
    );
    if (!result) return false;
    setNotice("已登记 · 第 " + result.value.revision + " 版");
    if (offset !== 0) {
      setBoard(null);
      setOffset(0);
    } else await load();
    return true;
  };
  const role = props.persona || "",
    edit = canReview(props.space.role),
    members = props.assignees.map((m) => [m.user_id, m.name] as const);
  const member = (v: string) =>
    members.find(([id]) => id === v)?.[1] || "空间成员";
  const due: ProjectField = {
    key: "due_on",
    label: "跟进日期",
    kind: "date",
    required: true,
  };
  const choice = source ? board?.byId.get(source) : undefined;
  const selectedScope = choice && source ? choiceScope(source, choice) : "";
  const draft = (scope: string, form: string) => ({
    values: drafts[scope]?.[form] ?? {},
    change: (values: Fields) =>
      setDrafts((previous) => {
        if (Object.keys(values).length) {
          return {
            ...previous,
            [scope]: { ...previous[scope], [form]: values },
          };
        }
        if (!previous[scope]?.[form]) return previous;
        const next = { ...previous, [scope]: { ...previous[scope] } };
        delete next[scope][form];
        if (!Object.keys(next[scope]).length) delete next[scope];
        return next;
      }),
  });
  const topics = draft(selectedScope, "topics");
  const cards = (choice?.cards ?? [])
    .map((c) => c.action_type)
    .filter((id) => topics.values[id] === "selected");
  const basis = (items: Check[]) => (
    <ul>
      {items.map((c) => (
        <li key={c.item}>
          {c.item} · {c.ready ? "已取得" : "待补核"} · {c.basis}
        </li>
      ))}
    </ul>
  );
  const materials = (defaults?: string[]): ProjectField =>
    textField("materials", "交接材料（每行一项）", defaults?.join("\n"));
  const conditions = (defaults?: string[]): ProjectField => ({
    ...textField("conditions", "未决条件（每行一项）", defaults?.join("\n")),
    required: false,
  });
  const pages = (next: number) => {
    setBoard(null);
    setOffset(next);
  };
  return (
    <section aria-label={heading[domain]} className="mt-3 space-y-3">
      <Notice error={error} message={notice} />
      <button
        className={secondaryClass}
        disabled={busy}
        onClick={() => void load()}
      >
        刷新办理记录
      </button>
      {board && !board.byId.size && (
        <p>
          {domain === "agenda"
            ? "请先在本商机保存行动卡。"
            : domain === "handoff"
              ? "请先冻结可交接的范围。"
              : "请先在本商机登记服务工单。"}
        </p>
      )}
      {!!board?.byId.size && (
        <div>
          <label>
            办理依据{" "}
            <select
              className={fieldClass}
              value={source ?? ""}
              onChange={(e) =>
                setSource(board.byId.has(e.target.value) ? e.target.value : "")
              }
            >
              {!choice && <option value="">请重新选择办理依据</option>}
              {Array.from(board.byId, ([id, c]) => (
                <option key={id} value={id}>
                  {(c.title || "商机行动卡") +
                    " · 第 " +
                    c.revision +
                    " 版" +
                    (c.purpose === "service"
                      ? " · 服务范围"
                      : c.purpose === "internal"
                        ? " · 内部范围"
                        : "")}
                </option>
              ))}
            </select>
          </label>
          {choice && domain === "agenda" && (
            <fieldset>
              <legend>选择本次拜访的议题</legend>
              {choice.cards?.map((c) => (
                <label key={c.action_type} className="block py-1">
                  <input
                    type="checkbox"
                    checked={cards.includes(c.action_type)}
                    onChange={(e) =>
                      topics.change({
                        ...topics.values,
                        [c.action_type]: e.target.checked ? "selected" : "",
                      })
                    }
                  />{" "}
                  {c.title} · {c.target_persona || "项目团队"}
                </label>
              ))}
              {edit && ["sales", "sa"].includes(role) && (
                <button
                  className={secondaryClass}
                  disabled={!cards.length || busy}
                  onClick={async () => {
                    if (await save({ role, plan_id: choice.id, cards }))
                      topics.change({});
                  }}
                >
                  保存本岗拜访议程
                </button>
              )}
            </fieldset>
          )}
          {choice && domain === "handoff" && edit && role === "sa" && (
            <ProjectForm
              key={selectedScope}
              draft={draft(selectedScope, "manifest")}
              busy={busy}
              fields={[materials(), conditions()]}
              submit="冻结交接材料清单"
              send={(f) =>
                save({
                  scope: {
                    delivery_id: choice.delivery_id,
                    revision: choice.revision,
                    item_id: choice.item_id,
                    purpose: choice.purpose,
                  },
                  materials: lines(f.materials),
                  conditions: lines(f.conditions),
                })
              }
            />
          )}
          {choice && domain === "renewal" && (
            <>
              {basis(choice.checks || [])}
              {edit && ["sales", "service"].includes(role) && (
                <ProjectForm
                  key={selectedScope}
                  draft={draft(selectedScope, "checklist")}
                  busy={busy}
                  fields={[
                    {
                      key: "sales_owner_id",
                      label: "销售经办",
                      options: props.assignees
                        .filter((m) => m.persona === "sales")
                        .map((m) => [m.user_id, m.name]),
                      required: true,
                    },
                    {
                      key: "service_owner_id",
                      label: "服务经办",
                      options: props.assignees
                        .filter((m) => m.persona === "service")
                        .map((m) => [m.user_id, m.name]),
                      required: true,
                    },
                    due,
                  ]}
                  submit="登记续约准备清单"
                  send={(f) =>
                    save({
                      ...f,
                      case_id: choice.id,
                      case_revision: choice.revision,
                    })
                  }
                />
              )}
            </>
          )}
        </div>
      )}
      {board && (choiceOffset > 0 || board.more_choices) && (
        <nav aria-label="办理依据分页">
          {[
            [-25, "上一页依据"],
            [25, "下一页依据"],
          ].map(([step, label]) => (
            <button
              key={label}
              disabled={
                Number(step) < 0 ? choiceOffset === 0 : !board.more_choices
              }
              onClick={() => {
                setBoard(null);
                setSource(null);
                setChoiceOffset(choiceOffset + Number(step));
              }}
            >
              {label}
            </button>
          ))}
        </nav>
      )}
      {board && !board.items.length && <p>尚无办理记录。</p>}
      {board?.items.map((entry) => {
        const d = entry.data,
          b = entry.basis;
        return (
          <article
            className="border-t border-slate-200 py-3"
            key={entryScope(entry)}
          >
            <h4 className="font-semibold">
              {b.title || (d.role === "sa" ? "售前拜访议程" : "销售拜访议程")} ·
              第 {entry.revision} 版
            </h4>
            {domain === "agenda" && b.source_id && (
              <AgendaSource id={b.source_id} {...props} />
            )}
            {domain === "agenda" &&
              b.cards?.map((c) => {
                const result = d.results?.[c.action_type];
                return (
                  <div key={c.action_type}>
                    <h5>{c.title}</h5>
                    <details>
                      <summary>查看报告依据 · 第 {b.revision} 版行动卡</summary>
                      {c.evidence.length ? (
                        c.evidence.map((v, i) => (
                          <blockquote key={i}>{v}</blockquote>
                        ))
                      ) : (
                        <p>报告未列本议题的直接引文</p>
                      )}
                    </details>
                    {result ? (
                      <p>
                        {actions[result.disposition]} · {result.note} ·{" "}
                        {member(result.owner_id)} · {result.due_on}
                        {result.assignment_id && " · 已加入项目待办"}
                      </p>
                    ) : (
                      edit &&
                      d.author === props.userId &&
                      role === d.role && (
                        <ProjectForm
                          draft={draft(entryScope(entry), c.action_type)}
                          busy={busy}
                          fields={[
                            {
                              key: "disposition",
                              label: "议题结果",
                              options: [
                                ["confirmed", "已落实"],
                                ["investigate", "待查"],
                              ],
                              required: true,
                            },
                            textField("note", "客户答复或待查事项"),
                            {
                              key: "owner_id",
                              label: "议题经办",
                              options: members,
                              required: true,
                            },
                            due,
                          ]}
                          submit="登记本题结果"
                          send={(f) =>
                            save({ ...f, topic: c.action_type }, entry)
                          }
                        />
                      )
                    )}
                  </div>
                );
              })}
            {domain === "handoff" && (
              <>
                <p>
                  {actions[d.state || ""]} · 冻结范围第 {d.scope?.revision} 版 ·{" "}
                  {b.criteria}
                </p>
                <p>材料 · {d.materials?.join("、")}</p>
                <p>未决条件 · {d.conditions?.join("、") || "本次未登记"}</p>
                {edit && role === "delivery" && d.state === "submitted" && (
                  <ProjectForm
                    draft={draft(entryScope(entry), "delivery-decision")}
                    busy={busy}
                    fields={[
                      {
                        key: "decision",
                        label: "交付处置",
                        options: [
                          ["accept", "签收"],
                          ["return", "退回补正"],
                        ],
                        required: true,
                      },
                      textField("note", "交付处理意见"),
                    ]}
                    submit="登记交付处置"
                    send={(f) => save(f, entry)}
                  />
                )}
                {edit &&
                  role === "sa" &&
                  props.userId === d.author &&
                  d.state === "returned" && (
                    <ProjectForm
                      draft={draft(entryScope(entry), "correction")}
                      busy={busy}
                      fields={[
                        materials(d.materials),
                        conditions(d.conditions),
                        textField("note", "补正说明"),
                      ]}
                      submit="补正并再次提交"
                      send={(f) =>
                        save(
                          {
                            decision: "resubmit",
                            materials: lines(f.materials),
                            conditions: lines(f.conditions),
                            note: f.note,
                          },
                          entry,
                        )
                      }
                    />
                  )}
              </>
            )}
            {domain === "renewal" && (
              <>
                <p>
                  依据工单第 {d.case_revision} 版 · 当前第 {b.current_revision}{" "}
                  版 · {d.due_on} 前跟进
                </p>
                {basis(b.checks || [])}
                {Object.entries(d.tasks || {}).map(([r, t]) => (
                  <p key={r}>
                    {actions[r]} · {member(t.owner)} · {actions[t.state]}{" "}
                    {t.result}
                  </p>
                ))}
                {edit &&
                  d.tasks?.[role]?.owner === props.userId &&
                  d.tasks?.[role]?.state !== "done" && (
                    <ProjectForm
                      draft={draft(entryScope(entry), "result")}
                      busy={busy}
                      fields={[
                        {
                          key: "state",
                          label: "本岗进展",
                          options:
                            d.tasks?.[role]?.state === "working"
                              ? [["done", "已完成"]]
                              : [
                                  ["working", "办理中"],
                                  ["done", "已完成"],
                                ],
                          required: true,
                        },
                        textField("result", "办理结果"),
                      ]}
                      submit="保存本岗回执"
                      send={(f) => save({ ...f, role }, entry)}
                    />
                  )}
              </>
            )}
            {!!d.history?.length && (
              <details>
                <summary>历次办理记录 · {d.history.length}</summary>
                <ol>
                  {d.history.map((h, i) => (
                    <li key={i}>
                      {h.at.slice(0, 10)} · {member(h.actor_id)} ·{" "}
                      {actions[h.action] || h.action} {h.note}
                      {h.materials && " · " + h.materials.join("、")}
                      {!!h.conditions?.length &&
                        " · " + h.conditions.join("、")}
                    </li>
                  ))}
                </ol>
              </details>
            )}
          </article>
        );
      })}
      {board && (offset > 0 || board.has_more) && (
        <nav aria-label="办理记录分页">
          <button disabled={offset === 0} onClick={() => pages(offset - 25)}>
            上一页
          </button>{" "}
          ·{" "}
          <button disabled={!board.has_more} onClick={() => pages(offset + 25)}>
            下一页
          </button>
        </nav>
      )}
    </section>
  );
}
