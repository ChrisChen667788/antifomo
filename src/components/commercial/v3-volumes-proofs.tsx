import { useState, useEffect, useRef } from "react";
import {
  type Context,
  type Copy,
  type Line,
  type Metric,
  type Rule,
  get,
  say,
  fingerprint,
} from "./v3-volumes-data";
import styles from "./v3-volumes.module.css";

const dimensions = [
  "name",
  "environment",
  "hardware",
  "precision",
  "load",
  "unit",
  "value",
] as const;
function metric(d: FormData) {
  return get(d, "m_name")
    ? Object.fromEntries(
        [...dimensions, "mode", "compare"].map((k) => [k, get(d, "m_" + k)]),
      )
    : null;
}
function Measurement({
  t,
  required = false,
  value,
}: {
  t: Copy;
  required?: boolean;
  value?: Metric;
}) {
  const [enabled, toggle] = useState(required || !!value);
  return (
    <div className={styles.stack}>
      <label className={styles.check}>
        <input
          type="checkbox"
          disabled={required}
          checked={enabled}
          onChange={(e) => toggle(e.target.checked)}
        />
        {t("包含性能指标", "Include a performance measure")}
      </label>
      {enabled && (
        <div className={styles.grid}>
          {dimensions.map((k) => (
            <label key={k}>
              {say(t, k)}
              <input
                name={"m_" + k}
                defaultValue={value?.[k]}
                required
                maxLength={80}
                pattern={
                  k === "value" ? "[0-9]{1,12}([.][0-9]{1,8})?" : undefined
                }
              />
            </label>
          ))}
          <label>
            {say(t, "mode")}
            <select name="m_mode" defaultValue={value?.mode}>
              <option value="sustained">{say(t, "sustained")}</option>
              <option value="peak">{say(t, "peak")}</option>
            </select>
          </label>
          <label>
            {say(t, "compare")}
            <select name="m_compare" defaultValue={value?.compare}>
              <option value="ge">≥</option>
              <option value="le">≤</option>
            </select>
          </label>
        </div>
      )}
    </div>
  );
}
function show(t: Copy, m: Metric) {
  return [
    m.name,
    (m.compare === "ge" ? "≥" : "≤") + m.value,
    m.unit,
    say(t, m.mode),
    m.hardware,
    m.precision,
    m.load,
    m.environment,
  ].join(" · ");
}
function treeText(t: Copy, rule: Rule): string {
  return (
    rule.kind ||
    (rule.take ? t("任选", "Choose ") + rule.take : t("全部", "All")) +
      " (" +
      (rule.children ?? []).map((n) => treeText(t, n)).join(", ") +
      ")"
  );
}
function Tree({
  t,
  value,
  change,
  level = 1,
}: {
  t: Copy;
  value: Rule;
  change: (next: Rule) => void;
  level?: number;
}) {
  const children = value.children ?? [];
  if (!children.length)
    return (
      <div className={styles.toolbar}>
        <label>
          {t("材料类别", "Proof type")}
          <input
            name="kind_leaf"
            required
            maxLength={80}
            value={value.kind ?? ""}
            onChange={(e) => change({ kind: e.target.value })}
          />
        </label>
        {level < 4 && (
          <button
            type="button"
            onClick={() => change({ children: [value, { kind: "" }] })}
          >
            {t("拆为组合", "Make a group")}
          </button>
        )}
      </div>
    );
  return (
    <fieldset className={styles.group}>
      <legend>{t("联合证明", "Proof group")}</legend>
      <div className={styles.toolbar}>
        <label>
          {t("门槛", "Require")}
          <select
            value={value.take ?? 0}
            onChange={(e) =>
              change({ ...value, take: Number(e.target.value) || null })
            }
          >
            <option value="0">{t("全部", "All")}</option>
            {children.map((_, i) => (
              <option key={i} value={i + 1}>
                {t("任选 ", "Any ")}
                {i + 1}
              </option>
            ))}
          </select>
        </label>
        {children.length < 8 && (
          <button
            type="button"
            onClick={() =>
              change({ ...value, children: [...children, { kind: "" }] })
            }
          >
            {t("添加材料", "Add type")}
          </button>
        )}
      </div>
      {children.map((node, i) => (
        <div className={styles.toolbar} key={i}>
          <Tree
            t={t}
            value={node}
            change={(next) =>
              change({
                ...value,
                children: children.map((existing, n) =>
                  n === i ? next : existing,
                ),
              })
            }
            level={level + 1}
          />
          <button
            type="button"
            onClick={() => {
              const remain = children.filter((_, n) => n !== i);
              change(
                remain.length === 1
                  ? remain[0]
                  : { children: remain, take: null },
              );
            }}
          >
            {t("移除", "Remove")}
          </button>
        </div>
      ))}
    </fieldset>
  );
}
export function ProofShelf({
  t,
  desk,
  volume: v,
  manager,
  writer,
  submit,
  activeProof,
  visit,
}: Context & {
  activeProof?: string;
  visit: (lot: string, line: string, proof: string) => void;
}) {
  const returnFocus = useRef<HTMLElement>(null);
  useEffect(() => {
    if (activeProof) returnFocus.current?.focus();
  }, [activeProof]);
  const [renew, setRenew] = useState("");
  const old = desk.proofs.find((p) => p.id === renew);
  return (
    <div className={styles.stack}>
      <p>
        {t(
          "只登记经授权原件的摘要、来源和适用条件。续发后需逐条选择新证并重新复核。",
          "Record only authorised file digests, locations and conditions. Select and review each renewal separately.",
        )}
      </p>
      {desk.proofs.map((p) => (
        <details key={p.id} open={activeProof === p.id}>
          <summary ref={activeProof === p.id ? returnFocus : undefined}>
            {p.kind} · {p.serial} · {p.start} – {p.end}{" "}
            {p.revoked && say(t, "revoked")}
          </summary>
          <p>
            {[
              p.issuer,
              p.bidder,
              p.product,
              p.lots.join(", "),
              p.delegate
                ? t("可转授权", "Delegation allowed")
                : t("不可转授权", "No delegation"),
              p.location,
              p.exclusive,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {p.metric && <p>{show(t, p.metric)}</p>}
          {p.gap_days != null && (
            <p>
              {p.gap_days > 0
                ? say(t, "gap")
                : p.gap_days < 0
                  ? t("重叠", "Overlap")
                  : t("连续", "Continuous")}{" "}
              · {Math.abs(p.gap_days)} {t("天", "days")}
            </p>
          )}
          <code>{p.digest}</code>
          {desk.volumes.map((book) => {
            const used = book.rows.filter(
              (row) =>
                book.parts[row.part - 1]?.readable &&
                row.response?.proofs.includes(p.id),
            );
            return used.length ? (
              <div key={book.id} className={styles.stack}>
                <strong>
                  {book.lot} · {t("涉及条款", "Affected lines")} {used.length}
                </strong>
                <ul className={styles.list}>
                  {used.map((r) => (
                    <li key={r.ref} className={styles.partProgress}>
                      <span>
                        {t("原页", "Page")} {r.page} · {say(t, r.status)} ·{" "}
                        {r.text.slice(0, 90)}
                        {r.text.length > 90 ? "…" : ""}
                      </span>
                      {book.block ? (
                        <small>{t("本卷已锁定", "Volume locked")}</small>
                      ) : (
                        <button
                          type="button"
                          onClick={() => visit(book.id, r.ref, p.id)}
                        >
                          {t("定位条款", "Open clause")} · {book.lot} · {r.page}{" "}
                          / {r.line}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null;
          })}
          {p.revoked ? (
            <p>{p.revoked.reason}</p>
          ) : (
            manager && (
              <form
                className={styles.toolbar}
                onSubmit={submit((d) => ({
                  action: "revoke",
                  proof: p.id,
                  reason: get(d, "reason"),
                }))}
              >
                <label>
                  {t("撤回依据", "Revocation reason")}
                  <input name="reason" minLength={3} required />
                </label>
                <button>{t("撤回本版证明", "Revoke this version")}</button>
              </form>
            )
          )}
        </details>
      ))}
      {writer && (
        <form
          className={styles.stack}
          onSubmit={submit(async (d) => ({
            action: "evidence",
            replaces: renew || null,
            digest: await fingerprint(d.get("file") as File),
            ...Object.fromEntries(
              [
                "issuer",
                "bidder",
                "product",
                "serial",
                "kind",
                "location",
                "start",
                "end",
              ].map((k) => [k, get(d, k)]),
            ),
            lots: get(d, "lots")
              .split(/[,，]/)
              .map((s) => s.trim()),
            delegate: d.has("delegate"),
            exclusive: get(d, "exclusive") || null,
            metric: metric(d),
          }))}
        >
          <label>
            {t("版本关系", "Version chain")}
            <select value={renew} onChange={(e) => setRenew(e.target.value)}>
              <option value="">{t("新证明", "New evidence")}</option>
              {desk.proofs.map((p) => (
                <option key={p.id} value={p.id}>
                  {t("续发", "Renew")} · {p.serial} · {p.start}
                </option>
              ))}
            </select>
          </label>
          <div key={renew} className={styles.grid}>
            <label>
              {t("本地原件（不上传）", "Local original (stays here)")}
              <input type="file" name="file" required />
            </label>
            <label>
              {t("证书编号", "Serial")}
              <input
                name="serial"
                defaultValue={old?.serial}
                readOnly={!!old}
                required
              />
            </label>
            <label>
              {t("材料类别", "Proof type")}
              <input
                name="kind"
                defaultValue={old?.kind}
                readOnly={!!old}
                required
              />
            </label>
            <label>
              {t("原件定位", "Source locator")}
              <input name="location" required />
            </label>
            {(["issuer", "bidder", "product"] as const).map((k) => (
              <label key={k}>
                {say(t, k)}
                <input
                  name={k}
                  defaultValue={old?.[k] ?? v[k]}
                  readOnly={k === "issuer" && !!old}
                  required
                />
              </label>
            ))}
            <label>
              {t("标包（逗号分隔）", "Lots (comma-separated)")}
              <input name="lots" defaultValue={v.lot} required />
            </label>
            <label>
              {t("有效期起", "Valid from")}
              <input type="date" name="start" required />
            </label>
            <label>
              {t("有效期止", "Valid through")}
              <input type="date" name="end" required />
            </label>
            <label>
              {t("互斥组（选填）", "Exclusive group (optional)")}
              <input name="exclusive" />
            </label>
            <label className={styles.check}>
              <input name="delegate" type="checkbox" />
              {t("允许转授权", "Delegation allowed")}
            </label>
          </div>
          <Measurement t={t} />
          <button className="primary">
            {t("登记证明", "Record evidence")}
          </button>
        </form>
      )}
    </div>
  );
}
export function Response({
  row,
  t,
  desk,
  submit,
  volume: v,
  name,
  userId,
}: Context & { row: Line }) {
  const saved = row.response;
  const [rule, change] = useState<Rule>(
    saved?.rule ?? { kind: row.required[0] ?? "" },
  );
  const [needed, need] = useState(!!(row.needs_proof || saved?.rule));
  const check = row.check;
  return (
    <div className={styles.stack}>
      {saved && (
        <div className={styles.stack}>
          <p>
            {name(saved.actor)} · {saved.note}
          </p>
          {saved.rule && <p>{treeText(t, saved.rule)}</p>}
          {saved.metric && <p>{show(t, saved.metric)}</p>}
          {saved.proofs.map((key) => {
            const p = desk.proofs.find((p) => p.id === key);
            return (
              p && (
                <div key={key}>
                  <strong>
                    {p.kind} · {p.serial} · {p.location}
                  </strong>
                  <p>
                    {p.start} – {p.end} · {p.lots.join(", ")} · {p.bidder}
                  </p>
                  {p.metric && <p>{show(t, p.metric)}</p>}
                  {check?.errors[key] && (
                    <p className={styles.alert}>
                      {check.errors[key]
                        .map((code) => say(t, code))
                        .join(" · ")}
                    </p>
                  )}
                </div>
              )
            );
          })}
          {check && !check.usable && (
            <p className={styles.alert}>
              {check.manual
                ? t(
                    "组合过多，请人工复核。",
                    "Too many combinations. Manual review required.",
                  )
                : t("待补证明", "Evidence gaps") +
                  " · " +
                  check.gaps.map((g) => say(t, g)).join(", ")}
            </p>
          )}
          {row.review && (
            <p>
              {name(row.review.actor)} · {row.review.reason}
            </p>
          )}
        </div>
      )}
      {row.owner === userId && (
        <form
          className={styles.stack}
          onSubmit={submit((d) => ({
            action: "respond",
            volume: v.id,
            ref: row.ref,
            note: get(d, "note"),
            proofs: needed ? d.getAll("proofs") : [],
            rule: needed ? rule : null,
            metric: needed ? metric(d) : null,
          }))}
        >
          <label>
            {t("新的内部回复", "New internal response")}
            <textarea
              required
              name="note"
              minLength={3}
              maxLength={650}
              defaultValue={saved?.note ?? row.draft ?? ""}
            />
          </label>
          <label className={styles.check}>
            <input
              type="checkbox"
              checked={needed}
              disabled={row.needs_proof}
              onChange={(e) => need(e.target.checked)}
            />
            {t("需关联证明", "Evidence required")}
          </label>
          {needed && (
            <>
              <Tree t={t} value={rule} change={change} />
              <p>
                {t(
                  "按证明类别填写规则，最多 4 层、24 个节点。请显式勾选适用版本。",
                  "Use exact proof type names, up to 4 levels and 24 nodes. Select the applicable versions.",
                )}
              </p>
              {desk.proofs.map((p) => (
                <label key={p.id} className={styles.check}>
                  <input
                    name="proofs"
                    value={p.id}
                    type="checkbox"
                    disabled={!!p.revoked}
                    defaultChecked={saved?.proofs.includes(p.id)}
                  />
                  {p.kind} · {p.serial} · {p.start} – {p.end}{" "}
                  {p.revoked && say(t, "revoked")}
                </label>
              ))}
              <Measurement
                t={t}
                required={row.needs_metric}
                value={saved?.metric}
              />
            </>
          )}
          <button className="primary">
            {t("提交内部复核", "Submit for internal review")}
          </button>
        </form>
      )}
      {saved &&
        row.owner !== userId &&
        ["review", "proof"].includes(row.status) && (
          <form
            className={styles.toolbar}
            onSubmit={submit((d) => ({
              action: "review",
              volume: v.id,
              ref: row.ref,
              approve: get(d, "decision") === "approve",
              reason: get(d, "reason"),
            }))}
          >
            <label>
              {t("复核意见", "Review note")}
              <input name="reason" required minLength={3} />
            </label>
            <label>
              {t("复核结论", "Decision")}
              <select name="decision" required defaultValue="">
                <option value="">{t("请选择", "Choose")}</option>
                <option value="approve" disabled={!!check && !check.usable}>
                  {t("通过", "Approve")}
                </option>
                <option value="return">{t("退回", "Return")}</option>
              </select>
            </label>
            <button>{t("确认复核", "Record review")}</button>
          </form>
        )}
    </div>
  );
}
