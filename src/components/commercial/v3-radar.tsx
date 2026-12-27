"use client";

import { useRef, useState } from "react";
import { Disclosure, post, useAuthorizedRead } from "./r8-radar-ui";
import { type IntelligenceProps } from "./source-panels";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  buttonClass,
  secondaryClass,
  fieldClass,
  Notice,
  canReview,
} from "./ui";
import { RadarTools } from "./v3-radar-tools";
import css from "./v3-radar.module.css";

type Props = IntelligenceProps & {
  path: string;
  openSignal: (id: string) => void;
};
type Evidence = {
  span_id: string;
  quote: string;
  value: string;
  revision_id: string;
};
type Time = {
  state: string;
  source: string;
  raw: string;
  instant: string | null;
  candidates: { local: string; team: string }[];
};
type Window = {
  field: string;
  status: string;
  closes?: Time;
  opens?: Time;
  prepare?: string;
  hours?: number;
  tight?: boolean;
};
type Supplier = Evidence & {
  role: string;
  amount?: Evidence;
  currency?: string;
};
type Change = {
  signal_id: string;
  fields: Record<
    string,
    { mode: string; evidence: Evidence[]; replaced?: string }
  >;
  suppliers: Supplier[];
  contract?: {
    earliest?: string;
    latest?: string;
    owner?: string;
    option?: string;
    pending?: string;
    declared_end?: string;
    evidence?: Evidence[];
  };
};
type Lot = {
  lot: string;
  receipt?: Evidence;
  proofs: Evidence[];
  reasons: string[];
  windows: Window[];
  timeline: Change[];
  current?: Record<string, Evidence | null>;
  stale?: boolean;
  preparation?: Record<string, number> | null;
};
type Process = {
  ref: string;
  basis: string;
  revision: number;
  number?: string;
  buyer?: string;
  title: string;
  blocked?: string;
  stale?: boolean;
  checked?: string;
  count: number;
  label: string;
  events: {
    title: string;
    signal_id: string;
    published?: string;
    observed: string;
    discovered: string;
  }[];
  lots: Lot[];
  link?: {
    number: string;
    evidence: Evidence;
    signal_id: string;
    decision: string;
  };
};
type Page = {
  items: Process[];
  total: number;
  offset: number;
  historical: boolean;
  next?: string;
  previous?: string;
};
const labels: Record<string, string> = {
  budget: "预算",
  eligibility: "资格",
  registration_deadline: "报名截止",
  clarification_deadline: "答疑截止",
  deadline: "投标截止",
  register_open: "报名开始",
  questions_open: "答疑开始",
  submit_open: "递交开始",
};
const decisions: Record<string, string> = {
  pending: "待确认",
  confirm: "已关联",
  reject: "已驳回",
  unlink: "已解除",
};
const compact = (date?: string) =>
  date?.replace("T", " ").replace(/(\d\d:\d\d):00(?=[+-])/, "$1") ?? "待核";
function Clock({ point, label }: { point?: Time; label: string }) {
  return (
    <div>
      {label} ·{" "}
      {point?.instant ? compact(point.instant) : (point?.state ?? "待核")}
      {point && (
        <small>
          原文 {point.raw} · {point.source}
        </small>
      )}
      {point &&
        !point.instant &&
        point.candidates.map((c) => (
          <small key={c.local}>
            {c.local} → {c.team}
          </small>
        ))}
    </div>
  );
}

function Changes({ row }: { row: Change }) {
  const omitted = Object.entries(row.fields)
    .filter(([, v]) => !v.evidence.length && !v.replaced)
    .map(([k]) => labels[k]);
  return (
    <div className={css.changes}>
      {Object.entries(row.fields)
        .filter(([, v]) => v.evidence.length || v.replaced)
        .map(([k, v]) => (
          <div key={k}>
            <b>
              {labels[k]} · {v.mode}
            </b>
            {v.replaced && (
              <small>
                原值 {v.replaced}
                {!v.evidence.length && " · 停止沿用"}
              </small>
            )}
            {v.evidence.map((e) => (
              <blockquote key={e.span_id}>{e.quote}</blockquote>
            ))}
          </div>
        ))}
      {omitted.length > 0 && <small>未提及 · {omitted.join("、")}</small>}
      {row.suppliers.map((s) => (
        <p key={s.span_id}>
          <b>{s.role}</b> · {s.quote} {s.amount?.quote} {s.currency}
        </p>
      ))}
      {row.contract && (
        <div>
          合同周年边界 · 最早 {row.contract.earliest ?? "待核"} / 最晚{" "}
          {row.contract.latest ?? "待核"}
          <small>
            {row.contract.option ?? "续期待核"} · 负责人{" "}
            {row.contract.owner ?? "待指定"}{" "}
            {row.contract.pending && " · " + row.contract.pending}
          </small>
          {row.contract.declared_end && (
            <p>明示结束日期 · {row.contract.declared_end}</p>
          )}
          {!!row.contract.evidence?.length && (
            <details>
              <summary>核对期限原文</summary>
              {row.contract.evidence.map((e) => (
                <blockquote key={e.span_id}>{e.quote}</blockquote>
              ))}
            </details>
          )}
        </div>
      )}
    </div>
  );
}

function Explorer(props: Props) {
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState("");
  const [opened, setOpened] = useState("");
  const url = props.path + "?" + query + (cursor ? "&cursor=" + cursor : "");
  const list = useAuthorizedRead<Page>(url, props.token, props);
  const write = useCommercialAction(props);
  const key = useIdempotency();
  const page = list.data;
  const contracts = useRef(new Map<Change, HTMLLIElement>());
  const deadlines =
    page?.items
      .flatMap((row) =>
        row.lots.flatMap((lot) =>
          lot.timeline.flatMap((change) =>
            change.contract
              ? [{ row, lot, change, contract: change.contract }]
              : [],
          ),
        ),
      )
      .sort((a, b) =>
        (a.contract.earliest ?? "9999-12-31").localeCompare(
          b.contract.earliest ?? "9999-12-31",
        ),
      ) ?? [];
  const busy = list.busy || write.busy;
  const edit = page && !page.historical && canReview(props.space.role);
  async function act(
    row: Process,
    action: string,
    evidence?: string,
    lot?: string,
    preparation?: Record<string, number>,
  ) {
    const body = {
      ref: row.ref,
      revision: row.revision,
      basis: row.basis,
      action,
      evidence,
      lot,
      preparation,
    };
    const saved = await write.perform(() =>
      post(props.path, props.token, { ...body, idempotency_key: key(body) }),
    );
    if (saved)
      write.setMessage(
        action === "prepare"
          ? "已更新本包准备时间，未更改公告截止时刻。"
          : "已保存本次核查，原公告与重招记录保持独立。",
      );
    await list.reload();
  }
  function turn(next = "") {
    setOpened("");
    setCursor(next);
  }
  return (
    <section className={css.radar} aria-label="按采购过程核查">
      <form
        className={css.filters}
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          const params = new URLSearchParams({
            q: String(form.get("q") || "").trim(),
            team: String(form.get("team")),
          });
          if (form.get("at"))
            params.set("at", new Date(String(form.get("at"))).toISOString());
          const next = params.toString();
          if (query === next && !cursor) void list.reload();
          setQuery(next);
          turn();
        }}
        onReset={() => {
          setQuery("");
          turn();
        }}
      >
        <label>
          编号、采购人或标题
          <input name="q" maxLength={100} className={fieldClass} />
        </label>
        <label>
          回看至（设备本地时间）
          <input type="datetime-local" name="at" className={fieldClass} />
        </label>
        <label>
          团队时区
          <select name="team" className={fieldClass}>
            {[
              "Asia/Shanghai",
              "Asia/Singapore",
              "Europe/London",
              "America/New_York",
              "UTC",
            ].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <button className={buttonClass} disabled={busy}>
          核对过程
        </button>
        <button className={secondaryClass} type="reset" disabled={busy}>
          回到当前
        </button>
      </form>
      <Notice error={list.error || write.error} message={write.message} />
      {list.error && cursor && (
        <button className={secondaryClass} onClick={() => turn()}>
          返回首屏重新核对
        </button>
      )}
      <div className={css.row} role="status">
        {busy
          ? "正重新核对权限与公告…"
          : page && (
              <span>
                {page.historical ? "历史回看 · 只读" : "当前可见"} ·{" "}
                {page.total
                  ? `${page.offset + 1}–${page.offset + page.items.length} / ${page.total} 个采购过程`
                  : "未找到相关过程"}
              </span>
            )}
        {page && (
          <>
            <button
              className={secondaryClass}
              disabled={busy || !page.previous}
              onClick={() => turn(page.previous)}
            >
              上一页
            </button>
            <button
              className={secondaryClass}
              disabled={busy || !page.next}
              onClick={() => turn(page.next)}
            >
              下一页
            </button>
          </>
        )}
      </div>
      <small>
        排期为核读提示，默认提前 24
        小时准备，各包可单独调整。变更未说明时点时暂停沿用。报名凭据须回到原文核实。
      </small>
      {deadlines.length > 0 && (
        <details>
          <summary>本页合同到期核查 · {deadlines.length} 条授标记录</summary>
          <small>
            按采购人筛选可收窄范围。周年边界用于安排核查，实际结束日期和续期决定以合同为准。
          </small>
          <ul className={css.contracts}>
            {deadlines.map(({ row, lot, change, contract }) => (
              <li key={row.ref + ":" + lot.lot + ":" + change.signal_id}>
                <div>
                  <b>
                    {row.buyer || "采购人待核"} · {row.number || row.title} ·{" "}
                    {lot.lot ? "标包 " + lot.lot : "包号待核"}
                  </b>
                  <small>
                    最早 {contract.earliest ?? "待核"} / 最晚{" "}
                    {contract.latest ?? "待核"} · 负责人{" "}
                    {contract.owner ?? "待指定"}
                  </small>
                  {contract.pending && <small>{contract.pending}</small>}
                </div>
                <button
                  type="button"
                  disabled={busy}
                  className={secondaryClass}
                  onClick={() => {
                    setOpened(row.ref);
                    requestAnimationFrame(() =>
                      contracts.current.get(change)?.focus(),
                    );
                  }}
                >
                  定位授标依据
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
      {page?.items.map((row) => (
        <details
          className={css.process}
          key={row.ref}
          open={opened === row.ref}
          onToggle={(e) => {
            if (e.currentTarget.open) setOpened(row.ref);
            else setOpened((old) => (old === row.ref ? "" : old));
          }}
        >
          <summary>
            {row.number || "编号待核"} · {row.buyer || "采购人待核"} ·{" "}
            {row.count} 份公告{" "}
            <small>
              {row.title} {row.stale ? " · 依据变化，请重核" : ""}
            </small>
          </summary>
          {row.blocked ? (
            <p className={css.warning}>{row.blocked}</p>
          ) : (
            <>
              <p>
                上次核对 · {row.checked ? compact(row.checked) : "尚未核对"}
              </p>
              <div className={css.row}>
                人工标注
                {Object.entries({
                  positive: "有效",
                  negative: "误报",
                  unknown: "未判定",
                }).map(([action, label]) => (
                  <button
                    className={secondaryClass}
                    key={action}
                    aria-pressed={row.label === action}
                    disabled={!edit || busy || row.label === action}
                    onClick={() => act(row, action)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              {row.link && (
                <div className={css.row}>
                  <b>
                    重招候选 · {row.link.number} ·{" "}
                    {decisions[row.link.decision]}
                  </b>{" "}
                  {row.link.evidence.quote}
                  {!page.historical && (
                    <button
                      className={secondaryClass}
                      onClick={() => props.openSignal(row.link!.signal_id)}
                    >
                      核对原终止公告
                    </button>
                  )}
                  {edit &&
                    Object.entries(
                      row.link.decision === "confirm"
                        ? { unlink: "解除关联" }
                        : { confirm: "确认重招", reject: "驳回关联" },
                    ).map(([action, label]) => (
                      <button
                        key={action}
                        className={secondaryClass}
                        disabled={busy || action === row.link?.decision}
                        onClick={() =>
                          act(row, action, row.link?.evidence.span_id)
                        }
                      >
                        {label}
                      </button>
                    ))}
                </div>
              )}
              {row.lots.map((lot) => (
                <section key={lot.lot} className={css.lot}>
                  <h4>{lot.lot ? "标包 " + lot.lot : "包号待核"}</h4>
                  {lot.stale && (
                    <p className={css.warning}>
                      本包依据已变，请重新核对报名凭据和准备时间。
                    </p>
                  )}
                  {lot.current && (
                    <div className={css.row}>
                      {["eligibility", "budget"].map((k) => (
                        <span key={k}>
                          当前{labels[k]} · {lot.current?.[k]?.value ?? "待核"}
                        </span>
                      ))}
                    </div>
                  )}
                  {!!lot.reasons.length && (
                    <p className={css.warning}>{lot.reasons.join(" · ")}</p>
                  )}
                  {lot.proofs.map((proof) => (
                    <div key={proof.span_id} className={css.row}>
                      {proof.quote}
                      {lot.receipt?.span_id === proof.span_id && <b>已核对</b>}
                      {edit && lot.lot && (
                        <button
                          className={secondaryClass}
                          disabled={busy}
                          onClick={() =>
                            act(
                              row,
                              lot.receipt?.span_id === proof.span_id
                                ? "remove"
                                : "receipt",
                              proof.span_id,
                              lot.lot,
                            )
                          }
                        >
                          {lot.receipt?.span_id === proof.span_id
                            ? "撤销凭据确认"
                            : "确认已核凭据"}
                        </button>
                      )}
                    </div>
                  ))}
                  <div className={css.windows}>
                    {lot.windows.map((w) => (
                      <article key={w.field}>
                        <b>
                          {labels[w.field].replace("截止", "")} · {w.status}
                        </b>
                        <Clock point={w.opens} label="开放" />
                        <Clock point={w.closes} label="截止" />
                        {w.prepare && (
                          <small>
                            最迟开始 · {compact(w.prepare)}（提前{" "}
                            {w.hours ?? 24} 小时）
                          </small>
                        )}
                        {w.tight && (
                          <p className={css.warning}>
                            剩余时间已不足计划工时，请核查进度。
                          </p>
                        )}
                      </article>
                    ))}
                  </div>
                  {edit &&
                    lot.lot &&
                    !lot.reasons.length &&
                    lot.windows.length === 3 && (
                      <details key={row.revision}>
                        <summary>调整本包准备时间</summary>
                        <form
                          className={css.filters}
                          onSubmit={(e) => {
                            e.preventDefault();
                            const fields = new FormData(e.currentTarget);
                            const preparation = Object.fromEntries(
                              lot.windows.map((w) => [
                                w.field,
                                Number(fields.get(w.field)),
                              ]),
                            );
                            void act(
                              row,
                              "prepare",
                              undefined,
                              lot.lot,
                              preparation,
                            );
                          }}
                        >
                          {lot.windows.map((w) => (
                            <label key={w.field}>
                              {labels[w.field]}前（小时）
                              <input
                                name={w.field}
                                required
                                type="number"
                                min="1"
                                max="720"
                                step="1"
                                className={fieldClass}
                                defaultValue={lot.preparation?.[w.field] ?? 24}
                              />
                            </label>
                          ))}
                          <button className={buttonClass} disabled={busy}>
                            保存本包安排
                          </button>
                        </form>
                      </details>
                    )}
                  <ol>
                    {lot.timeline.map((change) => {
                      const ev = row.events.find(
                        (e) => e.signal_id === change.signal_id,
                      );
                      return (
                        ev && (
                          <li
                            key={ev.signal_id}
                            tabIndex={change.contract ? -1 : undefined}
                            ref={
                              change.contract
                                ? (node) => {
                                    if (node)
                                      contracts.current.set(change, node);
                                    else contracts.current.delete(change);
                                  }
                                : undefined
                            }
                          >
                            <b>{ev.title}</b>
                            <small>
                              发布 {ev.published || "待核"} · 首见{" "}
                              {compact(ev.discovered)} · 本版入库{" "}
                              {compact(ev.observed)}
                            </small>
                            <Changes row={change} />
                            {!page.historical && (
                              <button
                                className={secondaryClass}
                                onClick={() => props.openSignal(ev.signal_id)}
                              >
                                查看公告原文
                              </button>
                            )}
                          </li>
                        )
                      );
                    })}
                  </ol>
                </section>
              ))}
            </>
          )}
        </details>
      ))}
    </section>
  );
}
export function RadarProcesses(props: Props) {
  return (
    <Disclosure title="跨页核查采购过程 · 变更、排期与授标">
      <Explorer {...props} />
      <RadarTools {...props} />
    </Disclosure>
  );
}
