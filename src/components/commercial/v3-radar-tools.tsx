"use client";
import { useEffect, useRef, useState } from "react";
import { Disclosure, post, useAuthorizedRead } from "./r8-radar-ui";
import type { IntelligenceProps } from "./source-panels";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  buttonClass,
  secondaryClass,
  canEdit,
  canReview,
  fieldClass,
  Notice,
} from "./ui";
import { TEDSearch } from "./ted-search";
import { WaveRadar } from "./wave-radar";
import css from "./v3-radar.module.css";

type Props = IntelligenceProps & { path: string };
type TED = {
  mode: "offline";
  count: number;
  retained?: boolean;
  truncated: boolean;
  items: {
    id: string;
    version: string;
    conflicts: string[];
    variants: {
      language: string;
      issued: string;
      in_batch?: boolean;
      source?: { xml_sha256: string; position: number };
      lots: {
        lot?: string;
        cpv: string[];
        amount: string[];
        deadline: string[];
        document: string[];
      }[];
    }[];
  }[];
};
type SAM = {
  first: string;
  observations: number;
  history: string;
  observation: { title: string; noticeId: string };
};
type Score = {
  hits: number;
  missed: number;
  false_positive: number;
  recall: number | null;
  unlabelled: number;
};
type Report = {
  basis: string;
  count: number;
  skipped: number;
  trial: boolean;
  current: Score;
  candidate: Score;
  items: {
    ref: string;
    number?: string;
    title: string;
    label: string;
    current: boolean;
    candidate: boolean;
  }[];
};
type Track = {
  id: string;
  revision: number;
  data: { name: string; terms: string[]; source_ids: string[] };
};

function useTransient<T>() {
  const [value, set] = useState<T>();
  const generation = useRef(0);
  function clear() {
    generation.current++;
    set(undefined);
  }
  useEffect(() => {
    const wipe = () => {
      generation.current++;
      set(undefined);
    };
    window.addEventListener("blur", wipe);
    document.addEventListener("visibilitychange", wipe);
    return () => {
      window.removeEventListener("blur", wipe);
      document.removeEventListener("visibilitychange", wipe);
    };
  }, []);
  return {
    value,
    clear,
    begin: () => {
      clear();
      const serial = generation.current;
      return (result: T) => {
        if (!document.hidden && generation.current === serial) set(result);
      };
    },
  };
}

function Replay(props: Props) {
  const { perform, error, busy } = useCommercialAction(props);
  const key = useIdempotency();
  const [source, select] = useState("ted");
  const report = useTransient<TED | SAM>();
  const result = report.value;
  return (
    <div className={css.radar}>
      <p>
        只读取已获授权的离线样本，不连接外部站点。请勿粘贴密钥、联系人或内部文件。
      </p>
      <select
        aria-label="离线来源"
        className={fieldClass}
        value={source}
        onChange={(e) => {
          select(e.target.value);
          report.clear();
        }}
        disabled={busy}
      >
        <option value="ted">欧盟 TED · XML 试搜</option>
        <option value="sam">美国 SAM.gov · 留存一次观测</option>
      </select>
      <form
        className={css.radar}
        key={source}
        onChange={report.clear}
        onSubmit={async (e) => {
          e.preventDefault();
          const fields = Object.fromEntries(new FormData(e.currentTarget));
          const request = {
            ...fields,
            confirmed: true,
            action: source,
            ...(source === "ted" ? { retain: fields.retain === "on" } : {}),
          };
          const save = report.begin();
          const response = await perform(() =>
            post<TED | SAM>(
              props.path,
              props.token,
              source === "sam"
                ? { ...request, idempotency_key: key(request) }
                : request,
            ),
          );
          if (response) save(response.value);
        }}
      >
        {source === "ted" ? (
          <>
            <div className={css.filters}>
              <label>
                CPV 分类（8 位）
                <input
                  name="cpv"
                  required
                  pattern="[0-9]{8}"
                  className={fieldClass}
                />
              </label>
              <label>
                国家代码
                <input
                  name="country"
                  required
                  pattern="[A-Z]{2,3}"
                  className={fieldClass}
                />
              </label>
              <label>
                发布日期从
                <input
                  name="since"
                  type="date"
                  required
                  className={fieldClass}
                />
              </label>
              <label>
                截至
                <input
                  name="until"
                  type="date"
                  required
                  className={fieldClass}
                />
              </label>
            </div>
            <label>
              ContractNotice XML · 仅回放前 20 份，每份最多 20 包
              <textarea
                required
                name="xml"
                className={fieldClass}
                maxLength={180000}
                rows={4}
              />
            </label>
            <label>
              <input type="checkbox" name="retain" />{" "}
              留存本次命中字段，与本人同版公告跨批核对
              <small>
                仅限同一工作空间、国家、公告号和版次。每次限一个未截断的公告版本。只保留提取字段和原件定位，不保存
                XML 全文。
              </small>
            </label>
          </>
        ) : (
          <div className={css.filters}>
            <label>
              公告号
              <input
                required
                pattern="[a-zA-Z0-9._\-]{1,100}"
                name="noticeId"
                className={fieldClass}
              />
            </label>
            <label>
              公告标题
              <input
                required
                name="title"
                maxLength={300}
                className={fieldClass}
              />
            </label>
            <label>
              发布日期
              <input
                type="date"
                required
                name="postedDate"
                className={fieldClass}
              />
            </label>
            <label>
              响应截止原文
              <input
                name="responseDeadLine"
                maxLength={80}
                className={fieldClass}
              />
            </label>
          </div>
        )}
        <div className={css.row}>
          <label>
            <input type="checkbox" required name="confirmed" />{" "}
            确认有权处理这些公开资料
          </label>
          <button className={buttonClass} disabled={busy}>
            {source === "ted" ? "离线检索" : "保存为本人观测"}
          </button>
        </div>
      </form>
      <Notice error={error} />
      {result &&
        ("items" in result ? (
          <div aria-live="polite">
            <p>
              {result.count} 个公告版本{" "}
              {result.truncated ? " · 已达到回放上限，结果有截断" : ""}
              {result.retained ? " · 已纳入本人跨批核对，重复字段仅计一次" : ""}
            </p>
            {result.items.map((item) => (
              <article key={item.id + "/" + item.version}>
                <b>
                  {item.id} · {item.version}
                </b>
                {!!item.conflicts.length && (
                  <p className={css.warning}>
                    语言版本分歧，需核对 ·{" "}
                    {item.conflicts
                      .map(
                        (k) =>
                          ({
                            amount: "金额",
                            issued: "发布日期",
                            deadline: "截止",
                            document: "附件",
                            cpv: "分类",
                            lot: "包号缺失或重复",
                          })[k],
                      )
                      .join("、")}
                  </p>
                )}
                {item.variants.map((v, i) => (
                  <div key={i}>
                    {v.language} · {v.issued}
                    {result.retained &&
                      (v.in_batch ? " · 本批命中" : " · 以前留存")}
                    {v.source && (
                      <details>
                        <summary>
                          定位首份来源 · 第 {v.source.position} 份公告
                        </summary>
                        <small>XML 去掉首尾空白后按 UTF-8 计算的 SHA-256</small>
                        <code>{v.source.xml_sha256}</code>
                      </details>
                    )}
                    {v.lots.map((l, j) => (
                      <p key={j}>
                        {l.lot || "未知包"} · {l.cpv.join(" / ") || "分类待核"}{" "}
                        ·{" "}
                        {[...l.amount, ...l.deadline, ...l.document].join(
                          " · ",
                        )}
                      </p>
                    ))}
                  </div>
                ))}
              </article>
            ))}
          </div>
        ) : (
          <p role="status">
            {result.observation.noticeId} · 首次观测 {result.first} · 已见{" "}
            {result.observations} 版。{result.history}
          </p>
        ))}
    </div>
  );
}

function Scoreboard({ score, title }: { score: Score; title: string }) {
  return (
    <article>
      <b>
        {title} · {score.hits} 命中
      </b>
      <p>
        误报 {score.false_positive} · 漏报 {score.missed} · 未判定{" "}
        {score.unlabelled}
      </p>
      召回率{" "}
      {score.recall === null
        ? "无有效标注"
        : (100 * score.recall).toFixed(1) + "%"}
    </article>
  );
}

function Rules(props: Props) {
  const tracks = useAuthorizedRead<{ items: Track[] }>(
    props.path.split("/followup/")[0],
    props.token,
    props,
  );
  const key = useIdempotency();
  const write = useCommercialAction(props);
  const [selected, choose] = useState("");
  const [terms, edit] = useState("");
  const report = useTransient<Report>();
  const track = tracks.data?.items.find((t) => t.id === selected);
  const result = report.value;
  const busy = write.busy || tracks.busy;
  async function command(action: string) {
    if (!track) return;
    const body = {
      track_id: selected,
      revision: track.revision,
      action,
      terms: terms
        .split(/[,，]/)
        .map((s) => s.trim())
        .filter(Boolean),
      basis: action === "trial" ? result?.basis : undefined,
    };
    const save = report.begin();
    const response = await write.perform(() =>
      post<Report>(props.path, props.token, {
        ...body,
        idempotency_key: key(body),
      }),
    );
    if (!response) return;
    if (action === "compare") {
      save(response.value);
      return;
    }
    write.setMessage(
      action === "rollback"
        ? "已恢复上一版规则，后续查询沿用试用前断点。"
        : "已更新该赛道的查询词。未发起新查询，历史认领保持不变。",
    );
    await tracks.reload();
  }
  return (
    <div className={css.radar}>
      <p>
        使用最近 60 个可见、同来源范围的采购过程，最多 180
        份公告。未判定样本单列，召回率只统计已标有效的过程。
      </p>
      <div className={css.filters}>
        <label>
          选定一条赛道
          <select
            className={fieldClass}
            value={selected}
            disabled={busy}
            onChange={(e) => {
              choose(e.target.value);
              report.clear();
            }}
          >
            <option value="">请选择</option>
            {tracks.data?.items
              .filter((t) => t.data.source_ids.length)
              .map((t) => (
                <option key={t.id} value={t.id}>
                  {t.data.name} · 第 {t.revision} 版
                </option>
              ))}
          </select>
        </label>
        <label>
          候选查询词（逗号分隔）
          <input
            maxLength={800}
            value={terms}
            className={fieldClass}
            onChange={(e) => {
              edit(e.target.value);
              report.clear();
            }}
            disabled={busy}
          />
        </label>
        <button
          className={buttonClass}
          disabled={!track || !terms.trim() || busy}
          onClick={() => command("compare")}
        >
          同题对比
        </button>
      </div>
      {track && <p>当前查询词 · {track.data.terms.join("、")}</p>}
      <Notice message={write.message} error={tracks.error || write.error} />
      {result && track && (
        <section className={css.radar} aria-label="赛道试验">
          <p>
            对比 {result.count} 个过程 · {result.skipped} 个超出样本或核读预算
          </p>
          <div className={css.windows}>
            <Scoreboard title="当前" score={result.current} />
            <Scoreboard title="候选" score={result.candidate} />
          </div>
          {result.items.map((item) => (
            <div key={item.ref}>
              {item.number} · {item.title} ·{" "}
              {item.current
                ? item.candidate
                  ? "持续命中"
                  : "移除"
                : item.candidate
                  ? "新增"
                  : "均未命中"}{" "}
              ·{" "}
              {item.label === "positive"
                ? "有效"
                : item.label === "negative"
                  ? "误报标注"
                  : "未判定"}
            </div>
          ))}
          <p>仅更改所选赛道。已启用定时扫描的赛道会在下次扫描使用新词。</p>
          <button
            className={secondaryClass}
            disabled={busy || (!result.trial && !result.count)}
            onClick={() => command(result.trial ? "rollback" : "trial")}
          >
            {result.trial ? "恢复试用前的订阅" : "在该赛道试用候选查询词"}
          </button>
        </section>
      )}
    </div>
  );
}
export function RadarTools(props: Props) {
  return (
    <>
      <WaveRadar {...props} />
      {canEdit(props.space.role) && (
        <Disclosure title="欧盟 TED · 公开采购试搜">
          <TEDSearch key={props.path + props.token} {...props} />
        </Disclosure>
      )}
      {canReview(props.space.role) && (
        <Disclosure title="海外公告 · 离线回放">
          <Replay {...props} />
        </Disclosure>
      )}
      {canEdit(props.space.role) && (
        <Disclosure title="赛道查询词 · 对比与回退">
          <Rules {...props} />
        </Disclosure>
      )}
    </>
  );
}
