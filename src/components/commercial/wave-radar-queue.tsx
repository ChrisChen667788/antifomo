"use client";
import { useState } from "react";
import { buttonClass, secondaryClass, fieldClass } from "./ui";
import { useIdempotency } from "./use-commercial-action";
import {
  Pending,
  useRadar,
  type Panel,
  type Translate,
} from "./wave-radar-request";
import css from "./wave-radar.module.css";

type Plan = {
  countries: string[];
  cpv: string;
  start: string;
  end: string;
  skip_dates: string[];
  pages: number;
  limit: number;
};
type Cell = {
  status: string;
  pages_read: number;
  valid_distinct: number;
  invalid_rows: number;
  duplicate_rows: number;
};
type Batch = {
  id: string;
  plan: Plan;
  budget: number;
  attempts: number;
  paused: boolean;
  active: string | null;
  can_abandon: boolean;
  pending: string | null;
  retry: string | null;
  cooldown_seconds: number;
  calendar: Record<string, Record<string, Cell>>;
  days: Record<string, { status: string }>;
  observed_codes: Record<string, { notices: number; same_prefix: boolean }>;
  distinct_notice_numbers: number;
  notices: {
    title: string;
    number: string;
    country: string;
    published: string;
    language: string;
    codes: string[];
    decision: string;
  }[];
};
type Snapshot = { revision: number; batch: Batch | null };
function words(s: string) {
  return s
    .trim()
    .split(/[\s,，]+/)
    .filter(Boolean);
}
function PlanEditor({
  t,
  save,
  exists,
}: {
  t: Translate;
  save: (plan: Plan, budget: number) => void;
  exists: boolean;
}) {
  const [draft, change] = useState({
    countries: "",
    cpv: "",
    start: "",
    end: "",
    skip_dates: "",
    pages: "1",
    limit: "5",
  });
  const plan = {
    ...draft,
    countries: words(draft.countries.toUpperCase()),
    skip_dates: words(draft.skip_dates),
    pages: Number(draft.pages),
    limit: Number(draft.limit),
  };
  const { countries, cpv, start, end, skip_dates, pages, limit } = plan;
  const days = (Date.parse(end) - Date.parse(start)) / 86400000 + 1;
  const budget = (days - skip_dates.length) * countries.length * pages;
  const valid =
    days > 0 &&
    days <= 7 &&
    budget > 0 &&
    countries.length * pages * days <= 24 &&
    countries.length <= 4 &&
    new Set(countries).size === countries.length &&
    countries.every((c) => /^[A-Z]{3}$/.test(c)) &&
    new Set(skip_dates).size === skip_dates.length &&
    skip_dates.every(
      (d) => /^\d{4}-\d{2}-\d{2}$/.test(d) && d >= start && d <= end,
    ) &&
    /^\d{8}$/.test(cpv) &&
    cpv !== "00000000" &&
    Number.isInteger(limit) &&
    Number.isInteger(pages) &&
    pages > 0 &&
    pages <= 3 &&
    limit > 0 &&
    limit <= 20;
  function field(
    k: keyof typeof draft,
    label: string,
    type = "text",
    placeholder = "",
  ) {
    return (
      <label>
        {label}
        <input
          className={fieldClass}
          type={type}
          placeholder={placeholder}
          value={draft[k]}
          maxLength={80}
          onChange={(e) => change({ ...draft, [k]: e.currentTarget.value })}
        />
      </label>
    );
  }
  return (
    <div className={css.box}>
      <p>
        {t(
          "最多 4 个国家、连续 7 天。含停采日在内，国家数 × 天数 × 页数不超过 24。",
          "Up to 4 countries and 7 days. Countries × days × pages cannot exceed 24, including skipped dates.",
        )}
      </p>
      <div className={css.grid}>
        {field(
          "countries",
          t("采购国三字码", "Buyer countries"),
          "text",
          "FRA, DEU",
        )}
        {field("cpv", t("八位 CPV", "8-digit CPV"), "text", "72000000")}
        {field("start", t("开始日期", "From"), "date")}
        {field("end", t("结束日期", "Through"), "date")}
        {field(
          "pages",
          t("每国每日页数 · 1–3", "Pages per country/day · 1–3"),
          "number",
        )}
        {field("limit", t("每页公告 · 1–20", "Page size · 1–20"), "number")}
      </div>
      {field(
        "skip_dates",
        t(
          "停采日期（可选，逗号分隔）",
          "Skip dates (optional, comma separated)",
        ),
        "text",
        "YYYY-MM-DD",
      )}
      <small>
        {t(
          "保存后仍需逐页确认外部查询。",
          "Saving does not contact TED. Confirm each page separately.",
        )}
      </small>
      <button
        type="button"
        className={buttonClass}
        disabled={!valid}
        onClick={() => save(plan, budget)}
      >
        {exists
          ? t("确认替换当前批次", "Replace current batch")
          : t("确认保存批次", "Save batch")}{" "}
        · {valid ? budget : "—"} {t("页上限", "pages max")}
      </button>
    </div>
  );
}
function Results({
  batch: b,
  t,
  apply,
}: {
  batch: Batch;
  t: Translate;
  apply: (include: string[], exclude: string[]) => void;
}) {
  const [codes, setCodes] = useState<Record<string, string>>({});
  const [page, next] = useState(0);
  const [shortlist, filter] = useState(false);
  const labels: Record<string, string> = {
    empty: t("无公告", "Empty"),
    pending: t("未查", "Pending"),
    complete: t("已查完", "Complete"),
    skipped: t("停采", "Skipped"),
    incomplete: t("未查全", "Incomplete"),
    limited: t("限频或超限", "Limited"),
    failed: t("查询失败", "Failed"),
    capped: t("到页数上限", "Page cap"),
    short: t("短页", "Short page"),
    changed: t("总量变化", "Total changed"),
    partial: t("待续页", "More pages"),
    check: t("重复或缺项", "Check rows"),
    candidate: t("候选", "Candidate"),
    verify_lots: t("核对标包", "Check lots"),
    outside_selection: t("未选分类", "Not selected"),
    excluded: t("排除", "Excluded"),
  };
  const rows = b.notices.filter(
    (n) => !shortlist || ["candidate", "verify_lots"].includes(n.decision),
  );
  const picks = (value: string) =>
    Object.keys(codes).filter((key) => codes[key] === value);
  return (
    <>
      <div className={css.grid}>
        {Object.entries(b.calendar).map(([date, countries]) => (
          <div key={date} className={css.box}>
            <strong>
              {date} · {labels[b.days[date].status]}
            </strong>
            {Object.entries(countries).map(([region, c]) => (
              <div
                key={region}
                data-warn={[
                  "limited",
                  "failed",
                  "changed",
                  "short",
                  "check",
                ].includes(c.status)}
              >
                {region} · {labels[c.status]}
                <small>
                  {c.pages_read} {t("页", "pages")} · {c.valid_distinct}{" "}
                  {t("条", "notices")} · {c.duplicate_rows + c.invalid_rows}{" "}
                  {t("重复或缺项", "invalid or duplicate")}
                </small>
              </div>
            ))}
          </div>
        ))}
      </div>
      {!!b.notices.length && (
        <>
          <details>
            <summary>
              {t("筛选本批 CPV", "Filter observed codes")} ·{" "}
              {Object.keys(b.observed_codes).length}
            </summary>
            <p>
              {t(
                "仅使用本批出现的精确编码。前缀接近不代表官方分类关系。排除优先，筛选不发起新查询。",
                "Exact observed codes only. Prefixes are not an official hierarchy. Exclusions win. Filtering is local.",
              )}
            </p>
            <div className={css.grid}>
              {Object.entries(b.observed_codes).map(([code, info]) => (
                <label key={code}>
                  {code} · {info.notices}
                  <select
                    className={fieldClass}
                    value={codes[code] || ""}
                    onChange={(e) =>
                      setCodes({ ...codes, [code]: e.currentTarget.value })
                    }
                  >
                    <option value="">{t("不限", "Any")}</option>
                    {info.same_prefix && (
                      <option value="include">{t("纳入", "Include")}</option>
                    )}
                    <option value="exclude">{t("排除", "Exclude")}</option>
                  </select>
                </label>
              ))}
            </div>
            <button
              type="button"
              className={secondaryClass}
              onClick={() => {
                next(0);
                apply(picks("include"), picks("exclude"));
              }}
            >
              {t("应用筛选", "Apply filters")}
            </button>
          </details>
          <strong>
            {b.distinct_notice_numbers} {t("个不同公告号", "distinct notices")}{" "}
            · {rows.length} {t("条地区记录", "regional rows")}
          </strong>
          <label>
            <input
              type="checkbox"
              checked={shortlist}
              onChange={(e) => {
                filter(e.currentTarget.checked);
                next(0);
              }}
            />
            {t("只看候选和待核标包", "Only candidates and lots to check")}
          </label>
          {rows.slice(page * 6, page * 6 + 6).map((item) => (
            <article
              className={css.line}
              key={item.country + item.published + item.number}
            >
              <small>
                {item.country} · {item.published} · {item.language} ·{" "}
                {labels[item.decision]}
              </small>
              <strong>{item.title}</strong>
              <small>CPV · {item.codes.join(", ")}</small>
              <a
                href={
                  "https://ted.europa.eu/en/notice/-/detail/" +
                  encodeURIComponent(item.number)
                }
                target="_blank"
                rel="noreferrer"
              >
                {t("查看原公告", "Open notice")} · {item.number} ↗
              </a>
            </article>
          ))}
          {rows.length > 6 && (
            <div className={css.row}>
              <button
                type="button"
                className={secondaryClass}
                disabled={!page}
                onClick={() => next(page - 1)}
              >
                {t("上一页", "Previous")}
              </button>
              {page + 1} / {Math.ceil(rows.length / 6)}
              <button
                type="button"
                className={secondaryClass}
                disabled={(page + 1) * 6 >= rows.length}
                onClick={() => next(page + 1)}
              >
                {t("下一页", "Next")}
              </button>
            </div>
          )}
        </>
      )}
    </>
  );
}
export function WaveQueue(props: Panel) {
  const { t } = props;
  const request = useRadar(props);
  const key = useIdempotency();
  const [snap, set] = useState<Snapshot>();
  const b = snap?.batch;
  function update(action: string, params: object = {}) {
    const value = { revision: snap?.revision, ...params };
    const body =
      action === "queue"
        ? {}
        : action === "filter"
          ? value
          : { ...value, idempotency_key: key({ action, ...value }) };
    return request.run<Snapshot>(action, body, set, () => set(undefined));
  }
  return (
    <Pending {...request} t={t}>
      <div className={css.row}>
        <button
          type="button"
          className={secondaryClass}
          onClick={() => update("queue")}
        >
          {t("读取我的批次", "Load my batch")}
        </button>
        {snap && (
          <small role="status">
            {b
              ? t("已尝试", "Attempts") + " " + b.attempts + " / 32"
              : t("暂无批次", "No batch saved")}
          </small>
        )}
      </div>
      {snap &&
        !b?.active &&
        (b ? (
          <details>
            <summary>{t("更换批次", "Replace batch")}</summary>
            <PlanEditor
              key={b.id}
              t={t}
              exists
              save={(plan, budget) =>
                update("plan", { confirmed: true, budget, plan })
              }
            />
          </details>
        ) : (
          <PlanEditor
            t={t}
            exists={false}
            save={(plan, budget) =>
              update("plan", { confirmed: true, budget, plan })
            }
          />
        ))}
      {b && (
        <>
          <strong>
            {b.plan.countries.join(" · ")} · CPV {b.plan.cpv}
          </strong>
          <p>
            {b.plan.start} → {b.plan.end} · {b.budget}{" "}
            {t("页预算", "page budget")} · {b.plan.limit}{" "}
            {t("条/页", "per page")}
          </p>
          {b.active ? (
            <p role="status">
              {b.active} ·{" "}
              {t(
                "请求未确认，请重新读取。中断超过 120 秒可标记失败。",
                "Unconfirmed request. Reload or mark interrupted after 120 seconds.",
              )}
            </p>
          ) : (
            <p>
              {t(
                "每次确认只向 TED 发送公开筛选条件并查询一页。重试计入 32 次总上限。最小间隔",
                "Each confirmation sends public filters for one page. Retries count toward 32 attempts. Minimum interval",
              )}{" "}
              {b.cooldown_seconds}s
            </p>
          )}
          <div className={css.row}>
            {b.active ? (
              b.can_abandon && (
                <button
                  type="button"
                  className={secondaryClass}
                  onClick={() => update("abandon")}
                >
                  {t("标记中断", "Mark interrupted")}
                </button>
              )
            ) : (
              <>
                {!b.paused && b.attempts < 32 && (
                  <>
                    {b.pending && (
                      <button
                        type="button"
                        className={buttonClass}
                        onClick={() => update("advance", { confirmed: true })}
                      >
                        {t("确认查询 TED", "Query TED now")} · {b.pending}
                      </button>
                    )}
                    {b.retry && (
                      <button
                        type="button"
                        className={secondaryClass}
                        onClick={() => update("retry", { confirmed: true })}
                      >
                        {t("确认重试 TED", "Retry TED now")} · {b.retry}
                      </button>
                    )}
                  </>
                )}
                {(b.pending || b.retry) && b.attempts < 32 && (
                  <button
                    type="button"
                    className={secondaryClass}
                    onClick={() => update(b.paused ? "resume" : "pause")}
                  >
                    {b.paused
                      ? t("继续批次", "Resume")
                      : t("暂停批次", "Pause")}
                  </button>
                )}
                {b.attempts >= 32 && (
                  <small>{t("已达到尝试上限", "Attempt limit reached")}</small>
                )}
              </>
            )}
          </div>
          <Results
            t={t}
            batch={b}
            key={snap.revision}
            apply={(include, exclude) => update("filter", { include, exclude })}
          />
        </>
      )}
    </Pending>
  );
}
