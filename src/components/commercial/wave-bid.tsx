"use client";
import { useState } from "react";
import {
  usePreview,
  type Props,
  type Request,
  type Copy,
  type Response,
} from "./wave-bid-net";
import { Quotation } from "./wave-bid-quote";
import { Documents } from "./wave-bid-documents";
import styles from "./wave-lab.module.css";

export type Position = {
  part: number;
  page: number;
  line: number;
  ref: string;
  document: string;
  text_sha256: string;
};
type Task = {
  position: Position;
  owner: string | null;
  reason: string;
  missing?: string[];
};
type Dates = { deadline: string; opening: string; performance: string };
type Volume = {
  lot: string;
  pages: number;
  dates: Dates;
  state: string;
  gaps: Task[];
  verified: number;
  continuations: { column: number; joined: string | null; trace: Position[] }[];
};
type Scan = { volumes: Volume[]; books: { id: string; lot: string }[] };
export type Panel = { t: Copy; run: Request; clear: () => void };

export function Trail({ points, t }: { points: Position[]; t: Copy }) {
  return (
    <details>
      <summary>
        {points
          .map((p) =>
            t(
              "第 " + p.page + " 页 · 行 " + p.line,
              "p. " + p.page + " · row " + p.line,
            ),
          )
          .join(" → ")}
      </summary>
      {points.map((p) => (
        <div className={styles.item} key={p.ref}>
          <span>
            {t("分卷", "Part")} {p.part} · {p.page} / {p.line}
          </span>
          <small>
            {t("定位", "Reference")} {p.ref}
          </small>
          <small>
            {t("卷摘要", "Source hash")} {p.document}
          </small>
          <small>
            {t("行摘要", "Row hash")} {p.text_sha256}
          </small>
        </div>
      ))}
    </details>
  );
}

function Tasks({
  items,
  t,
  people,
}: {
  items: Task[];
  t: Copy;
  people: Props["assignees"];
}) {
  const words: Record<string, string> = {
    gap: t("覆盖空档", "Coverage gap"),
    scope: t("核对归属", "Check scope"),
    confirm: t("独立复核", "Seek independent review"),
    assign: t("指定责任人", "Assign an owner"),
    attach: t("补充证明", "Attach evidence"),
    repair: t("修复证明链", "Repair proof chain"),
    renew: t("补换证明", "Renew evidence"),
    deadline: t("截止", "Deadline"),
    opening: t("开标", "Opening"),
    performance: t("履约", "Performance"),
  };
  const [limit, more] = useState(10);
  return (
    <>
      {items.slice(0, limit).map((x) => (
        <div key={x.position.ref} className={styles.item}>
          <strong>
            {people.find((p) => p.user_id === x.owner)?.name ??
              (x.owner
                ? t("已指派", "Assigned") + " · " + x.owner.slice(0, 8)
                : t("待指派", "Unassigned"))}{" "}
            · {words[x.reason]}{" "}
            {x.missing?.map((key) => words[key] ?? key).join(" / ")}
          </strong>
          <Trail t={t} points={[x.position]} />
        </div>
      ))}
      {items.length > limit && (
        <button
          className="cu-button cu-button-secondary"
          type="button"
          onClick={() => more(limit + 20)}
        >
          {t("继续查看", "Show more")} · {limit}/{items.length}
        </button>
      )}
    </>
  );
}
function Evidence({
  vol,
  t,
  people,
  run,
  clear,
}: Panel & { vol: Volume; people: Props["assignees"] }) {
  const [tasks, setTasks] = useState<Task[]>();
  const [limit, more] = useState(5);
  const labels = {
    deadline: t("截止日", "Deadline"),
    opening: t("开标日", "Opening"),
    performance: t("履约日", "Performance"),
  };
  if (vol.state !== "inspect")
    return (
      <p className={styles.warn}>
        {t(
          "请先修复分卷缺页或导入异常。",
          "Resolve missing pages or failed imports first.",
        )}
      </p>
    );
  return (
    <>
      <div className={styles.note}>
        <b>{vol.pages}</b>
        {t("页", "pages")}
        <b>{vol.verified}</b>
        {t("项已复核", "verified")}
        <b>{vol.gaps.length}</b>
        {t("项待跟进", "open")}
      </div>
      <details open={!!vol.gaps.length}>
        <summary>
          {t("证明缺口与责任人", "Evidence gaps by owner")} · {vol.gaps.length}
        </summary>
        <Tasks t={t} items={vol.gaps} people={people} />
      </details>
      <details open={!!vol.continuations.length}>
        <summary>
          {t("跨页表格候选", "Table continuations")} ·{" "}
          {vol.continuations.length}
        </summary>
        <small>
          {t(
            "仅识别列数、表号和行号一致且带续页标记的文本。",
            "Only marked continuations with matching columns, table and row IDs are considered.",
          )}
        </small>
        {vol.continuations.slice(0, limit).map((c) => (
          <div className={styles.item} key={c.trace[0].ref}>
            <strong>
              {t("列", "Column")} {c.column} ·{" "}
              {c.joined ?? t("请对照原页", "Inspect source pages")}
            </strong>
            <Trail t={t} points={c.trace} />
          </div>
        ))}
        {vol.continuations.length > limit && (
          <button
            className="cu-button cu-button-secondary"
            type="button"
            onClick={() => more(limit + 10)}
          >
            {t("更多续页", "More continuations")}
          </button>
        )}
      </details>
      <form
        className={styles.card}
        onChange={() => {
          clear();
          setTasks(undefined);
        }}
        onSubmit={(e) => {
          e.preventDefault();
          setTasks(undefined);
          run<{ tasks: Task[] }>(
            {
              action: "delay",
              dates: Object.fromEntries(new FormData(e.currentTarget)),
            },
            (res) => setTasks(res.result.tasks),
          );
        }}
      >
        <h3>{t("延期后的证明有效期", "Evidence after postponement")}</h3>
        <small>
          {t(
            "将截止日推后，开标与履约日期须依次不早于前一项。只生成催办清单。",
            "Move the deadline later and keep dates in order. No reminders are sent.",
          )}
        </small>
        <div className={styles.fields}>
          {(Object.keys(labels) as (keyof Dates)[]).map((key) => (
            <label key={key}>
              {labels[key]}
              <input
                type="date"
                required
                name={key}
                min={vol.dates[key]}
                defaultValue={vol.dates[key]}
              />
            </label>
          ))}
        </div>
        <div>
          <button className="cu-button" type="submit">
            {t("推演受影响条款", "Preview affected rows")}
          </button>
        </div>
        {tasks && (
          <>
            <strong role="status">
              {t("需跟进", "Follow up")} · {tasks.length}
            </strong>
            <Tasks items={tasks} t={t} people={people} />
          </>
        )}
      </form>
    </>
  );
}
export function WaveBid(props: Props) {
  return (
    <Workspace
      {...props}
      key={JSON.stringify([
        props.opportunity.id,
        props.opportunity.revision,
        props.space.space_id,
        props.userId,
        props.token,
        props.space.role,
      ])}
    />
  );
}
function Workspace(props: Props) {
  const [scan, setScan] = useState<Response<Scan>>();
  const [lot, setLot] = useState("");
  const [mode, setMode] = useState("evidence");
  const { request, busy, message, clear, t } = usePreview(props, "bid", () =>
    setScan(undefined),
  );
  const options = (result: Scan) =>
    Array.from(new Set([...result.volumes, ...result.books].map((v) => v.lot)));
  const pick = (key: string, view: Scan) => {
    clear();
    setLot(key);
    setMode(view.volumes.some((v) => v.lot === key) ? "evidence" : "docs");
  };
  const load = () => {
    setScan(undefined);
    request<Scan>({}, (out) => {
      setScan(out);
      pick(options(out.result)[0] ?? "", out.result);
    });
  };
  const volume = scan?.result.volumes.find((v) => v.lot === lot);
  const books = scan?.result.books.filter((v) => v.lot === lot) ?? [];
  const run: Request = (data, accept) =>
    request({ ...data, lot, stamp: scan?.stamp }, accept);
  const common = { t, run, clear };
  return (
    <section className={styles.panel} aria-busy={busy}>
      <div className={styles.line}>
        <h2>{t("投标复核", "Bid review")}</h2>
        <button
          type="button"
          className="cu-button cu-button-secondary"
          disabled={busy}
          onClick={load}
        >
          {scan ? t("重新读取", "Reload") : t("读取标包", "Load lots")}
        </button>
      </div>
      <p className={styles.muted}>
        {t(
          "对照可见原卷、报价和签发件。切换工具或标包会清空临时输入，不修改项目或对外发送。",
          "Check source pages, prices and released files. Switching tools or lots clears inputs. No project changes or external messages.",
        )}
      </p>
      {scan && !lot && (
        <p role="status">
          {t(
            "暂无可见资料。请先在投标工作区导入原卷或创建响应书。",
            "No visible material. Import a source volume or create a response first.",
          )}
        </p>
      )}
      {scan && lot && (
        <fieldset
          className={styles.stack}
          style={{ padding: 0, border: 0, margin: 0 }}
          disabled={busy}
          key={lot}
        >
          <div className={styles.fields}>
            <label>
              {t("标包", "Lot")}
              <select
                value={lot}
                onChange={(e) => pick(e.target.value, scan.result)}
              >
                {options(scan.result).map((key) => (
                  <option key={key}>{key}</option>
                ))}
              </select>
            </label>
            <label>
              {t("复核内容", "Review area")}
              <select
                value={mode}
                onChange={(e) => {
                  clear();
                  setMode(e.target.value);
                }}
              >
                {volume && (
                  <option value="evidence">
                    {t("原卷与证明", "Pages and evidence")}
                  </option>
                )}
                <option value="quote">
                  {t("报价与税额", "Price and tax")}
                </option>
                {books.length > 0 && (
                  <option value="docs">
                    {t("答疑、回传与归档", "Replies, files and archive")}
                  </option>
                )}
              </select>
            </label>
          </div>
          {mode === "evidence" && volume && (
            <Evidence {...common} vol={volume} people={props.assignees} />
          )}
          {mode === "quote" && <Quotation {...common} />}
          {mode === "docs" && (
            <Documents
              {...common}
              books={books}
              readable={volume?.state === "inspect"}
            />
          )}
        </fieldset>
      )}
      {busy && (
        <p role="status">
          {t("正在核验项目与标包权限…", "Checking project and lot access…")}
        </p>
      )}
      {message && (
        <p className={styles.warn} role="alert">
          {message}
        </p>
      )}
    </section>
  );
}
