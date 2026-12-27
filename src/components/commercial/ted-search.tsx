"use client";

import { useEffect, useRef, useState } from "react";
import { CommercialApiError } from "@/lib/api/commercial";
import { post } from "./r8-radar-ui";
import type { IntelligenceProps } from "./source-panels";
import { useCommercialAction } from "./use-commercial-action";
import { buttonClass, fieldClass, Notice } from "./ui";
import css from "./v3-radar.module.css";

type Result = {
  total: number;
  retrieved: number;
  excluded: number;
  truncated: boolean;
  filters: { cpv: string; country: string; since: string; until: string };
  items: {
    number: string;
    language: string;
    title: string;
    published: string;
    match: "mixed" | "category" | "verify";
    codes: string[];
  }[];
};

const matches = {
  category: "分类相符，待核标包",
  mixed: "包含其他分类，先核对具体标包",
  verify: "分类需核实",
};

export function TEDSearch(props: IntelligenceProps & { path: string }) {
  const [result, show] = useState<Result>();
  const [invalid, explain] = useState("");
  const { perform, busy, error } = useCommercialAction(props);
  const generation = useRef(0);
  const checked = useRef<HTMLInputElement>(null);
  function clear() {
    generation.current++;
    show(undefined);
    explain("");
  }
  useEffect(() => {
    document.addEventListener("visibilitychange", clear);
    return () => document.removeEventListener("visibilitychange", clear);
  }, []);
  return (
    <div className={css.radar}>
      <p>
        按采购方国家和 CPV
        试搜竞争性公告，含下级分类和历史项目。只查询首页，最多 20
        条，不自动认领或下载附件。
      </p>
      <form
        onChange={(event) => {
          clear();
          if (checked.current && event.nativeEvent.target !== checked.current)
            checked.current.checked = false;
        }}
        onSubmit={async (e) => {
          e.preventDefault();
          if (busy) return;
          const form = e.currentTarget;
          const data = new FormData(form);
          const since = String(data.get("since")),
            until = String(data.get("until"));
          clear();
          const days = (Date.parse(until) - Date.parse(since)) / 86400000;
          if (!Number.isFinite(days) || days < 0 || days >= 31) {
            explain("请选择先后有序、含起止日在内不超过 31 天的时段。");
            return;
          }
          if (!data.has("confirmed")) return;
          const serial = generation.current;
          const query = {
            action: "ted_search",
            country: String(data.get("country")).toUpperCase(),
            cpv: String(data.get("cpv")),
            since,
            until,
            limit: Number(data.get("limit")),
            confirmed: true,
          };
          if (checked.current) checked.current.checked = false;
          const answer = await perform(async () => {
            try {
              return await post<Result>(props.path, props.token, query);
            } catch (failure) {
              if (
                failure instanceof CommercialApiError &&
                serial === generation.current
              ) {
                if (failure.status === 429) {
                  const detail = failure.detail as { until?: string } | null;
                  const retry = Date.parse(detail?.until ?? "");
                  explain(
                    Number.isFinite(retry)
                      ? "TED 查询已暂停，可在 " +
                          new Date(retry).toLocaleString("zh-CN") +
                          " 后手动重试。"
                      : "TED 查询已暂停，请稍后手动重试。",
                  );
                } else if (failure.status === 502) {
                  explain(
                    "未取得完整的 TED 结果，请稍后重试。本次不能判为无公告。",
                  );
                }
              }
              throw failure;
            }
          });
          if (answer && serial === generation.current && !document.hidden)
            show(answer.value);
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
            最多读取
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
          <button type="submit" className={buttonClass} disabled={busy}>
            {busy ? "正在检索…" : "查询 TED 公告"}
          </button>
        </div>
      </form>
      <Notice error={invalid || error} />
      {result && (
        <section className={css.tedResults} aria-label="欧盟公告候选">
          <header>
            <p role="status">
              公告总数 {result.total} · 本次读取 {result.retrieved} · 待核{" "}
              {result.items.length} · 重复或字段异常 {result.excluded}
              {result.truncated ? " · 仅展示部分结果" : ""}
            </p>
            <small>
              {result.filters.country} · {result.filters.cpv} ·{" "}
              {result.filters.since} 至 {result.filters.until}
              。历史公告不表示仍可投标，请核实更正、截止及资格。
            </small>
          </header>
          {result.items.length === 0 && (
            <p>没有可核查的公告。请检查国家和分类，或换一个发布时间段。</p>
          )}
          {result.items.map((item) => (
            <article key={item.number}>
              <div>
                <small>
                  {item.number}　·　发布于 {item.published}　·　
                  {item.language.toUpperCase()}
                </small>
                <strong dir="auto">{item.title}</strong>
                <div className={css.tedCodes}>
                  <span data-match={item.match}>{matches[item.match]}</span>
                  <small>CPV {item.codes.join(" / ")}</small>
                </div>
              </div>
              <a
                aria-label={"查阅官方原文 " + item.number + "（新窗口）"}
                href={`https://ted.europa.eu/en/notice/-/detail/${encodeURIComponent(item.number)}`}
                rel="noreferrer noopener"
                target="_blank"
              >
                查阅官方原文 <span aria-hidden>↗</span>
              </a>
            </article>
          ))}
        </section>
      )}
    </div>
  );
}
