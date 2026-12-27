"use client";
import { useId, useState, type ReactNode } from "react";
import { CommercialIcon } from "./icons";
import { labels, type Room } from "./r22-deals-data";
import { terms, type DecisionView } from "./v3-deals-data";
import css from "./r37-decision.module.css";

type Person = DecisionView["people"][number];
type Access = Pick<DecisionView, "routes" | "limited">;
type I18n = (zh: string, en: string) => string;

// "paths" contains at most two examples per destination. Only "shared"
// is computed over ALL known paths by the authorised backend traversal.
function dependencies(
  people: Person[],
  visible: Set<string>,
  access: Access,
  excluded?: string,
) {
  if (access.limited) return [];
  const active = people.filter((p) => p.active && p.id !== excluded);
  const bySource = new Map<string, Person[]>();
  for (const person of active) {
    if (!visible.has(person.id)) continue;
    const route = access.routes[person.id];
    if (!route || route.independent !== 1) continue;
    for (const source of new Set(route.shared)) {
      if (source === person.id) continue;
      const targets = bySource.get(source) ?? [];
      targets.push(person);
      bySource.set(source, targets);
    }
  }
  return active
    .filter((p) => bySource.has(p.id))
    .map((source) => ({ source, targets: bySource.get(source.id)! }))
    .sort((a, b) => b.targets.length - a.targets.length);
}

export function IntroductionMap({
  people,
  visible,
  access,
  excluded,
  english,
  locate,
  reset,
  children,
}: {
  people: Person[];
  visible: Set<string>;
  access: Access;
  excluded?: string;
  english: boolean;
  locate: (origin: HTMLButtonElement, id: string) => void;
  reset: () => void;
  children: ReactNode;
}) {
  const [expanded, setExpanded] = useState(false);
  const [selected, select] = useState("");
  const id = useId();
  const t: I18n = (zh, en) => (english ? en : zh);
  const groups = dependencies(people, visible, access, excluded);
  if (!groups.length) return children;
  const { source, targets } =
    groups.find((r) => r.source.id === selected) ?? groups[0];
  const name = (p: Person) => p.alias + " · #" + (people.indexOf(p) + 1);
  const roles = (p: Person) =>
    p.seats.map((seat) => terms[seat]?.[english ? 1 : 0] ?? seat).join(" · ");
  return (
    <div className={css.map} data-dependency-map="">
      {children}
      <button
        type="button"
        className={css.toggle}
        aria-expanded={expanded}
        aria-controls={id}
        onClick={() => {
          reset();
          setExpanded(!expanded);
        }}
      >
        <CommercialIcon name="network" size={16} />
        {t("引荐依赖图", "Referral map")}
        <CommercialIcon name="chevron" size={14} />
      </button>
      <div id={id} hidden={!expanded} className={css.plot}>
        {expanded && (
          <>
            <div className={css.key}>
              {groups.length === 1 ? (
                <strong>
                  {t("关键引荐人", "Key introducer")} · {targets.length}
                  {t(
                    " 人依赖",
                    targets.length === 1 ? " dependent" : " dependents",
                  )}
                </strong>
              ) : (
                <label>
                  {t("关键引荐人", "Key introducer")}
                  <select
                    value={source.id}
                    onChange={(e) => {
                      reset();
                      select(e.target.value);
                    }}
                  >
                    {groups.map(({ source: parent, targets: dependents }) => (
                      <option value={parent.id} key={parent.id}>
                        {name(parent)} · {dependents.length}
                        {t(
                          " 人依赖",
                          dependents.length === 1
                            ? " dependent"
                            : " dependents",
                        )}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <p>
                {t(
                  "已知路径都经过此人，也可能有其他引荐人。",
                  "All known paths go through this person, sometimes via others.",
                )}
              </p>
            </div>
            <div className={css.branch} data-dependency-branch="">
              <div className={css.hub}>
                <span>{roles(source)}</span>
                {visible.has(source.id) ? (
                  <button
                    type="button"
                    onClick={(e) => locate(e.currentTarget, source.id)}
                  >
                    <bdi>{name(source)}</bdi>{" "}
                    <CommercialIcon name="arrow" size={14} />
                  </button>
                ) : (
                  <strong>
                    {name(source)} · {t("其他单位", "Other organisation")}
                  </strong>
                )}
              </div>
              <ul
                aria-label={t(
                  "依赖此人的联系人",
                  "Contacts depending on this person",
                )}
              >
                {targets.map((p) => (
                  <li key={p.id}>
                    <button
                      type="button"
                      data-dependency-target=""
                      onClick={(e) => locate(e.currentTarget, p.id)}
                    >
                      <span>
                        <bdi>{name(p)}</bdi>
                      </span>
                      <span>{roles(p)}</span>
                      <CommercialIcon name="arrow" size={14} />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export function ForecastPath({
  room,
  english,
  date,
  checks,
}: {
  room: Room;
  english: boolean;
  date: (iso: string) => string;
  checks: () => void;
}) {
  const { forecast, history = [] } = room.ledger;
  if (!forecast) return null;
  const t: I18n = (zh, en) => (english ? en : zh);
  const label = (key: string) => labels[key]?.[english ? 1 : 0] ?? key;
  const last = history.at(-1);
  const slipped = history.filter((h) => h.slipped).length;
  const showPath = !room.closed && !room.changed;
  return (
    <div className={css.forecast}>
      <div className={css.close}>
        <span>
          {forecast.current && showPath
            ? t("预计成交", "Expected close")
            : t("上次填报", "Last submission")}
        </span>
        <strong>
          {label(forecast.category)} · {date(forecast.closes)}
        </strong>
      </div>
      {showPath && (
        <ol
          className={css.ladder}
          data-forecast-ladder=""
          aria-label={t(
            "内部预测档位与申报条件",
            "Internal forecast categories and eligibility",
          )}
        >
          {["pipeline", "best_case", "commit"].map((key) => {
            // Read eligibility directly. Never infer a probability, promotion
            // or authority to issue a customer-facing commitment.
            const eligible = room.categories.includes(key);
            const current =
              eligible && forecast.current && forecast.category === key;
            return (
              <li
                key={key}
                aria-current={current ? "true" : undefined}
                data-eligible={eligible}
              >
                <strong>{label(key)}</strong>
                <span>
                  {current
                    ? t("已报", "Submitted")
                    : eligible
                      ? t("符合条件", "Eligible")
                      : t("条件未齐", "Unavailable")}
                </span>
              </li>
            );
          })}
        </ol>
      )}
      {showPath && room.blockers.length > 0 && (
        <button type="button" className={css.checks} onClick={checks}>
          <CommercialIcon name="warning" size={15} />
          {t("查看内部承诺前的待办", "Review outstanding commit checks")} ·{" "}
          {room.blockers.length}
          <CommercialIcon name="return" size={14} />
        </button>
      )}
      {last && (
        <div className={css.previous} data-slipped={last.slipped}>
          <span>
            {t("上期", "Previous")} · {label(last.category)} ·{" "}
            {date(last.closes)}
          </span>
          {last.slipped && (
            <strong>
              <CommercialIcon name="clock" size={14} />
              {t("较上期推迟", "Later than previous")}
            </strong>
          )}
          {history.length > 1 && (
            <span>
              {t("近", "Last ")}
              {history.length}
              {t(" 次调整中延期 ", " revisions · delayed ")}
              {slipped}
              {t(" 次", slipped === 1 ? " time" : " times")}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
