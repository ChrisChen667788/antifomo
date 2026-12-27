"use client";

import { useEffect, useRef, useState } from "react";
import {
  commercialRequest,
  commercialResponse,
  CommercialApiError,
} from "@/lib/api/commercial";
import { sendJSON } from "@/lib/api/commercial-project";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import type { Book } from "./r12-bid-editor";
import { Reconcile } from "./response-reconcile";
import styles from "./response-collaboration.module.css";

type Item = { id: string; heading: string; wording: string; version: string };
type Plan = {
  revision: number;
  bid_revision: number;
  dispatch_revision: number;
  lot: string;
  plan: string | null;
  slot: number;
  sections: Item[];
  rule?: { blind: boolean; forbidden: string[]; requirement: string } | null;
  matrix: {
    id: string;
    check: string;
    sections: string[];
    draft: boolean;
    evidence: boolean;
    ready: boolean;
  }[];
  candidates: {
    key: string;
    page: number;
    text: string;
    wording: string;
    proof_count: number;
    previous: string | null;
    draft: string | null;
    state: string;
  }[];
  comments: {
    id: string;
    section: string;
    quote: string;
    severity: string;
    reason: string;
    closed: boolean;
    version: string;
  }[];
  chains: Record<
    string,
    { steps: { job: string; note: string }[]; due: string[] }
  >;
  risk_sections: string[];
  commitments: {
    metric: string;
    scope: string;
    status: string;
    observations: { label: string; section: string }[];
  }[];
  stops: string[];
  sheet: { rows: { id: string; answer: string }[]; sheet: string };
  receipt: { id: string; sha256: string } | null;
  release: null | {
    recipient: string;
    expires: string;
    live: boolean;
    approved?: string;
    files: string[];
    formats: string[];
    manifest: {
      name: string;
      bytes: number;
      pages: number | null;
      sha256: string;
      template: number;
    }[];
    registration?: { matched?: string; number: string; files: string[] };
    items: Record<string, { action: string; reason: string }>;
  };
};
const tabs = ["转入与覆盖", "分工与审阅", "承诺与披露", "文件与交接"];
const labels: Record<string, string> = {
  new: "待转入",
  missing: "原段落已移除",
  conflict: "正文已改写",
  existing: "已转入",
  different: "数值冲突",
  consistent: "同口径",
  unknown: "口径待核",
  chain: "分工未完成",
  terms: "承诺待核",
  blind: "暗标标识风险",
  source: "签发依据待重核",
  unresolved: "异议待处理",
  block: "阻断",
  suggest: "建议",
  answer: "需答复",
  price: "价格",
  period: "时限",
  latency: "时延",
  sa: "售前",
  finance: "财务",
  manager: "复核",
  delivery: "交付",
  handoff: "已签收",
  return_handoff: "已退回",
};
function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function ResponseCollaboration({
  url,
  token,
  admin,
  update,
  disabled,
  revision,
}: {
  url: string;
  token: string;
  admin: boolean;
  update: (book: Book) => void;
  disabled: boolean;
  revision: number;
}) {
  const [plan, setPlan] = useState<Plan>();
  const [tab, setTab] = useState(0);
  const [cid, choose] = useState("");
  const [conflict, setConflict] = useState<{ plan: Plan; item: Item }>();
  const [draft, setDraft] = useState<string>();
  const editor = useRef<HTMLTextAreaElement>(null);
  function discard() {
    setConflict(undefined);
    setDraft(undefined);
    edit(false);
  }
  const [sid, select] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, notify] = useState("");
  const [dirty, edit] = useState(false);
  const disclosureList = useRef<HTMLDetailsElement>(null);
  const [answers, preview] = useState<Record<string, string>>();
  const pending = useRef<AbortController | null>(null);

  useWorkspaceUnsaved(dirty);
  useEffect(() => () => pending.current?.abort(), []);
  const current = plan?.sections.find((s) => s.id === sid) ?? plan?.sections[0];
  const target =
    plan?.matrix.find((c) => c.id === cid) ??
    plan?.matrix.find((c) => c.ready) ??
    plan?.matrix[0];
  const chain = current && plan?.chains[current.id];
  const dispatch = plan?.release;
  const endpoint = url + "/collaboration";
  function leave() {
    return !dirty || window.confirm("还有未提交的编辑。确认放弃这些修改？");
  }
  async function send(
    action?: string,
    fields: Record<string, unknown> = {},
    delivery = false,
  ) {
    if (pending.current || disabled || (action && !plan)) return;
    if (
      action &&
      action !== "edit_section" &&
      (conflict || draft !== undefined)
    ) {
      notify("请先保存本节正文，或放弃修改并刷新。");
      return;
    }
    const req = new AbortController();
    pending.current = req;
    setBusy(true);
    notify("");
    try {
      const params = { cache: "no-store" as const, signal: req.signal };
      if (action === "package") {
        const res = await commercialResponse(endpoint + "/package", token, {
          ...params,
          ...sendJSON({
            dispatch_revision: plan!.dispatch_revision,
            recipient: dispatch!.recipient,
          }),
        });
        if (!req.signal.aborted) save(await res.blob(), "response-package.zip");
        return;
      }
      const result = await commercialRequest<Plan>(endpoint, token, {
        ...params,
        ...(action
          ? sendJSON({
              ...fields,
              action,
              expected_revision: plan!.revision,
              bid_revision: plan!.bid_revision,
              idempotency_key: crypto.randomUUID(),
              ...(delivery
                ? { dispatch_revision: plan!.dispatch_revision }
                : {}),
            })
          : {}),
      });
      if (req.signal.aborted) return;
      if ((action && !delivery) || revision !== result.revision) {
        const book = await commercialRequest<Book>(url, token, params);
        if (req.signal.aborted) return;
        update(book);
      }
      setPlan(result);
      discard();
      preview(undefined);
      notify(action ? "已保存，本页已更新。" : "");
    } catch (err) {
      if (req.signal.aborted) return;
      if (
        action === "edit_section" &&
        err instanceof CommercialApiError &&
        err.code === "section_conflict"
      ) {
        try {
          const latest = await commercialRequest<Plan>(endpoint, token, {
            signal: req.signal,
            cache: "no-store",
          });
          if (req.signal.aborted) return;
          const item = latest.sections.find((s) => s.id === fields.section);
          if (item && latest.bid_revision === plan?.bid_revision) {
            setConflict({ plan: latest, item });
            setDraft(String(fields.wording));
            edit(true);
            notify("已保留本地文字，请先处理本节的新稿。");
          } else notify("章节已移除或标包已换版。请复制本地文字，再重新核对。");
          return;
        } catch (failure) {
          err = failure;
        }
        if (req.signal.aborted) return;
      }
      if (
        err instanceof CommercialApiError &&
        [401, 403, 404].includes(err.status)
      ) {
        setPlan(undefined);
        preview(undefined);
        discard();
        notify("权限或来源已变化，请重新检查。");
      } else
        notify(
          "未能确认操作结果。请核对当前版本、分工和签发条件，刷新前可复制未保存的文字。",
        );
    } finally {
      if (pending.current === req) {
        pending.current = null;
        setBusy(false);
      }
    }
  }
  function submit(fn: (data: FormData) => void) {
    return (e: React.FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      fn(new FormData(e.currentTarget));
    };
  }
  async function workbook(file?: File) {
    if (!plan || pending.current || disabled) return;
    const req = new AbortController();
    pending.current = req;
    setBusy(true);
    notify("");
    const params = { cache: "no-store" as const, signal: req.signal };
    try {
      if (!file) {
        const disclose = Array.from(
          disclosureList.current?.querySelectorAll<HTMLInputElement>(
            "input:checked",
          ) ?? [],
          (el) => el.value,
        );
        const res = await commercialResponse(endpoint + "/sheet", token, {
          ...params,
          ...sendJSON({ sheet: plan.sheet.sheet, disclose }),
        });
        const blob = await res.blob();
        if (!req.signal.aborted) {
          save(blob, "questions.xlsx");
          notify(
            `已下载模板，附带 ${disclose.length} 项问题文字。请勿修改编号和校验码。`,
          );
        }
        return;
      }
      preview(undefined);
      if (file.size > 1_000_000) {
        notify("文件超过 1 MB。请仅保留原模板和文字回复。");
        return;
      }
      if (!file.name?.toLowerCase().endsWith(".xlsx")) {
        const raw = await file.text();
        if (!req.signal.aborted) receive(raw);
        return;
      }
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      for (let i = 0; i < bytes.length; i += 16384)
        binary += String.fromCharCode(...bytes.subarray(i, i + 16384));
      const rows = await commercialRequest<Plan["sheet"]>(
        endpoint + "/sheet",
        token,
        {
          ...params,
          ...sendJSON({ sheet: plan.sheet.sheet, content: btoa(binary) }),
        },
      );
      if (!req.signal.aborted) receive(JSON.stringify(rows));
    } catch (err) {
      if (req.signal.aborted) return;
      if (
        err instanceof CommercialApiError &&
        [401, 403, 404].includes(err.status)
      ) {
        setPlan(undefined);
        preview(undefined);
        discard();
        notify("权限或来源已变化，请重新检查。");
      } else if (err instanceof CommercialApiError && err.status === 409) {
        notify("标包已更新，请重新核对并下载当前模板。");
      } else
        notify(
          "无法处理模板。请保留原工作表和全部问题行，仅在回复列填写文字，不含公式和链接。",
        );
    } finally {
      if (pending.current === req) {
        pending.current = null;
        setBusy(false);
      }
    }
  }
  function receive(raw: string) {
    try {
      const parsed = JSON.parse(raw);
      if (
        !plan ||
        parsed.sheet !== plan.sheet.sheet ||
        !Array.isArray(parsed.rows) ||
        parsed.rows.length > plan.sheet.rows.length
      )
        throw Error();
      const next: Record<string, string> = {};
      const seen = new Set<string>();
      for (const row of parsed.rows) {
        if (
          !plan.sheet.rows.some((q) => q.id === row.id) ||
          seen.has(row.id) ||
          typeof row.answer !== "string" ||
          /^[=+@-]/.test(row.answer.trim()) ||
          row.answer.length > 2000
        )
          throw Error();
        seen.add(row.id);
        if (row.answer.trim()) next[row.id] = row.answer;
      }
      preview(next);
      edit(true);
      notify("");
    } catch {
      preview(undefined);
      notify("请检查包号、模板版本、重复编号及公式。只接收原模板的文本答案。");
    }
  }
  const reason = (
    <label>
      处理依据
      <input name="reason" maxLength={160} required />
    </label>
  );
  const canRelease = dispatch?.live && dispatch.approved;
  return (
    <details
      className={styles.shell}
      onToggle={(e) => {
        if (e.currentTarget.open) {
          if (!plan) void send();
        } else if (dirty) {
          e.currentTarget.open = true;
          notify("请先提交或放弃未保存的修改。");
        } else {
          pending.current?.abort();
          pending.current = null;
          setBusy(false);
          discard();
          setPlan(undefined);
          preview(undefined);
        }
      }}
    >
      <summary>响应协作与交接</summary>
      <div className={styles.bar}>
        {tabs.map((title, n) => (
          <button
            type="button"
            aria-pressed={tab === n}
            key={title}
            disabled={busy}
            onClick={() => {
              if (tab !== n && leave()) {
                discard();
                setTab(n);
                preview(undefined);
              }
            }}
          >
            {title}
          </button>
        ))}
        <button
          type="button"
          disabled={busy || disabled}
          onClick={() => {
            if (leave()) {
              setPlan(undefined);
              discard();
              void send();
            }
          }}
        >
          {dirty ? "放弃修改并刷新" : "重新核对"}
        </button>
      </div>
      <p role="status">{busy ? "正在核对标包和来源…" : message}</p>
      {plan && (
        <fieldset
          disabled={busy || disabled}
          key={plan.revision + "-" + plan.dispatch_revision}
          onInput={(e) => {
            if ((e.target as HTMLElement).closest("form")) edit(true);
          }}
        >
          <div className={styles.caption}>
            包号 {plan.lot} · 第 {plan.revision} 版 ·{" "}
            {plan.matrix.filter((m) => m.draft).length} / {plan.matrix.length}{" "}
            项已作答
            {plan.stops.length > 0 && (
              <strong> · {plan.stops.map((s) => labels[s]).join("、")}</strong>
            )}
          </div>
          {(tab === 0 || tab === 2 || tab === 3) && target && (
            <label>
              对应要求
              <select
                value={target.id}
                onChange={(e) => {
                  if (leave()) {
                    choose(e.target.value);
                    discard();
                  }
                }}
              >
                {plan.matrix.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.check}
                    {m.ready ? "" : " · 未通过复核"}
                  </option>
                ))}
              </select>
            </label>
          )}
          {tab === 0 && (
            <>
              {!plan.matrix.length && <p>先在条款与验收中拆分本包要求。</p>}
              {plan.matrix.map((m) => (
                <div className={styles.row} key={m.id}>
                  <span>{m.check}</span>
                  <span>
                    {m.sections.length} 段 · {m.draft ? "已有正文" : "待作答"} ·{" "}
                    {m.evidence ? "已附证明" : "缺证明"} ·{" "}
                    {m.ready ? "通过" : "待核"}
                  </span>
                </div>
              ))}
              <h5>内部交接</h5>
              {!plan.candidates.length && (
                <p>
                  当前没有可转入的条款。投标核对中同包、已冻结且审核通过的条款会显示在这里。
                </p>
              )}
              {plan.candidates.map((r) => (
                <form
                  key={r.key}
                  onSubmit={submit(
                    (f) =>
                      void send(String(f.get("method")), {
                        ref: r.key,
                        plan: plan.plan,
                        slot: plan.slot,
                        criterion: target?.id,
                        heading: f.get("heading"),
                        wording: f.get("wording"),
                        checked_for_disclosure: true,
                      }),
                  )}
                >
                  <strong>
                    第 {r.page} 页 · {labels[r.state]}
                  </strong>
                  <p>{r.text}</p>
                  <div className={styles.compare}>
                    {[
                      ["上次转入", r.previous],
                      ["正式草稿", r.draft],
                      ["本次交接", r.wording],
                    ].map(([title, text]) => (
                      <div key={title}>
                        <b>{title}</b>
                        <p>{text || "—"}</p>
                      </div>
                    ))}
                  </div>
                  <p>
                    关联 {r.proof_count}{" "}
                    份内部证明。证明、批注和签名不会随正文转入。
                  </p>
                  <label>
                    章节标题
                    <input
                      name="heading"
                      maxLength={160}
                      defaultValue={target?.check}
                      required
                    />
                  </label>
                  <label>
                    可对外表述
                    <textarea
                      name="wording"
                      maxLength={2000}
                      required
                      defaultValue={r.draft ?? r.wording}
                    />
                  </label>
                  <label>
                    <input type="checkbox" required />{" "}
                    我已逐项确认对外范围和对应要求
                  </label>
                  <div className={styles.bar}>
                    <select name="method" aria-label="转入策略">
                      {r.state === "new" ? (
                        <option value="adopt">新建段落</option>
                      ) : (
                        <>
                          <option value="keep">保留正式草稿</option>
                          <option value="merge">按编辑结果合并</option>
                        </>
                      )}
                    </select>
                    <button disabled={!target?.ready || r.state === "missing"}>
                      确认转入
                    </button>
                    {r.state === "existing" && (
                      <button
                        type="button"
                        onClick={() => void send("undo_import", { ref: r.key })}
                      >
                        撤回未修改的转入
                      </button>
                    )}
                  </div>
                </form>
              ))}
              <h5>离线问答</h5>
              <p>
                默认只给出已复核、尚无正文的要求编号。Excel
                模板只填蓝色回复列，允许整行调序。
              </p>
              {plan.sheet.rows.length > 0 && (
                <details
                  key={plan.sheet.sheet}
                  className={styles.allow}
                  ref={disclosureList}
                >
                  <summary>选择允许附在 Excel 里的问题文字</summary>
                  <p>
                    请逐项核实对方的查阅权限。内部草稿、证明和批注不会附带。
                  </p>
                  {plan.sheet.rows.map((q) => (
                    <label key={q.id}>
                      <input type="checkbox" value={q.id} />
                      {plan.matrix.find((x) => x.id === q.id)?.check}
                    </label>
                  ))}
                </details>
              )}
              <div className={styles.bar}>
                <button
                  type="button"
                  disabled={
                    !plan.sheet.rows.length || plan.sheet.rows.length > 500
                  }
                  onClick={() => void workbook()}
                >
                  下载 Excel 模板
                </button>
                <button
                  type="button"
                  disabled={!plan.sheet.rows.length}
                  onClick={() =>
                    save(
                      new Blob([JSON.stringify(plan.sheet, null, 2)], {
                        type: "application/json",
                      }),
                      "questions.json",
                    )
                  }
                >
                  下载文本模板
                </button>
                <label>
                  预览回复
                  <input
                    type="file"
                    accept=".json,.xlsx"
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      e.target.value = "";
                      if (file) void workbook(file);
                    }}
                  />
                </label>
              </div>
              {answers && (
                <>
                  <p>
                    已答 {Object.keys(answers).length} · 缺答{" "}
                    {plan.sheet.rows.length - Object.keys(answers).length}
                  </p>
                  {plan.sheet.rows.some((q) => !answers[q.id]) && (
                    <details className={styles.allow}>
                      <summary>查看未答项</summary>
                      {plan.sheet.rows
                        .filter((q) => !answers[q.id])
                        .map((q) => (
                          <p key={q.id}>
                            {plan.matrix.find((x) => x.id === q.id)?.check}
                          </p>
                        ))}
                    </details>
                  )}
                  {Object.entries(answers).map(([id, text]) => (
                    <p key={id}>
                      {plan.matrix.find((x) => x.id === id)?.check} · {text}
                    </p>
                  ))}
                  <button
                    type="button"
                    disabled={!Object.keys(answers).length}
                    onClick={() =>
                      void send("import_answers", {
                        answers,
                        sheet: plan.sheet.sheet,
                        confirm: true,
                      })
                    }
                  >
                    确认写入草稿
                  </button>
                </>
              )}
            </>
          )}
          {tab === 1 &&
            (!current ? (
              <p>添加正文段落后即可分工和批注。</p>
            ) : (
              <>
                <label>
                  章节
                  <select
                    value={current.id}
                    onChange={(e) => {
                      if (leave()) {
                        select(e.target.value);
                        discard();
                      }
                    }}
                  >
                    {plan.sections.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.heading}
                      </option>
                    ))}
                  </select>
                </label>
                {conflict && (
                  <Reconcile
                    base={current.wording}
                    local={draft ?? current.wording}
                    server={conflict.item.wording}
                    resolve={(text) => {
                      const changed = text !== conflict.item.wording;
                      select(conflict.item.id);
                      setPlan(conflict.plan);
                      setDraft(changed ? text : undefined);
                      edit(changed);
                      setConflict(undefined);
                      notify(
                        changed
                          ? "合并结果尚未提交，请检查并保存。"
                          : "已采用最新稿。",
                      );
                      requestAnimationFrame(() => editor.current?.focus());
                    }}
                  />
                )}
                <form
                  key={current.id}
                  onSubmit={submit(
                    (f) =>
                      !conflict &&
                      void send("edit_section", {
                        section: current.id,
                        version: current.version,
                        wording: f.get("wording"),
                      }),
                  )}
                >
                  <label>
                    本节正文
                    <textarea
                      name="wording"
                      rows={5}
                      required
                      maxLength={2000}
                      ref={editor}
                      value={draft ?? current.wording}
                      onChange={(e) => {
                        setDraft(e.target.value);
                        edit(true);
                      }}
                    />
                  </label>
                  <button disabled={!!conflict}>保存本节</button>
                </form>
                <details>
                  <summary>分工接力 · {chain?.steps.length ?? 0} / 4</summary>
                  {chain?.steps.map((s) => (
                    <p key={s.job}>
                      {labels[s.job]} · {s.note}
                    </p>
                  ))}
                  {chain && chain.steps.length < 4 && (
                    <form
                      onSubmit={submit(
                        (f) =>
                          void send("contribute", {
                            section: current.id,
                            note: f.get("note"),
                          }),
                      )}
                    >
                      <label>
                        本轮意见 · 截止{" "}
                        {new Date(
                          chain.due[chain.steps.length],
                        ).toLocaleString()}
                        <input name="note" required />
                      </label>
                      <button>完成本步</button>
                    </form>
                  )}
                  {admin && (
                    <form
                      onSubmit={submit(
                        (f) =>
                          void send("assign_chain", {
                            section: current.id,
                            deadlines: f
                              .getAll("due")
                              .map((d) => new Date(String(d)).toISOString()),
                          }),
                      )}
                    >
                      {["售前", "交付", "财务", "独立复核"].map((label) => (
                        <label key={label}>
                          {label}截止
                          <input type="datetime-local" name="due" required />
                        </label>
                      ))}
                      <button>{chain ? "重新发起接力" : "按顺序分工"}</button>
                    </form>
                  )}
                </details>
                <form
                  onSubmit={submit(
                    (f) =>
                      void send("comment", {
                        section: current.id,
                        version: current.version,
                        start: Number(f.get("start")) - 1,
                        end: Number(f.get("end")),
                        severity: f.get("severity"),
                        reason: f.get("reason"),
                      }),
                  )}
                >
                  <h5>按已保存正文批注</h5>
                  <p>{current.wording}</p>
                  <div className={styles.bar}>
                    <label>
                      首字
                      <input
                        type="number"
                        name="start"
                        min={1}
                        max={Array.from(current.wording).length}
                        required
                        defaultValue={1}
                      />
                    </label>
                    <label>
                      末字
                      <input
                        type="number"
                        name="end"
                        min={1}
                        max={Array.from(current.wording).length}
                        required
                        defaultValue={Array.from(current.wording).length}
                      />
                    </label>
                    <select aria-label="批注方式" name="severity">
                      <option value="suggest">建议</option>
                      <option value="block">阻断</option>
                      <option value="answer">需答复</option>
                    </select>
                  </div>
                  {reason}
                  <button>新增批注</button>
                </form>
                {plan.comments
                  .filter((c) => c.section === current.id)
                  .map((c) => (
                    <form
                      key={c.id}
                      onSubmit={submit(
                        (f) =>
                          void send(c.closed ? "reopen" : "resolve", {
                            comment: c.id,
                            reason: f.get("reason"),
                          }),
                      )}
                    >
                      <p>
                        {labels[c.severity]} ·{" "}
                        {c.version === current.version
                          ? "当前正文"
                          : "历史正文"}{" "}
                        · “{c.quote}”
                      </p>
                      <p>{c.reason}</p>
                      {reason}
                      <button>{c.closed ? "重新打开" : "处理批注"}</button>
                    </form>
                  ))}
              </>
            ))}
          {tab === 2 && (
            <>
              <h5>承诺比对</h5>
              {!plan.commitments.length && (
                <p>尚未识别到时延、交期或价格。请人工核对未识别的表述。</p>
              )}
              {plan.commitments.map((m) => (
                <div key={m.metric + m.scope} className={styles.row}>
                  <b>
                    {labels[m.metric] ?? m.metric} ·{" "}
                    {labels[m.scope] ?? m.scope} · {labels[m.status]}
                  </b>
                  <p>
                    {m.observations
                      .map(
                        (o) =>
                          plan.sections.find((s) => s.id === o.section)
                            ?.heading +
                          " " +
                          o.label,
                      )
                      .join(" / ")}
                  </p>
                </div>
              ))}
              <h5>暗标披露</h5>
              {plan.sections
                .filter((s) => plan.risk_sections.includes(s.id))
                .map((s) => (
                  <p key={s.id}>{s.heading} · 发现需核对的主体或个人信息</p>
                ))}
              {admin && target && (
                <form
                  onSubmit={submit(
                    (f) =>
                      void send("disclosure", {
                        requirement: target.id,
                        blind: f.has("blind"),
                        forbidden: String(f.get("tokens"))
                          .split("\n")
                          .map((s) => s.trim())
                          .filter(Boolean),
                      }),
                  )}
                >
                  <label>
                    <input
                      type="checkbox"
                      name="blind"
                      defaultChecked={plan.rule?.blind ?? false}
                    />{" "}
                    当前标包采用暗标
                  </label>
                  <label>
                    禁用名称，每行一项
                    <textarea
                      name="tokens"
                      defaultValue={plan.rule?.forbidden.join("\n") ?? ""}
                    />
                  </label>
                  <button>保存披露要求</button>
                </form>
              )}
            </>
          )}
          {tab === 3 && (
            <>
              {!plan.receipt ? (
                <p>业务签发通过后可在此核对文件。每种格式须先由另一人核读。</p>
              ) : (
                <>
                  {dispatch?.live ? (
                    <>
                      <strong>
                        {dispatch.recipient} ·{" "}
                        {dispatch.approved ? "已复核" : "待独立复核"} ·{" "}
                        {new Date(dispatch.expires).toLocaleString()} 到期
                      </strong>
                      {dispatch.manifest.map((m) => (
                        <div key={m.name} className={styles.row}>
                          <b>
                            {m.name} · {m.pages ? m.pages + " 页 · " : ""}
                            {m.bytes} B
                          </b>
                          <code>{m.sha256}</code>
                        </div>
                      ))}
                      {canRelease && dispatch.formats.length > 0 && (
                        <button
                          type="button"
                          onClick={() => void send("package")}
                        >
                          复验并下载获准文件
                        </button>
                      )}
                      <form
                        onSubmit={submit((f) => {
                          const action = String(f.get("op"));
                          if (
                            action === "register_receipt" &&
                            (!f.get("submitted") ||
                              !String(f.get("number")).trim())
                          ) {
                            notify("请填写受理号和提交时间。");
                            return;
                          }
                          void send(
                            action,
                            {
                              recipient: dispatch.recipient,
                              files:
                                action === "register_receipt"
                                  ? String(f.get("actual"))
                                      .split(/\s+/)
                                      .filter(Boolean)
                                  : dispatch.files,
                              reason: f.get("reason"),
                              ...(action === "register_receipt"
                                ? {
                                    number: f.get("number"),
                                    submitted: new Date(
                                      String(f.get("submitted")),
                                    ).toISOString(),
                                  }
                                : action === "match_receipt"
                                  ? { number: dispatch.registration?.number }
                                  : { criterion: target?.id }),
                            },
                            true,
                          );
                        })}
                      >
                        {dispatch.registration && (
                          <p>
                            受理号 {dispatch.registration.number} ·{" "}
                            {dispatch.registration.matched
                              ? "已独立核对"
                              : "待复核"}{" "}
                            · {dispatch.registration.files.length}{" "}
                            份。收讫不代表中标或验收。
                          </p>
                        )}
                        {target && dispatch.items[target.id] && (
                          <p>
                            {labels[dispatch.items[target.id].action]} ·{" "}
                            {dispatch.items[target.id].reason}
                          </p>
                        )}
                        <label>
                          办理事项
                          <select name="op">
                            {!dispatch.approved && admin && (
                              <option value="approve_release">批准清单</option>
                            )}
                            {canRelease && (
                              <option value="register_receipt">登记收讫</option>
                            )}
                            {dispatch.registration &&
                              !dispatch.registration.matched && (
                                <option value="match_receipt">复核收讫</option>
                              )}
                            {dispatch.registration?.matched && (
                              <>
                                <option value="handoff">签收本项</option>
                                <option value="return_handoff">退回本项</option>
                              </>
                            )}
                            {admin && (
                              <option value="revoke_release">撤回清单</option>
                            )}
                          </select>
                        </label>
                        {canRelease && (
                          <>
                            <label>
                              平台受理号
                              <input name="number" />
                            </label>
                            <label>
                              平台提交时间
                              <input
                                type="datetime-local"
                                name="submitted"
                                step={1}
                              />
                            </label>
                            <label>
                              实际收讫的文件摘要，每行一项
                              <textarea name="actual" />
                            </label>
                          </>
                        )}
                        {reason}
                        <button disabled={!admin && !canRelease}>
                          确认办理
                        </button>
                      </form>
                    </>
                  ) : (
                    <form
                      onSubmit={submit(
                        (f) =>
                          void send(
                            "propose_release",
                            {
                              recipient: f.get("recipient"),
                              expires: new Date(
                                String(f.get("expires")),
                              ).toISOString(),
                              reason: f.get("reason"),
                              files: [plan.receipt!.sha256],
                              formats: f.getAll("format"),
                              max_pages: Number(f.get("pages")),
                              max_bytes: Number(f.get("bytes")),
                            },
                            true,
                          ),
                      )}
                    >
                      <label>
                        接收对象
                        <input name="recipient" required />
                      </label>
                      <label>
                        授权截止
                        <input name="expires" type="datetime-local" required />
                      </label>
                      <label>
                        <input
                          type="checkbox"
                          value="bid_summary"
                          name="format"
                        />{" "}
                        业务摘要 Word 与 PDF
                      </label>
                      <label>
                        <input
                          type="checkbox"
                          value="bid_technical"
                          name="format"
                        />{" "}
                        技术应答 Word 与 PDF
                      </label>
                      <label>
                        <input
                          type="checkbox"
                          value="bid_sources"
                          name="format"
                        />
                        采购依据与答疑索引 Word 与 PDF
                      </label>
                      <label>
                        PDF 合计页数上限
                        <input
                          type="number"
                          name="pages"
                          required
                          defaultValue={200}
                          min={1}
                        />
                      </label>
                      <label>
                        文件总字节上限
                        <input
                          type="number"
                          name="bytes"
                          required
                          defaultValue={50000000}
                          min={1}
                        />
                      </label>
                      {reason}
                      <button>提交清单供独立复核</button>
                    </form>
                  )}
                </>
              )}
            </>
          )}
        </fieldset>
      )}
    </details>
  );
}
