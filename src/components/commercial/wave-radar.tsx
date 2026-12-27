"use client";
import { useState, useEffect, useRef } from "react";
import { Disclosure } from "./r8-radar-ui";
import {
  canEdit,
  canReview,
  buttonClass,
  fieldClass,
  secondaryClass,
} from "./ui";
import type { IntelligenceProps } from "./source-panels";
import {
  Pending,
  useRadar,
  type Panel,
  type Translate,
} from "./wave-radar-request";
import { WaveQueue } from "./wave-radar-queue";
import css from "./wave-radar.module.css";

type Citation = {
  number: string;
  language: string;
  title: string;
  alignment?: string;
  fields?: string[];
};
type Evidence = {
  criterion: string;
  kind: string;
  issues: string[];
  chains: {
    windows: { start: string; expires: string }[];
    uncovered: string[];
  }[];
  excluded: { expires: string; issues: string[] }[];
};
type Dossier = {
  status: string;
  blockers: string[];
  originals: Citation[];
  translations: Citation[];
  corrections: {
    notice: string;
    parent: string | null;
    sections: string[];
    issues: string[];
    documents_need_review: boolean;
  }[];
  unreviewed_lots: string[];
  lots: {
    lot: string;
    issues: string[];
    previous_deadline: string | null;
    candidate_deadline: string | null;
    candidate_team_time: string | null;
    checks: {
      task: string;
      appointment: string;
      proposed: string | null;
      state: string;
    }[];
    bidders: { bidder: string; criteria: Evidence[] }[];
  }[];
};
function Amendments(props: Panel) {
  const { t } = props;
  const request = useRadar(props);
  const [report, show] = useState<Dossier>();
  const [reading, setReading] = useState(false);
  const plan = useRef<HTMLInputElement>(null);
  const docs = useRef<HTMLInputElement>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  function clear() {
    show(undefined);
    request.setError("");
  }
  async function review() {
    clear();
    const file = plan.current?.files?.[0];
    const files = Array.from(docs.current?.files ?? []);
    const error = t(
      "请核对文件类型、大小及 JSON 格式。",
      "Check file sizes, formats and JSON.",
    );
    if (
      !file ||
      !files.length ||
      file.size > 900000 ||
      files.length > 40 ||
      files.some((f) => f.size > 180000) ||
      files.reduce((s, f) => s + f.size, 0) > 900000
    ) {
      request.setError(error);
      return;
    }
    setReading(true);
    try {
      const plan = JSON.parse(await file.text());
      const xml = await Promise.all(
        files.map(async (f) =>
          new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(
            await f.arrayBuffer(),
          ),
        ),
      );
      if (mounted.current && !document.hidden)
        await request.run<Dossier>(
          "dossier",
          { files: xml, plan },
          show,
          clearReport,
        );
    } catch {
      request.setError(error);
    } finally {
      setReading(false);
    }
  }
  function clearReport() {
    show(undefined);
  }
  const issue: Record<string, string> = {
    translation_conflict: t("译文与原文冲突", "Translation conflict"),
    correction_unresolved: t("更正关系待核实", "Unresolved correction"),
    future_publication: t("公告尚未发布", "Future publication"),
    missing_evidence: t("证明缺失", "Missing evidence"),
    coverage_gap: t("有效期未覆盖", "Coverage gap"),
    milestones_unresolved: t("节点待确认", "Unresolved milestones"),
    review_change: t("需确认改期", "Check schedule"),
    past_proposal: t("候选时间已过", "Proposed time has passed"),
  };
  const flags = (items: string[]) =>
    items.map((x) => issue[x] || x).join(" · ");
  return (
    <Pending {...request} busy={reading || request.busy} t={t}>
      <p>
        {t(
          "选择已授权的复核计划与对应原文、译文和更正文件。只在当前服务解析，不写入项目，不改预约。",
          "Select an authorised plan, originals, translations and amendments. Parsed on this server without changing project data or appointments.",
        )}
      </p>
      <label>
        {t("复核计划", "Plan")} · JSON
        <input type="file" accept=".json" ref={plan} onChange={clear} />
      </label>
      <label>
        TED ContractNotice · XML · UTF-8
        <input type="file" multiple accept=".xml" ref={docs} onChange={clear} />
      </label>
      <small>
        {t(
          "最多 40 份 XML，单份 180 KB，合计 900 KB。",
          "Up to 40 XML files, 180 KB each and 900 KB total.",
        )}
      </small>
      <button type="button" className={buttonClass} onClick={review}>
        {t("核对公告与标包", "Check notices and lots")}
      </button>
      {report && (
        <>
          <strong role="status" data-warn={!!report.blockers.length}>
            {report.blockers.length
              ? flags(report.blockers)
              : t(
                  "待人工确认，不能据此认定投标资格",
                  "Manual confirmation required. No bid eligibility decision.",
                )}
          </strong>
          {[...report.originals, ...report.translations].map((r) => (
            <article key={r.number + r.language} className={css.line}>
              <small>
                {r.alignment ? t("译文", "Translation") : t("原文", "Original")}{" "}
                · {r.language} · {r.number}
              </small>
              {r.title}
              {r.alignment && (
                <strong data-warn={r.alignment === "conflict"}>
                  {r.alignment === "conflict"
                    ? t("冲突", "Conflict") + " · " + r.fields?.join(", ")
                    : t("候选对齐", "Candidate match")}
                </strong>
              )}
            </article>
          ))}
          {report.corrections.map((r) => (
            <p key={r.notice}>
              {r.parent || t("未关联", "Unlinked")} → {r.notice} ·{" "}
              {r.sections.join(", ")} {flags(r.issues)}{" "}
              {r.documents_need_review && t("请复核附件", "Review attachments")}
            </p>
          ))}
          {!!report.unreviewed_lots.length && (
            <p>
              {t("未核标包", "Unchecked lots")} ·{" "}
              {report.unreviewed_lots.join(", ")}
            </p>
          )}
          {report.lots.map((r) => (
            <details key={r.lot}>
              <summary>
                {t("标包", "Lot")} · {r.lot} {flags(r.issues)}
              </summary>
              <div className={css.box}>
                <p>
                  {t("原截止 → 候选截止", "Original → candidate deadline")}
                  <br />
                  {r.previous_deadline || "—"} → {r.candidate_deadline || "—"}
                </p>
                <strong>
                  {t("团队时间", "Team time")} · {r.candidate_team_time || "—"}
                </strong>
                {r.checks.map((x, i) => (
                  <p key={i}>
                    {x.task} · {flags([x.state])}
                    <br />
                    {x.appointment} → {x.proposed || "—"}
                  </p>
                ))}
                {r.bidders.map((b) => (
                  <section key={b.bidder} className={css.line}>
                    <strong>
                      {t("投标主体", "Bidder")} · {b.bidder}
                    </strong>
                    {b.criteria.map((c, i) => (
                      <div key={i}>
                        {c.criterion} · {c.kind} ·{" "}
                        {flags(c.issues) ||
                          t(
                            "日期覆盖，仍需复核",
                            "Dates covered, check evidence",
                          )}
                        {c.chains.map((a, k) => (
                          <div key={k}>
                            {a.windows.map((w, j) => (
                              <small key={j}>
                                {w.start} → {w.expires}
                              </small>
                            ))}
                            {!!a.uncovered.length && (
                              <small>
                                {t("缺口", "Gaps")} · {flags(a.uncovered)}
                              </small>
                            )}
                          </div>
                        ))}
                        {c.excluded.map((e, k) => (
                          <small key={k}>
                            {t("未计入", "Excluded")} · {e.expires} ·{" "}
                            {flags(e.issues)}
                          </small>
                        ))}
                      </div>
                    ))}
                  </section>
                ))}
              </div>
            </details>
          ))}
        </>
      )}
    </Pending>
  );
}
type Source = { id: string; revision_id: string; title: string; url: string };
type Check = {
  state: string;
  observed: string | null;
  expected: string;
  review: boolean;
  checked_at: string;
  checked_url: string;
};
function Recheck(props: Panel) {
  const { t } = props;
  const request = useRadar(props);
  const [sources, set] = useState<Source[]>();
  const [selected, choose] = useState("");
  const [link, input] = useState("");
  const [report, show] = useState<Check>();
  const [ok, consent] = useState(false);
  function reset() {
    consent(false);
    show(undefined);
  }
  function clear() {
    reset();
    set(undefined);
    choose("");
    input("");
  }
  const source = sources?.find((s) => s.id === selected);
  const statuses: Record<string, string> = {
    same: t("正文一致", "Body unchanged"),
    changed: t("正文变化", "Body changed"),
    unavailable: t("公告失联", "Source unavailable"),
    unreadable: t("无法解析正文", "Body unreadable"),
  };
  return (
    <Pending {...request} t={t}>
      <button
        type="button"
        className={secondaryClass}
        onClick={() => {
          clear();
          request.run<{ sources: Source[] }>(
            "sources",
            {},
            (d) => set(d.sources),
            clear,
          );
        }}
      >
        {t("读取近期授权公告", "Load recent authorised notices")}
      </button>
      {sources &&
        (!sources.length ? (
          <p>
            {t(
              "暂无可复核的中国政府采购网公开招标公告。",
              "No accessible CCGP invitation notices.",
            )}
          </p>
        ) : (
          <>
            <label>
              {t("原公告", "Original notice")}
              <select
                className={fieldClass}
                value={selected}
                onChange={(e) => {
                  reset();
                  choose(e.currentTarget.value);
                  input("");
                }}
              >
                <option value="">{t("请选择", "Select")}</option>
                {sources.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.title}
                  </option>
                ))}
              </select>
            </label>
            {source && (
              <>
                <small>{source.url}</small>
                <label>
                  {t(
                    "迁移候选地址（留空核对原址）",
                    "New URL (leave blank for original)",
                  )}
                  <input
                    type="url"
                    maxLength={200}
                    className={fieldClass}
                    value={link}
                    onChange={(e) => {
                      reset();
                      input(e.currentTarget.value);
                    }}
                  />
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={ok}
                    onChange={(e) => consent(e.currentTarget.checked)}
                  />
                  {t(
                    "允许访问上述授权栏目，核对正文。不自动换绑。",
                    "Allow this public source check. It will not replace the original.",
                  )}
                </label>
                <button
                  type="button"
                  className={buttonClass}
                  disabled={!ok}
                  onClick={() => {
                    reset();
                    request.run<Check>(
                      "recheck",
                      {
                        signal_id: source.id,
                        revision_id: source.revision_id,
                        confirmed: true,
                        candidate: link.trim() || null,
                      },
                      show,
                      clear,
                    );
                  }}
                >
                  {t("核对来源", "Check source")}
                </button>
                {report && (
                  <article className={css.box}>
                    <strong role="status">
                      {statuses[report.state]} ·{" "}
                      {report.review
                        ? t("请人工核实", "Manual check required")
                        : t("原址未变", "Original verified")}
                    </strong>
                    <small>
                      {report.checked_at} · {report.checked_url}
                    </small>
                    <small>
                      SHA-256 · {report.expected} → {report.observed || "—"}
                    </small>
                  </article>
                )}
              </>
            )}
          </>
        ))}
    </Pending>
  );
}
type Trial = {
  id: string;
  date: string;
  track: string;
  name: string;
  ready: boolean;
  sample_size: number;
};
type Summary = {
  valid: number;
  false_positive: number;
  false_negative: number;
  minutes: number;
  minutes_per_valid: number | null;
  cny: string;
  cny_per_valid: string | null;
};
type Compared = Trial & {
  excluded: number;
  complete: boolean;
  old: Summary;
  new: Summary;
};
function Cost(props: Panel) {
  const { t } = props;
  const request = useRadar(props);
  const [trials, set] = useState<Trial[]>();
  const [selected, select] = useState<string[]>([]);
  const [result, show] = useState<Compared[]>();
  const [hour, rate] = useState("120");
  const [unit, price] = useState("0.20");
  const day = trials?.find((x) => selected.includes(x.id))?.date;
  function clear() {
    select([]);
    show(undefined);
    set(undefined);
  }
  return (
    <Pending {...request} t={t}>
      <p>
        {t(
          "使用赛道规则试验的双人盲评，按北京时间同一采集日分别测算。未完成和争议样本不可比较。",
          "Use two independent reviews from rule trials collected on the same day in Beijing. Incomplete trials and disputes are excluded.",
        )}
      </p>
      <button
        type="button"
        className={secondaryClass}
        onClick={() => {
          clear();
          request.run<{ trials: Trial[] }>(
            "trials",
            {},
            (d) => set(d.trials),
            clear,
          );
        }}
      >
        {t("读取近期盲评", "Load recent trials")}
      </button>
      {trials &&
        (!trials.length ? (
          <p>
            {t(
              "请先完成单日覆盖清单和规则试验。",
              "Start with a single-day coverage manifest and a rule trial.",
            )}
          </p>
        ) : (
          <>
            {trials.map((x) => (
              <label key={x.id}>
                <input
                  type="checkbox"
                  disabled={
                    !x.ready ||
                    (!!day && day !== x.date) ||
                    (selected.length >= 6 && !selected.includes(x.id))
                  }
                  checked={selected.includes(x.id)}
                  onChange={(e) => {
                    show(undefined);
                    select(
                      e.currentTarget.checked
                        ? [...selected, x.id]
                        : selected.filter((id) => id !== x.id),
                    );
                  }}
                />
                <span>
                  {x.date} · {x.name} · {x.track} · {x.sample_size}{" "}
                  {t("条", "samples")} ·{" "}
                  {x.ready ? t("已评", "Reviewed") : t("待双人复核", "Pending")}
                </span>
              </label>
            ))}
            <div className={css.grid}>
              <label>
                {t("人工成本（元/小时）", "Review cost (CNY/hour)")}
                <input
                  type="number"
                  className={fieldClass}
                  value={hour}
                  onChange={(e) => {
                    rate(e.currentTarget.value);
                    show(undefined);
                  }}
                />
              </label>
              <label>
                {t("采集成本（元/条）", "Acquisition cost (CNY/item)")}
                <input
                  type="number"
                  className={fieldClass}
                  value={unit}
                  onChange={(e) => {
                    price(e.currentTarget.value);
                    show(undefined);
                  }}
                />
              </label>
            </div>
            <button
              type="button"
              className={buttonClass}
              disabled={
                !selected.length ||
                ![hour, unit].every(
                  (s) =>
                    /^\d{1,7}(\.\d{1,2})?$/.test(s) && Number(s) <= 1000000,
                )
              }
              onClick={() =>
                request.run<{ comparisons: Compared[] }>(
                  "cost",
                  {
                    trial_ids: selected,
                    hourly_fen: Math.round(+hour * 100),
                    per_item_fen: Math.round(+unit * 100),
                  },
                  (d) => show(d.comparisons),
                  clear,
                )
              }
            >
              {t("估算每条有效线索成本", "Estimate cost per valid lead")}
            </button>
            {result?.map((r) => (
              <article key={r.id} className={css.box}>
                <strong>
                  {r.name} · {r.track} · {r.date}
                </strong>
                <small>
                  {r.complete ? "" : t("覆盖不全 · ", "Partial coverage · ")}
                  {r.excluded}{" "}
                  {t("条未计入判断", "excluded from classification")}
                </small>
                <div className={css.grid}>
                  {[r.old, r.new].map((x, i) => (
                    <section className={css.line} key={i}>
                      <strong>
                        {i ? t("候选", "Candidate") : t("现行", "Current")} ·{" "}
                        {x.cny_per_valid == null ? "—" : "¥" + x.cny_per_valid}{" "}
                        {t("/有效条", "per valid lead")}
                      </strong>
                      <p>
                        {t(
                          "有效 / 误报 / 漏报",
                          "Valid / false positive / missed",
                        )}{" "}
                        · {x.valid} / {x.false_positive} / {x.false_negative}
                      </p>
                      <small>
                        {x.minutes} min · ¥{x.cny} ·{" "}
                        {x.minutes_per_valid ?? "—"}{" "}
                        {t("分钟/有效条", "min/valid lead")}
                      </small>
                    </section>
                  ))}
                </div>
              </article>
            ))}
          </>
        ))}
    </Pending>
  );
}
function Session(props: IntelligenceProps) {
  const [en, language] = useState(false);
  const [choice, select] = useState(
    canEdit(props.space.role) ? "queue" : "dossier",
  );
  const [generation, increment] = useState(0);
  useEffect(() => {
    const clear = () => increment((i) => i + 1);
    window.addEventListener("pagehide", clear);
    document.addEventListener("visibilitychange", clear);
    return () => {
      window.removeEventListener("pagehide", clear);
      document.removeEventListener("visibilitychange", clear);
    };
  }, []);
  const t: Translate = (zh, english) => (en ? english : zh);
  const panels = [
    { id: "queue", title: t("多地区查询", "TED queue"), view: WaveQueue },
    {
      id: "dossier",
      title: t("更正与资质", "Changes & eligibility"),
      view: Amendments,
    },
    { id: "source", title: t("来源复检", "Source check"), view: Recheck },
    { id: "cost", title: t("抽检成本", "Review costs"), view: Cost },
  ].filter(
    (p) => canEdit(props.space.role) || ["cost", "dossier"].includes(p.id),
  );
  const View = panels.find((p) => p.id === choice)!.view;
  return (
    <section className={css.shell} lang={en ? "en" : "zh-CN"}>
      <div className={css.row}>
        {panels.map((p) => (
          <button
            type="button"
            key={p.id}
            className={choice === p.id ? buttonClass : secondaryClass}
            aria-pressed={choice === p.id}
            onClick={() => select(p.id)}
          >
            {p.title}
          </button>
        ))}
        <button
          type="button"
          className={secondaryClass}
          onClick={() => language(!en)}
        >
          {t("English", "中文")}
        </button>
      </div>
      <View key={generation} {...props} t={t} />
    </section>
  );
}
export function WaveRadar(props: IntelligenceProps) {
  if (!canReview(props.space.role)) return null;
  return (
    <Disclosure title="商机复核 · Notice review">
      <Session
        key={JSON.stringify([
          props.space.space_id,
          props.space.role,
          props.token,
        ])}
        {...props}
      />
    </Disclosure>
  );
}
