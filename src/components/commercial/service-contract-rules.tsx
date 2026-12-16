"use client";
import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { ProjectForm } from "./project-form";
import { Field, fieldClass } from "./ui";
import {
  useCommercialAction,
  useIdempotency,
  type AuthBoundary,
} from "./use-commercial-action";

export type ContractPin = { id: string; revision: number };
type Terms = {
  contract_ref: string;
  sla_minutes: number;
  calendar: string;
  weekdays: number[];
  opens: string;
  closes: string;
  holidays: string[];
  work_dates: string[];
  pause_while_waiting: boolean;
  pause_rule?: "approval"|"contract";
};
type Contract = ContractPin & { data: Terms };
export function ServiceContracts(
  props: AuthBoundary & {
    token: string;
    project: string;
    editable: boolean;
    chosen: ContractPin | null;
    choose: (pin: ContractPin | null) => void;
  },
) {
  const [items, setItems] = useState<Contract[]>([]),
    [edit, setEdit] = useState(""),
    [localError, setLocalError] = useState("");
  const { perform, error, busy } = useCommercialAction(props);
  const idem = useIdempotency();
  const path = projectPath(props.project) + "/service-contracts";
  const current = items.find((row) => row.id === edit);
  async function load() {
    const res = await perform(() =>
      commercialRequest<{ items: Contract[] }>(path, props.token),
    );
    setItems(res?.value.items ?? []);
    if (!res) props.choose(null);
  }
  const values = (s: string) =>
    s
      .split(/[，,;；\s]+/)
      .map((x) => x.trim())
      .filter(Boolean);
  return (
    <details
      onToggle={(e) => {
        if (e.currentTarget === e.target && e.currentTarget.open) void load();
      }}
    >
      <summary>合同服务规则</summary>
      <Field label="新工单采用的合同版本">
        <select
          className={fieldClass}
          value={
            props.chosen ? props.chosen.id + ":" + props.chosen.revision : ""
          }
          onChange={(e) => {
            const row = items.find(
              (c) => c.id + ":" + c.revision === e.target.value,
            );
            props.choose(row ? { id: row.id, revision: row.revision } : null);
          }}
        >
          <option value="">逐单录入</option>
          {props.chosen &&
            !items.some(
              (c) =>
                c.id === props.chosen?.id &&
                c.revision === props.chosen.revision,
            ) && (
              <option value={props.chosen.id + ":" + props.chosen.revision}>
                已选合同第 {props.chosen.revision} 版
              </option>
            )}
          {items.map((c) => (
            <option value={c.id + ":" + c.revision} key={c.id}>
              {c.data.contract_ref} · 第 {c.revision} 版 · {c.data.sla_minutes}{" "}
              分钟
            </option>
          ))}
        </select>
      </Field>
      {(localError || error) && <p role="alert">{localError || error}</p>}
      {props.editable && (
        <details>
          <summary>新增或修订合同日历</summary>
          <Field label="修订合同">
            <select
              className={fieldClass}
              value={edit}
              onChange={(e) => setEdit(e.target.value)}
            >
              <option value="">新合同</option>
              {items.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.data.contract_ref}（第 {c.revision} 版）
                </option>
              ))}
            </select>
          </Field>
          <ProjectForm
            key={current?.id + ":" + current?.revision}
            busy={busy}
            submit="保存合同版本"
            fields={[
              {
                key: "ref",
                label: "合同及条款编号",
                initial: current?.data.contract_ref,
                required: true,
              },
              {
                key: "effective_at",
                label: "补充条款起效时间（按本机时区，关联存量工单时必填）",
                kind: "datetime-local",
              },
              {
                key: "sla",
                label: "合同处理时限（分钟）",
                kind: "number",
                min: 1,
                max: 525600,
                initial: String(current?.data.sla_minutes ?? 480),
                required: true,
              },
              {
                key: "calendar",
                label: "工作日历",
                options: [
                  ["custom", "按合同时段（北京时间）"],
                  ["24x7", "每天全天"],
                ],
                initial: current?.data.calendar ?? "custom",
                required: true,
              },
              {
                key: "weekdays",
                label: "每周工作日（1 为周一，7 为周日）",
                initial: (current?.data.weekdays ?? [0, 1, 2, 3, 4])
                  .map((n) => n + 1)
                  .join(","),
              },
              {
                key: "opens",
                label: "每日开始（时:分）",
                initial: current?.data.opens ?? "09:00",
                required: true,
              },
              {
                key: "closes",
                label: "每日结束（时:分）",
                initial: current?.data.closes ?? "18:00",
                required: true,
              },
              {
                key: "holidays",
                label: "休息日期（YYYY-MM-DD，逗号分隔）",
                initial: current?.data.holidays.join(","),
              },
              {
                key: "work_dates",
                label: "补班日期（YYYY-MM-DD，逗号分隔）",
                initial: current?.data.work_dates.join(","),
              },
              {
                key: "pause",
                label: "等待客户",
                options: [
                  ["yes", "仅凭批复暂停"],
                  ["contract", "合同明文允许等待期间暂停"],
                  ["no", "计入时限"],
                ],
                initial:
                  current?.data.pause_while_waiting === false ? "no" : current?.data.pause_rule==="contract" ? "contract" : "yes",
                required: true,
              },
            ]}
            send={async (f) => {
              if (current && f.ref.trim() !== current.data.contract_ref) {
                setLocalError("修订须沿用原合同编号。");
                return false;
              }
              const body = {
                contract_ref: f.ref.trim(),
                sla_minutes: Number(f.sla),
                calendar: f.calendar,
                weekdays: values(f.weekdays).map((v) => Number(v) - 1),
                opens: f.opens,
                closes: f.closes,
                holidays: values(f.holidays),
                work_dates: values(f.work_dates),
                pause_while_waiting: f.pause !== "no",
                pause_rule: f.pause==="contract"?"contract":"approval",
                ...(f.effective_at?{effective_at:new Date(f.effective_at).toISOString()}:{}),
                expected_revision: current?.revision ?? 0,
              };
              const saved = await perform(() =>
                commercialRequest<Contract>(
                  path,
                  props.token,
                  sendJSON({ ...body, idempotency_key: idem(body) }),
                ),
              );
              if (!saved) return false;
              setLocalError("");
              setItems((old) => [
                saved.value,
                ...old.filter((c) => c.id !== saved.value.id),
              ]);
              setEdit(saved.value.id);
              props.choose({
                id: saved.value.id,
                revision: saved.value.revision,
              });
              return true;
            }}
          />
        </details>
      )}
    </details>
  );
}
