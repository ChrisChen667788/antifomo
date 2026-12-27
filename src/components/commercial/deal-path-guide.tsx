import { useId, useState } from "react";
import { labels, seats, type Room } from "./r22-deals-data";
import {
  type Committee,
  type Seat,
  type JointStep,
  dependencies,
  scheduleBounds,
} from "./deal-path-model";
import css from "./r22-deals.module.css";

type Context = {
  data: Room;
  committee: Committee;
  en: boolean;
};
function language(en: boolean) {
  return {
    t: (zh: string, english: string) => (en ? english : zh),
    label: (key: string) => labels[key]?.[en ? 1 : 0] ?? key,
  };
}

const questions: Record<Seat, [string, string]> = {
  sponsor: [
    "谁能确认业务目标，并安排下次评审？",
    "Who can confirm the business goal and schedule a review?",
  ],
  economic: [
    "谁能批这笔预算，额度保留到哪天？",
    "Who can approve the budget and when does it lapse?",
  ],
  technical: [
    "谁验收接口和样本，哪一项必须复测？",
    "Who checks the interface and sample, and what requires a retest?",
  ],
  security: [
    "谁批准数据范围，哪些材料不能离开现场？",
    "Who approves data access and what must stay on site?",
  ],
  procurement: [
    "采购方要求哪种授权，最迟何时补齐？",
    "What authorization does procurement require, and by when?",
  ],
  legal: [
    "谁能确认责任边界，哪些条款还需修订？",
    "Who can confirm liability and which clauses still need edits?",
  ],
};

function issue(data: Room, committee: Committee, k: Seat, en: boolean) {
  const contact = data.ledger.seats?.[k];
  const { t } = language(en);
  if (!contact) return t("待查人选", "Contact missing");
  if (!contact.valid) return t("登记人需重新授权", "Recorder access expired");
  if (contact.stance === "veto")
    return t("先核对反对原因", "Clarify objection");
  if (!committee.paths[k].length)
    return t("引荐中断，需重核", "Recheck introduction");
  if (!committee.source(k))
    return t("找不到原文，需补证", "Check missing source");
  if (contact.stance === "concern") return t("核对顾虑", "Clarify concerns");
  if (contact.stance === "unknown") return t("核实态度", "Confirm position");
  if (committee.unconfirmed(k).length)
    return t("核实引荐人态度", "Check introducer position");
  return t("已记录支持", "Support recorded");
}

export function CommitteeReview({
  data,
  committee,
  en,
  locate,
}: Context & { locate: (k: Seat) => void }) {
  const { t, label } = language(en);
  const [expanded, setExpanded] = useState(false);
  const { vacant, paused, directAliases, source, sameAlias, dependents } =
    committee;
  const recorded = seats.filter((k) => data.ledger.seats?.[k]);
  const shared = recorded.filter(
    (k) => data.ledger.seats?.[k].valid && sameAlias(k).length,
  );
  return (
    <details
      className={css.audit}
      onToggle={(event) => setExpanded(event.currentTarget.open)}
    >
      <summary data-section="committee-audit">
        <strong>{t("联系核查", "Contact review")}</strong>
        <span>
          {t("空缺", "Missing")} {vacant.length} · {t("中断", "Unavailable")}{" "}
          {paused.length} · {t("直接联系代称", "Direct aliases")}{" "}
          {directAliases}
        </span>
      </summary>
      {expanded && (
        <>
          {shared.length > 0 && (
            <p className={css.warn}>
              {t(
                "多个角色共用代称，请核实是否一人兼任。",
                "Several roles share an alias. Check whether the same person holds them.",
              )}
            </p>
          )}
          {data.blockers.includes("single") && !data.closed && (
            <p>
              {t(
                "独立联系不足。先向发起人核对预算方的直接联系途径，转述仍按引荐登记。",
                "Independent coverage is limited. Ask the sponsor about direct access to the budget owner. Keep relayed messages as introductions.",
              )}
            </p>
          )}
          <ol>
            {seats.map((k) => {
              const entry = data.ledger.seats?.[k];
              const pos = source(k);
              const upstream = committee.paths[k].at(-2);
              const downstream = dependents(k);
              const match = entry?.valid ? sameAlias(k) : [];
              return (
                <li key={k}>
                  <button
                    type="button"
                    data-section={"review-" + k}
                    onClick={() => locate(k)}
                  >
                    <strong>{label(k)}</strong>{" "}
                    <span>{issue(data, committee, k, en)}</span>
                  </button>
                  {entry && (
                    <small>
                      {entry.alias}
                      {pos &&
                        " · " +
                          t("原文", "Source") +
                          " v" +
                          data.source_version +
                          " · ¶" +
                          pos}
                      {entry.owner && " · " + entry.owner}
                    </small>
                  )}
                  {upstream && (
                    <small>
                      {t("引荐人", "Introduced by")} · {label(upstream)} ·{" "}
                      {data.ledger.seats?.[upstream].alias} ·{" "}
                      {label(data.ledger.seats?.[upstream].stance ?? "unknown")}
                    </small>
                  )}
                  {match.length > 0 && (
                    <small>
                      {t("同代称", "Also recorded as")} ·{" "}
                      {match.map(label).join(" / ")}
                    </small>
                  )}
                  {downstream.length > 0 && (
                    <small>
                      {t("经此引荐", "Introduces")} ·{" "}
                      {downstream.map(label).join(" / ")}
                    </small>
                  )}
                  {!data.closed && <span>{questions[k][en ? 1 : 0]}</span>}
                </li>
              );
            })}
          </ol>
          <small>
            {t(
              "代称按大小写和空格合并提示。客户身份与决策权仍需本人核实。",
              "Aliases are compared ignoring case and space differences. Verify identity and decision authority separately.",
            )}
          </small>
        </>
      )}
    </details>
  );
}

export function ContactEditor({
  data,
  committee,
  en,
  seat,
}: Context & { seat: Seat }) {
  const { t, label } = language(en);
  const contact = data.ledger.seats?.[seat];
  const [alias, setAlias] = useState(contact?.alias ?? "");
  const matches = committee.sameAlias(seat, alias);
  const choices = committee.introducers(seat);
  const prior =
    contact?.via === undefined ? committee.paths[seat].at(-2) : contact.via;
  const broken =
    !!contact &&
    (!contact.valid ||
      (!committee.paths[seat].length && !prior) ||
      (!!prior && !choices.some((k) => k === prior)));
  const [via, setVia] = useState(!contact || broken ? "" : (prior ?? "direct"));
  const previous = contact && committee.source(seat);
  const impacted = committee.receiptImpact(seat);
  const repeated = useId(),
    linkHelp = useId();
  return (
    <>
      <h3>{label(seat)}</h3>
      <input type="hidden" name="seat" value={seat} />
      <p>{questions[seat][en ? 1 : 0]}</p>
      {contact && (
        <details className={css.previous}>
          <summary>
            {t("上次核对", "Prior check")} · {contact.owner ?? "—"} ·{" "}
            {previous
              ? t("原文", "Source") +
                " v" +
                data.source_version +
                " · ¶" +
                previous
              : t("原文不可用", "Source unavailable")}
          </summary>
          <p>{contact.note}</p>
          {previous && (
            <blockquote className={css.quote} tabIndex={0}>
              {data.spans[previous - 1].text}
            </blockquote>
          )}
        </details>
      )}
      <label>
        {t(
          "部门或角色代称，勿填私人联系方式",
          "Team or role alias, no personal contact details",
        )}
        <input
          name="alias"
          required
          maxLength={60}
          value={alias}
          onChange={(e) => setAlias(e.target.value)}
          aria-describedby={matches.length ? repeated : undefined}
        />
      </label>
      <small role="status" id={repeated} hidden={!matches.length}>
        {matches.length > 0 &&
          t(
            "请核对是否一人兼任，已有相同代称",
            "Check for shared responsibility. Matching alias",
          ) +
            " · " +
            matches.map(label).join(" / ")}
      </small>
      <div className={css.groups}>
        <label>
          {t("态度", "Position")}
          <select name="stance" defaultValue={contact?.stance ?? "unknown"}>
            {["unknown", "backing", "concern", "veto"].map((v) => (
              <option key={v} value={v}>
                {label(v)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("引荐人", "Introduction via")}
          <select
            name="via"
            required
            value={via}
            aria-describedby={linkHelp}
            onChange={(e) => setVia(e.target.value)}
          >
            {(!contact || broken) && (
              <option value="" disabled>
                {!contact
                  ? t("请选择联系途径", "Choose how you made contact")
                  : t(
                      "原路径已失效，请重选",
                      "Prior route unavailable. Choose again",
                    )}
              </option>
            )}
            <option value="direct">{t("直接联系", "Direct contact")}</option>
            {choices.map((k) => (
              <option key={k} value={k}>
                {label(k)} · {data.ledger.seats?.[k].alias}
              </option>
            ))}
          </select>
        </label>
      </div>
      <small
        id={linkHelp}
        className={!via ? css.warn : undefined}
        role="status"
      >
        {!via && !contact
          ? t(
              "仅在确认接触方式后选择。尚未确认时，请先核实。",
              "Confirm how the team made contact before saving.",
            )
          : !via
            ? t(
                "原路径已不可用。请重新核实，系统不会自动改为直接联系。",
                "The prior route is unavailable. Confirm the route before saving. Direct access cannot be assumed.",
              )
            : via === "direct"
              ? t(
                  "仅在团队已直接接触对方时登记直接联系。",
                  "Select direct contact only if the team has reached this person directly.",
                )
              : t("经由", "Via") +
                " " +
                committee.paths[via as Seat]
                  .map((k) => data.ledger.seats?.[k].alias)
                  .join(" → ")}
      </small>
      {impacted.length > 0 && (
        <details className={css.previous}>
          <summary>
            {t(
              "保存后需复查的回执与后续行动",
              "Receipts and dependent actions to recheck",
            )}{" "}
            · {impacted.length}
          </summary>
          <ul>
            {impacted.map((s) => (
              <li key={s.id}>
                {s.note} · {label(s.seat)} · {s.owner ?? "—"}
              </li>
            ))}
          </ul>
          <small>
            {t(
              "保存后按项目最新状态核对，不会自动替换回执。",
              "Recheck the refreshed plan. No receipt is replaced automatically.",
            )}
          </small>
        </details>
      )}
    </>
  );
}

export function StepChain({
  steps,
  item,
  en,
  locate,
}: {
  steps: JointStep[];
  item: JointStep;
  en: boolean;
  locate: (id: string) => void;
}) {
  const { t, label } = language(en);
  const { chain, incomplete } = dependencies(steps, item);
  if (incomplete)
    return (
      <small className={css.warn}>
        {t(
          "前置记录不完整，请重新读取计划。",
          "The dependency chain is incomplete. Reload the plan.",
        )}
      </small>
    );
  if (!chain.length) return null;
  const firstOpen = chain.find((s) => s.state !== "done");
  return (
    <details className={css.previous}>
      <summary>
        {t("追溯前置行动", "Trace dependencies")} · {chain.length}
        {firstOpen && " · " + t("先处理", "First open") + " " + firstOpen.note}
      </summary>
      <ol className={css.stepTrail}>
        {chain.map((row) => (
          <li key={row.id}>
            <button type="button" onClick={() => locate(row.id)}>
              <b>{row.note}</b> · {label(row.state)} · {row.owner ?? "—"}
            </button>
          </li>
        ))}
      </ol>
    </details>
  );
}

export function ScheduleGuide({
  steps,
  item,
  en,
  date,
}: {
  steps: JointStep[];
  item: JointStep;
  en: boolean;
  date: (iso: string) => string;
}) {
  const { t } = language(en);
  const { parent, children, firstChild } = scheduleBounds(steps, item);
  return (
    <div className={css.dates}>
      {parent && (
        <p>
          {t("须晚于前置", "After prerequisite")} · {date(parent.due)} ·{" "}
          {parent.note}
        </p>
      )}
      {firstChild && (
        <p>
          {t("须早于最早的后续行动", "Before earliest dependent action")} ·{" "}
          {date(firstChild.due)} · {firstChild.note}
        </p>
      )}
      {children.length > 1 && (
        <details>
          <summary>
            {t("直接依赖此项的行动", "Direct dependents")} · {children.length}
          </summary>
          <ul>
            {children.map((s) => (
              <li key={s.id}>
                {date(s.due)} · {s.note} · {s.owner ?? "—"}
              </li>
            ))}
          </ul>
        </details>
      )}
      {item.receipt && (
        <p className={css.warn}>
          {t(
            "改期将移除本项原有回执，请先核实原因。",
            "Rescheduling removes this action’s receipt. Confirm the reason first.",
          )}
        </p>
      )}
      <small>
        {t("改期次数", "Reschedules")} {item.moves.length} / 20
      </small>
    </div>
  );
}
