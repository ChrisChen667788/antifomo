"use client";
import { ScenarioPlanner } from "./r18-schedule";
import { useState } from "react";
import type { DeliveryData, Handoff } from "./project-delivery-data";
import styles from "./r17-delivery.module.css";

export function focusDisclosure(id: string) {
  const panel = document.getElementById(id);
  if (!(panel instanceof HTMLDetailsElement)) return;
  panel.open = true;
  panel.querySelector("summary")?.focus({ preventScroll: true });
  panel.scrollIntoView?.({ block: "nearest" });
}

function nextCheck(item: Handoff) {
  if (item.status === "returned") return "按退回意见修正";
  if (item.status === "pending") return "核对前置条件和范围";
  if (item.status !== "accepted") return "核查记录状态";
  const site = item.site_checks?.at(-1);
  if (!item.measurement) return "核实实测与签收凭据";
  if (
    !site ||
    !item.revision ||
    site.item_revision !== item.revision ||
    site.plan_digest !== item.measurement.digest
  )
    return "按当前口径补测";
  return (
    {
      proof_required: "补充现场佐证",
      rebaseline: "先核准新基线",
      incomparable: "核实样本及环境",
      fail: "整改后复测",
      pass: "核对签收凭据",
    }[site.outcome] ?? "核查测量口径"
  );
}

export function handoffRows(items: Handoff[], now: number) {
  return items
    .filter(
      (item) => item.title && !["excluded", "signed"].includes(item.status),
    )
    .map((item) => {
      const stamp = Date.parse(item.due_at ?? "");
      const deadline = Number.isFinite(stamp) ? stamp : Infinity;
      return { item, deadline, late: deadline < now, action: nextCheck(item) };
    })
    .sort(
      (a, b) =>
        a.deadline - b.deadline ||
        Number(b.item.status === "returned") -
          Number(a.item.status === "returned"),
    );
}

type Jump = { prefix: string };
export function HandoffInbox({
  items,
  userId,
  member,
  prefix,
}: Jump & {
  items: Handoff[];
  userId?: string;
  member: (id: string) => string;
}) {
  const [view, setView] = useState("all");
  const [stamp, setStamp] = useState(() => Date.now());
  const rows = handoffRows(items, stamp);
  if (!rows.length) return null;
  const groups = [
    { key: "all", name: "全部待核", lines: rows },
    {
      key: "mine",
      name: "我负责",
      lines: rows.filter((x) => userId && x.item.owner_id === userId),
    },
    { key: "late", name: "已过里程碑", lines: rows.filter((x) => x.late) },
    {
      key: "returned",
      name: "需修正",
      lines: rows.filter((x) => x.item.status === "returned"),
    },
  ];
  const shown = groups.find((x) => x.key === view)?.lines ?? [];
  return (
    <details
      className={styles.panel}
      onToggle={(e) => {
        if (e.currentTarget.open) setStamp(Date.now());
      }}
    >
      <summary>交接待核清单 · {rows.length} 项</summary>
      <div role="group" aria-label="按交接状态筛选" className={styles.options}>
        {groups.map((g) => (
          <button
            type="button"
            aria-pressed={view === g.key}
            onClick={() => setView(g.key)}
            key={g.key}
          >
            {g.name} {g.lines.length}
          </button>
        ))}
      </div>
      <p className={styles.muted}>
        按里程碑先后排列，仅含当前可见的未签认项。点名称回到承诺原件。
      </p>
      {!shown.length && <p className={styles.line}>该条件下暂无承诺。</p>}
      {shown.map(({ item, deadline, late, action }) => (
        <div className={styles.line} key={item.id}>
          <div className={styles.bar}>
            <button
              type="button"
              className={styles.action}
              onClick={() => focusDisclosure(prefix + "-item-" + item.id)}
            >
              {item.title}
            </button>
            <span>{action}</span>
          </div>
          <div className={styles.bar}>
            <span className={styles.muted}>
              {member(item.owner_id)} · {item.milestone || "里程碑待核"}
            </span>
            <span className={late ? styles.late : styles.muted}>
              {late && "已过期 · "}
              {Number.isFinite(deadline)
                ? new Date(deadline).toLocaleString("zh-CN")
                : "未设日期"}
            </span>
          </div>
        </div>
      ))}
    </details>
  );
}

type Change = DeliveryData["changes"][number];
export function alternatives(data: Pick<DeliveryData, "changes" | "items">) {
  const items = new Map(data.items.map((row) => [row.id, row]));
  const open = data.changes.filter((c) =>
    ["pending", "proposed", "approved"].includes(c.status),
  );
  const reserved = new Set(
    open
      .filter(
        (c) =>
          c.status === "approved" &&
          c.item_revision &&
          items.get(c.item_id)?.revision === c.item_revision,
      )
      .map((c) => c.item_id),
  );
  return open.flatMap((change) => {
    const item = items.get(change.item_id);
    if (!item?.title) return [];
    const block =
      !item.revision || item.revision !== change.item_revision
        ? "范围版本已变或缺少版次，须重核"
        : reserved.has(item.id) && change.status !== "approved"
          ? "同项已有内部决定，暂不并入"
          : "";
    return [{ item, change, block }];
  });
}

export function quote(changes: Change[]) {
  const ids = new Set(changes.map((c) => c.item_id));
  if (ids.size !== changes.length) return null;
  const sum = (key: "additional_cost" | "effort_days") => {
    const values = changes.map((c) => c[key]);
    if (
      !values.every(
        (n): n is number =>
          typeof n === "number" && Number.isFinite(n) && n >= 0,
      )
    )
      return null;
    return values.reduce((acc, n) => acc + Math.round(n * 100), 0) / 100;
  };
  const days = changes.map((c) => c.delay_days);
  return {
    cost: sum("additional_cost"),
    effort: sum("effort_days"),
    delay:
      days.every(
        (n): n is number =>
          typeof n === "number" && Number.isFinite(n) && n >= 0,
      ) && days.length
        ? Math.max(...days)
        : null,
  };
}
export function ScopeScenario({
  data,
  prefix,
  people,
}: Jump & {
  data: DeliveryData;
  people?: { user_id: string; name: string }[];
}) {
  const [picked, choose] = useState<string[]>([]);
  const rows = alternatives(data);
  if (!rows.length) return null;
  const selected = rows
    .filter((x) => !x.block && picked.includes(x.change.id))
    .map((x) => x.change);
  const total = quote(selected);
  return (
    <details className={styles.panel}>
      <summary>试算待定变更 · {rows.length} 份</summary>
      <p className={styles.muted}>
        同一交付项一次只试算一个方案。选择另一份会替换原方案。内部试算不写入合同，不调整交付日期。
      </p>
      {selected.length > 0 && total && (
        <dl aria-live="polite" className={styles.facts}>
          <div>
            <dt>新增人日</dt>
            <dd>{total.effort ?? "待补"}</dd>
          </div>
          <div>
            <dt>新增费用</dt>
            <dd>{total.cost == null ? "待补" : "¥" + total.cost.toFixed(2)}</dd>
          </div>
          <div>
            <dt>最长单项顺延</dt>
            <dd>{total.delay == null ? "待补" : total.delay + " 天"}</dd>
          </div>
        </dl>
      )}
      {total && (
        <ScenarioPlanner
          people={people}
          estimate={total}
          choices={rows
            .filter(({ change }) => selected.includes(change))
            .map(({ item, change }) => ({
              id: change.id,
              title: item.title + " · " + change.new_value,
              days: change.delay_days,
              hint: change.dependencies,
              owner: item.owner_id,
              effort: change.effort_days,
            }))}
          jump={(id) => focusDisclosure(prefix + "-change-" + id)}
        />
      )}
      {rows.map(({ change: c, item, block }) => {
        const checked = selected.includes(c);
        return (
          <div className={styles.line} key={c.id}>
            <label>
              <input
                type="checkbox"
                disabled={!!block}
                checked={checked}
                onChange={() =>
                  choose([
                    ...selected
                      .filter((x) => x.item_id !== item.id)
                      .map((x) => x.id),
                    ...(checked ? [] : [c.id]),
                  ])
                }
              />
              {item.title} · {c.new_value}
            </label>
            <div className={styles.bar}>
              <span className={block ? styles.late : styles.muted}>
                {block || (c.status === "approved" ? "待客户确认" : "内部待审")}
              </span>
              <button
                type="button"
                onClick={() => focusDisclosure(prefix + "-change-" + c.id)}
                className={styles.action}
              >
                核对变更单
              </button>
            </div>
            {checked && (
              <p>
                依赖项 · {c.dependencies || "待补"}
                <br />
                验收影响 · {c.acceptance_impact || "待补"}
              </p>
            )}
          </div>
        );
      })}
    </details>
  );
}
