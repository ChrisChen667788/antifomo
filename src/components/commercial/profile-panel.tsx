"use client";
import { CommercialIcon } from "./icons";
import { AdminReadState, AdminJump, focusAdminPart } from "./admin-sections";
import sections from "./admin-navigation.module.css";
import css from "./admin-sections.module.css";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import {
  FormEvent,
  useEffect,
  useState,
  useRef,
  type CSSProperties,
} from "react";
import {
  CommercialApi,
  CommercialSpace,
  DomainProfile,
  OrganizationProfile,
  ProfileRecord,
} from "@/lib/api/commercial";
import {
  AuthBoundary,
  useCommercialAction,
  useIdempotency,
} from "./use-commercial-action";
import {
  buttonClass,
  Field,
  fieldClass,
  lines,
  Notice,
  Panel,
  secondaryClass,
} from "./ui";

const routeOptions = [
  ["existing_system", "现有系统/流程"],
  ["rules", "规则与自动化"],
  ["bi", "BI与数据治理"],
  ["rag", "知识检索问答"],
  ["agent", "Agent"],
  ["document_ai", "文档与视觉"],
];
const weightLabels = {
  value: "业务价值",
  timing: "时机",
  feasibility: "实施可行性",
  fit: "供给适配",
  path: "推进路径",
};
const memoryOptions = [
  ["memmy_enabled", "允许可选 Memmy 接入"],
  ["memos_enabled", "允许可选 MemOS 接入"],
  ["team_promotion_enabled", "允许团队经验晋升流程"],
] as const;
const emptyProfile = (): OrganizationProfile => ({
  name: "",
  domains: [
    {
      key: "knowledge",
      name: "知识与智能服务",
      keywords: [],
      negative_examples: [],
      routes: ["existing_system", "rules", "bi", "rag", "agent"],
    },
  ],
  industries: [],
  regions: [],
  capability_scope: [],
  hardware_policy: "research",
  priority_weights: {
    value: 25,
    timing: 20,
    feasibility: 20,
    fit: 20,
    path: 15,
  },
  data_mode: "synthetic",
  memory_policy: {
    memmy_enabled: false,
    memos_enabled: false,
    team_promotion_enabled: false,
  },
});

export function ProfilePanel({
  api,
  token,
  space,
  onExpired,
  onForbidden,
}: {
  api: CommercialApi;
  token: string;
  space: CommercialSpace;
} & AuthBoundary) {
  const [record, setRecord] = useState<ProfileRecord | null>(null);
  const [form, setForm] = useState<OrganizationProfile>(emptyProfile);
  const { perform, busy, error, message, setMessage, setError } =
    useCommercialAction({ onExpired, onForbidden });
  const addTopic = useRef<HTMLButtonElement>(null);
  const topicList = useRef<HTMLDivElement>(null);
  const [removed, remember] = useState<
    { item: DomainProfile; index: number }[]
  >([]);
  function revealTopic(index: number) {
    requestAnimationFrame(() => {
      const topic = topicList.current?.querySelectorAll("details")[index];
      if (!topic) return;
      topic.open = true;
      focusAdminPart(topic.querySelector("input"));
    });
  }
  function restoreTopic() {
    const last = removed.at(-1);
    if (!last || form.domains.length >= 10) return;
    const domains = form.domains.slice();
    const index = Math.min(last.index, domains.length);
    domains.splice(index, 0, last.item);
    setForm({ ...form, domains });
    remember(removed.slice(0, -1));
    revealTopic(index);
  }
  const keyFor = useIdempotency();
  const owner = space.role === "owner";
  const total = Object.values(form.priority_weights).reduce(
    (sum, value) => sum + value,
    0,
  );
  const dirty =
    !!record &&
    owner &&
    JSON.stringify(form) !== JSON.stringify(record.profile ?? emptyProfile());
  useWorkspaceUnsaved(dirty);
  useEffect(() => {
    void perform(() => api.profile(token, space.space_id)).then((result) => {
      if (result) {
        remember([]);
        setRecord(result.value);
        setForm(result.value.profile ?? emptyProfile());
      }
    });
  }, [api, token, space.space_id, perform]);
  function domain(index: number, patch: Partial<DomainProfile>) {
    setForm((old) => ({
      ...old,
      domains: old.domains.map((value, i) =>
        i === index ? { ...value, ...patch } : value,
      ),
    }));
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    if (total !== 100) {
      setError("五项权重合计必须为100。");
      focusAdminPart(
        event.currentTarget.querySelector<HTMLElement>(
          '[data-admin-part="weights"]',
        ),
      );
      return;
    }
    const payload = {
      space_id: space.space_id,
      expected_revision: record?.revision ?? 0,
      profile: form,
    };
    const result = await perform(() =>
      api.saveProfile(token, { ...payload, idempotency_key: keyFor(payload) }),
    );
    if (result) {
      remember([]);
      setRecord(result.value);
      setForm(result.value.profile ?? form);
      setMessage(`配置已保存为第 ${result.value.revision} 版。`);
    }
  }
  async function reload() {
    if (dirty && !window.confirm("放弃尚未保存的配置并重新载入？")) return;
    const result = await perform(() => api.profile(token, space.space_id));
    if (result) {
      remember([]);
      setRecord(result.value);
      setForm(result.value.profile ?? emptyProfile());
      setMessage("已载入服务器版本，本地未保存输入已替换。");
    }
  }
  return (
    <Panel
      title="研究范围与排序"
      description="设置全团队关注的市场和主题。项目能力证明仍需单独核实。"
    >
      <div className={sections.revision}>
        <span data-dirty={dirty}>
          <CommercialIcon name={dirty ? "edit" : "settings"} size={16} />
          {dirty ? "修改尚未保存 · " : null}
          {record
            ? record.revision
              ? `当前第 ${record.revision} 版`
              : "尚未配置 · 默认模板"
            : "组织配置"}
        </span>
        <button
          type="button"
          className={secondaryClass}
          onClick={() => void reload()}
          disabled={busy}
        >
          重新载入配置
        </button>
      </div>
      {!record ? (
        <AdminReadState subject="组织配置" error={error} />
      ) : (
        <>
          <Notice error={error} message={message} />
          <form
            onSubmit={save}
            className={css.settings + " " + sections.form + " space-y-5"}
            data-admin-page="profile"
          >
            <AdminJump
              compact
              label="配置分区"
              items={[
                ["scope", "组织与市场"],
                ["topics", "研究主题 · " + form.domains.length],
                ["weights", "优先级权重"],
                ["memory", "记忆策略"],
                ["save", "前往保存", owner],
              ]}
            />
            <fieldset
              disabled={!owner || busy || !record}
              className="space-y-4"
            >
              <h3 data-admin-part="scope" tabIndex={-1}>
                组织与市场范围
              </h3>
              <div className="grid gap-4 md:grid-cols-2">
                <Field label="组织名称">
                  <input
                    required
                    maxLength={120}
                    className={fieldClass}
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                  />
                </Field>
                <Field label="资料范围">
                  <select
                    className={fieldClass}
                    value={form.data_mode}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        data_mode: e.target
                          .value as OrganizationProfile["data_mode"],
                      })
                    }
                  >
                    <option value="synthetic">合成演练资料</option>
                    <option value="authorized">已获授权的业务资料</option>
                  </select>
                </Field>
                <ListInput
                  label="目标行业（逗号或换行分隔）"
                  values={form.industries}
                  change={(industries) => setForm({ ...form, industries })}
                />
                <ListInput
                  label="目标地区（逗号或换行分隔）"
                  values={form.regions}
                  change={(regions) => setForm({ ...form, regions })}
                />
              </div>
              <Field label="供给范围说明（仍须能力证据核实）">
                <textarea
                  rows={3}
                  className={fieldClass}
                  value={form.capability_scope.join("\n")}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      capability_scope: e.target.value.split("\n"),
                    })
                  }
                  placeholder="逐行填写产品、解决方案、服务或伙伴范围"
                />
              </Field>
              <Field label="纯硬件项目的分流方式">
                <select
                  className={fieldClass}
                  value={form.hardware_policy}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      hardware_policy: e.target
                        .value as OrganizationProfile["hardware_policy"],
                    })
                  }
                >
                  <option value="research">保留研究，待判断</option>
                  <option value="partner">评估伙伴路径</option>
                  <option value="in_scope">在当前业务范围内</option>
                  <option value="out_of_scope">不在当前业务范围</option>
                </select>
              </Field>
              <h3 data-admin-part="topics" tabIndex={-1}>
                研究主题与匹配方式
              </h3>
              <div className="space-y-4" ref={topicList}>
                {form.domains.map((item, index) => (
                  <details
                    key={item.key}
                    className={css.topic}
                    open={
                      form.domains.length === 1 ||
                      !record?.profile?.domains.some(
                        (entry) => entry.key === item.key,
                      )
                    }
                    onInvalidCapture={(event) => {
                      event.currentTarget.open = true;
                    }}
                  >
                    <summary>
                      {index + 1}. {item.name || "新主题"}
                      <span>
                        {item.keywords.length} 个关键词 · {item.routes.length}{" "}
                        种匹配方式
                      </span>
                    </summary>
                    <fieldset
                      className="space-y-3"
                      aria-label={`主题 ${index + 1}`}
                    >
                      <Field label={`主题${index + 1}名称`}>
                        <input
                          className={fieldClass}
                          required
                          maxLength={120}
                          value={item.name}
                          onChange={(e) =>
                            domain(index, { name: e.target.value })
                          }
                        />
                      </Field>
                      <div className="grid gap-3 md:grid-cols-2">
                        <ListInput
                          label={`主题${index + 1}关键词`}
                          values={item.keywords}
                          change={(keywords) => domain(index, { keywords })}
                        />
                        <ListInput
                          label={`主题${index + 1}排除或观察样例`}
                          values={item.negative_examples}
                          change={(negative_examples) =>
                            domain(index, { negative_examples })
                          }
                        />
                      </div>
                      <div className="flex flex-wrap gap-3">
                        {routeOptions.map(([key, label]) => (
                          <label
                            key={key}
                            className="flex items-center gap-2 text-sm"
                          >
                            <input
                              type="checkbox"
                              checked={item.routes.includes(key)}
                              onChange={(e) =>
                                domain(index, {
                                  routes: e.target.checked
                                    ? [...item.routes, key]
                                    : item.routes.filter((r) => r !== key),
                                })
                              }
                            />
                            {label}
                          </label>
                        ))}
                      </div>
                      {form.domains.length > 1 && (
                        <button
                          type="button"
                          className={secondaryClass}
                          onClick={() => {
                            remember([...removed, { item, index }]);
                            setForm({
                              ...form,
                              domains: form.domains.filter(
                                (_, i) => i !== index,
                              ),
                            });
                            requestAnimationFrame(() =>
                              addTopic.current?.focus(),
                            );
                          }}
                        >
                          移除主题 {index + 1}
                        </button>
                      )}
                    </fieldset>
                  </details>
                ))}
              </div>
              <div className={sections.topicActions}>
                <button
                  type="button"
                  ref={addTopic}
                  className={secondaryClass}
                  disabled={form.domains.length >= 10}
                  onClick={() => {
                    revealTopic(form.domains.length);
                    setForm({
                      ...form,
                      domains: [
                        ...form.domains,
                        {
                          key: `domain_${crypto.randomUUID().slice(0, 8)}`,
                          name: "",
                          keywords: [],
                          negative_examples: [],
                          routes: ["existing_system", "rules", "bi"],
                        },
                      ],
                    });
                  }}
                >
                  <CommercialIcon name="plus" size={16} /> 添加研究主题
                </button>
                <span role="status">
                  {removed.length
                    ? "已移除 " +
                      (removed.at(-1)?.item.name || "新主题") +
                      " · 保存前可撤销"
                    : form.domains.length + " / 10 个主题"}
                </span>
                {!!removed.length && (
                  <button
                    type="button"
                    disabled={form.domains.length >= 10}
                    className={secondaryClass}
                    onClick={restoreTopic}
                  >
                    <CommercialIcon name="return" size={16} />
                    撤销移除
                  </button>
                )}
              </div>
              <div>
                <h3
                  className={css.weight + " mb-2"}
                  data-admin-part="weights"
                  tabIndex={-1}
                >
                  <strong>商机排序权重</strong>
                  <meter
                    className={sections.total}
                    data-invalid={total !== 100}
                    min={0}
                    max={100}
                    value={Math.min(total, 100)}
                    aria-label="权重合计"
                    aria-valuetext={total + " / 100"}
                  />
                  <span data-bad={total !== 100} aria-live="polite">
                    合计 {total} / 100 ·{" "}
                    {total === 100
                      ? "仅用于排序，不代表赢单概率"
                      : total > 100
                        ? "需减少 " + (total - 100)
                        : "还需分配 " + (100 - total)}
                  </span>
                </h3>
                <div className={sections.weights}>
                  {Object.entries(weightLabels).map(([key, label]) => (
                    <div
                      key={key}
                      style={
                        {
                          "--weight":
                            Math.min(
                              100,
                              Math.max(
                                0,
                                form.priority_weights[
                                  key as keyof typeof weightLabels
                                ],
                              ),
                            ) + "%",
                        } as CSSProperties
                      }
                    >
                      <Field label={label}>
                        <input
                          type="number"
                          min={0}
                          max={100}
                          required
                          className={fieldClass}
                          value={
                            form.priority_weights[
                              key as keyof typeof weightLabels
                            ]
                          }
                          onChange={(e) =>
                            setForm({
                              ...form,
                              priority_weights: {
                                ...form.priority_weights,
                                [key]: Number(e.target.value),
                              },
                            })
                          }
                        />
                      </Field>
                    </div>
                  ))}
                </div>
              </div>
              <details
                data-admin-part="memory"
                tabIndex={-1}
                className="rounded-xl border border-slate-200 p-4"
              >
                <summary className="cursor-pointer text-sm font-medium">
                  高级：可选记忆接入策略
                </summary>
                <p className="mt-2 text-sm text-slate-500">
                  开关仅记录是否允许可选接入，不代表已连接服务或授权资料外传。凭据由服务端管理；团队经验仍需用途审阅和权限检查。
                </p>
                <div className="mt-3 space-y-2">
                  {memoryOptions.map(([key, label]) => (
                    <label
                      key={key}
                      className="flex items-center gap-2 text-sm"
                    >
                      <input
                        type="checkbox"
                        checked={form.memory_policy?.[key] ?? false}
                        onChange={(e) =>
                          setForm({
                            ...form,
                            memory_policy: {
                              memmy_enabled: false,
                              memos_enabled: false,
                              team_promotion_enabled: false,
                              ...form.memory_policy,
                              [key]: e.target.checked,
                            },
                          })
                        }
                      />
                      {label}
                    </label>
                  ))}
                </div>
              </details>
              {owner && (
                <div
                  className={css.save}
                  data-admin-part="save"
                  tabIndex={-1}
                  role="group"
                  aria-label="保存配置"
                >
                  <button className={buttonClass} type="submit">
                    保存组织配置
                  </button>
                  <span role="status" data-dirty={dirty}>
                    {dirty
                      ? "修改尚未保存"
                      : record?.revision
                        ? `已保存第 ${record.revision} 版`
                        : ""}
                  </span>
                  {total !== 100 && (
                    <button
                      type="button"
                      className={secondaryClass}
                      onClick={(event) =>
                        focusAdminPart(
                          event.currentTarget.form?.querySelector<HTMLElement>(
                            '[data-admin-part="weights"]',
                          ),
                        )
                      }
                    >
                      检查权重 · {total} / 100
                    </button>
                  )}
                </div>
              )}
            </fieldset>
            {!owner && (
              <p className="text-sm text-slate-500">
                当前可查看配置；仅空间负责人可修改。
              </p>
            )}
            <details>
              <summary className="cursor-pointer text-sm text-slate-500">
                查看配置结构
              </summary>
              <pre
                role="region"
                tabIndex={0}
                aria-label="配置结构"
                className="mt-2 max-h-72 overflow-auto rounded-lg bg-slate-50 p-3 text-xs"
              >
                {JSON.stringify(form, null, 2)}
              </pre>
            </details>
          </form>
        </>
      )}
    </Panel>
  );
}
function ListInput({
  label,
  values,
  change,
}: {
  label: string;
  values: string[];
  change: (values: string[]) => void;
}) {
  // Keep separators while typing; normalize on blur to avoid swallowing commas/IME input.
  return (
    <Field label={label}>
      <textarea
        className={fieldClass}
        rows={2}
        value={values.join("\n")}
        onChange={(e) => change(e.target.value.split("\n"))}
        onBlur={(e) => change(lines(e.target.value))}
      />
    </Field>
  );
}
