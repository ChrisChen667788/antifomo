"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath } from "@/lib/api/commercial-project";
import { type TeamPanelProps, failureText } from "./r21-shared";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { useIdempotency } from "./use-commercial-action";
import {
  type Board,
  type Book,
  type Entry,
  label,
  localTime,
  stamp,
} from "./r22-bids-data";
import styles from "./r22-bids.module.css";

type Submission = Record<string, unknown> & { action: string };
type Actions = {
  board: Board;
  en: boolean;
  userId: string;
  submit: (body: Submission) => void;
};
const copy = (en: boolean) => (zh: string, eng: string) => (en ? eng : zh);
const caption = (en: boolean) => (key: string) =>
  label(key, en) ?? (en ? "Check source" : "核对原文");
function values(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  return (k: string) => String(data.get(k) ?? "");
}
function Editor({ board, en, submit }: Actions) {
  const t = copy(en),
    say = caption(en),
    feed = board.feed;
  const [source, choose] = useState("");
  const span = board.spans?.find((s) => s.id === source);
  const [lot, pick] = useState(feed?.lots.find((x) => x.available)?.lot ?? "");
  const [error, fail] = useState("");
  const input = useRef<HTMLTextAreaElement>(null),
    pending = useRef(0);
  const [reading, wait] = useState(false);
  const found = board.books.find((b) =>
    feed ? b.lot === lot : b.lot.toLowerCase() === lot.trim().toLowerCase(),
  );
  const option = feed?.lots.find((x) => x.lot === lot);
  const available = !feed || feed.lots.some((x) => x.available);
  async function select(file: File | undefined) {
    if (!file || !input.current) return;
    const seq = ++pending.current;
    const el = input.current;
    el.value = "";
    fail("");
    wait(true);
    try {
      if (!/\.txt$/i.test(file.name) || file.size > 120000) throw Error();
      const text = new TextDecoder("utf-8", { fatal: true }).decode(
        await file.arrayBuffer(),
      );
      if (!text.trim() || text.length > 30000 || text.includes("\0"))
        throw Error();
      if (seq === pending.current && input.current === el) el.value = text;
    } catch {
      fail(
        t(
          "请选择 3 万字以内的 UTF-8 纯文本文件。",
          "Choose a UTF-8 text file up to 30,000 characters.",
        ),
      );
    } finally {
      if (seq === pending.current) wait(false);
    }
  }
  if (board.market === "GB" && !feed)
    return (
      <p>
        {t(
          "请先在「地区与伙伴」确认关联英国公告。",
          "Link the UK notice in Markets & partners first.",
        )}
      </p>
    );
  if (feed?.block || !available) return null;
  return (
    <article>
      <h3>{t("按标包录入核对材料", "Capture one lot for review")}</h3>
      <p>
        {t(
          "只录入项目组获准查看的摘录。每行一项要求，最多 80 行。空白行计入定位，换页符切换页码。",
          "Use authorised excerpts only. One item per line, up to 80 items. Blank lines count towards line numbers. Form feeds start a new page.",
        )}
      </p>
      <form
        onSubmit={(e) => {
          const get = values(e);
          submit({
            action: "edition",
            lot: lot.trim(),
            title: get("title").trim(),
            page: Number(get("page")),
            confirmation: get("confirmation").trim(),
            text: get("text"),
            ...(span ? { span: span.id } : {}),
            ...(lot.startsWith("~")
              ? { official_reference: get("official_reference") }
              : {}),
            ...(feed ? {} : { deadline: stamp(get("deadline")) }),
            ...(found ? { replace: found.id } : {}),
          });
        }}
      >
        <div className={styles.cols}>
          <label>
            {t("标包编号", "Lot code")}
            {feed ? (
              <select value={lot} onChange={(e) => pick(e.target.value)}>
                {feed.lots
                  .filter((x) => x.available)
                  .map((x) => (
                    <option key={x.lot} value={x.lot}>
                      {x.lot || t("整单", "Whole tender")} · {say(x.decision)}
                    </option>
                  ))}
              </select>
            ) : (
              <input
                required
                maxLength={70}
                value={lot}
                onChange={(e) => pick(e.target.value)}
              />
            )}
          </label>
          {feed ? (
            <p>
              {t("公告截止", "Published deadline")}
              <br />
              {localTime(option?.deadline, en)}
            </p>
          ) : (
            <label>
              {t("递交截止（本地时间）", "Submission deadline (local)")}
              <input name="deadline" type="datetime-local" required />
            </label>
          )}
          {lot.startsWith("~") && (
            <label>
              {t(
                "原始完整包号（只核对，不保存）",
                "Exact source lot code (checked only)",
              )}
              <input name="official_reference" maxLength={192} required />
            </label>
          )}
          <label>
            {t("附件名称和版次", "Document and revision")}
            <input
              required
              name="title"
              maxLength={100}
              placeholder={t("附件 B · 第 3 版", "Schedule B · rev 3")}
            />
          </label>
          <label>
            {t("首个页码", "Starting page")}
            <input
              key={source}
              readOnly={!!span}
              name="page"
              type="number"
              min={1}
              max={99999}
              defaultValue={span?.page ?? 1}
              required
            />
          </label>
        </div>
        <label>
          {t(
            "核对记录（原公告、标包与更正）",
            "Notice, lot and amendment check",
          )}
          <input required name="confirmation" minLength={3} maxLength={650} />
        </label>
        {!!board.spans?.length && (
          <label>
            {t("材料来源", "Evidence source")}
            <select
              value={source}
              disabled={reading}
              onChange={(e) => choose(e.target.value)}
            >
              <option value="">
                {t("本地文本或粘贴", "Local text or paste")}
              </option>
              {board.spans.map((s, i) => (
                <option key={s.id} value={s.id}>
                  {t("原情报", "Project source")} {i + 1} ·{" "}
                  {s.text.slice(0, 55)}
                </option>
              ))}
            </select>
          </label>
        )}
        {!span && (
          <label>
            {t("从本机读取 .txt（可选）", "Load local .txt (optional)")}
            <input
              type="file"
              accept=".txt"
              onChange={(e) => void select(e.target.files?.[0])}
            />
          </label>
        )}
        {error && <p role="alert">{error}</p>}
        <label>
          {t("材料摘录", "Source excerpt")}
          <textarea
            required
            ref={input}
            key={source}
            defaultValue={span?.text}
            readOnly={reading || !!span}
            name="text"
            minLength={3}
            maxLength={30000}
            rows={6}
          />
        </label>
        {found && (
          <label key={found.id}>
            <input type="checkbox" required />
            {t(
              "我确认换版。该包原响应、复核与决策将退出当前工作区。",
              "Replace this edition and remove its responses, reviews and decision from the active workspace.",
            )}
          </label>
        )}
        <div>
          <button className="primary" disabled={reading}>
            {found
              ? t("确认换版", "Replace edition")
              : t("建立核对清单", "Build checklist")}
          </button>
        </div>
      </form>
    </article>
  );
}

function Detail({
  board,
  en,
  userId,
  submit,
  entry,
  book,
}: Actions & { entry: Entry; book: Book }) {
  const t = copy(en),
    say = caption(en),
    row = entry;
  const owner = entry.owner?.actor === userId;
  const has = (...jobs: string[]) => board.roles.some((r) => jobs.includes(r));
  const name = (id: string) =>
    board.team.find((m) => m.id === id)?.name ??
    t("授权已变", "Access changed");
  const phase = row.status;
  const ready = !["unassigned", "reassign"].includes(phase);
  const reply = row.response;
  const send = (data: Submission) =>
    submit({ ...data, edition: book.id, line: entry.line });
  const exception = phase === "exception";
  const canReview =
    !owner &&
    ((exception && has("legal")) ||
      (phase === "review" &&
        has("manager", "sa") &&
        row.exception?.actor !== userId));
  const category =
    row.category ?? (row.hint === "unknown" ? "required" : row.hint);
  const reviewForm = (
    <form
      onSubmit={(e) => {
        const get = values(e);
        send({
          action: exception ? "exception" : "review",
          reason: get("reason"),
          allow: get("result") === "accept",
        });
      }}
    >
      <label>
        {exception
          ? t("偏差处置", "Variance disposition")
          : t("独立核对", "Independent review")}
        <select name="result" required defaultValue="">
          <option value="" disabled>
            {t("请选择", "Select")}
          </option>
          <option value="return">{t("退回补证", "Return for evidence")}</option>
          <option value="accept">{t("内部接受", "Accept internally")}</option>
        </select>
      </label>
      <label>
        {t("复核依据", "Reason for review")}
        <input required name="reason" minLength={3} maxLength={650} />
      </label>
      <button className="primary">{t("保存复核", "Record review")}</button>
    </form>
  );
  const assign = (
    <form
      onSubmit={(e) => {
        const get = values(e);
        send({
          action: "assign",
          category: get("category"),
          owner: get("owner"),
          due: stamp(get("due")),
          same_hint: get("same_hint") === "on",
        });
      }}
    >
      <label>
        {t("判读", "Classification")}
        <select name="category" defaultValue={category}>
          {["required", "scored", "information"]
            .filter(
              (c) =>
                c === "required" || row.hint === "unknown" || c === row.hint,
            )
            .map((c) => (
              <option key={c} value={c}>
                {say(c)}
              </option>
            ))}
        </select>
      </label>
      <label>
        {t("响应负责人", "Response owner")}
        <select name="owner" required defaultValue={row.owner?.actor ?? ""}>
          <option value="" disabled>
            {t("选择项目成员", "Select member")}
          </option>
          {board.team.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        {t("内部截止（本地时间）", "Internal deadline (local)")}
        <input type="datetime-local" required name="due" />
      </label>
      {!row.owner &&
        row.hint !== "unknown" &&
        book.rows.some(
          (r) => !r.owner && r.line !== row.line && r.hint === row.hint,
        ) && (
          <label>
            <input type="checkbox" name="same_hint" />
            {t(
              "同时指派该包全部同类未分工项",
              "Assign all unassigned items with this hint in the lot",
            )}{" "}
            ({book.rows.filter((r) => !r.owner && r.hint === row.hint).length})
          </label>
        )}
      {reply && (
        <label>
          <input required type="checkbox" />
          {t(
            "重新分工会清除当前响应与复核。",
            "Reassignment clears the response and reviews.",
          )}
        </label>
      )}
      <button>
        {ready ? t("重新分工", "Reassign") : t("确认分工", "Assign")}
      </button>
    </form>
  );
  const answer = (
    <form
      onSubmit={(e) => {
        const get = values(e);
        send({
          action: "reply",
          response: get("response"),
          reference: get("reference"),
          quote: get("quote"),
          valid_to: stamp(get("valid_to")),
          variance: get("variance") === "yes",
        });
      }}
    >
      <label>
        {t("逐项响应", "Proposed response")}
        <textarea
          name="response"
          required
          minLength={3}
          maxLength={650}
          defaultValue={reply?.text}
        />
      </label>
      <label>
        {t("证明材料及页码", "Proof reference and page")}
        <input
          required
          name="reference"
          maxLength={100}
          defaultValue={reply?.reference}
        />
      </label>
      <label>
        {t(
          "证明原文（录入后由另一人核对）",
          "Proof excerpt for independent checking",
        )}
        <textarea
          name="quote"
          required
          minLength={3}
          maxLength={650}
          defaultValue={reply?.quote}
        />
      </label>
      <label>
        {t("证明有效至（本地时间）", "Proof valid until (local)")}
        <input type="datetime-local" name="valid_to" required />
      </label>
      <label>
        {t("偏差", "Variance")}
        <select
          name="variance"
          required
          defaultValue={reply ? (reply.variance ? "yes" : "no") : ""}
        >
          <option value="" disabled>
            {t("请选择", "Select")}
          </option>
          <option value="no">{t("满足", "Meets requirement")}</option>
          <option value="yes">{t("存在偏差", "Variance identified")}</option>
        </select>
      </label>
      <button>
        {reply
          ? t("重提并重新复核", "Replace and request review")
          : t("提交内部复核", "Request review")}
      </button>
    </form>
  );
  return (
    <article className={styles.detail}>
      <div className="r21-line">
        <strong>
          {t("页", "Page")} {entry.page} · {t("行", "Line")} {entry.number}
        </strong>
        <span>{say(phase)}</span>
      </div>
      <blockquote>{entry.text}</blockquote>
      <p>
        {say(row.category ?? row.hint)}
        {row.owner &&
          " · " + name(row.owner.actor) + " · " + localTime(row.due, en)}
      </p>
      {row.question && (
        <p>
          <b>{t("澄清", "Question")}</b>　{row.question.text}
        </p>
      )}
      {row.resolution && (
        <p>
          {row.resolution.source} · {row.resolution.answer}
        </p>
      )}
      {reply && (
        <section>
          <p>
            <b>{say("reply")}</b>　{reply.text}
          </p>
          <p>
            {reply.reference} · {localTime(reply.valid_to, en)}
            {reply.variance && t(" · 有偏差", " · Variance")}
          </p>
          <blockquote>{reply.quote}</blockquote>
          {[row.exception, row.review].map(
            (s, i) =>
              s && (
                <p key={i}>
                  {name(s.actor)} ·{" "}
                  {s.allow ? t("接受", "Accepted") : t("退回", "Returned")} ·{" "}
                  {s.reason}
                </p>
              ),
          )}
        </section>
      )}
      {!book.block && (
        <>
          {phase === "clarify" && has("manager", "sales") && (
            <form
              onSubmit={(e) => {
                const get = values(e);
                send({
                  action: "resolve",
                  source: get("source"),
                  answer: get("answer"),
                });
              }}
            >
              <label>
                {t("答疑原件编号", "Answer reference")}
                <input name="source" required maxLength={100} />
              </label>
              <label>
                {t("书面答复", "Written response")}
                <textarea
                  name="answer"
                  required
                  minLength={3}
                  maxLength={650}
                />
              </label>
              <button>{t("记录澄清结果", "Record clarification")}</button>
            </form>
          )}
          {canReview && reviewForm}
          {owner && ready && phase !== "clarify" && (
            <>
              {reply ? (
                <details>
                  <summary>{t("修改响应并重审", "Revise response")}</summary>
                  {answer}
                </details>
              ) : (
                answer
              )}
              <details>
                <summary>{t("登记澄清问题", "Log a clarification")}</summary>
                <form
                  onSubmit={(e) => {
                    const get = values(e);
                    send({ action: "ask", question: get("question") });
                  }}
                >
                  <p>
                    {t(
                      "仅内部登记。开启澄清将清除本行响应和复核。",
                      "Internal only. A new question clears the response and reviews.",
                    )}
                  </p>
                  <label>
                    {t("待确认问题", "Question")}
                    <textarea
                      name="question"
                      required
                      minLength={3}
                      maxLength={650}
                    />
                  </label>
                  <button
                    disabled={
                      !!book.enquiry &&
                      Date.parse(book.enquiry) <= Date.parse(board.as_of)
                    }
                  >
                    {t("登记问题", "Log question")}
                  </button>
                </form>
              </details>
            </>
          )}
          {has("manager", "sa", "sales") &&
            (ready ? (
              <details>
                <summary>
                  {t("调整判读与分工", "Reclassify or reassign")}
                </summary>
                {assign}
              </details>
            ) : (
              assign
            ))}
        </>
      )}
    </article>
  );
}

function Matrix(props: Actions & { book: Book; canSwitch: () => boolean }) {
  const { board, book, userId, en, submit, canSwitch } = props;
  const t = copy(en),
    say = caption(en);
  const [line, focus] = useState(1),
    [onlyMine, mine] = useState(false),
    [pending, filter] = useState(false),
    [search, find] = useState("");
  const rows = book.rows.filter(
    (row) =>
      (!onlyMine || row.owner?.actor === userId) &&
      (!pending || row.status !== "accepted") &&
      row.text.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const shown = rows.find((r) => r.line === line) ?? rows[0];
  const count = book.counts.accepted ?? 0;
  const name = (id: string) =>
    board.team.find((m) => m.id === id)?.name ??
    t("授权已变", "Access changed");
  return (
    <>
      {book.block && (
        <p role="status" className={styles.note}>
          {say(book.block)}
        </p>
      )}
      {book.rows.length > 0 && (
        <>
          <div className={styles.stats}>
            <div>
              <h3>{book.title}</h3>
              <span>
                {t("投标截止", "Closing")} {localTime(book.deadline, en)}
                {book.enquiry &&
                  t(" · 答疑截止 ", " · Questions by ") +
                    localTime(book.enquiry, en)}
              </span>
            </div>
            <label>
              {t("独立核对通过", "Reviewed")} {count} / {book.rows.length}
              <progress max={book.rows.length} value={count} />
            </label>
          </div>
          <details>
            <summary>
              {t(
                "查看原件核对记录与摘录摘要",
                "Source check and excerpt digest",
              )}
            </summary>
            <p>{book.confirmation}</p>
            {book.anchor && (
              <p>
                {t(
                  "原情报修订及字符区间",
                  "Source revision and character range",
                )}{" "}
                · {book.anchor.revision} · {book.anchor.start}–{book.anchor.end}
              </p>
            )}
            <code>SHA-256 · {book.sha256}</code>
          </details>
          <div className={styles.split}>
            <div>
              <div className={styles.tools}>
                <input
                  type="search"
                  aria-label={t("搜索条款", "Search requirements")}
                  placeholder={t("搜索条款", "Search requirements")}
                  value={search}
                  onChange={(e) => {
                    if (canSwitch()) find(e.target.value);
                  }}
                />
                <button
                  type="button"
                  aria-pressed={onlyMine}
                  onClick={() => {
                    if (canSwitch()) mine(!onlyMine);
                  }}
                >
                  {t("我的", "Mine")}
                </button>
                <button
                  type="button"
                  aria-pressed={pending}
                  onClick={() => {
                    if (canSwitch()) filter(!pending);
                  }}
                >
                  {t("待完成", "Open")}
                </button>
              </div>
              <div className={styles.rows}>
                {rows.length ? (
                  rows.map((r) => (
                    <button
                      key={r.line}
                      type="button"
                      aria-current={r === shown ? "true" : undefined}
                      onClick={() => {
                        if (r !== shown && canSwitch()) focus(r.line);
                      }}
                    >
                      <span className={styles.number}>
                        {r.page}.{r.number}
                      </span>
                      <span className={styles.preview}>{r.text}</span>
                      <small>
                        {r.owner ? name(r.owner.actor) : say(r.hint)} ·{" "}
                        {say(r.status)}
                      </small>
                    </button>
                  ))
                ) : (
                  <p>{t("当前筛选下没有条款。", "No matching items.")}</p>
                )}
              </div>
            </div>
            {shown && (
              <Detail
                key={shown.line + "-" + board.revision}
                {...props}
                entry={shown}
              />
            )}
          </div>
          <article>
            <h3>{t("标包决策与交接", "Lot decision and handoff")}</h3>
            <p>
              {book.ready
                ? t(
                    "已核对全部录入行。需另行核实原件是否完整。",
                    "All entered lines reviewed. Check the completeness of the source separately.",
                  )
                : t(
                    "内部建议参与前须完成逐行核对，且至少有一项硬性或评分要求。",
                    "Review all lines including at least one mandatory or scored item before recommending a bid.",
                  )}
            </p>
            {book.decision && (
              <p>
                {book.decision_live
                  ? book.decision.proceed
                    ? t("内部建议参与", "Proceed to internal bid preparation")
                    : t("内部建议不参与", "Do not pursue")
                  : t("历史决定已失效", "Previous decision inactive")}{" "}
                · {name(book.decision.actor)} · {book.decision.reason}
              </p>
            )}
            {!book.block && board.roles.includes("manager") && (
              <form
                key={board.revision}
                onSubmit={(e) => {
                  const get = values(e);
                  submit({
                    action: "decide",
                    edition: book.id,
                    proceed: get("decision") === "yes",
                    reason: get("reason"),
                  });
                }}
              >
                <div className={styles.cols}>
                  <label>
                    {t("负责人意见", "Manager decision")}
                    <select name="decision" required defaultValue="">
                      <option value="" disabled>
                        {t("请选择", "Select")}
                      </option>
                      <option value="yes" disabled={!book.ready}>
                        {t("建议参与", "Recommend bid")}
                      </option>
                      <option value="no">{t("不参与", "No bid")}</option>
                    </select>
                  </label>
                  <label>
                    {t("决策依据", "Decision basis")}
                    <input
                      required
                      name="reason"
                      minLength={3}
                      maxLength={650}
                    />
                  </label>
                </div>
                <div>
                  <button>{t("记录决定", "Record decision")}</button>
                </div>
              </form>
            )}
            {book.packet && (
              <>
                <details open>
                  <summary>
                    {t("内部交接清单", "Internal handoff manifest")}
                  </summary>
                  <ol>
                    {book.packet.lines.map((r) => (
                      <li key={r.line}>
                        {r.reference} · {name(r.owner)} → {name(r.reviewer)} ·{" "}
                        {localTime(r.valid_to, en)}
                        {r.variance && t(" · 偏差", " · Variance")}
                      </li>
                    ))}
                  </ol>
                  <code>SHA-256 · {book.checksum}</code>
                </details>
                {book.receipt ? (
                  <strong>
                    {name(book.receipt.actor)} ·{" "}
                    {t("已核对清单", "Handoff verified")} ·{" "}
                    {localTime(book.receipt.at, en)}
                  </strong>
                ) : userId !== book.decision?.actor ? (
                  <div>
                    <button
                      className="primary"
                      onClick={() =>
                        submit({
                          action: "verify",
                          edition: book.id,
                          checksum: book.checksum,
                        })
                      }
                    >
                      {t(
                        "核对当前清单并接手",
                        "Verify and acknowledge handoff",
                      )}
                    </button>
                  </div>
                ) : (
                  <p>
                    {t(
                      "待另一位项目成员核对。",
                      "Awaiting another project member.",
                    )}
                  </p>
                )}
              </>
            )}
          </article>
        </>
      )}
    </>
  );
}

export function BidsPanel(p: TeamPanelProps) {
  return (
    <Room
      {...p}
      key={[p.userId, p.space.space_id, p.opportunity.id, p.token].join("/")}
    />
  );
}
function Room({
  opportunity,
  lang,
  token,
  userId,
  onExpired,
  onForbidden,
}: TeamPanelProps) {
  const en = lang === "en",
    t = copy(en),
    say = caption(en);
  const [board, set] = useState<Board>(),
    [error, fail] = useState<{ status: number; code?: string }>(),
    [busy, wait] = useState(false);
  const [current, pick] = useState(""),
    [editing, edit] = useState(false),
    [dirty, mark] = useState(false);
  const session = useRef<AbortController | null>(null);
  const path = projectPath(opportunity.id) + "/bidroom";
  const release = useWorkspaceUnsaved(dirty);
  const key = useIdempotency();
  const load = useCallback(
    async (body?: Record<string, unknown>) => {
      session.current?.abort();
      const controller = (session.current = new AbortController());
      wait(true);
      fail(undefined);
      try {
        const data = await commercialRequest<Board>(path, token, {
          signal: controller.signal,
          ...(body ? { method: "POST", body: JSON.stringify(body) } : {}),
        });
        if (controller.signal.aborted) return;
        if (body?.action === "edition") {
          edit(false);
          pick(data.books.find((b) => b.lot === body.lot)?.id ?? "");
        }
        set(data);
        mark(false);
        release();
      } catch (err) {
        if (controller.signal.aborted) return;
        const status = err instanceof CommercialApiError ? err.status : 0;
        const code = err instanceof CommercialApiError ? err.code : undefined;
        if ([401, 403, 404, 409].includes(status) || !body) {
          set(undefined);
          mark(false);
          release();
        }
        if (status === 401) onExpired();
        else if (code === "source_access_denied") onForbidden("source");
        fail({ status, code });
      } finally {
        if (!controller.signal.aborted) wait(false);
      }
    },
    [path, token, onExpired, onForbidden, release],
  );
  useEffect(() => {
    function reset() {
      session.current?.abort();
      set(undefined);
      mark(false);
      edit(false);
      release();
      fail(undefined);
      wait(false);
      if (!document.hidden) void load();
    }
    const timer = setTimeout(reset, 0);
    document.addEventListener("visibilitychange", reset);
    return () => {
      clearTimeout(timer);
      session.current?.abort();
      document.removeEventListener("visibilitychange", reset);
    };
  }, [load, release]);
  const canSwitch = () => {
    if (
      dirty &&
      !window.confirm(t("放弃未保存的修改？", "Discard unsaved edits?"))
    )
      return false;
    mark(false);
    release();
    return true;
  };
  const submit = (value: Submission) => {
    if (!board || busy) return;
    const data = {
      ...value,
      basis: board.basis,
      expected_revision: board.revision,
    };
    void load({ ...data, idempotency_key: key(data) });
  };
  const book = board?.books.find((b) => b.id === current) ?? board?.books[0];
  const author = board?.roles.some((r) =>
    ["sales", "manager", "sa"].includes(r),
  );
  const showEditor = author && !board?.closed && (editing || !book);
  const feed = board?.feed,
    probe = board?.probe;
  return (
    <section
      className={"r21-page " + styles.panel}
      aria-label={t("投标核对", "Bid review")}
      aria-busy={busy}
    >
      <div className="r21-line">
        <h2>{t("投标核对", "Bid review")}</h2>
        <button
          disabled={busy}
          onClick={() => {
            if (canSwitch()) void load();
          }}
        >
          {t("刷新", "Refresh")}
        </button>
      </div>
      <p>
        {t(
          "仅供内部投标准备。时间按本地显示。切到其他标签页会清除未保存内容。",
          "Internal preparation only. Times use your local zone. Unsaved edits clear when you leave this tab.",
        )}
      </p>
      {error && (
        <p role="alert">
          {label(error.code ?? "", en) ?? failureText(lang, error.status)}
        </p>
      )}
      {busy && <p role="status">{t("正在核对…", "Checking…")}</p>}
      {board && (
        <fieldset
          disabled={busy}
          className={styles.fields}
          onChange={(e) => {
            if ((e.target as HTMLElement).closest("form")) mark(true);
          }}
        >
          {feed && (
            <article>
              <div className="r21-line">
                <strong>
                  {feed.ocid} · {feed.notice}
                </strong>
                {author && (
                  <button
                    disabled={
                      dirty ||
                      (!!probe &&
                        Date.parse(probe.retry) > Date.parse(board.as_of))
                    }
                    onClick={() => submit({ action: "probe" })}
                  >
                    {t("比对英国公开公告", "Compare with Find a Tender")}
                  </button>
                )}
              </div>
              <p>
                {t("已关联版本核对于 ", "Linked snapshot checked ")}
                {localTime(feed.checked, en)}
              </p>
              {probe && (
                <p>
                  {say(probe.state)} · {localTime(probe.at, en)}
                  {probe.documents != null &&
                    t(" · 最新文档条目 ", " · Latest document entries ") +
                      probe.documents}
                  {!!probe.new?.length &&
                    t(" · 新增 ", " · New ") + probe.new.join(", ")}
                  {!!probe.missing?.length &&
                    t(" · 缺失 ", " · Missing ") + probe.missing.join(", ")}
                  {Date.parse(probe.retry) > Date.parse(board.as_of) &&
                    t(" · 此后刷新再查 ", " · Refresh after ") +
                      localTime(probe.retry, en)}
                </p>
              )}
              {feed.block && <strong>{say(feed.block)}</strong>}
              <details>
                <summary>{t("标包可用性", "Lot availability")}</summary>
                {feed.lots.map((x) => (
                  <p key={x.lot}>
                    {x.lot || t("整单", "Whole tender")} · {say(x.decision)} ·{" "}
                    {localTime(x.deadline, en)}
                    {!x.available && t(" · 不可办理", " · Blocked")}
                  </p>
                ))}
              </details>
            </article>
          )}
          {book && (
            <div className="r21-line">
              <label>
                {t("标包", "Lot")}
                <select
                  value={book.id}
                  onChange={(e) => {
                    if (canSwitch()) {
                      pick(e.target.value);
                      edit(false);
                    }
                  }}
                >
                  {board.books.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.lot || t("整单", "Whole tender")} ·{" "}
                      {b.title ?? t("需换版", "New edition required")}
                    </option>
                  ))}
                </select>
              </label>
              {author && !board.closed && (
                <button
                  onClick={() => {
                    if (canSwitch()) edit(!editing);
                  }}
                >
                  {editing
                    ? t("回到清单", "Back to checklist")
                    : t("新建或换版", "New or replacement edition")}
                </button>
              )}
            </div>
          )}
          {showEditor ? (
            <Editor {...{ board, en, userId, submit }} />
          ) : book ? (
            <Matrix
              key={book.id}
              {...{ board, en, userId, book, submit, canSwitch }}
            />
          ) : (
            <p>
              {board.closed
                ? say("closed")
                : t(
                    "请销售、售前或负责人录入标包。",
                    "Ask Sales, Presales or a manager to add a lot.",
                  )}
            </p>
          )}
          {!!board.events.length && (
            <details>
              <summary>{t("最近操作", "Recent activity")}</summary>
              {board.events.map((x, i) => (
                <p key={i}>
                  {localTime(x.at, en)} ·{" "}
                  {board.team.find((m) => m.id === x.actor)?.name ?? "—"} ·{" "}
                  {say(x.action)} {x.line && "#" + x.line}
                </p>
              ))}
            </details>
          )}
        </fieldset>
      )}
    </section>
  );
}
