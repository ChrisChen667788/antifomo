"use client";

import { SourcePassage } from "./r35-passage";

import {
  useCallback,
  useEffect,
  useId,
  useImperativeHandle,
  type Ref,
  useMemo,
  useLayoutEffect,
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
  type DocumentPreview,
  label,
  localTime,
  proofName,
  stamp,
} from "./r22-bids-data";
import {
  eligibleReviewer,
  originalNames,
  sourceOf,
  inQueue,
  type Queue,
  queueLabels,
} from "./bid-review-data";
import { ReadingContext, ReviewQueue } from "./bid-review-queue";
import { Citations, SearchGuide } from "./bid-review-citations";
import {
  evidenceIndex,
  matchesTerms,
  searchTerms,
  type EvidenceIndex,
} from "./bid-review-evidence";
import { EditionComparison } from "./bid-review-edition";
import { ReferenceDesk } from "./reference-desk";
import { VolumeReader } from "./v3-volumes";
import { ReferenceMigration } from "./reference-migration";
import { CommercialIcon } from "./icons";
import { AppIcon } from "@/components/ui/app-icon";
import styles from "./r22-bids.module.css";
import {
  OriginalInputs,
  CoveragePanel,
  validateFiles,
  encodeDocuments,
  type Originals,
  type DocumentPayload,
} from "./r22-bids-documents";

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
function Editor({
  board,
  en,
  submit,
  requestPreview,
}: Actions & {
  requestPreview: (
    payload: DocumentPayload,
    signal: AbortSignal,
  ) => Promise<DocumentPreview>;
}) {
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
  const [draft, attach] = useState<Originals>();
  const [preview, showPreview] = useState<DocumentPreview>();
  const documentRequest = useRef<AbortController | null>(null);
  const editionKey = useRef<string | null>(null);
  useEffect(
    () => () => {
      documentRequest.current?.abort();
      pending.current++;
    },
    [],
  );
  function changeDocuments(next?: Originals) {
    editionKey.current = null;
    documentRequest.current?.abort();
    documentRequest.current = null;
    showPreview(undefined);
    fail("");
    wait(false);
    attach(next);
  }
  async function runDocuments(edition?: Submission) {
    if (!draft || document.hidden || documentRequest.current) return;
    const invalid = validateFiles(draft);
    if (invalid) {
      fail(say(invalid));
      return;
    }
    if (
      edition &&
      (!preview?.coverage.can_import || !preview.coverage.checksum)
    )
      return;
    const controller = new AbortController();
    const { signal } = controller;
    documentRequest.current = controller;
    wait(true);
    fail("");
    if (!edition) showPreview(undefined);
    try {
      const payload = await encodeDocuments(draft, signal);
      if (signal.aborted || document.hidden) return;
      if (edition) {
        submit({
          ...edition,
          ...payload,
          preview_checksum: preview?.coverage.checksum,
        });
        return;
      }
      const data = await requestPreview(payload, signal);
      if (signal.aborted || document.hidden) return;
      if (
        data.revision !== board.revision ||
        data.basis !== board.basis ||
        !data.coverage.checksum
      ) {
        fail(say("bidroom_document_changed"));
        return;
      }
      showPreview(data);
    } catch (e) {
      if (!signal.aborted && !document.hidden) {
        const code =
          e instanceof CommercialApiError ? e.code : "bidroom_document_invalid";
        fail(
          label(code, en) ??
            t(
              "未能预览，请核对文件和项目权限后再试。",
              "Preview failed. Check the files and project access.",
            ),
        );
      }
    } finally {
      if (!signal.aborted) {
        documentRequest.current = null;
        wait(false);
      }
    }
  }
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
      {!draft && (
        <p>
          {t(
            "只录入项目组获准查看的摘录。每行一项要求，最多 80 行。空白行计入定位，换页符切换页码。",
            "Use authorised excerpts only. One item per line, up to 80 items. Blank lines count towards line numbers. Form feeds start a new page.",
          )}
        </p>
      )}
      <form
        autoComplete="off"
        onChangeCapture={(e) => {
          // Filtering the preview must not turn a retry into a new edition.
          if ((e.target as HTMLElement).closest("[data-preview-only]")) return;
          editionKey.current = null;
        }}
        onSubmit={(e) => {
          const get = values(e);
          if (reading || document.hidden) return;
          const common = {
            action: "edition",
            idempotency_key:
              editionKey.current ?? (editionKey.current = crypto.randomUUID()),
            lot: lot.trim(),
            title: get("title").trim(),
            confirmation: get("confirmation").trim(),

            ...(lot.startsWith("~")
              ? { official_reference: get("official_reference") }
              : {}),
            ...(feed ? {} : { deadline: stamp(get("deadline")) }),
            ...(found ? { replace: found.id } : {}),
          };
          if (draft) void runDocuments(common);
          else
            submit({
              ...common,
              page: Number(get("page")),
              text: get("text"),
              ...(span ? { span: span.id } : {}),
            });
        }}
      >
        <fieldset className={styles.fields} disabled={reading && !!preview}>
          <fieldset className={styles.modes} disabled={reading && !draft}>
            <legend>{t("录入方式", "Input method")}</legend>
            <label>
              <input
                type="radio"
                name="method"
                value="excerpt"
                checked={!draft}
                onChange={() => changeDocuments()}
              />
              {t("摘录或 TXT", "Excerpt or TXT")}
            </label>
            <label>
              <input
                type="radio"
                name="method"
                value="originals"
                checked={!!draft}
                onChange={() => changeDocuments({ files: [], manifest: "" })}
              />
              {t("多份原件", "Original files")}
            </label>
          </fieldset>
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
            {!draft && (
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
            )}
          </div>
          <label>
            {t(
              "核对记录（原公告、标包与更正）",
              "Notice, lot and amendment check",
            )}
            <input required name="confirmation" minLength={3} maxLength={650} />
          </label>
          {draft ? (
            <OriginalInputs
              draft={draft}
              en={en}
              change={changeDocuments}
              preview={preview}
              busy={reading}
              run={() => void runDocuments()}
            />
          ) : (
            <>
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
            </>
          )}
          {reading && draft && (
            <p role="status">{t("正在核对原件…", "Checking originals…")}</p>
          )}
          {error && <p role="alert">{error}</p>}
          {found && preview && (
            <EditionComparison
              key={JSON.stringify([
                "difference",
                found.id,
                preview.coverage.checksum,
              ])}
              previous={found}
              preview={preview}
              en={en}
            />
          )}
          {found && (
            <label
              key={JSON.stringify([
                found.id,
                draft ? preview?.coverage.checksum : "excerpt",
              ])}
            >
              <input
                type="checkbox"
                required
                disabled={!!draft && !preview?.coverage.can_import}
              />
              {t(
                "我确认换版。该包原响应、复核与决策将退出当前工作区。",
                "Replace this edition and remove its responses, reviews and decision from the active workspace.",
              )}
            </label>
          )}
          <div>
            <button
              className="primary"
              disabled={reading || !!(draft && !preview?.coverage.can_import)}
            >
              {found
                ? t("确认换版", "Replace edition")
                : t("建立核对清单", "Build checklist")}
            </button>
          </div>
        </fieldset>
      </form>
    </article>
  );
}

function RuleFacts({ entry, en }: { entry: Entry; en: boolean }) {
  const info = entry.interpretation;
  if (!info) return null;
  const t = copy(en);
  const conditions = [
    info.hard && t("硬性要求", "Mandatory requirement"),
    info.locked &&
      info.cues.some((cue) => cue === "不得" || cue === "禁止") &&
      t("禁止性条款", "Prohibited action"),
    info.scored && t("涉及评分", "Scoring criterion"),
    info.ordinary && t("普通项", "Ordinary item"),
    info.exception && t("含例外", "Exception clause"),
    (info.requires_dual || !!entry.correction_reason) &&
      t("需两人独立复核", "Two reviewers required"),
  ].filter(Boolean);
  return (
    <section
      className={styles.rule}
      aria-label={t("条款判读提示", "Interpretation hints")}
    >
      <b>
        {conditions.length
          ? conditions.join(" · ")
          : t("需人工判读", "Classify manually")}
      </b>
      {!!info.cues.length && (
        <p>
          {t("提示依据", "Matched wording")} · {info.cues.join(" / ")}
        </p>
      )}
      {info.scored &&
        !info.hard &&
        info.cues.some((cue) =>
          /^(?:不得|不予|不计|计\s*0|计零|得\s*0)/u.test(cue),
        ) && (
          <p>
            {t(
              "失分本身不等于禁止行为，请对照评分标准。",
              "A scoring consequence alone does not prohibit an action. Check the scoring criteria.",
            )}
          </p>
        )}
      {info.locked && (
        <p>
          {t(
            "硬性要求已锁定，不得降级。偏差不能通过核对。",
            "Locked as mandatory. A variance blocks acceptance.",
          )}
        </p>
      )}
      {info.exception && (
        <p>
          {t(
            "请核实例外的适用范围，并逐条分工。",
            "Check the scope of the exception before assigning this item.",
          )}
        </p>
      )}
      {!!info.proofs.length && (
        <p>
          {info.mode === "any"
            ? t("材料任选其一", "Any one document")
            : info.mode === "all"
              ? t("材料须齐全", "All documents required")
              : t("原文提及材料", "Document mentioned")}{" "}
          · {info.proofs.map((key) => proofName(key, en)).join(" / ")}
        </p>
      )}
      {info.threshold && (
        <p>
          {t(
            "本包普通项偏差触发条件",
            "Ordinary variances in this lot trigger at",
          )}{" "}
          {info.threshold.inclusive ? "≥" : ">"} {info.threshold.limit}
        </p>
      )}
      {entry.correction_reason && (
        <p>
          {t("改判或例外理由", "Classification or exception rationale")} ·{" "}
          {entry.correction_reason}
        </p>
      )}
    </section>
  );
}

function ProofLinks({
  refs,
  en,
}: {
  refs?: Record<string, string>;
  en: boolean;
}) {
  if (!refs || !Object.keys(refs).length) return null;
  return (
    <dl className={styles.proofLinks}>
      {Object.entries(refs).map(([key, ref]) => (
        <div key={key}>
          <dt>{proofName(key, en)}</dt>
          <dd>{ref}</dd>
        </div>
      ))}
    </dl>
  );
}

function Detail({
  search,
  board,
  en,
  userId,
  submit,
  entry,
  book,
  open,
  references,
  visit,
  sourceFilter,
}: Actions & {
  search: string;
  sourceFilter?: { selected: boolean; toggle: () => void };
  entry: Entry;
  book: Book;
  open: (entry: Entry) => void;
  references: EvidenceIndex;
  visit: (entry: Entry) => void;
}) {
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
  const second = phase === "second_review";
  const canReview = eligibleReviewer(entry, board.roles, userId);
  const info = row.interpretation;
  const [category, classify] = useState(
    info?.locked
      ? "required"
      : (row.category ?? (row.hint === "unknown" ? "required" : row.hint)),
  );
  const needsReason =
    !!info &&
    (info.exception || (row.hint !== "unknown" && category !== row.hint));
  const batchCount = book.rows.filter(
    (r) => !r.owner && r.hint === row.hint && !r.interpretation?.exception,
  ).length;
  const canBatch =
    !row.owner && row.hint !== "unknown" && !needsReason && batchCount > 1;
  const [reasonError, setReasonError] = useState(false);
  const proofs = info && info.mode !== "none" ? info.proofs : [];
  const [proofError, setProofError] = useState<{
    at: number;
    message: string;
  }>();
  const failProof = (form: HTMLFormElement, at: number, message: string) => {
    setProofError({ at, message });
    (
      form.elements.namedItem("proof-" + at) as HTMLInputElement | null
    )?.focus();
  };
  const reviewForm = (
    <form
      onSubmit={(e) => {
        const get = values(e);
        send({
          action: exception ? "exception" : second ? "second_review" : "review",
          reason: get("reason"),
          allow: get("result") === "accept",
        });
      }}
    >
      <label>
        {exception
          ? t("偏差处置", "Variance disposition")
          : second
            ? t("第二人复核", "Second review")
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
      <button className="primary">
        {second
          ? t("保存第二人复核", "Record second review")
          : t("保存复核", "Record review")}
      </button>
    </form>
  );
  const assign = (
    <form
      className={styles.assignment}
      onSubmit={(e) => {
        const get = values(e);
        if (info?.locked && category !== "required") return;
        const reason = get("correction_reason").trim();
        if (needsReason && (!reason || Array.from(reason).length > 500)) {
          setReasonError(true);
          (
            e.currentTarget.elements.namedItem(
              "correction_reason",
            ) as HTMLTextAreaElement | null
          )?.focus();
          return;
        }
        send({
          action: "assign",
          category,
          ...(needsReason ? { correction_reason: reason } : {}),
          owner: get("owner"),
          due: stamp(get("due")),
          same_hint: canBatch && get("same_hint") === "on",
        });
      }}
    >
      <label>
        {t("判读", "Classification")}
        <select
          name="category"
          value={category}
          onChange={(e) => {
            classify(e.currentTarget.value);
            setReasonError(false);
          }}
        >
          {["required", "scored", "information"]
            .filter(
              (c) =>
                c === "required" ||
                (info
                  ? !info.locked
                  : row.hint === "unknown" || c === row.hint),
            )
            .map((c) => (
              <option key={c} value={c}>
                {say(c)}
              </option>
            ))}
        </select>
      </label>
      {needsReason && (
        <>
          <label>
            {t(
              "改判或例外理由（1–500 字）",
              "Classification or exception rationale (1–500 characters)",
            )}
            <textarea
              required
              minLength={1}
              maxLength={500}
              name="correction_reason"
              defaultValue={row.correction_reason}
              aria-invalid={reasonError}
              onChange={() => setReasonError(false)}
            />
          </label>
          {reasonError && (
            <p role="alert">
              {t(
                "请输入 1–500 字的有效理由。",
                "Enter a reason of 1–500 characters.",
              )}
            </p>
          )}
          <small>
            {t(
              "仅分工这一条，需两位不同的复核人。",
              "Assign individually. Two different reviewers are required.",
            )}
          </small>
        </>
      )}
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
      {canBatch && (
        <label>
          <input type="checkbox" name="same_hint" />
          {t(
            "同时指派该包全部同类未分工项",
            "Assign all unassigned items with this hint in the lot",
          )}{" "}
          ({batchCount}){info && t("，不含例外条款", " · exceptions excluded")}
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
      <button className={ready ? undefined : "primary"}>
        {ready ? t("重新分工", "Reassign") : t("确认分工", "Assign")}
      </button>
    </form>
  );
  const answer = (
    <form
      onSubmit={(e) => {
        const get = values(e);
        const variance = get("variance") === "yes";
        const refs: [string, string][] = [];
        const unique = new Set<string>();
        for (const [index, material] of proofs.entries()) {
          const ref = get("proof-" + index).trim();
          if (!ref) {
            if (!variance && info?.mode === "all")
              return failProof(
                e.currentTarget,
                index,
                t(
                  "请逐项填写材料引用。",
                  "Provide a reference for each document.",
                ),
              );
            continue;
          }
          if (Array.from(ref).length > 240)
            return failProof(
              e.currentTarget,
              index,
              t(
                "每项引用最多 240 字。",
                "Limit each reference to 240 characters.",
              ),
            );
          const normal = ref
            .replace(/\s+/gu, "")
            .normalize("NFKC")
            .toLowerCase();
          if (unique.has(normal))
            return failProof(
              e.currentTarget,
              index,
              t(
                "引用重复，请写明不同的文件或页码。",
                "Duplicate reference. Specify a different document or page.",
              ),
            );
          unique.add(normal);
          refs.push([material, ref]);
        }
        if (!variance && info?.mode === "any" && !refs.length)
          return failProof(
            e.currentTarget,
            0,
            t(
              "至少填写一项材料引用。",
              "Provide at least one document reference.",
            ),
          );
        send({
          action: "reply",
          ...(proofs.length ? { proof_refs: Object.fromEntries(refs) } : {}),
          response: get("response"),
          reference: get("reference"),
          quote: get("quote"),
          valid_to: stamp(get("valid_to")),
          variance,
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
          onChange={() => setProofError(undefined)}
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
      {proofs.length > 0 && (
        <fieldset className={styles.proofs}>
          <legend>
            {info?.mode === "all"
              ? t("材料引用 · 每项必填", "Document references · all required")
              : t("材料引用 · 至少一项", "Document references · at least one")}
          </legend>
          <small>
            {t(
              "每项 1–240 字，分别写明材料编号和页码。缺项时可选“存在偏差”登记。",
              "Use a distinct document ID and page for each reference (1–240 characters). Declare a variance if evidence is missing.",
            )}
          </small>
          {proofs.map((material, index) => (
            <label key={material}>
              {proofName(material, en)}
              <input
                name={"proof-" + index}
                maxLength={240}
                minLength={1}
                defaultValue={reply?.proof_refs?.[material] ?? ""}
                aria-invalid={proofError?.at === index}
                onChange={() => setProofError(undefined)}
              />
            </label>
          ))}
          {proofError && <p role="alert">{proofError.message}</p>}
        </fieldset>
      )}
      <button>
        {reply
          ? t("重提并重新复核", "Replace and request review")
          : t("提交内部复核", "Request review")}
      </button>
    </form>
  );
  return (
    <article className={styles.detail}>
      <div className={"r21-line " + styles.readingTitle}>
        <h3
          tabIndex={-1}
          aria-keyshortcuts="ArrowLeft ArrowRight Home End Escape"
        >
          {entry.location ? (
            t("第 " + entry.line + " 项", "Item " + entry.line)
          ) : (
            <>
              {t("页", "Page")} {entry.page} · {t("行", "Line")} {entry.number}
            </>
          )}
        </h3>
        <span data-state={phase} className={styles.state}>
          {say(phase)}
        </span>
      </div>
      {entry.location && (
        <div className={styles.origin}>
          <p className={styles.location}>
            <CommercialIcon name="source" size={16} />
            {entry.location}
          </p>
          {sourceFilter && (
            <button
              type="button"
              aria-pressed={sourceFilter.selected}
              onClick={sourceFilter.toggle}
              title={t(
                "保留其他条件，仅核对当前原件。再次点击取消。",
                "Keep other filters and review this file only. Press again to clear.",
              )}
            >
              <CommercialIcon
                name={sourceFilter.selected ? "check" : "filter"}
                size={15}
              />
              {t("仅此原件", "This file only")}
            </button>
          )}
        </div>
      )}
      <SourcePassage
        key={search}
        text={entry.text}
        query={search}
        className={styles.sourceText}
        en={en}
      />
      <div className={styles.sourceTools}>
        <ReadingContext {...{ en, book, entry, open }} />
        {!board.closed && (
          <Citations {...{ book, entry, en, visit }} index={references} />
        )}
      </div>
      <RuleFacts entry={entry} en={en} />
      {(row.owner || !has("manager", "sa", "sales")) && (
        <p className={styles.owner}>
          {row.owner && <CommercialIcon name="people" size={16} />}
          {say(row.category ?? row.hint)}
          {row.owner &&
            " · " + name(row.owner.actor) + " · " + localTime(row.due, en)}
        </p>
      )}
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
          <ProofLinks refs={reply.proof_refs} en={en} />
          <blockquote>{reply.quote}</blockquote>
          {[row.exception, row.review, row.second_review].map(
            (s, i) =>
              s && (
                <p key={i}>
                  {i === 0
                    ? t("偏差处置", "Variance")
                    : i === 1
                      ? t("独立复核", "Review")
                      : t("第二人复核", "Second review")}{" "}
                  · {name(s.actor)} ·{" "}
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
          {second && !canReview && (
            <p className={styles.note}>
              {t(
                "请另一位售前或负责人复核。响应人、偏差处理人和首位复核人不可兼任。",
                "A different presales specialist or manager must review. The response owner, variance reviewer and first reviewer are excluded.",
              )}
            </p>
          )}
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

type ReviewView = {
  line: number;
  search: string;
  onlyMine: boolean;
  pending: boolean;
  file: string;
  status: string;
  queue: Queue | "";
};
const initialView: ReviewView = {
  line: 1,
  search: "",
  onlyMine: false,
  pending: false,
  file: "",
  status: "",
  queue: "",
};

function EvidenceMap({
  files,
  rows,
  file,
  choose,
  en,
}: {
  files: string[];
  rows: Entry[];
  file: string;
  choose: (filename: string) => boolean;
  en: boolean;
}) {
  const t = copy(en);
  const [open, toggle] = useState(false);
  const mapped = new Map(
    files.map((name) => [name, { total: 0, accepted: 0 }]),
  );
  for (const row of rows) {
    const name = sourceOf(row, files);
    const item = name && mapped.get(name);
    if (!item) continue;
    item.total++;
    if (row.status === "accepted") item.accepted++;
  }
  const sorted = Array.from(mapped).sort((a, b) => b[1].total - a[1].total);
  const located = sorted.reduce((sum, [, counts]) => sum + counts.total, 0);
  return (
    <div className={styles.distribution}>
      <button
        type="button"
        className={styles.legend}
        aria-expanded={open}
        onClick={() => toggle(!open)}
      >
        <CommercialIcon name="portfolio" size={16} />
        <b>
          {t("原件分布", "Source breakdown")} · {files.length}
        </b>
        <span className={styles.ribbon} aria-hidden="true">
          {sorted.map(
            ([name, { total }], i) =>
              total > 0 && (
                <span
                  key={name}
                  data-selected={name === file || undefined}
                  data-tone={i % 3}
                  style={{ flexGrow: total }}
                />
              ),
          )}
        </span>
        <span>
          {t("已定位", "Located")} {located} / {rows.length}
        </span>
        <CommercialIcon name="chevron" size={15} />
      </button>
      {open && (
        <div
          className={styles.breakdown}
          role="group"
          aria-label={t("按原件查看条款", "Browse by original")}
        >
          <small>
            {t(
              "本标包全部条款 · 选择原件后保留其他筛选条件",
              "Whole lot · Selecting a file keeps other filters",
            )}
          </small>
          {sorted.map(([name, { total, accepted }], i) => (
            <button
              type="button"
              key={name}
              aria-pressed={file === name}
              onClick={() => {
                if (choose(file === name ? "" : name)) toggle(false);
              }}
            >
              <span data-tone={i % 3}>
                <span>{name}</span>
              </span>
              <span className={styles.fileBar} aria-hidden="true">
                <span
                  data-tone={i % 3}
                  style={{ width: (total / rows.length) * 100 + "%" }}
                />
              </span>
              <span>
                {t("条款", "Items")} {total}
              </span>
              <span>
                {t("已核对", "Reviewed")} {accepted} · {t("待核", "Open")}{" "}
                {total - accepted}
              </span>
            </button>
          ))}
          {located < rows.length && (
            <small>
              {t("尚未定位到原件", "No matching file")} ·{" "}
              {rows.length - located}
            </small>
          )}
        </div>
      )}
    </div>
  );
}

// On long touch lists browser smooth scrolling can stop several screens
// short after the reader is hidden. Restore focus and visibility together.
function focusClauseTarget(
  target: HTMLElement | null | undefined,
  block: ScrollLogicalPosition = "nearest",
) {
  if (!target) return;
  target.focus({ preventScroll: true });
  target.scrollIntoView?.({
    block,
    inline: "nearest",
    behavior: "instant",
  });
}

// Remove a repeated display ordinal only in the list preview. The source
// quotation, evidence locators, search text and handoff remain verbatim.
function previewText(row: Entry) {
  if (!row.location) return row.text;
  const prefix = "第 " + row.line + " 项 · ";
  const preview = row.text.startsWith(prefix)
    ? row.text.slice(prefix.length)
    : "";
  return preview.trim() ? preview : row.text;
}

function Matrix(
  props: Actions & {
    book: Book;
    canSwitch: () => boolean;
    view: ReviewView;
    remember: (view: ReviewView) => void;
    resume?: Entry;
    onPosition: (line: number | undefined) => void;
    findRef: Ref<() => void>;
  },
) {
  const { board, book, userId, en, submit, canSwitch, view, remember } = props;
  const t = copy(en),
    say = caption(en);
  const { line, search, pending, onlyMine, status, file, queue } = view;
  const files = originalNames(book.coverage);
  const references = useMemo<EvidenceIndex>(
    () => (board.closed ? new Map() : evidenceIndex(book)),
    [book, board.closed],
  );
  const [previous, store] = useState<{ view: ReviewView; revision: number }>();
  const statuses = [...new Set(book.rows.map((r) => r.status))];
  if (status && !statuses.includes(status)) statuses.push(status);
  const showNavigator = book.rows.length >= 10 || files.length > 1;
  const searchHelp = useId();
  const rowHelp = useId();
  const searchBox = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState(false);
  const currentRow = useRef<HTMLButtonElement>(null);
  const detail = useRef<HTMLDivElement>(null);
  const directFocus = useRef<"detail" | "row" | "search" | null>(null);
  // Reveal the existing controls instead of mounting a second search form.
  // The editor stays mounted when the narrow layout returns to list mode.
  useImperativeHandle(
    props.findRef,
    () => () => {
      if (reading) {
        directFocus.current = "search";
        setReading(false);
      } else {
        focusClauseTarget(searchBox.current, "start");
      }
    },
    [reading],
  );
  const alignReader = showNavigator ? "start" : "nearest";
  useLayoutEffect(() => {
    const to = directFocus.current;
    if (to === "detail") {
      focusClauseTarget(detail.current?.querySelector("h3"), alignReader);
    } else if (to === "row") focusClauseTarget(currentRow.current);
    else if (to === "search") focusClauseTarget(searchBox.current, alignReader);
    directFocus.current = null;
  });

  const name = (id: string) =>
    board.team.find((m) => m.id === id)?.name ??
    t("授权已变", "Access changed");
  function matching(filters: ReviewView) {
    const terms = searchTerms(filters.search);
    return book.rows.filter((row) => {
      if (filters.onlyMine && row.owner?.actor !== userId) return false;
      if (filters.pending && row.status === "accepted") return false;
      if (filters.status && row.status !== filters.status) return false;
      if (filters.file && filters.file !== sourceOf(row, files)) return false;
      if (
        filters.queue &&
        !inQueue(filters.queue, row, book, board, userId, files, references)
      )
        return false;
      if (!terms.length) return true;
      return matchesTerms(
        terms,
        row,
        row.line,
        [
          say(row.category ?? row.hint),
          say(row.status),
          row.owner ? name(row.owner.actor) : "",
          !row.location ? row.page + "." + row.number : "",
        ],
        book,
      );
    });
  }
  const rows = matching(view);
  const shown = rows.find((r) => r.line === line) ?? rows[0];
  const index = rows.indexOf(shown);
  const currentFile =
    shown && files.length > 1 ? sourceOf(shown, files) : undefined;
  const { onPosition } = props;
  useEffect(() => {
    onPosition(shown?.line);
  }, [shown?.line, onPosition]);
  // Keep the selected item inside a desktop scrolling list, without pulling
  // the document away from a focused filter or jumping on a narrow screen.
  useEffect(() => {
    const row = currentRow.current;
    const list = row?.parentElement;
    if (
      !row ||
      !list ||
      !list.clientHeight ||
      list.clientHeight >= list.scrollHeight
    )
      return;
    const bounds = list.getBoundingClientRect();
    const rect = row.getBoundingClientRect();
    if (rect.top < bounds.top || rect.bottom > bounds.bottom)
      list.scrollBy?.({
        top:
          rect.top -
          bounds.top -
          Math.max(0, (list.clientHeight - rect.height) / 2),
        behavior: "instant",
      });
  }, [shown?.line, index, rows.length, reading]);
  function openEntry(row: Entry) {
    if (row !== shown && !canSwitch()) return;
    if (reading && row === shown) {
      focusClauseTarget(detail.current?.querySelector("h3"), alignReader);
      return;
    }
    directFocus.current = "detail";
    remember({ ...view, line: row.line });
    setReading(true);
  }
  function returnToList() {
    if (!reading) {
      focusClauseTarget(currentRow.current);
      return;
    }
    directFocus.current = "row";
    setReading(false);
  }
  function updateFilters(change: Partial<ReviewView>) {
    const next = { ...view, ...change };
    const results = matching(next);
    // A filter that retains the same editor must not release the unsaved guard.
    if (shown && !results.includes(shown) && !canSwitch()) return false;
    if (shown && results.includes(shown)) next.line = shown.line;
    else setReading(false);
    store(undefined);
    remember(next);
    return true;
  }
  function openContext(row: Entry, trace = false) {
    const inView = rows.includes(row);
    if (inView && !trace) return openEntry(row);
    if (!canSwitch()) return;
    if (previous?.revision !== board.revision)
      store({
        view: { ...view, line: shown?.line ?? line },
        revision: board.revision,
      });
    directFocus.current = "detail";
    remember({ ...(inView ? view : initialView), line: row.line });
    setReading(true);
  }
  function restoreView() {
    if (!previous || previous.revision !== board.revision) return;
    const matches = matching(previous.view);
    const destination =
      matches.find((r) => r.line === previous.view.line) ?? matches[0];
    if (shown && shown !== destination && !canSwitch()) return;
    remember(previous.view);
    setReading(!!destination);
    store(undefined);
    directFocus.current = destination ? "detail" : "search";
  }
  const count = book.counts.accepted ?? 0;
  const exceeded = book.limits?.some((limit) => limit.exceeded) ?? false;
  const originals = book.coverage?.mode === "originals";
  const incomplete = originals && !book.coverage?.complete;
  const canProceed = book.ready && !exceeded && !incomplete;
  const activeFilter =
    !!search || pending || onlyMine || !!status || !!file || !!queue;
  function resetFilters() {
    if (updateFilters({ ...initialView, line })) {
      setReading(false);
      directFocus.current = "search";
    }
  }
  return (
    <>
      {book.block && (
        <p role="status" className={styles.note}>
          {say(book.block)}
        </p>
      )}
      {incomplete && book.coverage && (
        <CoveragePanel coverage={book.coverage} en={en} />
      )}
      {book.rows.length > 0 && (
        <>
          <details className={styles.source}>
            <summary
              className={styles.stats}
              title={t(
                "展开标包名称、原件核对记录与摘录摘要",
                "Lot title, source check and excerpt digest",
              )}
            >
              <span className={styles.deadlines}>
                <strong>{book.title}</strong>
                <span>
                  {originals
                    ? t("原件清单", "Original files")
                    : t("仅核对摘录", "Excerpt only")}
                </span>
                <span>
                  <CommercialIcon name="clock" size={15} />
                  {t("投标截止", "Closing")} {localTime(book.deadline, en)}
                  {book.enquiry &&
                    t(" · 答疑截止 ", " · Questions by ") +
                      localTime(book.enquiry, en)}
                </span>
              </span>
              <span className={styles.progress}>
                <span>{t("独立核对通过", "Reviewed")}</span>{" "}
                <b>
                  {count} / {book.rows.length}
                </b>
                <progress
                  aria-label={t("独立核对通过", "Reviewed")}
                  max={book.rows.length}
                  value={count}
                />
              </span>
            </summary>
            <strong>
              {t("原件核对记录与摘录摘要", "Source check and excerpt digest")}
            </strong>
            <p>{book.confirmation}</p>
            {book.coverage && !incomplete && (
              <CoveragePanel coverage={book.coverage} en={en} />
            )}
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
          {files.length > 1 && (
            <EvidenceMap
              files={files}
              rows={book.rows}
              file={file}
              en={en}
              choose={(name) => {
                if (!updateFilters({ file: name })) return false;
                setReading(false);
                directFocus.current = "search";
                return true;
              }}
            />
          )}
          <ReviewQueue
            {...{
              en,
              book,
              board,
              userId,
              rows,
              shown,
              queue,
              references,
              activeFilter,
            }}
            open={openContext}
            resume={props.resume !== shown ? props.resume : undefined}
            choose={(next) =>
              updateFilters({
                queue: next,
                onlyMine: next === "review" ? false : onlyMine,
              })
            }
            back={
              previous?.revision === board.revision ? restoreView : undefined
            }
          />
          <div
            className={styles.split}
            data-view={reading && shown ? "detail" : "list"}
          >
            <div>
              <div className={styles.tools}>
                <div className={styles.search}>
                  <span id={searchHelp} className="sr-only">
                    {t(
                      "可查证明编号。多词空格分隔，输入 # 加序号精确查找。按回车查看，向下键移至列表。",
                      "Search references too. Separate words with spaces. Use # followed by the item number for an exact match. Enter opens a result, down arrow moves to the list.",
                    )}
                  </span>
                  <AppIcon
                    name="search"
                    width={16}
                    height={16}
                    aria-hidden="true"
                  />
                  <input
                    ref={searchBox}
                    type="search"
                    aria-label={t("搜索条款", "Search requirements")}
                    aria-describedby={searchHelp}
                    aria-keyshortcuts="ArrowDown Enter Escape"
                    placeholder={
                      originals
                        ? t("条款、文件或负责人", "Text, file or owner")
                        : t("条款、页.行或负责人", "Text, page.line or owner")
                    }
                    onKeyDown={(event) => {
                      if (
                        event.nativeEvent.isComposing ||
                        event.ctrlKey ||
                        event.metaKey ||
                        event.shiftKey ||
                        event.altKey
                      )
                        return;
                      if (event.key === "Escape" && activeFilter) {
                        event.stopPropagation();
                        event.preventDefault();
                        resetFilters();
                      } else if (event.key === "Enter" && shown) {
                        event.preventDefault();
                        openEntry(shown);
                      } else if (event.key === "ArrowDown" && shown) {
                        event.preventDefault();
                        focusClauseTarget(currentRow.current);
                      }
                    }}
                    value={search}
                    onChange={(e) => {
                      updateFilters({ search: e.target.value });
                    }}
                  />
                </div>
                <button
                  type="button"
                  aria-pressed={onlyMine}
                  onClick={() => {
                    updateFilters({
                      onlyMine: !onlyMine,
                      queue: queue === "review" ? "" : queue,
                    });
                  }}
                >
                  {t("我的", "Mine")}
                </button>
                <button
                  type="button"
                  aria-pressed={pending}
                  onClick={() => {
                    updateFilters({
                      pending: !pending,
                      status: status === "accepted" ? "" : status,
                    });
                  }}
                >
                  {t("待完成", "Open")}
                </button>
              </div>
              <SearchGuide en={en} />
              {showNavigator && (
                <div
                  className={styles.locators}
                  role="group"
                  aria-label={t("定位标书条款", "Locate requirements")}
                >
                  {files.length > 1 && (
                    <select
                      value={file}
                      data-filtered={!!file || undefined}
                      aria-label={t(
                        "按原件筛选条款",
                        "Filter requirements by file",
                      )}
                      title={file || t("全部原件", "All files")}
                      onChange={(e) => updateFilters({ file: e.target.value })}
                    >
                      <option value="">{t("全部原件", "All files")}</option>
                      {files.map((name) => (
                        <option key={name}>{name}</option>
                      ))}
                    </select>
                  )}
                  <select
                    value={status}
                    data-filtered={!!status || undefined}
                    aria-label={t(
                      "按状态筛选条款",
                      "Filter requirements by status",
                    )}
                    onChange={(e) =>
                      updateFilters({
                        status: e.target.value,
                        pending:
                          e.target.value === "accepted" ? false : pending,
                      })
                    }
                  >
                    <option value="">{t("全部状态", "All statuses")}</option>
                    {statuses.map((key) => (
                      <option value={key} key={key}>
                        {say(key)}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label={t("跳至条款", "Jump to requirement")}
                    value=""
                    disabled={!rows.length}
                    onChange={(e) => {
                      const target = rows.find(
                        (r) => String(r.line) === e.target.value,
                      );
                      if (target) openEntry(target);
                    }}
                  >
                    <option value="" disabled>
                      {t("跳至条款", "Jump to item")}
                    </option>
                    {rows.map((r) => (
                      <option value={r.line} key={r.line}>
                        #{r.line} · {r.location ?? r.page + "." + r.number} ·{" "}
                        {r.text.slice(0, 50)}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              <div
                className={styles.rowHeader}
                data-long={showNavigator}
                data-filtered={activeFilter}
              >
                <span role="status">
                  {t("条款", "Requirements")} · {rows.length} /{" "}
                  {book.rows.length}
                </span>
                {showNavigator && (
                  <button
                    type="button"
                    className={styles.backToSearch}
                    onClick={() => focusClauseTarget(searchBox.current)}
                  >
                    <CommercialIcon name="search" size={14} />
                    {t("定位条款", "Find item")}
                  </button>
                )}
                {activeFilter ? (
                  <button type="button" onClick={resetFilters}>
                    {t("清除筛选", "Clear filters")}
                  </button>
                ) : (
                  <span>
                    {showNavigator
                      ? t(
                          "多词用空格分隔 · #序号",
                          "Space between words · #item",
                        )
                      : t("↑ ↓ 选择，回车查看", "↑ ↓ to move, Enter to open")}
                  </span>
                )}
              </div>
              <span id={rowHelp} className="sr-only">
                {t(
                  "上下键移动，翻页键跳十条。回车查看，详情标题上按左右键逐条核对，Home / End 跳至首尾。Esc 返回。",
                  "Move with the arrows, jump ten items with Page Up or Page Down. Enter opens a requirement. Use left or right on its heading to review adjacent items. Home and End jump to the first and last match. Escape returns.",
                )}
              </span>
              <div
                className={styles.rows}
                aria-describedby={rowHelp}
                role="group"
                aria-label={t("标包条款", "Lot requirements")}
              >
                {rows.length ? (
                  rows.map((r, index) => (
                    <button
                      key={r.line}
                      ref={r === shown ? currentRow : undefined}
                      type="button"
                      aria-current={r === shown ? "true" : undefined}
                      tabIndex={r === shown ? 0 : -1}
                      aria-keyshortcuts="ArrowDown ArrowUp Home End PageDown PageUp Enter ArrowRight Escape"
                      onKeyDown={(e) => {
                        if (
                          e.nativeEvent.isComposing ||
                          e.altKey ||
                          e.ctrlKey ||
                          e.metaKey ||
                          e.shiftKey
                        )
                          return;
                        if (e.key === "Escape") {
                          e.preventDefault();
                          e.stopPropagation();
                          focusClauseTarget(searchBox.current);
                          return;
                        }
                        if (e.key === "ArrowRight") {
                          e.preventDefault();
                          openEntry(r);
                          return;
                        }
                        const moves: Record<string, number> = {
                          ArrowDown: index + 1,
                          ArrowUp: index - 1,
                          PageDown: Math.min(index + 10, rows.length - 1),
                          PageUp: Math.max(0, index - 10),
                          Home: 0,
                          End: rows.length - 1,
                        };
                        if (!Object.hasOwn(moves, e.key)) return;
                        const target = moves[e.key];
                        e.preventDefault();
                        const buttons =
                          e.currentTarget.parentElement?.querySelectorAll(
                            "button",
                          );
                        focusClauseTarget(buttons?.[target]);
                      }}
                      onClick={() => {
                        openEntry(r);
                      }}
                    >
                      <span className={styles.number}>
                        {r.location
                          ? t("第 " + r.line + " 项", "Item " + r.line)
                          : r.page + "." + r.number}
                      </span>
                      <span className={styles.preview}>{previewText(r)}</span>
                      <small>
                        <span className={styles.rowMeta}>
                          {r.location && (
                            <span
                              className={styles.location}
                              title={r.location}
                            >
                              {r.location}
                            </span>
                          )}
                          <span>
                            {r.owner ? name(r.owner.actor) : say(r.hint)}
                          </span>
                        </span>
                        <span data-state={r.status} className={styles.state}>
                          {say(r.status)}
                        </span>
                      </small>
                    </button>
                  ))
                ) : (
                  <p>{t("当前筛选下没有条款。", "No matching items.")}</p>
                )}
              </div>
            </div>
            {shown && (
              <div
                className={styles.reader}
                ref={detail}
                onKeyDown={(e) => {
                  if (
                    e.nativeEvent.isComposing ||
                    e.defaultPrevented ||
                    e.metaKey ||
                    e.altKey ||
                    e.ctrlKey ||
                    e.shiftKey ||
                    !(e.target instanceof HTMLElement) ||
                    e.target.closest("form, input, select, textarea, dialog")
                  )
                    return;
                  if (
                    e.target.matches("h3[tabindex]") &&
                    ["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)
                  ) {
                    e.preventDefault();
                    e.stopPropagation();
                    const adjacent =
                      rows[
                        e.key === "Home"
                          ? 0
                          : e.key === "End"
                            ? rows.length - 1
                            : index + (e.key === "ArrowLeft" ? -1 : 1)
                      ];
                    if (adjacent && !e.repeat) openEntry(adjacent);
                    return;
                  }
                  if (e.key === "Escape") {
                    e.preventDefault();
                    e.stopPropagation();
                    returnToList();
                  }
                }}
              >
                <div
                  role="group"
                  className={styles.step}
                  aria-label={t("逐条核对", "Review requirements")}
                >
                  <button type="button" onClick={returnToList}>
                    <CommercialIcon
                      name="arrow"
                      size={15}
                      style={{ transform: "rotate(180deg)" }}
                    />
                    {t("返回条款", "Back to list")}
                  </button>
                  <span
                    className={styles.position}
                    aria-live="polite"
                    aria-atomic="true"
                  >
                    <span className="sr-only">
                      {activeFilter
                        ? t("筛选结果", "Filtered result")
                        : t("条款位置", "Reading position")}{" "}
                    </span>
                    {index + 1} / {rows.length}
                    {showNavigator && rows.length > 1 && (
                      <span aria-hidden="true" className={styles.track}>
                        <span
                          style={{
                            width: ((index + 1) / rows.length) * 100 + "%",
                          }}
                        />
                      </span>
                    )}
                  </span>
                  <button
                    type="button"
                    title={t(
                      "标题上按 ← 查看上一条",
                      "Previous · ← on the heading",
                    )}
                    disabled={!index}
                    onClick={() => openEntry(rows[index - 1])}
                  >
                    <CommercialIcon
                      name="chevron"
                      size={15}
                      style={{ transform: "rotate(180deg)" }}
                    />
                    {t("上一条", "Previous")}
                  </button>
                  <button
                    type="button"
                    title={t(
                      "标题上按 → 查看下一条",
                      "Next · → on the heading",
                    )}
                    disabled={index + 1 >= rows.length}
                    onClick={() => openEntry(rows[index + 1])}
                  >
                    {t("下一条", "Next")}
                    <CommercialIcon name="chevron" size={15} />
                  </button>
                </div>
                {showNavigator && activeFilter && (
                  <div className={styles.scope}>
                    <CommercialIcon name="filter" size={14} />
                    <span>
                      {[
                        onlyMine && t("我的", "Mine"),
                        pending && t("待完成", "Open"),
                        status && say(status),
                        queue && queueLabels[queue][en ? 1 : 0],
                        file,
                        search.trim(),
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </div>
                )}
                <Detail
                  key={shown.line + "-" + board.revision}
                  {...props}
                  entry={shown}
                  search={search}
                  sourceFilter={
                    currentFile
                      ? {
                          selected: currentFile === file,
                          toggle: () =>
                            updateFilters({
                              file: currentFile === file ? "" : currentFile,
                            }),
                        }
                      : undefined
                  }
                  open={openContext}
                  references={references}
                  visit={(row) => openContext(row, true)}
                />
              </div>
            )}
          </div>
          <article className={styles.handoff}>
            <h3>
              <CommercialIcon name="handoff" size={17} />
              {t("标包决策与交接", "Lot decision and handoff")}
            </h3>
            {!!book.limits?.length && (
              <section className={styles.limits}>
                <b>{t("本标包普通项偏差", "Ordinary variances in this lot")}</b>
                {book.limits.map((limit) => {
                  const source = book.rows.find((r) => r.line === limit.line);
                  return (
                    <p key={limit.line} data-block={limit.exceeded}>
                      {source?.location ??
                        (source
                          ? t(
                              "第 " +
                                source.page +
                                " 页第 " +
                                source.number +
                                " 行",
                              "Page " + source.page + ", line " + source.number,
                            )
                          : t("条款 ", "Requirement ") + limit.line)}
                      {" · "}
                      {t("已登记 ", "Count ")}
                      {limit.count}
                      {" · "}
                      {t("触发条件 ", "Trigger ")}
                      {limit.inclusive ? "≥" : ">"} {limit.limit}
                      {" · "}
                      {limit.exceeded
                        ? t("已触发", "Triggered")
                        : t("未触发", "Not triggered")}
                    </p>
                  );
                })}
              </section>
            )}
            <p className={exceeded || incomplete ? styles.note : undefined}>
              {incomplete
                ? say("bidroom_document_coverage")
                : exceeded
                  ? t(
                      "本包普通项偏差已触发累计门槛，不能建议参与。",
                      "The lot variance limit has been triggered. You cannot recommend this bid.",
                    )
                  : canProceed
                    ? originals
                      ? t(
                          "已核对全部录入行，仍需核实公告与原件清单一致。",
                          "All entered lines reviewed. Confirm the manifest matches the notice.",
                        )
                      : t(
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
                {book.decision_live &&
                (!book.decision.proceed || (!exceeded && !incomplete))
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
                  if (get("decision") === "yes" && !canProceed) return;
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
                      <option value="yes" disabled={!canProceed}>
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
            {book.packet && !exceeded && !incomplete && (
              <>
                <details open>
                  <summary>
                    {t("内部交接清单", "Internal handoff manifest")}
                  </summary>
                  <ol>
                    {book.packet.lines.map((r) => (
                      <li key={r.line}>
                        {book.rows.find((row) => row.line === r.line)
                          ?.location && (
                          <small>
                            {
                              book.rows.find((row) => row.line === r.line)
                                ?.location
                            }
                          </small>
                        )}
                        {r.reference} · {name(r.owner)} → {name(r.reviewer)}
                        {r.second_reviewer &&
                          " → " + name(r.second_reviewer)} ·{" "}
                        {localTime(r.valid_to, en)}
                        {r.variance && t(" · 偏差", " · Variance")}
                        <ProofLinks refs={r.proof_refs} en={en} />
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
function viewKey(board: Board, book: Book) {
  return JSON.stringify([
    board.basis,
    book.id,
    book.sha256,
    board.roles,
    book.block,
    board.closed,
  ]);
}
function Room({
  opportunity,
  space,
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
  // In-memory navigation only. Never retain an answer, file or draft across edits.
  const [views, setViews] = useState(() => new Map<string, ReviewView>());
  // No query, file or content survives a tab change. Offer just one item
  // number after the same edition and access scope have been revalidated.
  type Position = { key: string; line: number };
  const latest = useRef<Position | undefined>(undefined);
  const [parked, park] = useState<Position>();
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
          cache: "no-store",
          ...(body ? { method: "POST", body: JSON.stringify(body) } : {}),
        });
        if (controller.signal.aborted) return;
        setViews((previous) => {
          const allowed = new Set(data.books.map((b) => viewKey(data, b)));
          return new Map([...previous].filter(([id]) => allowed.has(id)));
        });
        park((previous) =>
          previous &&
          data.books.some(
            (b) =>
              !b.block &&
              viewKey(data, b) === previous.key &&
              b.rows.some((r) => r.line === previous.line),
          )
            ? previous
            : undefined,
        );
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
          setViews(new Map());
          latest.current = undefined;
          park(undefined);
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
      if (document.hidden) {
        park(latest.current);
        latest.current = undefined;
      }
      session.current?.abort();
      set(undefined);
      setViews(new Map());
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
  function invalidate(status: number, code?: string) {
    set(undefined);
    setViews(new Map());
    latest.current = undefined;
    park(undefined);
    mark(false);
    release();
    fail({ status, code });
    if (status === 401) onExpired();
    else if (status === 403)
      onForbidden(code === "source_access_denied" ? "source" : undefined);
  }
  async function requestPreview(payload: DocumentPayload, signal: AbortSignal) {
    if (!board || busy || signal.aborted || document.hidden) throw new Error();
    try {
      return await commercialRequest<DocumentPreview>(
        path + "/documents/preview",
        token,
        {
          method: "POST",
          cache: "no-store",
          signal,
          body: JSON.stringify({
            ...payload,
            basis: board.basis,
            expected_revision: board.revision,
          }),
        },
      );
    } catch (e) {
      if (
        !signal.aborted &&
        e instanceof CommercialApiError &&
        [401, 403, 404, 409].includes(e.status)
      ) {
        invalidate(e.status, e.code);
      }
      throw e;
    }
  }
  const submit = (value: Submission) => {
    if (!board || busy) return;
    const data = {
      ...value,
      basis: board.basis,
      expected_revision: board.revision,
    };
    // Keep file bytes and excerpt text out of the retry signature.
    void load({
      ...data,
      idempotency_key:
        value.action === "edition" ? value.idempotency_key : key(data),
    });
  };
  const book = board?.books.find((b) => b.id === current) ?? board?.books[0];
  const author = board?.roles.some((r) =>
    ["sales", "manager", "sa"].includes(r),
  );
  const findRef = useRef<(() => void) | null>(null);
  const showEditor = author && !board?.closed && (editing || !book);
  const feed = board?.feed,
    probe = board?.probe;
  return (
    <section
      className={"r21-page " + styles.panel}
      aria-label={t("投标核对", "Bid review")}
      aria-busy={busy}
    >
      <div className={styles.heading}>
        <div>
          <h2>{t("投标核对", "Bid review")}</h2>
          <p className={styles.context}>
            {t(
              "内部核对 · 本地时间。切换标签页会清空未保存内容。",
              "Internal review · Local times. Switching tabs clears unsaved edits.",
            )}
          </p>
        </div>
        {!showEditor && book && book.rows.length >= 10 && (
          <button
            type="button"
            className={styles.findAction}
            aria-label={t("直达条款搜索", "Go to requirement search")}
            title={t("直达条款搜索", "Go to requirement search")}
            disabled={busy}
            onClick={() => findRef.current?.()}
          >
            <CommercialIcon name="search" size={16} />
            <span>{t("直达条款搜索", "Go to requirement search")}</span>
          </button>
        )}
        <button
          aria-label={t("刷新", "Refresh")}
          title={t("刷新", "Refresh")}
          disabled={busy}
          onClick={() => {
            if (canSwitch()) void load();
          }}
        >
          <AppIcon name="refresh" width={15} height={15} aria-hidden="true" />
          <span>{t("刷新", "Refresh")}</span>
        </button>
      </div>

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
            <div className={styles.lot}>
              <label>
                <span>{t("标包", "Lot")}</span>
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
                  aria-label={
                    editing
                      ? t("回到清单", "Back to checklist")
                      : t("新建或换版", "New or replacement edition")
                  }
                  onClick={() => {
                    if (canSwitch()) edit(!editing);
                  }}
                >
                  <span className={styles.fullLabel}>
                    {editing
                      ? t("回到清单", "Back to checklist")
                      : t("新建或换版", "New or replacement edition")}
                  </span>
                  <span className={styles.shortLabel}>
                    {editing
                      ? t("返回", "Back")
                      : t("新建/换版", "New / revise")}
                  </span>
                </button>
              )}
            </div>
          )}
          {showEditor ? (
            <Editor
              key={board.basis + "-" + board.revision}
              {...{ board, en, userId, submit, requestPreview }}
            />
          ) : book ? (
            <Matrix
              key={viewKey(board, book)}
              findRef={findRef}
              view={views.get(viewKey(board, book)) ?? initialView}
              onPosition={(line) => {
                latest.current =
                  line && !book.block && book.sha256
                    ? { key: viewKey(board, book), line }
                    : undefined;
              }}
              resume={
                parked?.key === viewKey(board, book)
                  ? book.rows.find((r) => r.line === parked.line)
                  : undefined
              }
              remember={(view) =>
                setViews((prev) =>
                  new Map(prev).set(viewKey(board, book), view),
                )
              }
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
      {board?.reference_rehearsal === true && !busy && ["editor","owner"].includes(space.role) && (
        <ReferenceDesk key={JSON.stringify([space.space_id, userId, opportunity.id, board.basis, board.revision, token, dirty])}
          {...{ token, en, userId, dirty, invalidate }} admin={space.role === "owner"} oid={opportunity.id} />
      )}
      {board && !busy && (
        <VolumeReader
          {...{ board, token, userId, lang, dirty, invalidate }}
          oid={opportunity.id}
          key={board.basis + board.revision}
        />
      )}
      {board?.reference_rehearsal === true && !busy && space.role === "owner" && (
        <ReferenceMigration
          {...{ board, token, space, userId, lang, dirty, invalidate }}
          oid={opportunity.id}
        />
      )}
    </section>
  );
}
