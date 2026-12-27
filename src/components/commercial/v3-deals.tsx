"use client";
import { useState, useRef, useEffect, type FormEvent } from "react";
import { seats, type Room } from "./r22-deals-data";
import {
  terms,
  buildChange,
  eligibleMandates,
  localTimeChoices,
  excerpts,
  preview,
  environment,
  metrics,
  numerical,
  type DecisionView,
} from "./v3-deals-data";
import { CommercialIcon } from "./icons";
import { AnswerReview, MeetingBrief } from "./meeting-brief";
import { IntroductionMap } from "./r37-decision";
import css from "./v3-deals.module.css";

type Props = {
  room: Room;
  view: DecisionView;
  english: boolean;
  busy: boolean;
  dirty: boolean;
  mark: (value: boolean) => void;
  save: (body: Record<string, unknown>) => void;
  simulate: (id: string) => void;
};
type Choices = (readonly [string, string])[];
const sections = [
  {
    id: "people",
    zh: "参与人",
    en: "People",
    kinds: ["person", "relation"],
  },
  {
    id: "authority",
    zh: "授权",
    en: "Authority",
    kinds: ["matter", "grant", "delegate"],
  },
  {
    id: "quorum",
    zh: "意见",
    en: "Opinions",
    kinds: ["panel", "observe", "resolve"],
  },
  {
    id: "action",
    zh: "行动",
    en: "Actions",
    kinds: ["task", "reconnect", "move", "minutes", "retract"],
  },
  { id: "retest", zh: "复测", en: "Pilots", kinds: ["trial"] },
  { id: "transfer", zh: "交接", en: "Handoff", kinds: ["transfer", "ack"] },
];
const locate: Record<string, string> = {
  scope: "authority",
  path: "people",
  conflict: "quorum",
  veto: "quorum",
  limit: "people",
};
export function DecisionWorkbench(props: Props) {
  const { room, view: v, english, busy, dirty, mark, simulate } = props;
  const [area, setArea] = useState("people");
  const [form, setForm] = useState<{
    kind: string;
    revision: number;
    item?: string;
  }>();
  const board = useRef<HTMLElement>(null);
  // The trail only holds DOM references in this mounted, authorised project.
  // A jump never changes the organisation filter, simulation or open form.
  const [trail, setTrail] = useState<{
    source: HTMLButtonElement;
    overview: boolean;
    target: string;
    revision: number;
    simulation: string | undefined;
  }>();
  function inspectParticipant(
    source: HTMLButtonElement,
    target: string,
    overview = false,
  ) {
    const row = [
      ...(board.current?.querySelectorAll<HTMLElement>(
        "li[data-review-item]",
      ) ?? []),
    ].find((item) => item.dataset.reviewItem === target);
    if (!row) return;
    setTrail({
      source,
      overview,
      target,
      revision: room.revision,
      simulation: v.simulation?.excluded,
    });
    row.focus({ preventScroll: true });
    row.scrollIntoView?.({ block: "center" });
  }
  useEffect(() => {
    if (!form?.item || form.revision !== room.revision || !board.current)
      return;
    const target =
      Array.from(
        board.current.querySelectorAll<HTMLElement>("[data-review-item]"),
      ).find((el) => el.dataset.reviewItem === form.item) ??
      board.current.querySelector<HTMLElement>("nav button[aria-pressed=true]");
    target?.focus({ preventScroll: true });
    target?.scrollIntoView?.({ block: "nearest" });
  }, [form, room.revision]);
  const [org, setOrg] = useState("");
  const t = (zh: string, en: string) => (english ? en : zh);
  const label = (k: string) => terms[k]?.[english ? 1 : 0] ?? k;
  const date = (iso?: string) =>
    iso
      ? new Date(iso).toLocaleString(english ? "en-GB" : "zh-CN", {
          dateStyle: "medium",
          timeStyle: "short",
        })
      : "—";
  const person = (pid: string) => {
    const p = v.people.find((r) => r.id === pid);
    return p
      ? [p.alias, p.org, ...p.seats.map(label), "#" + (v.people.indexOf(p) + 1)]
          .filter(Boolean)
          .join(" · ")
      : t("旧任职", "Previous assignment");
  };
  const scope = (id: string) => {
    const m = v.matters.find((r) => r.id === id);
    return m ? [m.org, m.lot, m.topic].join(" / ") : "—";
  };
  const task = (id: string) =>
    v.tasks.find((r) => r.id === id)?.customer_task ?? "—";
  const user = (id: string) => v.users.find((u) => u.id === id)?.name ?? "—";
  const source = (row: {
    span_id?: string;
    owner?: string;
    note?: string;
    at?: string;
    valid?: boolean;
  }) =>
    row.span_id ? (
      <details className={css.source}>
        <summary>
          {row.owner} · {date(row.at)} ·{" "}
          {row.valid
            ? t("查看依据", "Source")
            : t("岗位已失效", "Role expired")}
        </summary>
        <blockquote>
          {room.spans.find((s) => s.id === row.span_id)?.text}
        </blockquote>
        {row.note}
      </details>
    ) : null;
  const current = sections.find((s) => s.id === area)!;
  const kind = form?.revision === room.revision ? form.kind : "";
  const change = (section: string, next = "", item?: string) => {
    if (
      dirty &&
      !window.confirm(t("放弃未保存的编辑？", "Discard unsaved edits?"))
    )
      return;
    mark(false);
    setTrail(undefined);
    if (item && section === "people") setOrg("");
    setArea(section);
    setForm({ kind: next, revision: room.revision, item });
  };
  const orgs = Array.from(
    new Set(
      [...v.people.map((p) => p.org), ...v.matters.map((m) => m.org)].filter(
        (s): s is string => !!s,
      ),
    ),
  );
  const access = v.simulation ?? v;
  const changedAccess =
    v.simulation && !v.limited && !access.limited
      ? v.people.filter(
          (p) =>
            p.id !== v.simulation?.excluded &&
            (v.routes[p.id]?.independent ?? 0) >
              (access.routes[p.id]?.independent ?? 0),
        )
      : [];
  const filtered = v.people.filter((p) => !org || p.org === org);
  const visiblePeople = new Set(filtered.map((row) => row.id));
  // Only the server can establish independence. A partial graph, a removed
  // participant and a genuinely missing route must stay distinguishable.
  const connections = filtered.map((p) => {
    const removed = p.id === v.simulation?.excluded;
    const route =
      removed || !p.active || access.limited ? undefined : access.routes[p.id];
    const direct = route?.paths.some((path) => path.length === 1);
    const group = removed
      ? "excluded"
      : !route
        ? "unknown"
        : direct || route.independent > 1
          ? "reachable"
          : "dependent";
    const status = removed
      ? t("试算已移除", "Excluded in preview")
      : !p.active
        ? t("任职待核", "Verify seat")
        : access.limited
          ? t("待核", "Review")
          : !route
            ? t("暂不可达", "Not reachable")
            : direct
              ? t("可直接联系", "Direct route")
              : route.independent > 1
                ? t("多路可达", "Multiple routes")
                : t("依赖引荐", "Needs introduction");
    return { p, route, group, status };
  });
  const groups = [
    ["unknown", t("待核实", "Review")],
    ["dependent", t("依赖引荐", "Dependent")],
    ["reachable", t("直联或多路", "Direct or multiple")],
  ]
    .map(([id, name]) => ({
      id,
      name,
      rows: connections.filter((r) => r.group === id),
    }))
    .filter((g) => g.rows.length);
  const total = groups.reduce((n, g) => n + g.rows.length, 0);
  const links = v.links.filter(
    (r) =>
      !org ||
      [r.origin, r.target].some(
        (endpoint) =>
          endpoint === org || filtered.some((p) => p.id === endpoint),
      ),
  );
  const canManage = room.roles.includes("manager");
  const conflict = v.opinions.filter(
    (o) => o.conflict && o.observations.every((r) => !r.mine || !r.valid),
  );
  const enabled: Record<string, boolean> = {
    relation: v.people.length >= 2 || orgs.length >= 2,
    grant: !!v.matters.length && !!v.people.length,
    delegate: v.grants.some((g) => g.active && g.transferable),
    panel: !!v.matters.length && !!v.people.length,
    observe: !!v.matters.length && !!v.people.length,
    resolve: canManage && !!conflict.length,
    task: v.grants.some(
      (g) => g.active && ["recommend", "decide"].includes(g.right),
    ),
    reconnect: v.tasks.some((r) => r.can_reconnect),
    move: v.tasks.some(
      (r) =>
        r.can_edit &&
        r.supported &&
        !v.receipts.some(
          (x) => x.item === r.id && !x.historical && !x.withdrawn,
        ),
    ),
    minutes: v.tasks.some(
      (r) => r.can_edit && r.state !== "done" && r.state !== "waiting",
    ),
    retract: v.receipts.some(
      (r) => !r.historical && !r.withdrawn && (canManage || r.mine),
    ),
    trial: !!v.matters.length && (canManage || room.roles.includes("sa")),
    transfer: v.users.some((u) => !u.self),
    ack: v.handoffs.some((h) => h.can_ack && !h.confirmed),
  };
  const detail = (item: string) =>
    v.matters.some((m) => m.id === item)
      ? scope(item)
      : v.tasks.some((t) => t.id === item)
        ? task(item)
        : v.trials.find((r) => r.id === item)?.target;
  const edges = (type: string) =>
    type === "parent"
      ? [t("下辖", "has subsidiary"), t("隶属于", "reports to")]
      : type === "introduces"
        ? [t("引荐", "introduces"), t("经其引荐", "introduced by")]
        : [t("为其代采", "procures for"), t("委托代采", "appoints")];
  function review(reason: string, item: string) {
    const target =
      reason === "path"
        ? v.matters.find((m) => m.id === item)?.deciders[0]
        : undefined;
    change(locate[reason] ?? reason, "", target ?? item);
  }
  const otherIssues = v.blockers.filter(
    (i) =>
      !v.priorities.some((p) => p.item === i.item && p.reason === i.reason),
  );
  return (
    <article
      ref={board}
      data-section="decision"
      tabIndex={-1}
      className={css.board}
    >
      <div className={css.line}>
        <h2>{t("项目决策链", "Decision network")}</h2>
        <small>
          {v.people.length} {t("人", "people")} ·{" "}
          {v.people.reduce((n, p) => n + p.seats.length, 0)}{" "}
          {t("项任职", "seats")} · {v.matters.length} {t("个事项", "decisions")}
        </small>
      </div>
      {v.changes.length > 0 && (
        <p role="status" className={css.warn}>
          {t(
            "预测依据有变化，请责任岗复核",
            "Forecast evidence changed. Owner review needed",
          )}{" "}
          · {v.changes.map(label).join(" · ")}
        </p>
      )}
      {v.priorities.length > 0 && (
        <div className={css.row}>
          <small>{t("优先核实", "Verify first")}</small>
          {v.priorities.map(({ reason, item }) => (
            <button
              key={reason + item}
              disabled={busy}
              onClick={() => review(reason, item)}
            >
              {label(reason)} {detail(item)}
            </button>
          ))}
        </div>
      )}
      {!!otherIssues.length && (
        <details className={css.source}>
          <summary>
            {t("其余待核事项", "More checks")} · {otherIssues.length}
          </summary>
          <div className={css.row}>
            {otherIssues.map(({ reason, item }) => (
              <button
                key={reason + item}
                type="button"
                disabled={busy}
                onClick={() => review(reason, item)}
              >
                {label(reason)} {detail(item)}
              </button>
            ))}
          </div>
        </details>
      )}
      <nav
        aria-label={t("决策链分区", "Decision sections")}
        className={css.nav}
        data-language={english ? "en" : "zh"}
      >
        {sections.map((s) => (
          <button
            key={s.id}
            disabled={busy}
            aria-pressed={s.id === area}
            onClick={() => change(s.id)}
          >
            {t(s.zh, s.en)}
          </button>
        ))}
      </nav>
      <div className={css.row}>
        {current.kinds
          .filter((k) => enabled[k] !== false)
          .map((k) => (
            <button
              key={k}
              type="button"
              disabled={busy}
              aria-pressed={k === kind}
              onClick={() => change(area, k === kind ? "" : k)}
            >
              {label(k)}
            </button>
          ))}
      </div>
      {kind && (
        <Editor
          key={kind + "-" + room.revision}
          {...props}
          kind={kind}
          person={person}
          scope={scope}
          edges={edges}
          orgs={orgs}
          cancel={() => change(area)}
        />
      )}
      {area === "people" && (
        <>
          {v.people.length === 0 ? (
            <p>
              {t(
                "先登记项目代号与任职。相同代号分别保留，代采关系不产生预算权限。",
                "Start with project aliases and seats. Identical aliases stay separate. Procurement agents have no implied budget authority.",
              )}
            </p>
          ) : (
            <>
              <div className={css.filters}>
                {(orgs.length > 0 || org) && (
                  <label>
                    {t("按单位查看", "Filter by organisation")}
                    <select
                      value={org}
                      onChange={(e) => {
                        setTrail(undefined);
                        setOrg(e.target.value);
                      }}
                    >
                      <option value="">
                        {t("全部单位", "All organisations")}
                      </option>
                      {orgs.map((o) => (
                        <option key={o}>{o}</option>
                      ))}
                    </select>
                  </label>
                )}
                <label>
                  {t("试算移除，不写入项目", "Simulate removal · read only")}
                  <select
                    disabled={busy || dirty}
                    value={v.simulation?.excluded ?? ""}
                    onChange={(e) => {
                      setTrail(undefined);
                      simulate(e.target.value);
                    }}
                  >
                    <option value="">{t("保留所有人", "Keep everyone")}</option>
                    {v.people.map((p) => (
                      <option key={p.id} value={p.id}>
                        {person(p.id)}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              {access.limited && <p className={css.warn}>{label("limit")}</p>}
              {v.simulation && !v.limited && !access.limited && (
                <div role="status" className={css.plan}>
                  <strong>
                    {t(
                      "试算后，其余参与人的独立路径减少",
                      "Other participants losing independent routes",
                    )}{" "}
                    · {changedAccess.length}
                  </strong>
                  {changedAccess.map((p) => (
                    <p key={p.id}>
                      {person(p.id)} · {v.routes[p.id].independent} →{" "}
                      {access.routes[p.id]?.independent ?? 0}
                    </p>
                  ))}
                </div>
              )}
              {!filtered.length && (
                <p role="status">
                  {t(
                    "该单位尚未登记参与人。",
                    "No participants are registered for this organisation.",
                  )}
                </p>
              )}
              {!access.limited && total > 1 && (
                <div
                  className={css.reach}
                  role="group"
                  aria-label={t("联系路径概览", "Contact coverage")}
                >
                  <div aria-hidden="true" className={css.segments}>
                    {groups.map((g) => (
                      <span
                        key={g.id}
                        data-route={g.id}
                        style={{ flexGrow: g.rows.length }}
                      />
                    ))}
                  </div>
                  <IntroductionMap
                    key={JSON.stringify([
                      room.revision,
                      org,
                      v.simulation?.excluded,
                    ])}
                    people={v.people}
                    visible={visiblePeople}
                    access={access}
                    excluded={v.simulation?.excluded}
                    english={english}
                    reset={() => setTrail(undefined)}
                    locate={(source, target) =>
                      inspectParticipant(source, target, true)
                    }
                  >
                    <div
                      className={css.shortcuts}
                      data-language={english ? "en" : "zh"}
                    >
                      {groups.map((g) => (
                        <button
                          type="button"
                          key={g.id}
                          data-route={g.id}
                          aria-label={
                            g.name +
                            " · " +
                            g.rows.length +
                            t(
                              " 人，定位首人",
                              g.rows.length === 1
                                ? " person, locate"
                                : " people, locate first",
                            )
                          }
                          onClick={(e) =>
                            inspectParticipant(
                              e.currentTarget,
                              g.rows[0].p.id,
                              true,
                            )
                          }
                        >
                          <span>{g.name}</span>
                          <strong>{g.rows.length}</strong>
                          <CommercialIcon
                            name="arrow"
                            size={14}
                            style={{ transform: "rotate(90deg)" }}
                          />
                        </button>
                      ))}
                    </div>
                  </IntroductionMap>
                </div>
              )}
              <ul className={css.list} data-people="">
                {connections.map(({ p, route, group, status }) => {
                  const index = v.people.indexOf(p) + 1;
                  const introductions =
                    route?.paths.filter((path) => path.length > 1) ?? [];
                  // Only join the badge and the link for a verified single hop.
                  // Longer routes keep every intermediate in its original order.
                  const via =
                    group === "dependent" &&
                    introductions.length === 1 &&
                    introductions[0].length === 2 &&
                    introductions[0][1] === p.id &&
                    introductions[0][0] !== p.id &&
                    visiblePeople.has(introductions[0][0]);
                  return (
                    <li
                      key={p.id}
                      data-via={via || undefined}
                      tabIndex={-1}
                      data-review-item={p.id}
                      data-route={group}
                    >
                      {trail?.target === p.id &&
                        trail.revision === room.revision &&
                        trail.simulation === v.simulation?.excluded && (
                          <button
                            type="button"
                            className={css.backLink}
                            onClick={() => {
                              const origin = trail.source;
                              setTrail(undefined);
                              if (origin.isConnected) {
                                origin.focus({ preventScroll: true });
                                origin.scrollIntoView?.({ block: "center" });
                              }
                            }}
                          >
                            <CommercialIcon name="return" size={15} />
                            {trail.overview
                              ? t("返回联系概览", "Back to coverage")
                              : t("返回引荐路径", "Back to introduction")}
                          </button>
                        )}
                      <details
                        key={[room.revision, v.simulation?.excluded, org].join(
                          ":",
                        )}
                        className={css.profile}
                      >
                        <summary
                          className={css.personToggle}
                          data-via={via || undefined}
                          title={t(
                            "展开或收起任职和依据",
                            "Toggle seat and evidence",
                          )}
                        >
                          <span className={css.number}>#{index}</span>
                          <strong className={css.identity}>
                            <span>{p.alias}</span>
                            <small>
                              {[p.org, ...p.seats.map(label)]
                                .filter(Boolean)
                                .join(" · ")}
                            </small>
                          </strong>
                          {!via && <span className={css.status}>{status}</span>}
                          <CommercialIcon name="chevron" size={15} />
                        </summary>
                        <div className={css.meta}>
                          {p.legacy && (
                            <span>{t("原角色映射", "Original seat")}</span>
                          )}
                          {route && (
                            <span>
                              {t("独立途径 ", "Independent paths ")}
                              {route.independent}
                            </span>
                          )}
                          {!!route?.shared.length && (
                            <p>
                              {t("共同引荐人", "Shared introducer")} ·{" "}
                              {route.shared.map(person).join(" / ")}
                            </p>
                          )}
                          {p.span_id ? (
                            <>
                              <small>
                                {[
                                  p.owner,
                                  date(p.at),
                                  p.valid
                                    ? t("依据", "Source")
                                    : t("岗位已失效", "Role expired"),
                                ]
                                  .filter(Boolean)
                                  .join(" · ")}
                              </small>
                              <blockquote>
                                {room.spans.find((s) => s.id === p.span_id)
                                  ?.text ??
                                  t(
                                    "当前版本无对应原文",
                                    "Source unavailable in this version",
                                  )}
                              </blockquote>
                              {p.note && <p>{p.note}</p>}
                            </>
                          ) : (
                            <small>
                              {t("暂无关联依据", "No source attached")}
                            </small>
                          )}
                        </div>
                      </details>
                      {introductions.map((path, i) => (
                        <ol
                          key={path.join()}
                          className={css.route}
                          aria-label={t("引荐顺序", "Introduction sequence")}
                        >
                          {path.slice(0, -1).map((node, j) => {
                            const origin = v.people.find((p) => p.id === node);
                            const number = origin ? v.people.indexOf(origin) + 1 : null;
                            const name = origin ? origin.alias + " · #" + number : person(node);
                            const linkName = origin ? (
                              <bdi>
                                {origin.alias}{" "}
                                <bdi className={css.indexSuffix}>· #{number}</bdi>
                              </bdi>
                            ) : <bdi>{name}</bdi>;
                            return (
                              <li key={j}>
                                {j > 0 ? (
                                  <CommercialIcon name="arrow" size={14} />
                                ) : via ? null : (
                                  <small>
                                    {t("经由", "Via")}
                                    {introductions.length > 1
                                      ? " " + (i + 1)
                                      : ""}
                                  </small>
                                )}
                                {node !== p.id && visiblePeople.has(node) ? (
                                  <button
                                    type="button"
                                    aria-label={
                                      t("定位引荐人", "Locate introducer") +
                                      " · " +
                                      name +
                                      (via ? " · " + status : "")
                                    }
                                    onClick={(event) =>
                                      inspectParticipant(
                                        event.currentTarget,
                                        node,
                                      )
                                    }
                                  >
                                    {via && <span>{status}</span>}
                                    {linkName}
                                    {via && (
                                      <CommercialIcon name="arrow" size={14} />
                                    )}
                                  </button>
                                ) : (
                                  <span>{linkName}</span>
                                )}
                              </li>
                            );
                          })}
                        </ol>
                      ))}
                    </li>
                  );
                })}
              </ul>
              {links.length > 0 && (
                <details className={css.connections}>
                  <summary>
                    {t("单位与参与人关系明细", "Relationship details")} ·{" "}
                    {links.length}
                    {links.some((r) => !r.active) && (
                      <span>
                        {" "}
                        · {t("已失效", "Inactive")}{" "}
                        {links.filter((r) => !r.active).length}
                      </span>
                    )}
                  </summary>
                  <ul className={css.list}>
                    {links.map((r) => {
                      const [direction] = edges(r.relation);
                      const name =
                        r.relation === "introduces" ? person : (s: string) => s;
                      return (
                        <li key={r.id}>
                          <p>
                            <bdi>
                              {name(r.origin)} {direction} {name(r.target)}
                            </bdi>
                          </p>
                          <small>
                            {r.active ? date(r.until) : t("已失效", "Inactive")}
                          </small>
                          {source(r)}
                        </li>
                      );
                    })}
                  </ul>
                </details>
              )}
            </>
          )}
        </>
      )}
      {["quorum", "authority"].includes(area) && (
        <>
          {!v.matters.length && (
            <p>
              {t(
                "请先在授权区登记采购主体、标包和事项。",
                "Define the buyer, lot and topic under Authority.",
              )}
            </p>
          )}
          <ul className={css.list}>
            {v.matters.map((m) => (
              <li key={m.id} tabIndex={-1} data-review-item={m.id}>
                <strong>{scope(m.id)}</strong>
                {area === "authority" ? (
                  <>
                    {source(m)}
                    {v.grants
                      .filter((g) => g.matter === m.id)
                      .map((g) => (
                        <div key={g.id}>
                          <p>
                            {[...(g.chain ?? []), g.person]
                              .map(person)
                              .join(" → ")}{" "}
                            · {label(g.right)} ·{" "}
                            {g.active
                              ? t("生效", "Active")
                              : t("未生效或已移交", "Inactive or delegated")}
                          </p>
                          <small>
                            {date(g.starts)} — {date(g.until)} ·{" "}
                            {g.transferable
                              ? t("可转授", "Delegable")
                              : t("不可转授", "No delegation")}
                          </small>
                          {source(g)}
                        </div>
                      ))}
                  </>
                ) : (
                  <>
                    <p>
                      {m.panel
                        ? t("认可 / 最少人数 ", "Yes / required ") +
                          m.yes.length +
                          " / " +
                          m.panel.minimum
                        : t("待确认书面规则", "Written rule missing")}{" "}
                      · {t("出席", "Present")} {m.present.length}{" "}
                      {m.veto && label("veto")}
                    </p>
                    {m.panel && (
                      <>
                        <p>{m.panel.clause}</p>
                        <small>
                          {t("成员", "Members")} ·{" "}
                          {m.panel.members.map(person).join(" / ")}
                        </small>
                        <small>
                          {t("必到席位", "Required seats")} ·{" "}
                          {m.panel.required.map(label).join(" / ") || "—"}
                        </small>
                        {source(m.panel)}
                      </>
                    )}
                    {!!m.missing.length && (
                      <p className={css.warn}>
                        {t("缺席", "Missing")} ·{" "}
                        {m.missing.map(label).join(" / ")}
                      </p>
                    )}
                    {v.opinions
                      .filter((o) => o.matter === m.id)
                      .map((o) => (
                        <div key={o.person}>
                          <strong>
                            {person(o.person)} ·{" "}
                            {o.conflict ? label("conflict") : label(o.opinion)}
                          </strong>
                          <div className={css.grid}>
                            {o.observations.map((obs) => (
                              <div key={obs.id}>
                                {label(obs.opinion)} · {obs.note}
                                {source(obs)}
                              </div>
                            ))}
                          </div>
                          {o.ruling && source(o.ruling)}
                        </div>
                      ))}
                  </>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {area === "action" && (
        <>
          <MeetingBrief key={v.fingerprint} room={room} view={v} english={english} />
          <AnswerReview key={"reply-" + v.fingerprint} room={room} view={v} english={english} />
          {!v.tasks.length && (
            <p>
              {t(
                "先登记建议权或最终决定权，再为对接人安排行动。",
                "Record recommendation or decision rights before scheduling an action.",
              )}
            </p>
          )}
          <ul className={css.list}>
            {v.tasks.map((a) => (
              <li key={a.id} tabIndex={-1} data-review-item={a.id}>
                <div className={css.line}>
                  <strong>{a.customer_task}</strong>
                  <small>
                    {label(a.state)} · {date(a.due)}
                  </small>
                </div>
                <p>
                  {a.legacy
                    ? t("原行动", "Original action")
                    : scope(a.matter) + " · " + person(a.person)}{" "}
                  · {a.assignee ? user(a.assignee) : a.owner}
                </p>
                {a.depends.length > 0 && (
                  <small>
                    {label(a.gate)} ·{" "}
                    {a.depends
                      .map(
                        (id) =>
                          task(id) +
                          " (" +
                          label(
                            v.tasks.find((r) => r.id === id)?.state ??
                              "unknown",
                          ) +
                          ")",
                      )
                      .join(" / ")}
                  </small>
                )}
                {a.supported === false && (
                  <p className={css.warn}>
                    {a.can_reconnect
                      ? eligibleMandates(v, a).length
                        ? t(
                            "请重核对接授权，再按新授权核对回执。",
                            "Renew task authority, then verify a new receipt.",
                          )
                        : t(
                            "请先登记同一事项、相同权限且覆盖行动期限的授权。",
                            "Record equivalent authority for this decision covering the due date.",
                          )
                      : t(
                          "原授权或责任岗已失效，需负责人重核。",
                          "Authority or assignment expired. Ask a manager to review.",
                        )}
                  </p>
                )}
                {!!a.changes?.length && (
                  <details className={css.source}>
                    <summary>
                      {t("对接变更记录", "Authority history")} ·{" "}
                      {a.changes.length}
                    </summary>
                    {a.changes.map((c) => (
                      <div key={c.id} className={css.plan}>
                        <strong>
                          {date(c.at)} · {person(c.previous_person)} →{" "}
                          {person(c.person)}
                        </strong>
                        <p>
                          {user(c.previous_assignee)} · {label(c.previous_role)}{" "}
                          → {user(c.assignee)} · {label(c.role)}
                        </p>
                        {c.previous_source && (
                          <details>
                            <summary>
                              {t("变更前的依据", "Previous basis")}
                            </summary>
                            <blockquote>
                              {
                                room.spans.find(
                                  (s) => s.id === c.previous_source,
                                )?.text
                              }
                            </blockquote>
                            {c.previous_note}
                          </details>
                        )}
                        {source(c)}
                      </div>
                    ))}
                  </details>
                )}
                {v.receipts
                  .filter((r) => r.item === a.id)
                  .map((r) => (
                    <div key={r.id}>
                      {r.historical && (
                        <small>
                          {t(
                            "历史回执，已停用",
                            "Historical receipt · inactive",
                          )}{" "}
                          · {r.person && person(r.person)} ·{" "}
                        </small>
                      )}
                      {r.withdrawn
                        ? t("已撤回", "Withdrawn")
                        : label(r.opinion)}{" "}
                      · “{r.quote}”{" "}
                      {r.offset !== undefined && <small>#{r.offset + 1}</small>}
                      {source(r)}
                    </div>
                  ))}
              </li>
            ))}
          </ul>
        </>
      )}
      {area === "retest" && (
        <>
          {!v.trials.length && (
            <p>
              {t(
                "售前或主管可在登记事项后按生产目标逐项核对试验。结果仅用于内部评估。",
                "After adding a decision, presales or a manager can compare pilots to production targets. Internal evaluation only.",
              )}
            </p>
          )}
          {v.trials.map((r) => (
            <div key={r.id} tabIndex={-1} data-review-item={r.id}>
              <strong>
                {scope(r.matter)} · {r.target}
              </strong>
              <p className={r.gaps.length ? css.warn : ""}>
                {r.gaps.length
                  ? t("需复测", "Retest needed") +
                    " · " +
                    r.gaps.map(label).join(" / ")
                  : t(
                      "同条件，可供内部评估",
                      "Comparable for internal evaluation",
                    )}
              </p>
              {environment.map((k) => (
                <small key={k}>
                  {label(k)} {r.tested[k]} → {r.required[k]}　
                </small>
              ))}
              {r.metrics.map((m) => (
                <p key={m.label}>
                  {m.label} · {m.value} ± {m.error} {m.unit} →{" "}
                  {label(String(m.direction))} {m.threshold} {m.unit}
                </p>
              ))}
              {source(r)}
            </div>
          ))}
        </>
      )}
      {area === "transfer" && (
        <>
          <p>
            {t("下一承诺时点", "Next commitment")} · {date(v.next_due)}
          </p>
          {v.handoffs.map((h) => (
            <div key={h.id}>
              <strong>
                {h.owner} → {user(h.recipient)} · {label(h.role)}
              </strong>
              <p>
                {h.confirmed
                  ? t("已内部确认", "Internally acknowledged")
                  : t("待接手", "Awaiting handoff")}{" "}
                · {h.changes.map(label).join(" / ")}
              </p>
              {source(h)}
            </div>
          ))}
          {!v.handoffs.length && (
            <small>
              {t(
                "接手人需具备当前项目岗位。内部确认不代替客户确认。",
                "The recipient needs a current project role. Internal acknowledgment is not customer consent.",
              )}
            </small>
          )}
        </>
      )}
    </article>
  );
}
type EditorProps = Props & {
  kind: string;
  person: (id: string) => string;
  scope: (id: string) => string;
  orgs: string[];
  edges: (s: string) => string[];
  cancel: () => void;
};
function LocalTimeField({
  name,
  title,
  english,
  onInstant,
}: {
  name: string;
  title: string;
  english: boolean;
  onInstant?: (value: string) => void;
}) {
  const [value, setValue] = useState("");
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const choices = localTimeChoices(value, zone);
  return (
    <div>
      <label>
        {title}
        <input
          name={name}
          type="datetime-local"
          required
          value={value}
          onChange={(e) => {
            const next = e.currentTarget.value,
              instants = localTimeChoices(next, zone);
            setValue(next);
            onInstant?.(instants.length === 1 ? instants[0] : "");
          }}
        />
      </label>
      <small>{zone}</small>
      {value && !choices.length && (
        <p className={css.warn} role="status">
          {english
            ? "This local time does not exist. Choose another minute."
            : "当地无此时刻，请选择其他时间。"}
        </p>
      )}
      {choices.length > 1 && (
        <label>
          {english
            ? "Repeated local time · choose UTC"
            : "当地时间重复，请选择对应的世界时"}
          <select
            name={"instant-" + name}
            required
            key={value}
            defaultValue=""
            onChange={(e) => onInstant?.(e.currentTarget.value)}
          >
            <option value="" disabled>
              {english ? "Choose an instant" : "选择时刻"}
            </option>
            {choices.map((iso) => (
              <option key={iso} value={iso}>
                {iso.slice(0, 16).replace("T", " ")} UTC
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
}
function ReceiptText({
  id,
  source,
  english,
}: {
  id: string;
  source: string;
  english: boolean;
}) {
  const [value, setValue] = useState("");
  const matches = excerpts(source, value);
  return (
    <>
      <label>
        {english ? "Receipt excerpt" : "回执原句"}
        <textarea
          name={"quote" + id}
          minLength={2}
          maxLength={300}
          required
          value={value}
          onChange={(e) => setValue(e.currentTarget.value)}
        />
      </label>
      {matches.length > 1 && (
        <label>
          {english ? "Which occurrence?" : "原句出现多次，选择引用位置"}
          <select
            key={source + "-" + value}
            required
            defaultValue=""
            name={"offset" + id}
          >
            <option value="" disabled>
              {english ? "Choose context" : "请选择上下文"}
            </option>
            {matches.map(({ offset, context }) => (
              <option key={offset} value={offset}>
                #{offset + 1} · {context}
              </option>
            ))}
          </select>
        </label>
      )}
    </>
  );
}
function Editor({
  kind,
  room,
  view: v,
  person,
  scope,
  orgs,
  edges,
  english,
  busy,
  mark,
  save,
  cancel,
}: EditorProps) {
  const [source, setSource] = useState(room.spans[0]?.id ?? "");
  const [relation, setRelation] = useState("introduces");
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [n, setCount] = useState(1);
  const [prior, follow] = useState("");
  const [message, warn] = useState("");
  const [itemId, pickItem] = useState("");
  const affected = v.tasks.filter((r) => r.can_reconnect && !r.legacy);
  const reconnect = affected.find((r) => r.id === itemId) ?? affected[0];
  const mandates = reconnect ? eligibleMandates(v, reconnect) : [];
  const t = (zh: string, en: string) => (english ? en : zh);
  const label = (k: string) => terms[k]?.[english ? 1 : 0] ?? k;
  const people: Choices = v.people
    .filter((p) => p.active)
    .map((p) => [p.id, person(p.id)]);
  const matters: Choices = v.matters
    .filter((m) => m.active)
    .map((m) => [m.id, scope(m.id)]);
  const grants: Choices = v.grants
    .filter(
      (g) =>
        g.active &&
        (kind === "delegate"
          ? g.transferable
          : ["decide", "recommend"].includes(g.right)),
    )
    .map((g) => [
      g.id,
      scope(g.matter) + " · " + person(g.person) + " · " + label(g.right),
    ]);
  const tasks: Choices = v.tasks.map((t) => [
    t.id,
    t.customer_task + " · " + label(t.state),
  ]);
  const owners: Choices = v.users
    .filter((u) => kind !== "transfer" || !u.self)
    .flatMap((u) =>
      u.roles.map((r) => [u.id + "/" + r, u.name + " · " + label(r)] as const),
    );
  const choices = (keys: readonly string[]): Choices =>
    keys.map((k) => [k, label(k)]);
  const select = (
    key: string,
    title: string,
    options: Choices,
    defaultValue?: string,
  ) => (
    <label>
      {title}
      <select required name={key} defaultValue={defaultValue ?? ""}>
        <option value="" disabled>
          {t("请选择", "Select")}
        </option>
        {options.map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </select>
    </label>
  );
  const field = (
    name: string,
    title: string,
    type = "text",
    value?: string | number,
  ) =>
    type === "datetime-local" ? (
      <LocalTimeField name={name} title={title} english={english} />
    ) : (
      <label>
        {title}
        <input
          required
          name={name}
          type={type}
          defaultValue={value}
          maxLength={type === "text" ? 64 : undefined}
          min={type === "number" ? 1 : undefined}
        />
      </label>
    );
  const multiple = (key: string, title: string, options: Choices) => (
    <fieldset className={css.pick}>
      <legend>{title}</legend>
      {options.map(([k, o]) => (
        <label key={k}>
          <input type="checkbox" name={key} value={k} />
          {o}
        </label>
      ))}
    </fieldset>
  );
  const target = v.trials.find((r) => r.id === prior);
  const sourceText = room.spans.find((s) => s.id === source)?.text ?? "";
  const endpoints: Choices =
    relation === "introduces" ? people : orgs.map((o) => [o, o]);
  const plan = preview(v.tasks, selected);
  const conflict = Array.from(plan.values()).some((r) => r.conflict);
  const testFields = (
    fields: string[],
    prefix: string,
    defaults?: Record<string, string | number>,
    locked = false,
  ) =>
    fields.map((key) => (
      <label key={key}>
        {label(key)}
        <input
          name={prefix + key}
          type={numerical.has(key) ? "number" : "text"}
          step={["duration_seconds", "concurrency"].includes(key) ? 1 : "any"}
          min={["duration_seconds", "concurrency"].includes(key) ? 1 : 0}
          defaultValue={defaults?.[key]}
          readOnly={locked && !["value", "error"].includes(key)}
          maxLength={64}
          required
        />
      </label>
    ));
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (busy) return;
    const form = new FormData(e.currentTarget);
    const val = (k: string) => String(form.get(k) ?? "").trim();
    if (
      (["minutes", "move"].includes(kind) && !form.has("items")) ||
      (kind === "person" && !form.has("seats")) ||
      (kind === "panel" &&
        Number(val("minimum")) > form.getAll("members").length)
    ) {
      warn(
        t(
          "请选足本次要核实的任职、行动或成员。",
          "Select the required seats, actions or panel members.",
        ),
      );
      return;
    }
    if (
      (kind === "panel" && !sourceText.includes(val("clause"))) ||
      (kind === "minutes" &&
        form
          .getAll("items")
          .some((id) => !sourceText.includes(val("quote" + id))))
    ) {
      warn(t("请逐字引用下方原文。", "Quote the source below exactly."));
      return;
    }
    if (kind === "move" && conflict) {
      warn(t("请先解决改期冲突。", "Resolve the scheduling conflict."));
      return;
    }
    let record;
    try {
      record = buildChange(kind, form, v);
    } catch (err) {
      if (!(err instanceof RangeError)) throw err;
      warn(
        t(
          "时间不存在或有歧义，请确认本地时间和对应的世界时。",
          "Check the local time and select a valid UTC instant.",
        ),
      );
      return;
    }
    save({
      action: "decision",
      source_revision: room.source_revision,
      opportunity_revision: room.opportunity_revision,
      expected_revision: room.revision,
      span_id: source,
      note: val("note"),
      change: record,
    });
  };
  return (
    <form
      aria-label={label(kind)}
      className={css.form}
      onChange={() => {
        mark(true);
        warn("");
      }}
      onSubmit={submit}
    >
      <fieldset disabled={busy}>
        <div className={css.line}>
          <strong>{label(kind)}</strong>
          <small>
            {t("内部记录 · 项目版本 ", "Internal · Project v")}
            {room.revision}
          </small>
        </div>
        <div className={css.grid}>
          {kind === "person" && (
            <>
              {field("alias", t("项目内代号", "Project alias"))}
              {field("org", t("所属单位", "Organisation"))}
              <label className={css.boolean}>
                <input name="direct" type="checkbox" />
                {t("可直接联系", "Direct contact")}
              </label>
            </>
          )}
          {kind === "relation" && (
            <>
              <label>
                {t("关系类型", "Relationship")}
                <select
                  name="relation"
                  value={relation}
                  onChange={(e) => setRelation(e.target.value)}
                >
                  {choices(["introduces", "parent", "procures_for"]).map(
                    ([k, l]) => (
                      <option key={k} value={k}>
                        {l}
                      </option>
                    ),
                  )}
                </select>
              </label>
              <div key={relation}>
                {select("origin", t("甲方", "A"), endpoints)}
                {select("target", t("乙方", "B"), endpoints)}
              </div>
              <small>
                {t("甲", "A")} {edges(relation)[0]} {t("乙", "B")} ·{" "}
                {t("乙", "B")} {edges(relation)[1]} {t("甲", "A")}
              </small>
            </>
          )}
          {kind === "matter" && (
            <>
              {field("org", t("采购主体", "Buyer"))}
              {field("lot", t("标包", "Lot"))}
              {field("topic", t("决策事项", "Topic"))}
            </>
          )}
          {["grant", "observe", "panel"].includes(kind) &&
            select("matter", t("决策范围", "Scope"), matters)}
          {["grant", "delegate", "observe"].includes(kind) &&
            select("person", t("参与人", "Participant"), people)}
          {kind === "grant" &&
            select(
              "right",
              t("权限", "Right"),
              choices(["speak", "recommend", "veto", "decide"]),
            )}
          {["delegate", "task"].includes(kind) &&
            select("authority", t("依据授权", "Authority record"), grants)}
          {kind === "delegate" &&
            field("starts", t("生效时间", "Starts"), "datetime-local")}
          {["grant", "delegate", "relation"].includes(kind) &&
            field("until", t("截止时间", "Until"), "datetime-local")}
          {["grant", "delegate"].includes(kind) && (
            <label className={css.boolean}>
              <input name="transferable" type="checkbox" />
              {t("书面允许转授", "Written permission to delegate")}
            </label>
          )}
          {kind === "panel" && (
            <>
              {field(
                "minimum",
                t("最少认可人数", "Minimum yes votes"),
                "number",
              )}
              <label>
                {t("表决规则原句", "Exact voting clause")}
                <textarea
                  name="clause"
                  minLength={2}
                  maxLength={300}
                  required
                />
              </label>
            </>
          )}
          {kind === "observe" &&
            select(
              "opinion",
              t("判断", "Opinion"),
              choices(["yes", "no", "unknown"]),
            )}
          {kind === "resolve" &&
            select(
              "selected",
              t("采纳的观察", "Observation to accept"),
              v.opinions
                .filter(
                  (o) =>
                    o.conflict &&
                    o.observations.every((r) => !r.valid || !r.mine),
                )
                .flatMap((o) =>
                  o.observations
                    .filter((r) => r.valid && r.opinion !== "unknown")
                    .map(
                      (r) =>
                        [
                          r.id,
                          [
                            scope(o.matter),
                            person(o.person),
                            label(r.opinion),
                            r.note,
                            r.owner,
                            r.at,
                          ].join(" · "),
                        ] as const,
                    ),
                ),
            )}
          {kind === "task" && (
            <>
              {field("customer_task", t("客户行动", "Customer task"))}
              {field("due", t("最晚完成", "Due"), "datetime-local")}
              {select(
                "gate",
                t("前置条件", "Dependency rule"),
                choices(["all", "any"]),
                "all",
              )}
            </>
          )}
          {kind === "reconnect" && reconnect && (
            <>
              <label>
                {t("待重核行动", "Task to renew")}
                <select
                  required
                  name="item"
                  value={reconnect.id}
                  onChange={(e) => pickItem(e.target.value)}
                >
                  {affected.map((r) => (
                    <option key={r.id} value={r.id}>
                      {scope(r.matter)} · {r.customer_task} · {person(r.person)}{" "}
                      · {new Date(r.due).toLocaleString()}
                    </option>
                  ))}
                </select>
              </label>
              {mandates.length ? (
                <div key={reconnect.id} className={css.grid}>
                  {select(
                    "authority",
                    t("新对接授权", "Replacement authority"),
                    mandates.map((g) => [
                      g.id,
                      person(g.person) +
                        " · " +
                        label(g.right) +
                        " · " +
                        new Date(g.until).toLocaleString(),
                    ]),
                  )}
                  {select(
                    "owner",
                    t("内部责任岗", "Internal owner"),
                    owners.filter(
                      ([id]) =>
                        room.roles.includes("manager") ||
                        id === reconnect.assignee + "/" + reconnect.role,
                    ),
                    reconnect.assignee + "/" + reconnect.role,
                  )}
                </div>
              ) : (
                <p className={css.warn} role="status">
                  {t(
                    "没有适用授权。请在授权页补充同一事项、相同权限且覆盖当前截止时间的记录。",
                    "No matching authority. Add the same right for this decision through the due date in Authority.",
                  )}
                </p>
              )}
              <small>
                {t(
                  "保留原截止时间和依赖关系。原回执只供查阅，依赖该回执的后续行动需重核。",
                  "Due date and dependencies stay in place. Old receipts become read-only. Recheck actions that relied on them.",
                )}
              </small>
            </>
          )}
          {["task", "transfer"].includes(kind) &&
            select("owner", t("内部责任岗", "Internal owner"), owners)}
          {kind === "retract" &&
            select(
              "receipt",
              t("选择回执原句", "Select receipt excerpt"),
              v.receipts
                .filter(
                  (r) =>
                    !r.historical &&
                    !r.withdrawn &&
                    (room.roles.includes("manager") || r.mine),
                )
                .map((r) => [
                  r.id,
                  v.tasks.find((t) => t.id === r.item)?.customer_task +
                    " · " +
                    r.quote +
                    " · " +
                    r.at,
                ]),
            )}
          {kind === "ack" &&
            select(
              "transfer",
              t("核过变更后确认", "Confirm after reviewing changes"),
              v.handoffs
                .filter((h) => h.can_ack && !h.confirmed)
                .map((h) => [h.id, h.owner + " · " + h.note + " · " + h.at]),
            )}
        </div>
        {kind === "person" &&
          multiple(
            "seats",
            t("客户任职，可多选", "Customer seats"),
            choices(seats),
          )}
        {kind === "panel" && (
          <>
            {multiple("members", t("委员会成员", "Panel members"), people)}
            {multiple(
              "required",
              t("必须到场", "Mandatory seats"),
              choices(seats),
            )}
          </>
        )}
        {kind === "task" &&
          !!tasks.length &&
          multiple(
            "depends",
            t("前置行动，可不选", "Predecessors (optional)"),
            tasks,
          )}
        {["move", "minutes"].includes(kind) &&
          v.tasks
            .filter((r) => !r.legacy)
            .map((r) => {
              const blocked =
                kind === "move"
                  ? v.receipts.some(
                      (x) => x.item === r.id && !x.historical && !x.withdrawn,
                    )
                  : ["waiting", "done"].includes(r.state);
              const impact = plan.get(r.id);
              const checked = r.id in selected;
              return (
                <div key={r.id} className={css.plan}>
                  <label className={css.boolean}>
                    <input
                      type="checkbox"
                      name="items"
                      disabled={!r.can_edit || blocked || !r.supported}
                      value={r.id}
                      checked={checked}
                      onChange={(e) => {
                        const next = { ...selected };
                        if (e.target.checked) next[r.id] = "";
                        else delete next[r.id];
                        setSelected(next);
                      }}
                    />
                    {r.customer_task} · {person(r.person)} · {scope(r.matter)}
                  </label>
                  <small>
                    {new Date(r.due).toLocaleString()} · {label(r.state)}{" "}
                    {blocked &&
                      kind === "move" &&
                      t(
                        "已有回执，不可改期",
                        "Receipt on file. Schedule locked.",
                      )}
                  </small>
                  {kind === "move" && (
                    <>
                      <small className={impact?.conflict ? css.warn : ""}>
                        {impact?.affected && t("受影响 · ", "Affected · ")}
                        {impact?.latest &&
                          t("最晚须早于 ", "Must precede ") +
                            new Date(impact.latest).toLocaleString()}
                        {impact?.conflict && t(" · 时间冲突", " · Conflict")}
                      </small>
                      {checked && (
                        <LocalTimeField
                          name={"due" + r.id}
                          title={t("新日期", "New date")}
                          english={english}
                          onInstant={(value) =>
                            setSelected((p) => ({ ...p, [r.id]: value }))
                          }
                        />
                      )}
                    </>
                  )}
                  {kind === "minutes" && checked && (
                    <>
                      {select(
                        "opinion" + r.id,
                        t("结论", "Decision"),
                        choices(["yes", "no", "unknown"]),
                      )}
                      <ReceiptText
                        id={r.id}
                        source={sourceText}
                        english={english}
                      />
                    </>
                  )}
                </div>
              );
            })}
        {kind === "trial" && (
          <>
            <label>
              {t("复测或新增", "Retest or add")}
              <select
                name="follows"
                value={prior}
                onChange={(e) => {
                  follow(e.target.value);
                  setCount(1);
                }}
              >
                <option value="">{t("新增目标", "New target")}</option>
                {v.trials.map((r) => (
                  <option key={r.id} value={r.id}>
                    {scope(r.matter)} · {r.target}
                  </option>
                ))}
              </select>
            </label>
            <div key={prior}>
              {target ? (
                <>
                  <input type="hidden" name="matter" value={target.matter} />
                  <input type="hidden" name="target" value={target.target} />
                </>
              ) : (
                <>
                  {select("matter", t("决策范围", "Scope"), matters)}
                  {field("target", t("生产目标", "Target"))}
                </>
              )}
              <h3>{t("生产环境", "Production")}</h3>
              <div className={css.grid}>
                {testFields(
                  environment,
                  "required",
                  target?.required,
                  !!target,
                )}
              </div>
              <h3>{t("试验环境", "Pilot")}</h3>
              <div className={css.grid}>
                {testFields(environment, "tested", target?.tested)}
              </div>
              {Array.from({ length: target?.metrics.length ?? n }, (_, i) => {
                const m = target?.metrics[i];
                return (
                  <div key={i} className={css.plan}>
                    <input type="hidden" name="metric" value={i} />
                    <div className={css.grid}>
                      {testFields(metrics, String(i), m, !!target)}
                      {m ? (
                        <>
                          <input
                            type="hidden"
                            name={i + "direction"}
                            value={m.direction}
                          />
                          {label(String(m.direction))}
                        </>
                      ) : (
                        select(
                          i + "direction",
                          t("阈值方向", "Threshold type"),
                          choices(["min", "max"]),
                        )
                      )}
                    </div>
                  </div>
                );
              })}
              {!target && (
                <div className={css.row}>
                  <button
                    type="button"
                    disabled={n >= 20}
                    onClick={() => setCount(n + 1)}
                  >
                    {t("新增指标", "Add metric")}
                  </button>
                  <button
                    type="button"
                    disabled={n === 1}
                    onClick={() => setCount(n - 1)}
                  >
                    {t("移除末项", "Remove last")}
                  </button>
                </div>
              )}
            </div>
          </>
        )}
        <label>
          {t("依据段落", "Source passage")} · v{room.source_version}
          <select
            required
            name="span"
            value={source}
            onChange={(e) => setSource(e.target.value)}
          >
            {room.spans.map((s, i) => (
              <option key={s.id} value={s.id}>
                {i + 1} · {s.text.slice(0, 60)}
              </option>
            ))}
          </select>
        </label>
        <blockquote tabIndex={0}>{sourceText}</blockquote>
        <label>
          {t("依据与说明", "Rationale")}
          <textarea name="note" minLength={2} maxLength={300} required />
        </label>
        {message && (
          <p role="alert" className={css.warn}>
            {message}
          </p>
        )}
        <div className={css.row}>
          <button
            type="submit"
            className={css.save}
            disabled={kind === "reconnect" && !mandates.length}
          >
            <CommercialIcon name="check" size={16} />
            {t("保存决策记录", "Save decision record")}
          </button>
          <button type="button" onClick={cancel}>
            {t("取消编辑", "Cancel edit")}
          </button>
        </div>
      </fieldset>
    </form>
  );
}
