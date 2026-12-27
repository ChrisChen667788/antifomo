"use client";
import { useState, type FormEvent } from "react";
import { commercialApi, type CommercialReview } from "@/lib/api/commercial";
import {
  businessApi,
  type Opportunity,
  type OpportunityStage,
  type AssessmentInput,
  type FactKey,
  type Finding,
} from "@/lib/api/commercial-business";
import type { IntelligenceSignal } from "@/lib/api/intelligence";
import { type TeamPanelProps, stageName } from "./r21-shared";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { useIdempotency } from "./use-commercial-action";
import { useTask } from "./r21-work";

const next: Partial<Record<OpportunityStage, OpportunityStage>> = {
  lead: "discovery",
  discovery: "qualified",
  qualified: "solution",
  solution: "proposal",
  proposal: "won",
};
const required: Partial<Record<OpportunityStage, FactKey[]>> = {
  discovery: ["pain_value"],
  qualified: ["pain_value", "stakeholder_path", "timing"],
  solution: ["pain_value", "data_authorized", "capability_fit"],
  proposal: ["pain_value", "capability_fit", "stakeholder_path"],
};
const names: Record<FactKey, string[]> = {
  pain_value: ["痛点及价值", "Problem and value"],
  stakeholder_path: ["决策路径", "Decision path"],
  timing: ["决策时间", "Decision timing"],
  capability_fit: ["能力匹配", "Capability fit"],
  data_authorized: ["数据已获授权", "Data access authorised"],
  data_ready: ["数据就绪", "Data available"],
  interface_ready: ["接口就绪", "Interfaces available"],
  qualification: ["满足资格", "Eligible"],
  multi_step: ["多步协作", "Multi-step process"],
  hardware_only: ["纯硬件采购", "Hardware only"],
};
const categories = {
  knowledge: ["知识", "Knowledge"],
  automation: ["自动化", "Automation"],
  document: ["文档", "Documents"],
  analytics: ["分析", "Analytics"],
  migration: ["迁移", "Migration"],
  process: ["流程", "Process"],
};
type Props = {
  p: TeamPanelProps & { saved: (item: Opportunity) => void };
  source: IntelligenceSignal;
};
export function StageReview({ p, source }: Props) {
  const o = p.opportunity,
    en = p.lang === "en",
    i = en ? 1 : 0,
    t = (zh: string, us: string) => (en ? us : zh);
  const target = next[o.stage],
    last = o.latest_assessment,
    prior = last?.input;
  const [reset, discard] = useState(0);
  const [to, move] = useState(target),
    [dirty, mark] = useState(false),
    [editing, edit] = useState(false);
  const [changed, replace] = useState<
    Partial<Record<FactKey, Finding["value"]>>
  >({});
  const [reviews, set] = useState<CommercialReview[]>();
  const { run, error, busy } = useTask(p),
    key = useIdempotency();
  const clear = useWorkspaceUnsaved(dirty || editing);
  if (!target || !to) return null;
  const exit = required[to] ?? [];
  const missing = exit.filter(
    (k) => last?.stale || prior?.facts[k]?.value !== "yes",
  );
  const order = Array.from(
    new Set([
      ...(required[target] ?? []),
      ...(Object.keys(names) as FactKey[]),
    ]),
  );
  const options = source.spans.map((s, n) => (
    <option key={s.id} value={s.id}>
      {n + 1} · {s.text.slice(0, 120)}
    </option>
  ));
  const ref = (id: string) =>
    source.spans
      .filter((s) => s.id === id)
      .map((s) => ({
        signal_id: source.id,
        revision_id: source.revision_id,
        span_id: s.id,
        quote: s.text,
      }));
  async function find() {
    const rows = await run(async () => {
      const [drafts, reviews] = await Promise.all([
        commercialApi.drafts(p.token, o.space_id),
        commercialApi.reviews(p.token, o.space_id),
      ]);
      return reviews.filter(
        (r) =>
          r.effective &&
          r.decision === "approved" &&
          r.status === "closed" &&
          ["internal", "customer_facing"].includes(r.purpose) &&
          drafts.some(
            (d) =>
              d.id === r.draft_id &&
              d.kind === "capability" &&
              d.revision === r.draft_revision,
          ),
      );
    });
    if (rows) set(rows);
  }
  async function assess(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const read = (name: string) => String(data.get(name) ?? "").trim();
    const facts = { ...prior?.facts };
    for (const k of order) {
      const value = changed[k];
      if (value)
        facts[k] = {
          value,
          evidence: value === "unknown" ? [] : ref(read(k)),
          note: read("note-" + k),
        };
    }
    const fields = {
      problem: read("question"),
      current_process: read("process"),
      value_baseline: read("baseline"),
      problem_type: read("category") as AssessmentInput["problem_type"],
      one_off: data.has("once"),
      facts,
      expected_revision: o.revision,
      memory_mode: "local" as const,
      capability_review_id:
        facts.capability_fit?.value === "yes"
          ? changed.capability_fit
            ? read("approval")
            : prior?.capability_review_id
          : undefined,
    };
    const updated = await run(async () => {
      await businessApi.assess(p.token, o.id, {
        ...fields,
        idempotency_key: key(fields),
      });
      return businessApi.opportunity(p.token, o.id);
    });
    if (updated) {
      clear();
      p.saved(updated);
    }
  }
  async function advance(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!to || editing || missing.length) return;
    const data = new FormData(e.currentTarget);
    const fields = {
      expected_revision: o.revision,
      reason: String(data.get("reason")).trim(),
      stage: to,
      exit_evidence: ref(String(data.get("quote"))),
    };
    const updated = await run(() =>
      businessApi.changeStage(p.token, o.id, {
        ...fields,
        idempotency_key: key(fields),
      }),
    );
    if (updated) {
      clear();
      p.saved(updated);
    }
  }
  return (
    <article>
      <h2>
        {t("阶段核查", "Stage review")} · {stageName(o.stage, p.lang)}
      </h2>
      {last?.stale && (
        <p role="alert">
          {t(
            "原评估已失效，请逐项更新证据。",
            "Assessment expired. Review the evidence for each finding.",
          )}
        </p>
      )}
      {last && (
        <p>
          {last.result.problem} · {t("证据覆盖", "Evidence coverage")}{" "}
          {Math.round(last.result.priority.coverage * 100)}%
        </p>
      )}
      {missing.length > 0 && (
        <p>
          {t("还需确认", "Needs confirmation")} ·{" "}
          {missing.map((k) => names[k][i]).join(" / ")}
        </p>
      )}
      <details>
        <summary>{t("补充需求和证据", "Assess needs and evidence")}</summary>
        <form key={reset} onChange={() => edit(true)} onSubmit={assess}>
          <fieldset disabled={busy || dirty}>
            <label>
              {t("客户问题", "Customer problem")}
              <input
                name="question"
                required
                maxLength={2000}
                defaultValue={prior?.problem}
              />
            </label>
            <div className="r21-grid">
              <label>
                {t("当前流程", "Current process")}
                <input
                  name="process"
                  maxLength={2000}
                  defaultValue={prior?.current_process}
                />
              </label>
              <label>
                {t("度量基线", "Baseline measure")}
                <input
                  name="baseline"
                  maxLength={2000}
                  defaultValue={prior?.value_baseline}
                />
              </label>
              <label>
                {t("需求类型", "Problem type")}
                <select name="category" defaultValue={prior?.problem_type}>
                  {Object.entries(categories).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v[i]}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <input
                  type="checkbox"
                  name="once"
                  defaultChecked={prior?.one_off}
                />
                {t("一次性需求", "One-off request")}
              </label>
            </div>
            {order.map((k) => {
              const old = prior?.facts[k];
              return (
                <div key={k}>
                  <label>
                    {names[k][i]}
                    <select
                      value={changed[k] ?? ""}
                      onChange={(e) =>
                        replace({
                          ...changed,
                          [k]: e.target.value as Finding["value"],
                        })
                      }
                    >
                      <option value="">
                        {old
                          ? t("保留上次", "Keep previous") +
                            " · " +
                            {
                              yes: t("是", "Yes"),
                              no: t("否", "No"),
                              unknown: t("未知", "Unknown"),
                            }[old.value]
                          : t("未评估", "Unassessed")}
                      </option>
                      <option value="unknown">{t("未知", "Unknown")}</option>
                      <option value="yes">{t("是", "Yes")}</option>
                      <option value="no">{t("否", "No")}</option>
                    </select>
                  </label>
                  {!changed[k] && old && (
                    <p>
                      {old.note} {old.evidence.map((e) => e.quote).join(" / ")}
                    </p>
                  )}
                  {changed[k] && changed[k] !== "unknown" && (
                    <div className="r21-grid">
                      <label>
                        {t("原文依据", "Original excerpt")}
                        <select required name={k}>
                          <option value="">
                            {t("选择原文", "Choose evidence")}
                          </option>
                          {options}
                        </select>
                      </label>
                      <label>
                        {t("结论依据", "Reasoning")}
                        <input name={"note-" + k} maxLength={2000} />
                      </label>
                    </div>
                  )}
                  {k === "capability_fit" && changed[k] === "yes" && (
                    <>
                      <p>
                        {t(
                          "需获批能力材料。能力与客户就绪条件请用不同原文。",
                          "Use an approved capability document and separate excerpts for capability and customer readiness.",
                        )}
                      </p>
                      <button type="button" onClick={find}>
                        {t("读取已审批能力", "Load approved capabilities")}
                      </button>
                      <select
                        name="approval"
                        aria-label={t("能力审批", "Capability approval")}
                        required
                      >
                        <option value="">
                          {reviews?.length === 0
                            ? t("无有效审批", "No active approvals")
                            : t("选择审批", "Select approval")}
                        </option>
                        {reviews?.map((r) => (
                          <option key={r.id} value={r.id}>
                            {r.title} · v{r.draft_revision}
                          </option>
                        ))}
                      </select>
                    </>
                  )}
                </div>
              );
            })}
            <button className="primary">
              {t(
                "保存评估，使用本地经验",
                "Save assessment with local experience",
              )}
            </button>
          </fieldset>
        </form>
      </details>
      {p.userId === o.owner_id ? (
        <form key={reset} onSubmit={advance} onChange={() => mark(true)}>
          <fieldset disabled={busy || editing}>
            <label>
              {t("更新到", "Move to")}
              <select
                value={to}
                onChange={(e) => move(e.target.value as OpportunityStage)}
              >
                <option value={target}>{stageName(target, p.lang)}</option>
                <option value="lost">{stageName("lost", p.lang)}</option>
              </select>
            </label>
            <label>
              {t("阶段依据", "Stage evidence")}
              <select name="quote" required>
                <option value="">{t("请选择原文", "Select excerpt")}</option>
                {options}
              </select>
            </label>
            <label>
              {t("变更原因", "Reason for change")}
              <input required name="reason" maxLength={2000} />
            </label>
            {(to === "lost" || to === "won") && (
              <label>
                <input required type="checkbox" key={to} />
                {t(
                  "确认关闭商机，已核对记录",
                  "I have verified the record and confirm closing this opportunity",
                )}
              </label>
            )}
            <button disabled={missing.length > 0}>
              {t("确认阶段变更", "Confirm stage change")}
            </button>
          </fieldset>
        </form>
      ) : (
        <p>
          {t(
            "仅当前商机负责人可变更阶段。",
            "Only the opportunity owner can change stage.",
          )}
        </p>
      )}
      {(dirty || editing) && (
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            clear();
            move(target);
            replace({});
            mark(false);
            edit(false);
            discard((x) => x + 1);
          }}
        >
          {t("放弃本次修改", "Discard changes")}
        </button>
      )}
      {error}
    </article>
  );
}
