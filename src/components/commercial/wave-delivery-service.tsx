import { useState, type FormEvent } from "react";
import { buttonClass, secondaryClass, fieldClass, Field } from "./ui";
import { label, type PanelProps } from "./wave-delivery-data";
import styles from "./wave-delivery.module.css";

type Totals = Record<string, number>;

function clock(values: Totals, en: boolean) {
  const format = (value: number) =>
    new Intl.NumberFormat(en ? "en" : "zh", {
      maximumFractionDigits: 2,
    }).format((value || 0) / 60);
  const pairs = [
    ["processing", "处理", "Work"],
    ["internal_wait", "内部等待", "Internal wait"],
    ["customer_wait", "客户等待", "Customer wait"],
    ["paused", "其中暂停", "Paused within wait"],
    ["review", "其中待复核", "Disputed within wait"],
    ["verifying", "复验", "Verification"],
    ["off_shift", "非工作时间", "Off duty"],
    ["charged", "计入时长", "Charged"],
  ];
  return (
    <dl className={styles.stats}>
      {pairs
        .filter(
          ([key]) =>
            !["off_shift", "review", "verifying"].includes(key) || values[key],
        )
        .map(([key, zh, english]) => (
          <div key={key}>
            <dt>{en ? english : zh}</dt>
            <dd>
              {format(values[key])} {en ? "min" : "分钟"}
            </dd>
          </div>
        ))}
    </dl>
  );
}

export function ServicePlan({
  data,
  en,
  busy,
  check,
  name,
  users,
}: PanelProps) {
  const [ticket, setTicket] = useState("");
  const [dirty, setDirty] = useState(true);
  const [blocked, setBlocked] = useState(false);
  const current = data.cases.find((x) => x.id === ticket);
  const exclusions = users.filter((u) => u.user_id !== current?.owner);
  async function simulate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const result = await check({
      complaints: [{ case: ticket, ...Object.fromEntries(form) }],
    });
    if (result) setDirty(false);
  }
  if (!data.cases.length)
    return (
      <p className={styles.note}>
        {en
          ? "No visible cases. Check the handoff and service history before renewal."
          : "暂无可见工单。续约前请另核交接记录和服务历史。"}
      </p>
    );
  const available = data.cases.filter((x) => x.state !== "closed");
  return (
    <>
      <div className={styles.line}>
        <h4>{en ? "Renewal checks" : "续约条件盘点"}</h4>
        <label className={styles.check}>
          <input
            type="checkbox"
            checked={blocked}
            onChange={(e) => setBlocked(e.target.checked)}
          />
          {en ? "Needs review" : "只看待核"} · {data.renewal_blockers}
        </label>
      </div>
      <p className={styles.muted}>
        {en
          ? "Paused and disputed time is included in customer wait. Review renewal terms separately."
          : "暂停及待复核时间均包含在客户等待内。续约仍须单独审查合同。"}
      </p>
      {blocked && data.renewal_blockers === 0 && (
        <p>
          {en
            ? "No unresolved checks on visible cases."
            : "可见工单无待核事项。"}
        </p>
      )}
      <div className={styles.list}>
        {data.cases
          .filter((x) => !blocked || x.reasons.length)
          .map((item) => (
            <details key={item.id} className={styles.row}>
              <summary>
                <b>{item.title}</b> ·{" "}
                {item.reasons.length
                  ? item.reasons.map((r) => label(r, en)).join(" / ")
                  : label(item.state, en)}
              </summary>
              <p className={styles.muted}>
                {name(item.owner)} · v{item.revision} · {item.id.slice(-6)}
              </p>
              {clock(item.seconds, en)}
              {Object.entries(item.owners).map(([uid, totals]) => (
                <details key={uid}>
                  <summary>
                    {en ? "Shift" : "经办时段"} · {name(uid)}
                  </summary>
                  {clock(totals, en)}
                </details>
              ))}
            </details>
          ))}
      </div>
      {available.length > 0 && (
        <form onSubmit={simulate} onChange={() => setDirty(true)}>
          <fieldset disabled={busy} className={styles.stack}>
            <h4>{en ? "Complaint escalation" : "投诉升级试算"}</h4>
            <p className={styles.muted}>
              {en
                ? "Set current availability for this trial. The assignee stays unchanged."
                : "在线状态由本次人工输入，试算不会改派工单。"}
            </p>
            <Field label={en ? "Complaint case" : "投诉涉及工单"}>
              <select
                value={ticket}
                onChange={(e) => setTicket(e.target.value)}
                className={fieldClass}
              >
                <option value="">
                  {en ? "Select an open case" : "选择未关闭的工单"}
                </option>
                {available.map((c) => (
                  <option value={c.id} key={c.id}>
                    {c.title} · {c.id.slice(-6)}
                  </option>
                ))}
              </select>
            </Field>
            {current &&
              (exclusions.length < 2 ? (
                <p className={styles.warn}>
                  {en
                    ? "Two other active members are needed for backup and lead."
                    : "需要另外两名在岗成员分别担任备岗和队长。"}
                </p>
              ) : (
                <>
                  <div key={current.id} className={styles.stack}>
                    {["primary", "backup", "lead"].map((role) => (
                      <div className={styles.fields} key={role}>
                        {role === "primary" ? (
                          <p>
                            <b>{label(role, en)}</b> · {name(current.owner)}
                          </p>
                        ) : (
                          <Field label={label(role, en)}>
                            <select required name={role} className={fieldClass}>
                              <option value="">
                                {en ? "Select a person" : "请选择人员"}
                              </option>
                              {exclusions.map((p) => (
                                <option key={p.user_id} value={p.user_id}>
                                  {name(p.user_id)}
                                </option>
                              ))}
                            </select>
                          </Field>
                        )}
                        <Field
                          label={
                            label(role, en) +
                            (en ? " availability" : "在线状态")
                          }
                        >
                          <select name={role + "_state"} className={fieldClass}>
                            <option value="unknown">
                              {en ? "Unknown" : "待确认"}
                            </option>
                            <option value="offline">
                              {en ? "Offline" : "离线"}
                            </option>
                            <option value="online">
                              {en ? "Online" : "在线"}
                            </option>
                          </select>
                        </Field>
                      </div>
                    ))}
                  </div>
                  <button className={buttonClass}>
                    {en ? "Find available cover" : "查找可接手人员"}
                  </button>
                  {!dirty && current.route && (
                    <p role="status" className={styles.note}>
                      {label(current.route.role, en)}
                      {current.route.owner && " · " + name(current.route.owner)}
                    </p>
                  )}
                </>
              ))}
          </fieldset>
        </form>
      )}
    </>
  );
}

export function CustomerSummary({ en, busy, check, data }: PanelProps) {
  const [selected, setSelected] = useState<string[]>([]);
  const [confirmation, setConfirmation] = useState("");
  const [downloaded, setDownloaded] = useState(false);
  const eligible = data.cases.filter((r) => r.share_date);
  async function preview() {
    setConfirmation("");
    setDownloaded(false);
    const result = await check({ share: selected });
    if (result?.customer) setConfirmation(result.customer.confirmation);
  }
  async function download() {
    const review = await check({ share: selected, confirm: confirmation });
    setConfirmation("");
    if (!review?.customer?.csv) return;
    const link = document.createElement("a");
    const url = URL.createObjectURL(
      new Blob([review.customer.csv], { type: "text/csv;charset=utf-8" }),
    );
    link.href = url;
    link.download = "verified-service.csv";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    setDownloaded(true);
  }
  if (!data.can_export)
    return (
      <p>
        {en
          ? "Only a space owner can prepare the customer copy."
          : "仅空间负责人可准备客户版。"}
      </p>
    );
  return (
    <>
      <p className={styles.muted}>
        {en
          ? "Select only cases cleared for disclosure. The CSV contains UTC verification dates and counts. No names, pricing, case IDs or notes. Nothing is sent."
          : "只选择已获准展示的工单。CSV 仅含 UTC 验证日期和数量，排除姓名、价格、单号和复盘意见，不自动外发。"}
      </p>
      {!eligible.length ? (
        <p className={styles.note}>
          {en
            ? "A verified closure with independent team approval and no open follow-up is needed."
            : "暂无符合条件的工单。需验证关闭、团队独立复核通过且无待办回访。"}
        </p>
      ) : (
        <>
          <fieldset className={styles.list} disabled={busy}>
            <legend>
              {en ? "Cases cleared for this summary" : "本次可披露范围"}
            </legend>
            {eligible.map((c) => (
              <label key={c.id} className={styles.check}>
                <input
                  type="checkbox"
                  checked={selected.includes(c.id)}
                  onChange={(e) => {
                    setSelected(
                      e.target.checked
                        ? [...selected, c.id]
                        : selected.filter((id) => id !== c.id),
                    );
                    setConfirmation("");
                    setDownloaded(false);
                  }}
                />
                {c.title} · {c.id.slice(-6)} · {c.share_date}
              </label>
            ))}
          </fieldset>
          <button
            type="button"
            className={secondaryClass}
            disabled={busy || !selected.length}
            onClick={preview}
          >
            {en ? "Preview customer copy" : "预览客户版"} · {selected.length}
          </button>
          {confirmation && data.customer?.confirmation === confirmation && (
            <div className={styles.note}>
              <h4>{en ? "Customer copy · UTC" : "客户版 · UTC"}</h4>
              {data.customer.counts.map(([date, count]) => (
                <p key={date}>
                  {date} · {count} {en ? "verified" : "笔已验证关闭"}
                </p>
              ))}
              <button
                type="button"
                disabled={busy}
                className={buttonClass}
                onClick={download}
              >
                {en ? "Confirm scope and download CSV" : "确认范围并下载 CSV"}
              </button>
            </div>
          )}
          {downloaded && (
            <p role="status">
              {en
                ? "Download requested. No message was sent."
                : "已请求下载，未外发。"}
            </p>
          )}
        </>
      )}
    </>
  );
}
