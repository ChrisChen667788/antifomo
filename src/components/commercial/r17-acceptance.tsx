"use client";
import { useState } from "react";
import { type Lot, type Action, actionLabels } from "./r11-delivery-fields";
import styles from "./r17-delivery.module.css";

export function consistentRuns({
  protocol: p,
  samples: s,
  history_only,
}: Lot["data"]) {
  if (
    history_only ||
    !p?.basis_digest ||
    !p.conditions_digest ||
    !s.length ||
    p.sample_size < 1
  )
    return false;
  const ids = new Set<string>();
  return s.every((run, i) => {
    if (!run.run_id || ids.has(run.run_id)) return false;
    ids.add(run.run_id);
    return (
      run.trace_id === s[0].run_id &&
      run.parent_run === (i ? s[i - 1].run_id : null) &&
      run.conditions_digest === p.conditions_digest &&
      run.basis_digest === p.basis_digest &&
      run.tested === p.sample_size &&
      Number.isInteger(run.passed) &&
      run.passed >= 0 &&
      run.passed <= run.tested &&
      run.meets === run.passed * 100 >= run.tested * p.minimum_percent
    );
  });
}

const kind: Record<string, string> = {
  sample: "首测",
  retest: "整改重跑",
  verify_sample: "独立复验",
};
const delta = (n: number) => (n > 0 ? "+" : "") + Number(n.toFixed(2));
export function RunComparison({ data: d }: { data: Lot["data"] }) {
  const [reference, choose] = useState("");
  const latest = d.samples.at(-1);
  if (!latest || !d.protocol) return null;
  if (!consistentRuns(d))
    return (
      <p className={styles.late}>
        运行记录的基线、样本条件或版本链不完整，不能对比。
      </p>
    );
  const earlier = d.samples.slice(0, -1);
  const base = earlier.find((r) => r.run_id === reference) ?? earlier.at(-1);
  const target = Math.ceil((latest.tested * d.protocol.minimum_percent) / 100);
  const change = base && latest.passed - base.passed;
  return (
    <details className={styles.panel}>
      <summary>
        本轮与历史对比 · {latest.passed} / {latest.tested} 项合格
      </summary>
      <div className={styles.bar}>
        <span>
          第 {d.samples.length} 轮 · {kind[latest.kind ?? ""] ?? "历史记录"}
        </span>
        {base && (
          <label>
            对照轮次{" "}
            <select
              value={base.run_id}
              className={styles.selector}
              onChange={(e) => choose(e.target.value)}
            >
              {earlier.map((r, i) => (
                <option key={r.run_id} value={r.run_id}>
                  第 {i + 1} 轮 · {kind[r.kind ?? ""] ?? "历史记录"} ·{" "}
                  {r.passed}/{r.tested}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <dl className={styles.facts} aria-live="polite">
        <div>
          <dt>至少合格 {target} 项</dt>
          <dd>
            {target > latest.passed
              ? "还差 " + (target - latest.passed) + " 项"
              : "达到数量要求"}
          </dd>
        </div>
        {change !== undefined && (
          <div>
            <dt>合格率变化</dt>
            <dd>{delta((100 * change) / latest.tested)} 个百分点</dd>
          </div>
        )}
        {base && (
          <div>
            <dt>每件人分钟变化</dt>
            <dd>
              {base.workflow_minutes != null && latest.workflow_minutes != null
                ? delta(latest.workflow_minutes - base.workflow_minutes)
                : "未记录"}
            </dd>
          </div>
        )}
      </dl>
      <p className={styles.muted}>
        限本批同一基线、样本清单、环境与脚本。按件数判断达标，显示的百分比经过舍入。
      </p>
    </details>
  );
}

const steps: Record<string, string[]> = {
  draft: ["verify_dependency", "protocol"],
  planned: ["sample"],
  failed: ["correct"],
  corrected: ["retest"],
  verification_pending: ["verify_sample", "assign_verifier"],
  passed: ["seal"],
  sealed: ["receipt"],
  receipt_pending: ["verify_receipt"],
  receipt_checked: ["drill"],
  launch_ready: ["takeover"],
};
export function checks(d: Lot["data"]) {
  const latest = d.samples.at(-1);
  const packet = d.packets.at(-1);
  const active = !!(
    packet?.digest &&
    !packet.withdrawn &&
    [
      "sealed",
      "receipt_pending",
      "receipt_checked",
      "launch_ready",
      "operating",
    ].includes(d.state)
  );
  const missing = d.dependencies.filter((dep) => !dep.proof);
  const receipt = packet?.receipt;
  const excluded = [
    d.samples.at(-2)?.author,
    d.correction?.author,
    ...(d.corrections ?? []).map((x) => x.author),
  ];
  const trace = consistentRuns(d);
  return [
    {
      label: "前置核实",
      ok: !missing.length,
      reason: missing.length + " 项待核",
    },
    {
      label: "测量基线",
      ok: !!d.protocol?.basis_digest,
      reason: "缺少有效方案",
    },
    {
      label: "独立复验",
      ok:
        trace &&
        latest?.kind === "verify_sample" &&
        !!latest.author &&
        !excluded.includes(latest.author) &&
        latest.meets,
      reason: d.samples.length && !trace ? "运行链待核" : "缺合格的独立记录",
    },
    {
      label: "本版证据包",
      ok: active,
      reason: packet?.withdrawn ? "已撤回" : "待封卷",
    },
    {
      label: "回执与原件",
      ok:
        active &&
        receipt?.decision === "accepted" &&
        receipt.packet_digest === packet?.digest &&
        !!receipt.checked,
      reason:
        receipt?.decision === "returned"
          ? "客户退回"
          : "待确认对应版本及核对记录",
    },
    {
      label: "上线演练",
      ok: d.drill?.result === "ready",
      reason: d.drill?.result === "failed" ? "需要重新演练" : "待记录",
    },
    {
      label: "值守交接",
      ok: d.state === "operating" && !!d.takeover?.runbook,
      reason: "待服务接收",
    },
  ];
}

export function AcceptanceSteps({
  data: d,
  actions,
  jump,
}: {
  data: Lot["data"];
  actions: Action[];
  jump: () => void;
}) {
  if (d.history_only) return null;
  const list = checks(d);
  const candidates =
    d.state === "draft" && d.dependencies.some((dep) => !dep.proof)
      ? ["verify_dependency", "reassign_dependency"]
      : (steps[d.state] ?? []);
  const next = candidates.find((k) => actions.some((a) => a.key === k));
  return (
    <details className={styles.panel}>
      <summary>
        签收与接管核对 · {list.filter((r) => !r.ok).length} 项待核
      </summary>
      <p className={styles.muted}>
        按当前可见记录逐项核对。合同签收、原件验真与上线授权仍按原流程办理。
      </p>
      {list.map((r) => (
        <div className={styles.bar + " " + styles.line} key={r.label}>
          <span>{r.label}</span>
          <span className={r.ok ? styles.muted : styles.late}>
            {r.ok ? "有记录" : r.reason}
          </span>
        </div>
      ))}
      {next ? (
        <button type="button" className={styles.action} onClick={jump}>
          定位办理事项，选择「{actionLabels[next]}」
        </button>
      ) : (
        !!candidates.length && (
          <p className={styles.muted}>
            当前无对应办理入口，请核实权限、分工与前置条件。
          </p>
        )
      )}
    </details>
  );
}
