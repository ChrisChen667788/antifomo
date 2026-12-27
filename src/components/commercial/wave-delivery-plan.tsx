import { useState, type FormEvent } from "react";
import { buttonClass, fieldClass, Field } from "./ui";
import { label, type PanelProps } from "./wave-delivery-data";
import styles from "./wave-delivery.module.css";

export function DeliveryPlan({
  data,
  en,
  check,
  name,
  users,
  busy,
}: PanelProps) {
  const [timing, setTiming] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [invalid, setInvalid] = useState(false);
  const [retests, setRetests] = useState(false);
  const items = data.items;
  const title = (id: string) => items.find((r) => r.id === id)?.title || "—";
  const network = dirty ? null : data.kickoff.network;
  const count = items.filter((r) => r.retest).length;
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const payload: Record<string, unknown> = {
      acceptor: form.get("acceptor") || null,
      checked: form.getAll("gate"),
    };
    if (timing) {
      const start = new Date(String(form.get("start"))),
        end = new Date(String(form.get("deadline")));
      if (!(start < end)) {
        setInvalid(true);
        return;
      }
      payload.schedule = {
        start: start.toISOString(),
        deadline: end.toISOString(),
        tasks: items.map((item) => ({
          item: item.id,
          minutes: Number(form.get("minutes-" + item.id)),
          after: form.getAll("after-" + item.id),
        })),
      };
    }
    const updated = await check(payload);
    if (updated) setDirty(false);
  }
  if (!items.length)
    return (
      <p className={styles.note}>
        {en
          ? "No visible handoff items. Confirm the agreed scope in Delivery first."
          : "暂无可见交接项。请先在交付清单中核实约定范围。"}
      </p>
    );
  return (
    <>
      <form
        onSubmit={submit}
        onChange={() => {
          setDirty(true);
          setInvalid(false);
        }}
      >
        <fieldset disabled={busy} className={styles.stack}>
          <Field label={en ? "Proposed acceptor" : "拟定验收人"}>
            <select className={fieldClass} name="acceptor">
              <option value="">{en ? "Not assigned" : "尚未指定"}</option>
              {users.map((u) => (
                <option key={u.user_id} value={u.user_id}>
                  {name(u.user_id)}
                </option>
              ))}
            </select>
          </Field>
          <div className={styles.list}>
            {items.map((item, i) => (
              <div className={styles.row} key={item.id}>
                <p>
                  <b>
                    {i + 1}. {item.title}
                  </b>{" "}
                  · {name(item.owner)}
                </p>
                {item.prerequisites ? (
                  <label className={styles.check}>
                    <input type="checkbox" name="gate" value={item.id} />
                    {en ? "Checked" : "已核对"} · {item.prerequisites}
                  </label>
                ) : (
                  <span className={styles.warn}>
                    {en
                      ? "Add missing prerequisites in the handoff."
                      : "请在原交接项补齐启动条件"}
                  </span>
                )}
              </div>
            ))}
          </div>
          {data.exceptions.length > 0 && (
            <section className={styles.list}>
              <h4>
                {en
                  ? "Scope changes outside the base plan"
                  : "范围变更 · 单独估时"}
              </h4>
              {data.exceptions.map((x, i) => (
                <div className={styles.row} key={i}>
                  <b>
                    {title(x.item)} · {label(x.field, en)}
                  </b>
                  <p>
                    {x.effort_days === null
                      ? en
                        ? "Estimate needed"
                        : "待核工时"
                      : x.effort_days + (en ? " person-days" : " 人日")}{" "}
                    · {en ? "Delay" : "延期"} {x.delay_days}
                    {en ? " days" : " 天"} · {label(x.next, en)}
                  </p>
                </div>
              ))}
            </section>
          )}
          <label className={styles.check}>
            <input
              type="checkbox"
              checked={timing}
              onChange={(e) => setTiming(e.currentTarget.checked)}
            />
            {en
              ? "Estimate dependencies and latest starts"
              : "试排依赖关系与最晚启动时间"}
          </label>
          {timing && (
            <>
              <p className={styles.muted}>
                {en
                  ? "Device time · elapsed minutes without staffing or holiday constraints."
                  : "按设备时区与自然分钟试算，未计入排班和节假日。"}
              </p>
              <div className={styles.fields}>
                <Field label={en ? "Start" : "最早开工"}>
                  <input
                    type="datetime-local"
                    name="start"
                    required
                    className={fieldClass}
                  />
                </Field>
                <Field label={en ? "Deadline" : "计划截止"}>
                  <input
                    type="datetime-local"
                    name="deadline"
                    required
                    className={fieldClass}
                  />
                </Field>
              </div>
              {items.map((item, i) => (
                <div key={item.id} className={styles.row}>
                  <Field
                    label={
                      i +
                      1 +
                      ". " +
                      item.title +
                      (en ? " · minutes" : " · 分钟")
                    }
                  >
                    <input
                      name={"minutes-" + item.id}
                      type="number"
                      min={1}
                      max={525600}
                      className={fieldClass}
                      required
                    />
                  </Field>
                  {items.length > 1 && (
                    <details>
                      <summary>{en ? "Predecessors" : "选择前置项"}</summary>
                      {items.map((p, j) =>
                        p.id === item.id ? null : (
                          <label className={styles.check} key={p.id}>
                            <input
                              type="checkbox"
                              name={"after-" + item.id}
                              value={p.id}
                            />
                            {j + 1}. {p.title}
                          </label>
                        ),
                      )}
                    </details>
                  )}
                </div>
              ))}
            </>
          )}
          <div className={styles.line}>
            <button type="submit" className={buttonClass}>
              {en ? "Review kickoff" : "复核启动条件"}
            </button>
            <span className={styles.muted}>
              {en
                ? "For planning only. No project acceptance."
                : "仅供试算，不接收项目。"}
            </span>
          </div>
        </fieldset>
      </form>
      {invalid && (
        <p role="alert" className={styles.warn}>
          {en ? "Deadline must follow start." : "截止时间须晚于开工时间。"}
        </p>
      )}
      <p className={styles.note} role="status">
        {dirty
          ? en
            ? "Inputs changed. Review again."
            : "条件已变更，请重新复核。"
          : data.kickoff.blocked_by.map((k) => label(k, en)).join(" · ") ||
            (en ? "Ready for human review" : "可提交人工复核")}
      </p>
      {network &&
        (network.cycle.length ? (
          <p className={styles.warn} role="alert">
            {en ? "Cycle" : "循环依赖"} · {network.cycle.map(title).join(" → ")}
          </p>
        ) : (
          <div className={styles.list}>
            <h4>
              {en ? "Elapsed / total effort" : "最短历时 / 总工作量"}　
              {network.elapsed} / {network.effort} {en ? "min" : "分钟"}
            </h4>
            {network.tasks.map((t) => (
              <div className={styles.row} key={t.item}>
                <b>{title(t.item)}</b>
                {t.after.length > 0 && (
                  <p>
                    {en ? "After" : "前置项"} · {t.after.map(title).join(" / ")}
                  </p>
                )}
                <p>
                  {en ? "Earliest" : "最早"}{" "}
                  {new Date(t.earliest).toLocaleString(en ? "en" : "zh")}
                </p>
                <p>
                  {en ? "Latest" : "最晚"}{" "}
                  {new Date(t.latest).toLocaleString(en ? "en" : "zh")}
                </p>
                <span className={t.slack < 0 ? styles.warn : styles.muted}>
                  {en ? "Slack" : "余量"} {t.slack} {en ? "min" : "分钟"}
                </span>
              </div>
            ))}
          </div>
        ))}
      <div className={styles.line}>
        <h4>{en ? "Acceptance checks" : "验收与复验"}</h4>
        <label className={styles.check}>
          <input
            type="checkbox"
            checked={retests}
            onChange={(e) => setRetests(e.target.checked)}
          />
          {en ? "Only tests due" : "只看待测"} · {count}
        </label>
      </div>
      {retests && !count && (
        <p>{en ? "No test currently due." : "暂无待测项。"}</p>
      )}
      <div className={styles.list}>
        {items
          .filter((t) => !retests || t.retest)
          .map((item) => (
            <details className={styles.row} key={item.id}>
              <summary>
                <b>{item.title}</b> · {label(item.next, en)}
              </summary>
              <p>{item.criteria}</p>
              <p className={styles.muted}>
                {en ? "Scope" : "范围"} v{item.revision} ·{" "}
                {item.basis.slice(0, 12)}
              </p>
              {item.test ? (
                <>
                  <p>
                    {item.test.environment} ·{" "}
                    {item.test.result === "pass"
                      ? en
                        ? "Passed"
                        : "实测通过"
                      : en
                        ? "Failed"
                        : "实测未通过"}
                  </p>
                  <p className={styles.muted}>
                    {new Date(item.test.at).toLocaleString(en ? "en" : "zh")} ·{" "}
                    {item.test.version.slice(0, 12)}
                  </p>
                </>
              ) : (
                <p>
                  {en
                    ? "No current evidence to reuse."
                    : "没有可沿用的本版测试凭证。"}
                </p>
              )}
            </details>
          ))}
      </div>
    </>
  );
}
