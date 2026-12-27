"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { useCommercialAction } from "./use-commercial-action";
import { CommercialIcon } from "./icons";
import { useAuthorizedRead } from "./r8-radar-ui";
import { fieldClass, secondaryClass, Notice, canReview } from "./ui";
import type { IntelligenceProps } from "./source-panels";
import styles from "./r17-screening.module.css";

const queues = {
  change: "核对变更",
  urgent: "优先核读",
  ready: "销售跟进",
  qualify: "售前核资",
  verify: "范围待核",
  watch: "持续跟踪",
  closed: "已结束",
};
const lanes = {
  app: "有软件交付线索",
  combined: "设备中含软件",
  equipment: "设备及配套服务",
  subscription: "内容订阅",
  pending: "需核实具体交付",
};
const kinds = {
  software: "软件与应用",
  mixed: "软硬件组合",
  hardware: "硬件为主",
  integration: "集成服务",
  unknown: "标的待核",
};
const windows = {
  expired: "已过截止",
  within24: "24 小时内",
  within72: "72 小时内",
  later: "超过 72 小时",
  date_only: "时刻待核",
  unknown: "时间待核",
};
const risks = {
  bundle: "整包限制",
  authorization: "厂商授权",
  no_joint: "不接受联合体",
  hardware_only: "未见独立软件标的",
  integration_only: "仅见集成服务",
  buyer_only: "仅采购人名称命中",
  unbound_lot: "未能对应标包",
  content_only: "可能只是内容订阅",
  missing_scope: "缺少标的明细",
  scope_unclear: "标的待核",
  conflict: "订阅判断或时间不一致",
  rule_excluded: "命中排除条件",
};
const batches = {
  covered: "已读取",
  partial: "仅读取部分",
  unrun: "尚未运行",
  paused: "已暂停",
  changed: "订阅或来源已变化",
  unfinished: "批次未成功",
};
const steps = {
  change: "先对照更正与原标包，确认新的范围和期限。",
  urgent: "今天先核报名条件、响应截止和最新更正，再联系售前。",
  ready: "与客户核实实际需求、预算来源和采购节点。",
  qualify: "核对整包交付责任、授权材料和联合体条款，再决定承接方式。",
  verify: "从原公告核实标的、期限和排除条件，再决定是否跟进。",
  watch: "关注正式采购公告，当前只能用于需求跟踪。",
  closed: "只作市场参考。另查有无后续重招或延期。",
};
type Risk = keyof typeof risks;
type Entry = {
  ref: string;
  kind: keyof typeof kinds;
  queue: keyof typeof queues;
  window: keyof typeof windows;
  checks: Risk[];
  flags: Risk[];
};
type Row = Entry & {
  lane?: keyof typeof lanes;
  title: string;
  package: string | null;
  signal_id: string;
  deadline: string | null;
  evidence: { code: string; span_id: string; offset: number; quote: string }[];
  matches: { track: string; terms: string[]; reason: string }[];
};
type Screen = {
  recheck?: { examined: number; available: number; found: number };
  checked_at: string;
  snapshot: string;
  rows: Row[];
  batches: {
    track: string;
    state: keyof typeof batches;
    started_at: string | null;
  }[];
  skipped: { snippet?: number; unavailable?: number };
  merged: number;
};
type Props = IntelligenceProps & {
  base: string;
  tracks: { id: string; data: { name: string; enabled: boolean } }[];
  initial?: string;
  openSignal: (id: string) => void;
  openWork: (id: string) => void;
  close: () => void;
};

function at(date: string | null) {
  if (!date) return "—";
  if (/^\d{4}-\d\d-\d\d$/.test(date)) return date;
  return new Date(date).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
}

export function TrackScreening(props: Props) {
  const [selected, select] = useState(() =>
    props.tracks
      .filter((t) => t.data.enabled)
      .sort(
        (a, b) =>
          Number(b.id === props.initial) - Number(a.id === props.initial),
      )
      .slice(0, 6)
      .map((t) => t.id),
  );
  const [missed, setMissed] = useState(false);
  const path =
    props.base +
    "?" +
    new URLSearchParams(selected.map((id) => ["screen_track", id])) +
    (missed ? "&missed=true" : "");
  return (
    <div className={styles.screen}>
      <header className="af-monitor-header">
        <h2>跨订阅核读</h2>
        <button className={secondaryClass} onClick={props.close}>
          返回订阅
        </button>
      </header>
      <fieldset>
        <legend>选择赛道 · 最多 6 个</legend>
        {props.tracks.map((t) => (
          <label key={t.id} className="af-monitor-check">
            <input
              type="checkbox"
              checked={selected.includes(t.id)}
              disabled={
                !t.data.enabled ||
                (!selected.includes(t.id) && selected.length >= 6)
              }
              onChange={(e) =>
                select(
                  e.target.checked
                    ? [...selected, t.id]
                    : selected.filter((id) => id !== t.id),
                )
              }
            />
            {t.data.name}
            {!t.data.enabled && "（暂停）"}
          </label>
        ))}
      </fieldset>
      <div className={styles.groups} role="group" aria-label="核读来源">
        <button aria-pressed={!missed} onClick={() => setMissed(false)}>
          订阅命中
        </button>
        <button aria-pressed={missed} onClick={() => setMissed(true)}>
          查漏 · 未命中原文
        </button>
      </div>
      {selected.length ? (
        <Results {...props} key={path} path={path} />
      ) : (
        <p>请先选择已启用的订阅。仅读取最新批次，不触发新采集。</p>
      )}
    </div>
  );
}

function Results(props: Props & { path: string }) {
  const { data, busy, error, reload } = useAuthorizedRead<Screen>(
    props.path,
    props.token,
    props,
  );
  const [invalidated, invalidate] = useState(false);
  const names = new Map(props.tracks.map((t) => [t.id, t.data.name]));
  const [kind, setKind] = useState("");
  const [risk, setRisk] = useState("");
  const [queue, setQueue] = useState("");
  const [active, setActive] = useState("");
  const [purpose, setPurpose] = useState("");
  const scope = (data?.rows ?? []).filter(
    (r) =>
      (!purpose ||
        (purpose === "primary"
          ? !["subscription", "equipment"].includes(r.lane ?? "")
          : purpose === "secondary"
            ? ["subscription", "equipment"].includes(r.lane ?? "")
            : r.lane === purpose)) &&
      (!kind || r.kind === kind) &&
      (!risk ||
        (risk === "urgent"
          ? ["within24", "within72"].includes(r.window)
          : risk === "checks"
            ? r.checks.length
            : risk === "flags"
              ? r.flags.length
              : [...r.flags, ...r.checks].some((code) => code === risk))),
  );
  const filtered = scope.filter((r) => !queue || r.queue === queue);
  const [minutes, setMinutes] = useState("5");
  const [budget, setBudget] = useState("30");
  const [planned, setPlanned] = useState(false);
  const validPlan =
    [minutes, budget].every((v) => /^[1-9]\d*$/.test(v)) &&
    Number(minutes) <= 120 &&
    Number(budget) <= 1440;
  const capacity = validPlan ? Math.floor(Number(budget) / Number(minutes)) : 0;
  const scheduled = filtered.slice(0, capacity);
  const shown = planned && validPlan ? scheduled : filtered;
  const limited = data?.batches.filter((b) => b.state !== "covered");
  const reset = () => {
    setKind("");
    setPurpose("");
    setRisk("");
    setQueue("");
    setActive("");
    setPlanned(false);
  };
  if (invalidated)
    return (
      <div className="af-monitor-header">
        <p role="alert">未能重新确认权限、原文或批次，本次导出已取消。</p>
        <button
          className={secondaryClass}
          onClick={() => {
            void reload();
            invalidate(false);
          }}
        >
          重新核读
        </button>
      </div>
    );
  return (
    <>
      {data?.recheck && (
        <p role="status">
          批次中 {data.recheck.examined} 份未命中，仍可核对{" "}
          {data.recheck.available} 份，发现 {data.recheck.found}{" "}
          份软件交付线索。保留原地区与排除规则，查漏不会改变订阅。
        </p>
      )}
      <div className="af-monitor-header">
        {data ? (
          <details className={styles.scope}>
            <summary>
              最新批次 · {at(data.checked_at)} 核读　合并 {data.merged}{" "}
              条同版重复
            </summary>
            <p>
              按北京时间显示。仅合并同一原文版本、标包和公告阶段。每次最多核读
              200 条有原文的候选。
            </p>
            {data.batches.map((b) => (
              <p key={b.track}>
                {names.get(b.track)} · {at(b.started_at)} · {batches[b.state]}
              </p>
            ))}
          </details>
        ) : (
          <small>
            {busy ? "正在核验原文与权限…" : "请刷新或减少订阅后重试"}
          </small>
        )}
        <button
          className={secondaryClass}
          disabled={busy}
          onClick={() => void reload()}
        >
          刷新核读
        </button>
      </div>
      <Notice error={error} />
      {data && (
        <>
          {!!(
            limited?.length ||
            data.skipped.snippet ||
            data.skipped.unavailable
          ) && (
            <p className={styles.warning}>
              覆盖不全　
              {limited
                ?.map((b) => names.get(b.track) + " · " + batches[b.state])
                .join("，")}
              {!!data.skipped.snippet &&
                "　仅摘要 " + data.skipped.snippet + " 条"}
              {!!data.skipped.unavailable &&
                "　原件变化或不可读 " + data.skipped.unavailable + " 条"}
            </p>
          )}
          <div className={styles.filters}>
            <label>
              软件核读
              <select
                className={fieldClass}
                value={purpose}
                onChange={(e) => setPurpose(e.target.value)}
              >
                <option value="">全部候选</option>
                <option value="primary">先读 · 保留待核</option>
                <option value="secondary">后读 · 设备与订阅</option>
                <option value="combined">设备中含软件</option>
                <option value="app">有软件交付线索</option>
              </select>
            </label>
            <label>
              交付能力
              <select
                className={fieldClass}
                value={kind}
                onChange={(e) => setKind(e.target.value)}
              >
                <option value="">全部标的</option>
                {Object.entries(kinds).map(([k, v]) => (
                  <option value={k} key={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            <label>
              风险筛选
              <select
                className={fieldClass}
                value={risk}
                onChange={(e) => setRisk(e.target.value)}
              >
                <option value="">全部条件</option>
                <option value="urgent">72 小时内截止</option>
                <option value="checks">须核对资格或整包限制</option>
                <option value="flags">可能误报或依据不足</option>
                {Object.entries(risks).map(([k, v]) => (
                  <option value={k} key={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            {(kind || risk || queue || purpose) && (
              <button className={secondaryClass} onClick={reset}>
                清空筛选
              </button>
            )}
          </div>
          <div className={styles.groups} role="group" aria-label="按动作分组">
            {[["", "全部"], ...Object.entries(queues)].map(([k, title]) => {
              const count = scope.filter((r) => !k || r.queue === k).length;
              if (k && !count && queue !== k) return null;
              return (
                <button
                  key={k}
                  aria-pressed={queue === k}
                  onClick={() => setQueue(k)}
                >
                  {title} {count}
                </button>
              );
            })}
          </div>
          <div className="af-monitor-header">
            <details className={styles.scope}>
              <summary>
                {validPlan
                  ? "核读估算 · " +
                    filtered.length +
                    " 条约 " +
                    filtered.length * Number(minutes) +
                    " 分钟"
                  : "请调整核读估算"}
                {planned &&
                  validPlan &&
                  " · 仅看本轮 " + scheduled.length + " 条"}
              </summary>
              <div className={styles.planning}>
                <label>
                  每条分钟
                  <input
                    type="number"
                    min={1}
                    max={120}
                    className={fieldClass}
                    value={minutes}
                    onChange={(e) => setMinutes(e.target.value)}
                  />
                </label>
                <label>
                  本轮可用分钟
                  <input
                    type="number"
                    min={1}
                    max={1440}
                    className={fieldClass}
                    value={budget}
                    onChange={(e) => setBudget(e.target.value)}
                  />
                </label>
                {validPlan && (
                  <label>
                    <input
                      type="checkbox"
                      checked={planned}
                      onChange={(e) => setPlanned(e.target.checked)}
                    />
                    仅看本轮清单
                  </label>
                )}
              </div>
              {validPlan ? (
                <p role="status">
                  按当前排序，本轮可核 {scheduled.length} 条，剩余{" "}
                  {filtered.length - scheduled.length}{" "}
                  条。仅作排班估算，不记录实际工时。
                </p>
              ) : (
                <p role="alert">
                  请填写整数。每条 1–120 分钟，本轮 1–1440 分钟。
                </p>
              )}
            </details>
            {canReview(props.space.role) && shown.length > 0 && (
              <ExportRows
                {...props}
                key={data.snapshot + shown.map((r) => r.ref).join()}
                snapshot={data.snapshot}
                refs={shown.map((r) => r.ref)}
                fail={() => invalidate(true)}
              />
            )}
          </div>
          {!shown.length ? (
            <p role="status">
              {filtered.length
                ? "本轮不足一条的核读时间，请增加预算。"
                : data.rows.length
                  ? "暂无符合筛选的原文，请调整条件。"
                  : "暂无可核读的原文，请检查赛道批次。"}
            </p>
          ) : (
            <div className={styles.grid} aria-label="核读清单">
              <div className={styles.heading}>
                <span>项目与标的</span>
                <span>下一步</span>
                <span>响应截止 · 北京</span>
              </div>
              {shown.map((row) => (
                <RecordView
                  {...props}
                  key={row.ref}
                  row={row}
                  names={names}
                  expanded={active === row.ref}
                  toggle={() => setActive(active === row.ref ? "" : row.ref)}
                />
              ))}
            </div>
          )}
        </>
      )}
    </>
  );
}

function RecordView({
  row,
  expanded,
  names,
  toggle,
  openSignal,
  openWork,
}: Props & {
  row: Row;
  expanded: boolean;
  names: Map<string, string>;
  toggle: () => void;
}) {
  const reasons = [...row.flags, ...row.checks].map((k) => risks[k]);
  const recheck = row.evidence.some((e) => e.code === "recheck");
  const examples = row.evidence.filter(
    (e, i) => row.evidence.findIndex((v) => v.offset === e.offset) === i,
  );
  return (
    <article className={styles.record}>
      <button className={styles.line} aria-expanded={expanded} onClick={toggle}>
        <span className={styles.project}>
          <CommercialIcon
            name="chevron"
            size={16}
            style={{ transform: expanded ? "rotate(90deg)" : undefined }}
          />
          <span>
            <strong>{row.title}</strong>
            <small>
              {row.package && "包 " + row.package + " · "}
              {kinds[row.kind]} · {row.matches.length}{" "}
              {recheck ? "个批次复核" : "次命中"}
            </small>
          </span>
        </span>
        <span>
          <b data-q={row.queue}>{queues[row.queue]}</b>
          {!!reasons.length && <small>{reasons[0]}</small>}
        </span>
        <span>
          <strong>{at(row.deadline)}</strong>
          <small>{windows[row.window]}</small>
        </span>
      </button>
      {expanded && (
        <div className={styles.detail}>
          {row.lane && (
            <p>
              软件团队核读 · {lanes[row.lane]}
              。以同一标包的交付要求为准，需另查资质和最新更正。
            </p>
          )}
          <div className={styles.evidence}>
            <div>
              <h4>标的与限制原文</h4>
              {!examples.length && (
                <p>未定位到对应的标的明细，请先核实原件。</p>
              )}
              {examples.map((e) => (
                <blockquote key={e.offset}>
                  {e.quote}
                  <small>原文位置 {e.offset + 1}</small>
                </blockquote>
              ))}
            </div>
            <div>
              <h4>{recheck ? "批次查漏依据" : "订阅命中依据"}</h4>
              {row.matches.map((entry, i) => (
                <div key={i}>
                  <strong>
                    {names.get(entry.track)} · {entry.terms.join("、")}
                  </strong>
                  <p>{entry.reason}</p>
                </div>
              ))}
            </div>
          </div>
          <div>
            <strong>{reasons.join(" · ")}</strong>
            <p>{steps[row.queue]}</p>
          </div>
          <div className="af-monitor-actions">
            <button
              className={secondaryClass}
              onClick={() => openSignal(row.signal_id)}
            >
              查看收件箱证据
            </button>
            <button
              className={secondaryClass}
              onClick={() => openWork(row.signal_id)}
            >
              进入岗位协作
            </button>
            <small>核读编号 {row.ref}</small>
          </div>
        </div>
      )}
    </article>
  );
}

type ExportData = { snapshot: string; rows: (Entry & { hits: number })[] };

function exportCsv(refs: string[], data: ExportData) {
  const byRef = new Map(data.rows.map((r) => [r.ref, r]));
  const rows = refs.map((ref) => {
    const r = byRef.get(ref);
    if (
      !r ||
      !/^[a-f0-9]{16}$/.test(ref) ||
      !Number.isSafeInteger(r.hits) ||
      r.hits < 1
    ) {
      throw new Error("Invalid export row");
    }
    // Fixed local labels only. Even a future API field containing a title,
    // source fragment or spreadsheet formula must stay out of the file.
    const columns = [
      queues[r.queue],
      kinds[r.kind],
      windows[r.window],
      ...[...r.checks, ...r.flags].map((code) => risks[code]),
    ];
    if (
      columns.some(
        (v) => typeof v !== "string" || !/^[\u4e00-\u9fff0-9 ]+$/.test(v),
      )
    ) {
      throw new Error("Unknown label");
    }
    return [
      "R-" + ref,
      ...columns.slice(0, 3),
      columns.slice(3).join("、"),
      r.hits,
    ].join(",");
  });
  return (
    "\uFEFF核读编号,下一步,标的类型,响应窗口,核查提示,命中次数\r\n" +
    rows.join("\r\n") +
    "\r\n"
  );
}

function ExportRows(
  props: Props & {
    path: string;
    snapshot: string;
    refs: string[];
    fail: () => void;
  },
) {
  const { busy, perform } = useCommercialAction(props);
  const request = useRef<symbol | null>(null);
  const [saved, setSaved] = useState(false);
  useLayoutEffect(() => {
    const cancel = () => {
      request.current = null;
    };
    document.addEventListener("visibilitychange", cancel);
    window.addEventListener("pagehide", cancel);
    return () => {
      cancel();
      document.removeEventListener("visibilitychange", cancel);
      window.removeEventListener("pagehide", cancel);
    };
  }, []);
  async function download() {
    if (busy || document.hidden) return;
    const id = Symbol();
    request.current = id;
    setSaved(false);
    const result = await perform(async () => {
      const data = await commercialRequest<ExportData>(
        props.path + "&confirm=" + encodeURIComponent(props.snapshot),
        props.token,
      );
      if (data.snapshot !== props.snapshot) throw new Error("Snapshot changed");
      return exportCsv(props.refs, data);
    });
    if (id !== request.current || document.hidden) return;
    if (!result) return props.fail();
    const href = URL.createObjectURL(
      new Blob([result.value], { type: "text/csv;charset=utf-8" }),
    );
    const link = document.createElement("a");
    link.href = href;
    link.download = "核读清单-" + props.snapshot.slice(0, 8) + ".csv";
    link.click();
    setSaved(true);
    const revoke = URL.revokeObjectURL.bind(URL);
    window.setTimeout(() => revoke(href), 1000);
  }
  return (
    <div className={styles.export}>
      <small>{saved ? "已请求下载" : "不含项目名、原文和链接"}</small>
      <button
        className={secondaryClass}
        disabled={busy}
        onClick={() => void download()}
      >
        {busy ? "重新核验中…" : "导出脱敏表 · " + props.refs.length + " 条"}
      </button>
    </div>
  );
}
