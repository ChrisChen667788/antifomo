"use client";
import { useState, useEffect, useRef, type FormEvent } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { sendJSON } from "@/lib/api/commercial-project";
import { useIdempotency } from "./use-commercial-action";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { failureText, type TeamPanelProps } from "./r21-shared";
import {
  buildCommand,
  operations,
  terms,
  roles,
  type OrgView,
} from "./v5-org-data";
import { CommercialIcon } from "./icons";
import layout from "./v5-org.module.css";
import css from "./v3-deals.module.css";

type Options = (readonly [string, string])[];
const groups = [
  [
    "directory",
    "组织与交接",
    "Directory & handoffs",
    [
      "directory",
      "move",
      "confirm",
      "verify",
      "project",
      "duty",
      "handover",
      "receive",
    ],
  ],
  [
    "access",
    "权限复核",
    "Access review",
    ["emergency", "approve", "use", "revoke", "audit", "attest"],
  ],
  ["time", "班次与借调", "Availability", ["shift", "leave", "loan", "book"]],
  [
    "partner",
    "伙伴与补件",
    "Partnerships",
    [
      "agreement",
      "invite",
      "claim",
      "award",
      "consortium",
      "request",
      "supply",
      "review",
      "withdraw",
      "correct",
      "rate",
      "dispatch",
      "report",
      "accept",
      "package",
      "sign",
      "deliver",
      "retire",
    ],
  ],
  [
    "exchange",
    "隔离交换",
    "Local exchange",
    [
      "instance",
      "map",
      "draft",
      "authorise",
      "dispatch_event",
      "retry",
      "receive_event",
      "resolve",
      "control",
      "switch",
    ],
  ],
  [
    "migration",
    "迁移与回退",
    "Migration",
    ["backup", "backfill", "rollback", "resume"],
  ],
] as const;
export function OrganizationLedger(p: TeamPanelProps) {
  const { token, lang, space, opportunity } = p;
  const [data, setData] = useState<OrgView>();
  const [kind, setKind] = useState("");
  const [busy, pending] = useState(false);
  const [message, fail] = useState("");
  const [section, show] = useState("directory");
  const [query, search] = useState("");
  const field = useRef<HTMLInputElement>(null);
  const editor = useRef<HTMLHeadingElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const [count, size] = useState(1);
  const [dirty, mark] = useState(false);
  const [source, assign] = useState<{
    revision_id: string;
    spans: { id: string; text: string }[];
  }>();
  const [orgKey, create] = useState("");
  const tick = useRef(0);
  const release = useWorkspaceUnsaved(dirty);
  const key = useIdempotency();
  const en = lang === "en";
  const t = (zh: string, enText: string) => (en ? enText : zh);
  const i = en ? 1 : 0;
  const term = (k: string) => terms[k]?.[i] ?? operations[k]?.[i] ?? k;
  const member = (k: string) => data?.members?.[k]?.display ?? k.slice(0, 8);
  const base = "/api/commercial/spaces/" + space.space_id + "/organizations";
  const selectKind = (k: string) => {
    if (dirty && !window.confirm(t("放弃未保存的内容？", "Discard edits?")))
      return false;
    mark(false);
    release();
    setKind(k);
    fail("");
    size(k === "consortium" ? 4 : 1);
    if (k === "init") create(crypto.randomUUID());
    return true;
  };
  useEffect(() => {
    const invalidate = () => {
      tick.current++;
    };
    const reset = () => {
      tick.current++;
      search("");
      setData(undefined);
      setKind("");
      assign(undefined);
      pending(false);
      mark(false);
      release();
    };
    const visibility = () => {
      if (document.hidden) reset();
    };
    document.addEventListener("visibilitychange", visibility);
    return () => {
      invalidate();
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [release]);
  const request = async (org?: string, payload?: Record<string, unknown>) => {
    const seq = ++tick.current;
    pending(true);
    fail("");
    try {
      const result = await commercialRequest<OrgView>(
        base + (!payload && org ? "?organization=" + org : ""),
        token,
        payload ? sendJSON(payload) : undefined,
      );
      if (seq !== tick.current || document.hidden) return;
      setData(result);
      if (!payload) search("");
      mark(false);
      release();
      setKind("");
      assign(undefined);
      if (result.role === "partner") show("partner");
      else if (result.paused) show("migration");
      else if (!payload) show("directory");
      if (result.role === "manager" && result.projects?.[opportunity.id]) {
        const sig = await commercialRequest<{
          revision_id: string;
          spans: { id: string; text: string }[];
        }>("/api/intelligence/signals/" + opportunity.signal_id, token);
        if (
          seq === tick.current &&
          sig.revision_id === result.projects[opportunity.id].source
        )
          assign(sig);
      }
    } catch (e) {
      if (seq !== tick.current) return;
      const status = e instanceof CommercialApiError ? e.status : 500;
      if (status === 401) p.onExpired();
      if ([401, 403, 404, 409, 410].includes(status)) {
        search("");
        setData(undefined);
        assign(undefined);
        mark(false);
        release();
        setKind("");
      }
      fail(failureText(lang, status));
    } finally {
      if (seq === tick.current) pending(false);
    }
  };
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!data || busy) return;
    const cmd = {
      organization: kind === "init" ? orgKey : data.organization,
      expected_revision: data.revision,
      authority_revision: kind === "init" ? 0 : data.authority_revision,
      change: buildCommand(
        kind,
        new FormData(e.currentTarget),
        source?.revision_id ?? "",
        data,
      ),
    };
    void request(undefined, { ...cmd, idempotency_key: key(cmd) });
  };
  const admin = data?.role === "manager";
  const reviewer = admin || data?.role === "reviewer";
  const can = (k: string) => {
    if (data?.paused) return k === "resume" && data.owner;
    if (
      ["verify", "review", "attest", "approve", "sign", "authorise"].includes(k)
    )
      return reviewer;
    if (["receive", "use", "accept"].includes(k))
      return data?.role !== "partner";
    if (["claim", "supply", "report"].includes(k))
      return data?.role === "partner";
    if (["directory", "backup", "backfill", "rollback"].includes(k))
      return admin && data?.owner;
    return admin && k !== "resume";
  };
  // Fields and actions can share identifiers ("project", "duty", "request").
  // Action labels must retain the verb, including in cross-section search.
  const operation = (k: string) => operations[k][i];
  const needle = query.trim().toLowerCase();
  const available = groups
    .map(([id, zh, english, keys]) => ({
      id,
      label: t(zh, english),
      keys: keys.filter(can),
    }))
    .filter((group) => group.keys.length);
  const activeSection =
    available.find((group) => group.id === section)?.id ?? available[0]?.id;
  const actions = available.flatMap((group) =>
    group.keys
      .filter((k) =>
        needle
          ? [group.label, ...operations[k].slice(0, 2)].some((label) =>
              label.toLowerCase().includes(needle),
            )
          : group.id === activeSection,
      )
      .map((k) => ({ k, group })),
  );
  // "partner" names both a form field (identifier) and a role (person).
  const roleName = (role: string) =>
    role === "partner" ? t("外部伙伴", "External partner") : term(role);
  const opts = (keys: readonly string[]): Options =>
    keys.map((k) => [k, term(k)]);
  const people: Options = Object.entries(data?.members ?? {})
    .filter(([, m]) => m.active)
    .map(([id, m]) => [id, [m.display, m.unit, id.slice(0, 6)].join(" · ")]);
  const agreements: Options = Object.entries(data?.agreements ?? {}).map(
    ([id, g]) => [id, g.name + " · " + g.partner + " v" + g.version],
  );
  const other: Options =
    data?.organizations
      .filter((o) => o.id !== data.organization)
      .map((o) => [o.id, o.name + " · " + o.id.slice(0, 6)]) ?? [];
  const invitations = Object.entries(data?.invitations ?? {}).filter(
    ([, v]) => !v.project || v.project === opportunity.id,
  );
  const batch: Options = Object.entries(data?.deliveries ?? {}).map(
    ([id, b]) => [id, b.batch],
  );
  const instances: Options = Object.entries(data?.instances ?? {}).map(
    ([id, s]) => [id, s.name],
  );
  const columns = ["stage", "amount", "currency", "deadline", "status"];
  const fields: Record<string, Options> = {
    recipient: people,
    prior: batch,
    replacement_for: batch,
    ...(kind === "dispatch" ? {} : { batch }),
    package: Object.entries(data?.packets ?? {}).map(([id, r]) => [
      id,
      id.slice(0, 6) + " · " + term(r.status),
    ]),
    currency: opts(["CNY", "USD", "GBP", "SGD"]),
    columns: opts(
      kind === "package"
        ? ["lot", "currency", "low", "high", "until"]
        : columns,
    ),
    instance: instances,
    target: instances,
    shadow_of: instances,
    object_type: opts(["deal", "ticket"]),
    mapping: Object.entries(data?.mappings ?? {}).map(([id, m]) => [
      id,
      m.external + " · " + id.slice(0, 6),
    ]),
    event: Object.entries(data?.outbox ?? {}).map(([id, r]) => [
      id,
      r.reason + " · " + term(r.status),
    ]),
    choice: opts(["local", "remote", "hold"]),
    account: Object.entries(data?.directory ?? {}).map(([id, n]) => [
      id,
      n + " · " + id.slice(0, 6),
    ]),
    role: ["staff", "reviewer", "manager", "partner"].map(
      (role): [string, string] => [role, roleName(role)],
    ),
    member: people,
    owner: people,
    candidate: people,
    grantee: people,
    members: people,
    borrower: other,
    project: [[opportunity.id, opportunity.title]],
    field: opts(
      kind === "resolve" ? columns : ["delivery_note", "handover_note"],
    ),
    duty:
      kind === "duty"
        ? opts(["opportunity", "on_call", "delivery", "approval"])
        : Object.entries(data?.duties ?? {}).map(([id, d]) => [
            id,
            term(d.duty) + " · " + member(d.owner),
          ]),
    proposal: Object.entries(data?.proposals ?? {}).map(([id, v]) => [
      id,
      term(v.kind) + " · " + id.slice(0, 6),
    ]),
    request: ["review", "supply"].includes(kind)
      ? Object.entries(data?.requests ?? {}).map(([id, r]) => [
          id,
          r.template + " · " + r.clause,
        ])
      : Object.entries(data?.emergency ?? {}).map(([id, r]) => [
          id,
          term(r.field) + " · " + member(r.grantee),
        ]),
    shift: Object.entries(data?.shifts ?? {}).map(([id, r]) => [
      id,
      member(r.member) + " · " + r.zone + " · " + r.segments[0].day,
    ]),
    loan: (data?.inbound ?? [])
      .filter((l) => l.available)
      .map((l) => [l.lender + "/" + l.loan, l.starts + " → " + l.ends]),
    audit: Object.entries(data?.audits ?? {}).map(([id, a]) => [id, a.until]),
    agreement: agreements,
    parent: agreements,
    invite: invitations.map(([id, v]) => [
      id,
      [v.lot, v.partner, id.slice(0, 6)].filter(Boolean).join(" · "),
    ]),
    actions: opts(["read", "claim", "supply", "price", "report"]),
    span: source?.spans.map((s) => [s.id, s.text]) ?? [],
  };
  const control = (k: string, prefix = "", choices = fields[k]) => {
    const name = prefix + k;
    const optional =
      ["parent", "case_id", "prior", "replacement_for", "shadow_of"].includes(
        k,
      ) ||
      (["draft", "receive_event"].includes(kind) && columns.includes(k));

    if (
      [
        "enabled",
        "complete",
        "approved",
        "cancelled",
        "paused",
        "simulate_timeout",
      ].includes(k)
    )
      return (
        <label key={name} className={css.boolean}>
          <input name={name} type="checkbox" defaultChecked={k === "enabled"} />
          {term(k)}
        </label>
      );
    if (["actions", "members", "columns"].includes(k))
      return (
        <fieldset key={name} className={css.pick}>
          <legend>{term(k)}</legend>
          {choices.map(([v, n]) => (
            <label key={v}>
              <input
                name={k}
                type="checkbox"
                value={v}
                defaultChecked={v === "read"}
              />
              {n}
            </label>
          ))}
        </fieldset>
      );
    if (choices)
      return (
        <label key={name}>
          {term(k)}
          <select
            name={name}
            required={!optional}
            defaultValue={
              prefix && k === "duty"
                ? roles[Number(prefix)]
                : k === "project"
                  ? opportunity.id
                  : ""
            }
          >
            <option value="">
              {optional
                ? "—"
                : choices.length
                  ? t("请选择", "Select")
                  : t("暂无可选记录", "No records available")}
            </option>
            {choices.map(([v, n]) => (
              <option key={v} value={v}>
                {n}
              </option>
            ))}
          </select>
        </label>
      );
    const type = [
      "starts",
      "ends",
      "until",
      "through",
      "certificate_until",
      "deadline",
    ].includes(k)
      ? "datetime-local"
      : k === "day"
        ? "date"
        : [
              "watermark",
              "low",
              "high",
              "floor",
              "sequence",
              "interval",
              "maximum",
            ].includes(k) || k.endsWith("_offset")
          ? "number"
          : "text";
    return (
      <label key={name}>
        {term(k)}
        <input
          name={name}
          type={type}
          maxLength={k === "text" ? 3000 : 96}
          required={!optional && !k.endsWith("_offset")}
        />
      </label>
    );
  };
  return (
    <article className={css.board} aria-busy={busy}>
      <div className={css.line}>
        <h2>{t("组织与伙伴", "Organisations & partners")}</h2>
        <button
          disabled={busy || dirty}
          onClick={() => void request(data?.organization)}
        >
          {data
            ? t("重新读取组织", "Reload organisations")
            : t("查看组织工作区", "Open organisations")}
        </button>
      </div>
      <small>
        {t(
          "独立影子记录。不会修改正式岗位、签发或向外发送。",
          "Shadow records only. No production role changes, signing or external delivery.",
        )}
      </small>
      {message && <p role="alert">{message}</p>}
      {data && (
        <>
          <div className={css.row}>
            <label>
              {t("切换组织", "Switch organisation")}
              <select
                disabled={busy || dirty}
                value={data.organization ?? ""}
                onChange={(e) => void request(e.target.value)}
              >
                <option value="">{t("选择组织", "Select organisation")}</option>
                {data.organizations.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name} · {o.id.slice(0, 6)}
                  </option>
                ))}
              </select>
            </label>
            {data.owner && (
              <button
                disabled={busy}
                onClick={(event) => {
                  if (kind !== "init" && !selectKind("init")) return;
                  opener.current = event.currentTarget;
                  requestAnimationFrame(() => editor.current?.focus());
                }}
              >
                {term("init")}
              </button>
            )}
            {data.role && (
              <small>
                {roleName(data.role)} · {t("授权版本", "Authority v")}
                {data.authority_revision}
              </small>
            )}
          </div>
          {data.stale && (
            <p className={css.warn}>
              {t(
                "权限复核已过期，敏感操作已暂停。",
                "Access review overdue. Sensitive writes suspended.",
              )}
            </p>
          )}
          {data.organization && (
            <>
              <nav
                className={css.nav}
                aria-label={t("组织业务分类", "Organisation sections")}
              >
                {available.map(({ id, label }) => (
                  <button
                    type="button"
                    disabled={busy}
                    key={id}
                    aria-pressed={!needle && activeSection === id}
                    onClick={() => {
                      if (
                        (activeSection === id && kind !== "init") ||
                        selectKind("")
                      ) {
                        search("");
                        show(id);
                      }
                    }}
                  >
                    {label}
                  </button>
                ))}
              </nav>
              {available.length > 1 && (
                <div className={layout.finder}>
                  <label>
                    <CommercialIcon name="search" size={16} />
                    <input
                      ref={field}
                      type="search"
                      aria-label={t(
                        "搜索有权使用的组织操作",
                        "Search permitted actions",
                      )}
                      placeholder={t(
                        "跨分类查找操作",
                        "Find an action in any section",
                      )}
                      disabled={busy}
                      value={query}
                      onChange={(e) => search(e.target.value)}
                      onKeyDown={(e) => {
                        if (
                          e.key === "Escape" &&
                          !e.nativeEvent.isComposing &&
                          query
                        ) {
                          e.preventDefault();
                          e.stopPropagation();
                          search("");
                        }
                      }}
                    />
                  </label>
                  {needle && (
                    <>
                      <span role="status">
                        {actions.length} {t("项操作", "actions")}
                      </span>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          search("");
                          field.current?.focus();
                        }}
                      >
                        {t("清除搜索", "Clear search")}
                      </button>
                    </>
                  )}
                </div>
              )}
              <div
                className={layout.actions}
                role="group"
                aria-label={t("可用操作", "Available actions")}
              >
                {actions.map(({ k, group }) => (
                  <button
                    type="button"
                    key={k}
                    disabled={busy}
                    aria-pressed={kind === k}
                    onClick={(e) => {
                      if (kind !== k && !selectKind(k)) return;
                      opener.current = e.currentTarget;
                      show(group.id);
                      search("");
                      requestAnimationFrame(() => editor.current?.focus());
                    }}
                  >
                    {needle && <small aria-hidden="true">{group.label}</small>}
                    {operation(k)}
                  </button>
                ))}
                {needle && !actions.length && (
                  <p>
                    {t(
                      "未找到可用操作，请缩短关键词。",
                      "No available action matches. Try a shorter keyword.",
                    )}
                  </p>
                )}
              </div>
            </>
          )}
          {kind && (
            <form
              key={kind}
              aria-label={operation(kind)}
              className={css.form}
              onChange={() => mark(true)}
              onSubmit={submit}
            >
              <fieldset disabled={busy}>
                <h3 ref={editor} tabIndex={-1} className={layout.heading}>
                  {operation(kind)}
                </h3>
                <div className={css.grid}>
                  {operations[kind][2]
                    .split(" ")
                    .filter(Boolean)
                    .map((k) => control(k))}
                </div>
                {["directory", "consortium"].includes(kind) && (
                  <>
                    {Array.from({ length: count }, (_, i) => (
                      <div className={css.grid} key={i}>
                        <input type="hidden" name="entry" value={i} />
                        {kind === "directory" ? (
                          [
                            "account",
                            "external",
                            "display",
                            "unit",
                            "role",
                            "enabled",
                          ].map((k) => control(k, String(i)))
                        ) : (
                          <>
                            {control("duty", String(i), opts(roles))}
                            {["agreement", "parent", "certificate_until"].map(
                              (k) => control(k, String(i)),
                            )}
                          </>
                        )}
                      </div>
                    ))}
                    <div className={css.row}>
                      <button type="button" onClick={() => size(count + 1)}>
                        {t("增加一行", "Add row")}
                      </button>
                      <button
                        type="button"
                        disabled={count <= (kind === "directory" ? 1 : 4)}
                        onClick={() => size(count - 1)}
                      >
                        {t("移除末行", "Remove last")}
                      </button>
                    </div>
                  </>
                )}
                <div className={css.row}>
                  <button type="submit">
                    {t("提交组织记录", "Save organisation record")}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (selectKind("")) {
                        const trigger = opener.current;
                        if (trigger?.isConnected) trigger.focus();
                        else field.current?.focus();
                      }
                    }}
                  >
                    {t("取消编辑", "Cancel edit")}
                  </button>
                </div>
              </fieldset>
            </form>
          )}
          {activeSection === "directory" && (
            <>
              {Object.entries(data.proposals ?? {}).map(([id, v]) => (
                <div key={id}>
                  <strong>
                    {operations[v.kind]?.[i] ?? term(v.kind)} · {id.slice(0, 6)}
                  </strong>
                  {v.changes.map((m) => (
                    <p key={m.display + m.unit}>
                      {m.display} · {m.unit} · {roleName(m.role)} ·{" "}
                      {m.enabled ? t("启用", "Enabled") : t("停用", "Disabled")}
                    </p>
                  ))}
                  <small>
                    {t("影响的责任项", "Affected duties")} {v.affected.length}
                  </small>
                </div>
              ))}
              {Object.entries(data.members ?? {}).map(([id, m]) => (
                <p key={id}>
                  {m.display} · {m.unit} · {roleName(m.role)} ·{" "}
                  {!m.active
                    ? t("已停用", "Disabled")
                    : m.verified
                      ? t("身份已复核", "Verified")
                      : t("待核验", "Not verified")}
                </p>
              ))}
              {Object.entries(data.duties ?? {}).map(([id, d]) => (
                <p key={id}>
                  {term(d.duty)} · {member(d.owner)}{" "}
                  {d.pending && " → " + member(d.pending.candidate)}{" "}
                  {d.needs_owner && t("需重新分派", "Reassign")}
                </p>
              ))}
            </>
          )}
          {activeSection === "access" && (
            <>
              {Object.entries(data.emergency ?? {}).map(([id, r]) => (
                <p key={id}>
                  {member(r.grantee)} · {term(r.field)} ·{" "}
                  {r.revoked
                    ? t("已撤回", "Revoked")
                    : r.consumed
                      ? t("已使用", "Used")
                      : Object.keys(r.approvals).length + " / 2"}{" "}
                  · {r.until}
                </p>
              ))}
              {data.events && (
                <details>
                  <summary>{t("授权历史", "Authority history")}</summary>
                  {data.events.map((e) => (
                    <p key={e.id}>
                      {e.at} · {term(e.kind)} · {roleName(e.role)} · v
                      {e.authority_revision}
                    </p>
                  ))}
                </details>
              )}
            </>
          )}
          {activeSection === "time" &&
            Object.entries(data.shifts ?? {}).map(([id, s]) => (
              <p key={id}>
                {member(s.member)} · {s.zone} ·{" "}
                {s.segments
                  .map(
                    (seg) =>
                      seg.day +
                      " (" +
                      seg.offset +
                      ") " +
                      (seg.leave ? t("调休", "Leave") : ""),
                  )
                  .join(" / ")}
              </p>
            ))}
          {activeSection === "partner" && (
            <>
              {invitations.map(([id, r]) => (
                <p key={id}>
                  {r.lot} · {r.partner}{" "}
                  {r.conflict
                    ? t("待仲裁", "Overlapping claims")
                    : r.selected
                      ? t("已分派", "Assigned")
                      : r.active === false
                        ? t("已失效", "Inactive")
                        : r.until}
                </p>
              ))}
              {Object.entries(data.requests ?? {}).map(([id, r]) => (
                <div key={id}>
                  <strong>
                    {r.template} · {term(r.status)}
                  </strong>
                  <p>{r.clause}</p>
                  {r.text && <blockquote>{r.text}</blockquote>}
                </div>
              ))}
            </>
          )}
          {activeSection === "partner" && (
            <>
              {Object.entries(data.rates ?? {}).map(([id, r]) => (
                <p key={id}>
                  {data.invitations?.[id]?.lot} · {r.currency} {r.low} –{" "}
                  {r.high} · {r.until}
                </p>
              ))}
              {Object.entries(data.deliveries ?? {}).map(([id, r]) => (
                <p key={id}>
                  {r.batch} ·{" "}
                  {r.needs_handoff
                    ? t("待交接", "Reassign")
                    : r.accepted
                      ? t("已签收", "Accepted")
                      : r.reported
                        ? t("待签收", "Awaiting acceptance")
                        : term("pending")}
                </p>
              ))}
              {Object.entries(data.packets ?? {}).map(([id, r]) => (
                <p key={id}>
                  {r.status && term(r.status)} ·{" "}
                  {Object.entries(r.content)
                    .map(([k, n]) => term(k) + " " + n)
                    .join(" · ")}{" "}
                  · {r.receipt}
                </p>
              ))}
            </>
          )}
          {activeSection === "exchange" && (
            <>
              {Object.entries(data.instances ?? {}).map(([id, r]) => (
                <p key={id}>
                  {r.name} ·{" "}
                  {r.paused
                    ? term("paused")
                    : r.active
                      ? t("主实例", "Primary")
                      : t("影子", "Shadow")}{" "}
                  · {r.columns.map(term).join(" / ")}
                </p>
              ))}
              {Object.entries(data.mappings ?? {}).map(([id, m]) => (
                <div key={id}>
                  {m.external} · {term("sequence")} {m.watermark} ·{" "}
                  {t("隔离", "Quarantine")} {m.quarantine.length}{" "}
                  {m.ticket !== "unlinked" && m.ticket}
                  {Object.entries(m.conflicts).map(([k, c]) => (
                    <p key={k}>
                      {term(k)} · {c.base ?? "—"} → {c.local ?? "—"} /{" "}
                      {c.remote ?? "—"}
                    </p>
                  ))}
                </div>
              ))}
              {Object.entries(data.outbox ?? {}).map(([id, r]) => (
                <p key={id}>
                  {r.reason} · {term(r.status)} ·{" "}
                  {Object.entries(r.values)
                    .map(([k, n]) => term(k) + " " + n)
                    .join(" · ")}{" "}
                  {r.receipt}
                </p>
              ))}
            </>
          )}
          {activeSection === "migration" && (
            <p>
              {t("备份索引", "Index snapshot")} {data.backup_count} ·{" "}
              {t("已回填", "Backfilled")} {data.legacy_count}
            </p>
          )}
        </>
      )}
    </article>
  );
}
