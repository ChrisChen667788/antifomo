"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CommercialApiError } from "@/lib/api/commercial";
import { post } from "./r8-radar-ui";
import type { IntelligenceProps } from "./source-panels";
import { useCommercialAction } from "./use-commercial-action";
import { canEdit, buttonClass, secondaryClass, fieldClass, Notice } from "./ui";
import {
  matchesRequest,
  pageCap,
  summarize,
  type TedFilters,
  type TedPage,
} from "./ted-pages";
import { TedReview } from "./ted-review-panel";
import { comparable, type TedBatch as Batch } from "./ted-review";
import css from "./v3-radar.module.css";
import styles from "./ted-search.module.css";

const matches = {
  category: "分类相符，待核标包",
  mixed: "包含其他分类，先核对具体标包",
  verify: "分类需核实",
};
type Props = IntelligenceProps & { path: string };
export function TEDSearch(props: Props) {
  if (!canEdit(props.space.role)) return null;
  return (
    <SearchSession
      key={JSON.stringify([
        props.path,
        props.token,
        props.space.space_id,
        props.space.role,
      ])}
      {...props}
    />
  );
}
function SearchSession(props: Props) {
  const [baseline, setBaseline] = useState<Batch>();
  const [batch, show] = useState<Batch>();
  const [invalid, explain] = useState("");
  const [pause, setPause] = useState(0);
  const [view, selectPage] = useState(0);
  const [term, filter] = useState("");
  const [scope, selectMatch] = useState("");
  const { perform, busy, error, setError } = useCommercialAction(props);
  const generation = useRef(0);
  const checked = useRef<HTMLInputElement>(null);
  const header = useRef<HTMLElement>(null);
  const resetQuery = useCallback(() => {
    generation.current++;
    show(undefined);
    filter("");
    selectMatch("");
    selectPage(0);
    explain("");
    setError("");
    if (checked.current) checked.current.checked = false;
  }, [setError]);
  const clear = useCallback(() => {
    setBaseline(undefined);
    resetQuery();
  }, [resetQuery]);
  useEffect(() => {
    document.addEventListener("visibilitychange", clear);
    window.addEventListener("pagehide", clear);
    return () => {
      document.removeEventListener("visibilitychange", clear);
      window.removeEventListener("pagehide", clear);
    };
  }, [clear]);
  useEffect(() => {
    if (!pause) return;
    function schedule() {
      const delay = pause - Date.now();
      if (delay <= 0) setPause(0);
      else timer = window.setTimeout(schedule, Math.min(delay, 86400000));
    }
    let timer = window.setTimeout(
      schedule,
      Math.max(0, Math.min(pause - Date.now(), 86400000)),
    );
    return () => window.clearTimeout(timer);
  }, [pause]);
  const latest = batch?.pages.at(-1);
  const next = !batch?.stale && latest?.next_page;
  const stats = summarize(batch?.pages ?? []);
  const terms = term.trim().toLowerCase().split(/\s+/);
  const items = stats.items.filter(
    (item) =>
      (!view || item.sourcePage === view) &&
      (!scope || item.match === scope) &&
      terms.every((word) =>
        [item.number, item.title, ...item.codes].some((s) =>
          s.toLowerCase().includes(word),
        ),
      ),
  );
  function resetLocal() {
    filter("");
    selectMatch("");
    selectPage(0);
  }
  function focusResults() {
    requestAnimationFrame(() => {
      header.current?.focus({ preventScroll: true });
      header.current?.scrollIntoView?.({ block: "start" });
    });
  }
  async function query(filters: TedFilters, prior?: Batch) {
    if (busy || pause || document.hidden) return;
    if (baseline && !comparable(baseline.filters, filters))
      setBaseline(undefined);
    const page = (prior?.pages.length ?? 0) + 1;
    const serial = ++generation.current;
    explain("");
    const answer = await perform(async () => {
      try {
        return await post<TedPage>(props.path, props.token, {
          action: "ted_search",
          ...filters,
          ...(page > 1 ? { page } : {}),
          confirmed: true,
        });
      } catch (failure) {
        if (serial !== generation.current || document.hidden) return;
        if (failure instanceof CommercialApiError) {
          if ([401, 403, 404].includes(failure.status)) clear();
          else if (failure.status === 429) {
            const detail = failure.detail as { until?: string } | null;
            const retry = Date.parse(detail?.until ?? "");
            if (Number.isFinite(retry) && retry > Date.now()) setPause(retry);
            explain("TED 查询已暂停，限流结束后请手动重试。");
          } else if (failure.code === "ted_page_changed" && prior) {
            show({ ...prior, stale: true });
            explain(
              "该页已失效，之前读取的公告仅供参考。请重新确认并从首页查询。",
            );
          } else if (failure.status === 502 || failure.status === 409) {
            explain(
              "未取得完整的 TED 结果，请稍后手动重试。本次不能判为无公告。",
            );
          }
        }
        throw failure;
      }
    });
    if (!answer || serial !== generation.current || document.hidden) return;
    const response = answer.value;
    if (
      !response ||
      !matchesRequest(response, filters, page) ||
      (prior && response.total !== prior.pages[0].total)
    ) {
      if (prior) show({ ...prior, stale: true });
      explain("查询范围或公告总数已变化，未合并本页。请重新确认并从首页查询。");
      return;
    }
    if (response.cooldown_seconds && response.cooldown_seconds > 0)
      setPause(Date.now() + response.cooldown_seconds * 1000);
    show({
      id: prior?.id ?? serial,
      filters,
      pages: [...(prior?.pages ?? []), { ...response, receivedAt: Date.now() }],
    });
    selectPage(page === 1 ? 0 : page);
    if (prior) focusResults();
  }
  return (
    <div className={css.radar}>
      <p>
        按采购方国家和 CPV
        查询竞争性公告，含下级分类和历史项目。每次确认只读一页，最多 {pageCap}{" "}
        页，不自动认领或下载附件。切出页面后会清空本次结果。
      </p>
      <form
        onChange={(event) => {
          if (event.nativeEvent.target !== checked.current) clear();
        }}
        onSubmit={(e) => {
          e.preventDefault();
          if (busy || pause || document.hidden) return;
          const data = new FormData(e.currentTarget);
          const since = String(data.get("since")),
            until = String(data.get("until"));
          if (!data.has("confirmed")) return;
          resetQuery();
          const days = (Date.parse(until) - Date.parse(since)) / 86400000;
          if (!Number.isFinite(days) || days < 0 || days >= 31) {
            explain("请选择先后有序、含起止日在内不超过 31 天的时段。");
            return;
          }
          if (data.get("cpv") === "00000000") {
            explain("请填写有效的八位 CPV 分类。");
            return;
          }
          void query({
            country: String(data.get("country")).toUpperCase(),
            cpv: String(data.get("cpv")),
            since,
            until,
            limit: Number(data.get("limit")),
          });
        }}
      >
        <fieldset disabled={busy} className={css.filters}>
          <label>
            采购方国家三字码
            <input
              className={fieldClass}
              required
              name="country"
              maxLength={3}
              pattern="[a-zA-Z]{3}"
              placeholder="FRA"
            />
          </label>
          <label>
            CPV 采购分类
            <input
              className={fieldClass}
              required
              name="cpv"
              inputMode="numeric"
              pattern="[0-9]{8}"
              maxLength={8}
              placeholder="72000000"
            />
          </label>
          <label>
            发布起日
            <input className={fieldClass} required name="since" type="date" />
          </label>
          <label>
            发布止日
            <input className={fieldClass} required name="until" type="date" />
          </label>
          <label>
            每页最多读取
            <select className={fieldClass} name="limit" defaultValue="5">
              {[3, 5, 10, 20].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        </fieldset>
        <div className={css.consent}>
          <label>
            <input
              ref={checked}
              type="checkbox"
              name="confirmed"
              required
              disabled={busy}
            />{" "}
            仅向欧盟 TED 发送以上公开筛选条件
          </label>
          <button
            type="submit"
            className={buttonClass}
            disabled={busy || !!pause}
          >
            {busy && !batch
              ? "正在检索…"
              : batch
                ? "重新查询首页"
                : "查询 TED 公告"}
          </button>
        </div>
      </form>
      {!batch && <Notice error={invalid || error} />}
      {!next && !!pause && (
        <small role="status">
          可在 {new Date(pause).toLocaleString("zh-CN")} 后手动查询。
        </small>
      )}
      <TedReview
        baseline={baseline}
        current={batch}
        setBaseline={setBaseline}
        busy={busy}
      />
      {batch && latest && (
        <section
          className={css.tedResults}
          aria-label="欧盟公告候选"
          aria-busy={busy}
        >
          <header ref={header} className={styles.header} tabIndex={-1}>
            <p role="status">
              公告总数 {latest.total} · 本次读取 {stats.read} · 待核{" "}
              {stats.items.length} · 重复或字段异常 {stats.excluded}
              {latest.truncated ? " · 仅展示部分结果" : ""}
            </p>
            <small>
              {batch.filters.country} · {batch.filters.cpv} ·{" "}
              {batch.filters.since} 至 {batch.filters.until}
            </small>
            {latest.page && (
              <small>
                已读 {latest.page} 页 · 来源位置 {stats.read ? 1 : 0}–
                {latest.range_end} · 页内重复 {stats.duplicates} · 跨页重复{" "}
                {stats.overlaps} · 字段异常 {stats.invalid}
              </small>
            )}
            <small>
              按公告编号保留首次出现的记录。来源顺序可能变化，历史公告不表示仍可投标，请核实更正、截止及资格。
            </small>
          </header>
          {stats.overlaps > 0 && (
            <p className={css.warning}>
              跨页存在重复，来源排序可能已变化。已读范围不代表完整覆盖，请复查原文。
            </p>
          )}
          {latest.short_page && (
            <p className={css.warning}>
              本页返回数量不足，继续翻页可能遗漏公告。请缩短日期范围后重新查询。
            </p>
          )}
          {latest.truncated && latest.page === pageCap && (
            <p>已到 {pageCap} 页上限。请缩短日期范围后重新查询。</p>
          )}
          {stats.read > 0 && (
            <div className={styles.scope}>
              <label>
                本地筛选
                <input
                  className={fieldClass}
                  type="search"
                  placeholder="编号、标题或 CPV"
                  value={term}
                  maxLength={120}
                  onChange={(e) => filter(e.target.value)}
                />
              </label>
              <label>
                分类核查
                <select
                  className={fieldClass}
                  value={scope}
                  onChange={(e) => selectMatch(e.target.value)}
                >
                  <option value="">全部分类</option>
                  <option value="category">分类相符</option>
                  <option value="mixed">混合分类</option>
                  <option value="verify">需核实</option>
                </select>
              </label>
              {batch.pages.length > 1 && (
                <label>
                  已读页
                  <select
                    className={fieldClass}
                    value={view}
                    onChange={(e) => selectPage(Number(e.target.value))}
                  >
                    <option value={0}>全部已读</option>
                    {batch.pages.map((p, i) => (
                      <option key={i} value={i + 1}>
                        第 {i + 1} 页
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
          )}
          {stats.read > 0 && (
            <div className={styles.actions}>
              <small role="status">
                {view ? "第 " + view + " 页" : "全部已读"} · 当前显示{" "}
                {items.length} 条
              </small>
              {!!(scope || term || view) && (
                <button
                  type="button"
                  className={secondaryClass}
                  onClick={resetLocal}
                >
                  清除本地筛选
                </button>
              )}
            </div>
          )}
          {items.length === 0 && (
            <p>
              {latest.total === 0
                ? "该筛选范围内没有公告。请核对国家、分类和发布时间。"
                : scope || term
                  ? "当前本地筛选无匹配项，清除筛选后可查看全部已读公告。"
                  : "此范围没有新增待核公告，可能存在重复或字段异常。"}
            </p>
          )}
          {items.map((item) => (
            <article key={item.number}>
              <div>
                <small>
                  {item.number} · 发布于 {item.published} ·{" "}
                  {item.language.toUpperCase()} · 第 {item.sourcePage} 页
                </small>
                <strong dir="auto">{item.title}</strong>
                <div className={css.tedCodes}>
                  <span data-match={item.match}>{matches[item.match]}</span>
                  <small>CPV {item.codes.join(" / ")}</small>
                </div>
              </div>
              <a
                aria-label={"查阅官方原文 " + item.number + "（新窗口）"}
                href={
                  "https://ted.europa.eu/en/notice/-/detail/" +
                  encodeURIComponent(item.number)
                }
                rel="noreferrer noopener"
                target="_blank"
              >
                查阅官方原文 <span aria-hidden>↗</span>
              </a>
            </article>
          ))}
          <Notice error={invalid || error} />
          {next && (
            <div className={styles.actions}>
              <small>
                {pause
                  ? "可在 " +
                    new Date(pause).toLocaleString("zh-CN") +
                    " 后手动查询。"
                  : ""}
                仅向 TED 发送原公开条件和新页码。本地筛选不外发。
              </small>
              <button
                className={buttonClass}
                type="button"
                disabled={busy || !!pause}
                onClick={() => {
                  if (checked.current) checked.current.checked = false;
                  void query(batch.filters, batch);
                }}
              >
                {busy ? "正在读取…" : "确认读取第 " + next + " 页"}
              </button>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
