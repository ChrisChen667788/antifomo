"use client";
import { useState, useEffect, useCallback, useRef } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { scopedMemoryApi } from "@/lib/api/commercial-memory";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { CommercialIcon, type CommercialIconName } from "./icons";
import ui from "./r21-learning.module.css";
import { readCard } from "./skill-field";
import { useTask } from "./r21-work";
import { useIdempotency } from "./use-commercial-action";
import type { TeamPanelProps } from "./r21-shared";

const jobs = {
  sales: [
    "销售",
    "Sales",
    "重新确认客户发起人和决策日期。",
    "Reconfirm the customer sponsor and decision date.",
  ],
  sa: [
    "售前",
    "Presales",
    "将资格逐项对到原文。另列尚缺的证据。",
    "Match each requirement to an excerpt. List missing evidence.",
  ],
  legal: [
    "法务",
    "Legal",
    "核实例外适用的条款、边界与有效期。",
    "Verify the exact clause, scope and expiry of each exception.",
  ],
  finance: [
    "财务",
    "Finance",
    "核实币种、付款条件和触发凭证。",
    "Check the currency, payment terms and required proof.",
  ],
  delivery: [
    "交付",
    "Delivery",
    "核实客户准备事项、排除项和验收标准。",
    "Verify customer obligations, exclusions and acceptance criteria.",
  ],
  service: [
    "服务",
    "Service",
    "接班前核实工单等级、剩余时间和前班责任。",
    "Check the service level, time remaining and current owner before accepting.",
  ],
  manager: [
    "负责人",
    "Manager",
    "逐项复核授权岗位、审批版本和签发范围。",
    "Verify each authorised reviewer, revision and release scope.",
  ],
};
const impact = {
  prevented_rework: ["避免返工", "Avoided rework"],
  no_change: ["未见变化", "No change"],
  needs_revision: ["需要修订", "Needs revision"],
};
const status = {
  pending: ["待独立复核", "Awaiting review"],
  approved: ["已复核", "Reviewed"],
  withdrawn: ["已撤回", "Withdrawn"],
};
const handoffs = {
  none: ["未交接", "No handoff"],
  offered: ["待接手", "Pending handoff"],
  accepted: ["已接手", "Accepted"],
  returned: ["已退回", "Returned"],
};
type Job = keyof typeof jobs;
type Outcome = {
  issued: boolean;
  handoff: keyof typeof handoffs;
  signed: boolean;
  paid: boolean;
  service: boolean;
};
type Summary = {
  revision: number;
  jobs: Job[];
  proposal_revision: number;
  source_revision: string;
  source_version: number;
  can_record: boolean;
  result: Outcome;
  entries: {
    id: string;
    job: Job;
    impact: keyof typeof impact;
    status: keyof typeof status;
    result: Outcome;
    proposal_revision: number;
    valid: boolean;
    with_procedure: boolean;
    may_approve: boolean;
    may_withdraw: boolean;
  }[];
  patterns: Partial<Record<Job, Record<keyof typeof impact, number>>>;
};
type Cards = ReturnType<typeof readCard>;
export function LearningPanel(p: TeamPanelProps) {
  const { lang, token, opportunity: o } = p,
    i = lang === "en" ? 1 : 0;
  const t = (zh: string, en: string) => (i ? en : zh);
  const url = projectPath(o.id) + "/lessons";
  const [data, set] = useState<Summary>(),
    [job, select] = useState<Job>();
  const [pool, populate] = useState<{
    cards: Cards;
    next?: number | null;
    index?: number;
  }>();
  const [selected, choose] = useState<keyof typeof impact>();
  const key = useIdempotency(),
    epoch = useRef(0);
  const { busy, run, error } = useTask(p);
  const refresh = useCallback(async () => {
    const result = await run(() => commercialRequest<Summary>(url, token));
    if (result) set(result);
  }, [url, token, run]);
  useEffect(() => {
    let live = true;
    void Promise.resolve().then(() => {
      if (live) void refresh();
    });
    return () => {
      live = false;
    };
  }, [refresh]);
  useEffect(() => {
    function clear() {
      epoch.current++;
      populate(undefined);
    }
    document.addEventListener("visibilitychange", clear);
    window.addEventListener("pagehide", clear);
    const end = pool?.cards.length
      ? Math.min(...pool.cards.map((x) => x.deadline))
      : undefined;
    const timer = end
      ? window.setTimeout(clear, Math.max(0, end - performance.now()))
      : undefined;
    return () => {
      document.removeEventListener("visibilitychange", clear);
      window.removeEventListener("pagehide", clear);
      clearTimeout(timer);
    };
  }, [pool]);
  const target = data?.jobs.find((j) => j === job) ?? data?.jobs[0];
  const counts = target && data?.patterns[target];
  const card = pool?.index !== undefined ? pool.cards[pool.index] : undefined;
  async function lookup(offset = 0) {
    const mark = ++epoch.current;
    const start = performance.now();
    populate(undefined);
    const page = await run(() =>
      scopedMemoryApi(o.id).list(token, o.space_id, offset),
    );
    if (page && !document.hidden && mark === epoch.current)
      populate({
        cards: page.items
          .filter((r) => r.destination === "local")
          .flatMap((row) =>
            readCard(row, { project: p, opportunity: o.id }, start),
          ),
        next: page.next_offset,
      });
  }
  async function save(body: Record<string, unknown>) {
    if (!data || document.hidden) return;
    if (card && card.deadline <= performance.now()) {
      populate(undefined);
      return;
    }
    const fields = { ...body, expected_revision: data.revision };
    const result = await run(() =>
      commercialRequest<Summary>(
        url,
        token,
        sendJSON({ ...fields, idempotency_key: key(fields) }),
      ),
    );
    if (result) {
      set(result);
      choose(undefined);
      populate(undefined);
    }
  }
  function trail(r: Outcome) {
    const facts: [CommercialIconName, string, boolean, boolean?][] = [
      [
        "review",
        r.issued
          ? t("签发有效", "Release current")
          : t("无有效签发", "No current release"),
        r.issued,
      ],
      [
        "handoff",
        handoffs[r.handoff][i],
        r.handoff === "accepted",
        r.handoff === "returned",
      ],
      [
        "edit",
        r.signed ? t("已签字", "Signed") : t("未签字", "Not signed"),
        r.signed,
      ],
      [
        "business",
        r.paid ? t("已付款", "Paid") : t("未付款", "Not paid"),
        r.paid,
      ],
    ];
    if (r.service)
      facts.push(["ticket", t("有服务工单", "Service case opened"), false]);
    return (
      <ul className={ui.facts} aria-label={t("项目结果", "Project outcomes")}>
        {facts.map(([icon, text, complete, returned]) => (
          <li
            key={icon}
            data-state={
              returned ? "returned" : complete ? "confirmed" : undefined
            }
          >
            <CommercialIcon name={icon} size={17} />
            {text}
          </li>
        ))}
      </ul>
    );
  }
  return (
    <>
      <article>
        <div className="r21-line">
          <div className={ui.heading}>
            <h2>{t("岗位复盘", "Role review")}</h2>
            {data && (
              <span className="r21-muted">
                {t("原文", "Source")} v{data.source_version} ·{" "}
                {t("承诺记录", "Commitment record")} v{data.proposal_revision}
              </span>
            )}
          </div>
          <button
            disabled={busy}
            onClick={() => {
              set(undefined);
              void refresh();
            }}
          >
            <CommercialIcon name="refresh" size={15} />
            {t("刷新", "Refresh")}
          </button>
        </div>
        {error}
        {data && trail(data.result)}
      </article>
      {data && target && (
        <article>
          <div className={ui.role}>
            <label>
              {t("以哪个岗位复盘", "Review as")}
              <select
                value={target}
                disabled={busy}
                onChange={(e) => {
                  select(e.target.value as Job);
                  choose(undefined);
                  populate(undefined);
                }}
              >
                {data.jobs.map((r) => (
                  <option key={r} value={r}>
                    {jobs[r][i]}
                  </option>
                ))}
              </select>
            </label>
            <div className={ui.suggestion}>
              <span>{t("本次核查重点", "What to check")}</span>
              <strong>{jobs[target][2 + i]}</strong>
            </div>
          </div>
          <div className={ui.related}>
            <h3>{t("其他项目的同岗经验", "Same role across projects")}</h3>
            <p>
              {counts
                ? Object.entries(counts)
                    .map(
                      ([k, n]) => impact[k as keyof typeof impact][i] + " " + n,
                    )
                    .join(" · ")
                : t(
                    "其他可读项目暂无经复核的同岗记录。",
                    "No reviewed observations from this role in other accessible projects.",
                  )}
            </p>
            <details>
              <summary>
                {t("统计范围与复核方式", "Scope and review criteria")}
              </summary>
              <p className="r21-muted">
                {t(
                  "按最近更新的 30 个其他项目复盘簿统计。效果由岗位人员反馈，独立复核后计入，不代表实际节省工时。",
                  "Counts cover up to 30 recent project logs. Outcomes are self-reported and independently reviewed. Time savings are unmeasured.",
                )}
              </p>
            </details>
          </div>
          <button
            className={ui.lookup}
            disabled={busy}
            onClick={() => void lookup()}
          >
            <CommercialIcon name="memory" size={16} />
            {t("查本项目本地操作卡", "Find local project playbooks")}
          </button>
          {pool && (
            <>
              <p className="r21-muted">
                {t(
                  "只显示当前可读、已复核的项目操作卡，最多显示 25 秒。",
                  "Reviewed project procedures are visible for up to 25 seconds.",
                )}
              </p>
              {!pool.cards.length && (
                <p>
                  {t(
                    "本页没有适用的本地操作卡。",
                    "No eligible local procedures on this page.",
                  )}
                </p>
              )}
              {pool.cards.map((x, n) => (
                <label key={x.pin.memory_id}>
                  <span>
                    <input
                      type="checkbox"
                      checked={n === pool.index}
                      onChange={(e) =>
                        populate({
                          ...pool,
                          index: e.target.checked ? n : undefined,
                        })
                      }
                    />{" "}
                    {x.fields.role} · {x.fields.applies}
                  </span>
                  <span>{x.fields.steps}</span>
                  <span>
                    {t("停用条件", "Stop when")} · {x.fields.stop}
                  </span>
                </label>
              ))}
              {pool.next != null && (
                <button disabled={busy} onClick={() => void lookup(pool.next!)}>
                  {t("下一页", "Next page")}
                </button>
              )}
            </>
          )}
          {data.can_record &&
          !data.entries.some(
            (e) =>
              e.job === target &&
              e.status !== "withdrawn" &&
              e.proposal_revision === data.proposal_revision,
          ) ? (
            <>
              <label>
                {t("本次核查效果", "Outcome of this check")}
                <select
                  value={selected ?? ""}
                  onChange={(e) =>
                    choose(e.target.value as keyof typeof impact)
                  }
                >
                  <option value="">{t("请选择", "Choose outcome")}</option>
                  {Object.entries(impact).map(([k, pair]) => (
                    <option key={k} value={k}>
                      {pair[i]}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="primary"
                disabled={busy || !selected}
                onClick={() =>
                  void save({
                    action: "observe",
                    job: target,
                    impact: selected,
                    proposal_revision: data.proposal_revision,
                    source_revision: data.source_revision,
                    procedure: card?.pin,
                  })
                }
              >
                {card
                  ? t(
                      "关联操作卡并提交复核",
                      "Link procedure and request review",
                    )
                  : t("提交岗位复核", "Request role review")}
              </button>
            </>
          ) : (
            !data.can_record && (
              <p className={ui.hint}>
                {t(
                  "有退回意见或交接记录后可复盘。失效的承诺需先重审。",
                  "Record outcomes after a return or handoff. Renew stale commitments first.",
                )}
              </p>
            )
          )}
        </article>
      )}
      {data?.entries.map((e) => (
        <article key={e.id}>
          <strong>
            v{e.proposal_revision} · {jobs[e.job][i]} · {impact[e.impact][i]} ·{" "}
            {status[e.status][i]}
          </strong>
          {trail(e.result)}
          {e.with_procedure && (
            <p>{t("已关联项目操作卡", "Project procedure linked")}</p>
          )}
          {!e.valid && (
            <p>
              {t(
                "依据或授权已变化，不计入统计。",
                "Evidence or authority changed. Excluded from totals.",
              )}
            </p>
          )}
          {e.may_approve && (
            <button
              disabled={busy}
              onClick={() => void save({ action: "approve", entry: e.id })}
            >
              {t("确认复核", "Approve observation")}
            </button>
          )}
          {e.may_withdraw && (
            <button
              disabled={busy}
              onClick={() => void save({ action: "withdraw", entry: e.id })}
            >
              {t("撤回记录", "Withdraw observation")}
            </button>
          )}
        </article>
      ))}
    </>
  );
}
