"use client";
import { useState } from "react";
import { Disclosure, post, useAuthorizedRead } from "./r8-radar-ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import type { TeamPanelProps } from "./r21-shared";
import { Notice, fieldClass, secondaryClass, buttonClass } from "./ui";

const labels = {
  condition: ["适用条件", "Use when"],
  question: ["建议先问", "Ask first"],
  stop: ["反例与暂停条件", "Stop when"],
  handoff: ["交接物", "Hand over"],
  verify: ["验证动作", "Verify"],
};
const stages = {
  lead: ["线索", "Lead"],
  discovery: ["需求发现", "Discovery"],
  qualified: ["条件确认", "Qualified"],
  solution: ["方案验证", "Solution"],
  proposal: ["商务提案", "Proposal"],
  won: ["赢单", "Won"],
};
type Texts = Record<keyof typeof labels, string>;
type Target = {
  pin: string;
  kind: "proof" | "handoff" | "shift";
  lot?: string;
  page?: number;
  line?: number;
  required?: string[];
  state?: string;
  field?: string;
  release?: number;
  transfer?: boolean;
  sla_minutes?: number;
};
type Prior = {
  id: string;
  revision: number;
  fields: Texts;
  differences: (keyof Texts)[];
};
type Method = {
  targets?: Target[];
  id: string;
  revision: number;
  fields: Texts;
  expires: string;
  job: string;
};
type Draft = Method & {
  comparisons?: Prior[];
  entry: string;
  risk: (keyof Texts)[];
  status: string;
  may_publish: boolean;
  stage: keyof typeof stages;
  region: string;
  current: boolean;
  alert: boolean;
  pilot?: { revision: number; status: string };
};
type Data = {
  stage: string;
  owner: boolean;
  manager: boolean;
  entries: { id: string; job: string }[];
  recipients: { id: string; name: string }[];
  own: Draft[];
  suggestions: Method[];
  uses: {
    revision: number;
    target?: string | null;
    method_id: string;
    version: number;
    mine: boolean;
    status: string;
    outcome: string;
  }[];
};
type Props = TeamPanelProps & { path: string };
function Methods(p: Props) {
  const i = p.lang === "en" ? 1 : 0;
  const tr = (cn: string, en: string) => (i ? en : cn);
  const [pins, setPins] = useState<Record<string, string>>({});
  const [region, setRegion] = useState("CN");
  const [q, query] = useState("");
  const list = useAuthorizedRead<Data>(
    p.path + "?" + new URLSearchParams({ region, q }).toString(),
    p.token,
    p,
  );
  const write = useCommercialAction(p);
  const key = useIdempotency();
  const data = list.data,
    busy = write.busy || list.busy;
  const chosen = (card: Method) =>
    card.targets?.find((t) => t.pin === pins[card.id]) ?? card.targets?.[0];
  const actions = (card: Method) => ({
    target: chosen(card)?.pin,
    method_id: card.id,
    version: card.revision,
    region,
  });
  async function act(
    action: string,
    expected_revision: number,
    fields: object,
  ) {
    const body = { ...fields, action, expected_revision };
    const saved = await write.perform(() =>
      post(p.path, p.token, { ...body, idempotency_key: key(body) }),
    );
    if (saved)
      write.setMessage(
        tr(
          "已保存，当前承诺与交付状态保持不变。",
          "Saved. Commitments and delivery are unchanged.",
        ),
      );
    await list.reload();
  }
  function labelTarget(t: Target) {
    if (t.kind === "proof")
      return (
        tr("待补证明", "Missing evidence") +
        " · " +
        t.lot +
        " · " +
        tr("页", "Page") +
        " " +
        t.page +
        " · " +
        tr("行", "Line") +
        " " +
        t.line +
        " · " +
        (t.required ?? []).join(" / ")
      );
    if (t.kind === "handoff")
      return (
        tr("本版交接", "Handoff") +
        " v" +
        t.release +
        " · " +
        t.state +
        (t.field ? " · " + t.field : "")
      );
    return (
      tr("本班工单", "Current ticket") +
      " · " +
      t.state +
      " · SLA " +
      t.sla_minutes +
      " min" +
      (t.transfer ? tr(" · 待接班", " · Pending transfer") : "")
    );
  }
  function describe(card: Method) {
    return (
      <dl>
        {(Object.keys(labels) as (keyof Texts)[]).map((k) => (
          <div key={k} className="grid gap-1 py-1 sm:grid-cols-[8rem_1fr]">
            <dt>{labels[k][i]}</dt>
            <dd className="break-words">{card.fields[k]}</dd>
          </div>
        ))}
      </dl>
    );
  }
  function editor(entry: string, card?: Draft) {
    return (
      <details key={entry}>
        <summary>
          {card
            ? tr("重写并重新送审", "Rewrite for review")
            : tr("提炼为新的方法草稿", "Draft a new method")}
        </summary>
        <form
          className="grid gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const form = new FormData(e.currentTarget);
            const fields = Object.fromEntries(form);
            void act(card ? "rewrite" : "draft", card?.revision ?? 0, {
              ...fields,
              days: Number(fields.days),
              audience: form.getAll("audience"),
              entry,
            });
          }}
        >
          <p>
            {tr(
              "仅填通用做法，不写客户、人名、项目、合同编号、价格或原文。",
              "General guidance only. Omit names, identifiers, prices and quotations.",
            )}
          </p>
          {(Object.keys(labels) as (keyof Texts)[]).map((k) => (
            <label key={k}>
              {labels[k][i]}
              <input
                name={k}
                required
                minLength={2}
                maxLength={220}
                defaultValue={card?.fields[k]}
                className={fieldClass}
              />
            </label>
          ))}
          <label>
            {tr("适用阶段", "Project stage")}
            <select
              className={fieldClass}
              name="stage"
              defaultValue={card?.stage}
            >
              {Object.entries(stages).map(([k, v]) => (
                <option key={k} value={k}>
                  {v[i]}
                </option>
              ))}
            </select>
          </label>
          <label>
            {tr("适用区域", "Region")}
            <select
              className={fieldClass}
              name="region"
              defaultValue={card?.region ?? region}
            >
              {["CN", "SG", "GB", "US", "EU"].map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
          </label>
          <label>
            {tr("有效天数", "Days valid")}
            <input
              className={fieldClass}
              name="days"
              type="number"
              required
              min={1}
              max={365}
              defaultValue={90}
            />
          </label>
          <fieldset>
            <legend>
              {tr(
                "明确指定可读成员，每次修订重新选择",
                "Select permitted readers for this revision",
              )}
            </legend>
            {data?.recipients.map((r) => (
              <label key={r.id} className="mr-3">
                <input type="checkbox" name="audience" value={r.id} />
                {r.name}
              </label>
            ))}
          </fieldset>
          <button className={buttonClass} disabled={busy}>
            {tr("保存待审草稿", "Save draft")}
          </button>
        </form>
      </details>
    );
  }
  return (
    <>
      <p>
        {tr(
          "只参考经独立复核的方法。原项目材料、审批和证明不会带入当前项目。",
          "Reviewed guidance only. Original approvals, evidence and project content are excluded.",
        )}
      </p>
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          setRegion(String(f.get("region")));
          query(String(f.get("q")));
        }}
      >
        <label>
          {tr("区域", "Region")}
          <select name="region" className={fieldClass}>
            {["CN", "SG", "GB", "US", "EU"].map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
        </label>
        <label>
          {tr("任务关键词", "Task keywords")}
          <input name="q" maxLength={80} className={fieldClass} />
        </label>
        <button className={secondaryClass} disabled={busy}>
          {tr("查找方法", "Search")}
        </button>
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => list.reload()}
        >
          {tr("复核权限", "Recheck access")}
        </button>
      </form>
      <Notice message={write.message} error={write.error || list.error} />
      {data && (
        <>
          {!data.suggestions.length && (
            <p>
              {tr(
                "当前岗位、区域和业务阶段下没有可用的方法。",
                "No available guidance for your role, region and project stage.",
              )}
            </p>
          )}
          {data.suggestions.map((card) => {
            const use = data.uses.find(
              (r) =>
                r.method_id === card.id &&
                r.version === card.revision &&
                (r.target ?? undefined) === chosen(card)?.pin &&
                r.status !== "recheck",
            );
            return (
              <div key={card.id} className="cu-project-card p-3">
                <b>
                  {card.job} · v{card.revision} · {card.expires.slice(0, 10)}
                </b>
                {describe(card)}
                {card.targets?.length ? (
                  <label>
                    {tr("绑定本项目待办", "Link the current task")}
                    <select
                      className={fieldClass}
                      value={chosen(card)?.pin}
                      onChange={(e) =>
                        setPins({ ...pins, [card.id]: e.target.value })
                      }
                    >
                      {card.targets.map((t) => (
                        <option key={t.pin} value={t.pin}>
                          {labelTarget(t)}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : null}
                {card.job === "service" && (
                  <p>
                    {use?.status === "verified"
                      ? tr(
                          "本班已验证，交接仍需另行确认",
                          "Verified this shift. Handoff still requires confirmation.",
                        )
                      : tr(
                          "本班待核实，不改变合同服务时限",
                          "Pending verification. Contract clocks are unchanged.",
                        )}
                  </p>
                )}
                {!use && (
                  <button
                    className={secondaryClass}
                    disabled={busy}
                    onClick={() => act("select", 0, actions(card))}
                  >
                    {tr("选用并自行核实", "Select for verification")}
                  </button>
                )}
                {use && (
                  <p>
                    {use.status} · {use.outcome}
                  </p>
                )}
                {use?.mine &&
                  use.status === "selected" &&
                  Object.entries({
                    useful: ["有帮助", "Useful"],
                    no_change: ["未见变化", "No change"],
                    rework: ["返工", "Rework"],
                  }).map(([outcome, text]) => (
                    <button
                      key={outcome}
                      disabled={busy}
                      onClick={() =>
                        act("verify", use.revision, {
                          ...actions(card),
                          outcome,
                        })
                      }
                    >
                      {text[i]}
                    </button>
                  ))}
                {use &&
                  !use.mine &&
                  use.status === "verified" &&
                  data.manager && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        act("review", use.revision, {
                          ...actions(card),
                          outcome: use.outcome,
                        })
                      }
                    >
                      {tr("复核实际反馈", "Review outcome")}
                    </button>
                  )}
              </div>
            );
          })}
          {data.uses.some((row) => row.status === "recheck") && (
            <p>
              {tr(
                "此前使用的方法已变更或无权限，需重核。",
                "Earlier guidance needs rechecking.",
              )}
            </p>
          )}
          {data.entries
            .filter((r) => !data.own.some((d) => d.entry === r.id))
            .map((r) => (
              <div key={r.id}>
                {r.job} · {r.id.slice(0, 8)}
                {editor(r.id)}
              </div>
            ))}
          {data.own.map((card) => (
            <div className="cu-project-card p-3" key={card.id}>
              <b>
                {card.job} · {card.region} · {stages[card.stage][i]} · v
                {card.revision} · {card.status}
              </b>
              {describe(card)}
              {!!card.risk.length && (
                <p role="alert">
                  {tr("请改写可能含标识的字段", "Rewrite possible identifiers")}{" "}
                  · {card.risk.map((k) => labels[k][i]).join("、")}
                </p>
              )}
              {card.alert && (
                <p role="alert">
                  {tr(
                    "已有三条经复核的返工反馈，暂停推荐。",
                    "Three reviewed rework reports. Recommendations paused.",
                  )}
                </p>
              )}
              {card.status !== "withdrawn" && card.status !== "superseded" && (
                <>
                  {editor(card.entry, card)}
                  {card.may_publish && (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const form = new FormData(e.currentTarget);
                        const resolution = String(
                          form.get("resolution") ?? "coexist",
                        );
                        const prior =
                          resolution === "coexist"
                            ? undefined
                            : card.comparisons?.find(
                                (c) => c.id === form.get("predecessor"),
                              );
                        void act("publish", card.revision, {
                          resolution,
                          predecessor: prior?.id,
                          predecessor_revision: prior?.revision,
                          keep:
                            resolution === "merge" ? form.getAll("keep") : [],
                          rationale: form.get("rationale") || undefined,
                          entry: card.entry,
                          reason: "reviewed",
                          coexist: new FormData(e.currentTarget).has("coexist"),
                        });
                      }}
                    >
                      {!!card.comparisons?.length && (
                        <>
                          <p>
                            {tr(
                              "先核对相同阶段的有效方法，反例冲突时请保留差异。",
                              "Compare methods at this stage before resolving differences.",
                            )}
                          </p>
                          {card.comparisons.map((c) => (
                            <details key={c.id}>
                              <summary>
                                {c.id.slice(0, 8)} · v{c.revision} ·{" "}
                                {c.differences.length}{" "}
                                {tr("处差异", "differences")}
                              </summary>
                              {(Object.keys(labels) as (keyof Texts)[]).map(
                                (k) => (
                                  <p key={k}>
                                    <strong>{labels[k][i]}</strong> ·{" "}
                                    {c.fields[k]}{" "}
                                    {c.differences.includes(k) && (
                                      <> → {card.fields[k]}</>
                                    )}
                                  </p>
                                ),
                              )}
                            </details>
                          ))}
                          <label>
                            {tr("处置", "Resolution")}
                            <select className={fieldClass} name="resolution">
                              <option value="coexist">
                                {tr("并存", "Coexist")}
                              </option>
                              <option value="merge">
                                {tr("合并后停用前版", "Merge and retire prior")}
                              </option>
                              <option value="replace">
                                {tr("以本版替换前版", "Replace prior")}
                              </option>
                            </select>
                          </label>
                          <label>
                            {tr("待合并或替换的版本", "Prior version")}
                            <select className={fieldClass} name="predecessor">
                              {card.comparisons.map((c) => (
                                <option key={c.id} value={c.id}>
                                  {c.id.slice(0, 8)} · v{c.revision}
                                </option>
                              ))}
                            </select>
                          </label>
                          <fieldset>
                            <legend>
                              {tr(
                                "仅合并时，从前版保留 1 至 4 项",
                                "Merge only · retain one to four earlier fields",
                              )}
                            </legend>
                            {Object.entries(labels).map(([k, v]) => (
                              <label key={k}>
                                <input type="checkbox" value={k} name="keep" />
                                {v[i]}
                              </label>
                            ))}
                          </fieldset>
                          <label>
                            {tr("判断理由", "Rationale")}
                            <select
                              name="rationale"
                              required
                              className={fieldClass}
                            >
                              <option value="">{tr("请选择", "Choose")}</option>
                              <option value="scope">
                                {tr("范围调整", "Scope changed")}
                              </option>
                              <option value="clearer">
                                {tr("操作更清晰", "Clearer steps")}
                              </option>
                              <option value="counterexample">
                                {tr("反例需要修正", "Counterexample revised")}
                              </option>
                              <option value="independent">
                                {tr("适用场景不同", "Distinct situations")}
                              </option>
                            </select>
                          </label>
                        </>
                      )}
                      <label>
                        <input type="checkbox" name="coexist" />
                        {tr(
                          "已对读同阶段方法，确认并存",
                          "Checked related methods and confirmed coexistence",
                        )}
                      </label>
                      <button disabled={busy}>
                        {tr("独立复核并发布", "Approve and publish")}
                      </button>
                    </form>
                  )}
                  <button
                    disabled={busy}
                    onClick={() =>
                      act("suspend", card.revision, {
                        entry: card.entry,
                        reason: "rework",
                      })
                    }
                  >
                    {tr("暂停推荐", "Suspend")}
                  </button>
                  <button
                    disabled={busy}
                    onClick={() =>
                      act("withdraw", card.revision, {
                        entry: card.entry,
                        reason: "outdated",
                      })
                    }
                  >
                    {tr("撤回此方法", "Retire")}
                  </button>
                </>
              )}
              {data.owner && (card.current || card.pilot) && (
                <div>
                  <small>
                    {tr(
                      "MemOS 仅本地摘要演练，未连接或外发。",
                      "MemOS digest rehearsal only. Nothing leaves this server.",
                    )}{" "}
                    {card.pilot?.status}
                  </small>
                  {card.current && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        act("simulate", card.pilot?.revision ?? 0, {
                          method_id: card.id,
                          version: card.revision,
                          consent: true,
                        })
                      }
                    >
                      {tr("同意本地演练", "Rehearse locally")}
                    </button>
                  )}
                  {card.pilot && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        act("stop", card.pilot?.revision ?? 0, {
                          method_id: card.id,
                          version: card.revision,
                        })
                      }
                    >
                      {tr("停止演练", "Stop rehearsal")}
                    </button>
                  )}
                </div>
              )}
            </div>
          ))}
        </>
      )}
    </>
  );
}
export function LocalMethods(props: Props) {
  return (
    <Disclosure
      title={
        props.lang === "en"
          ? "Reviewed guidance · local organization library"
          : "跨项目经验 · 本地方法库"
      }
    >
      <Methods {...props} />
    </Disclosure>
  );
}
