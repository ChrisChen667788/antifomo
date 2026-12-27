"use client";

import { useEffect, useRef, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath } from "@/lib/api/commercial-project";
import { type Language, failureText } from "./r21-shared";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { useIdempotency } from "./use-commercial-action";
import { type Board, label } from "./r22-bids-data";
import { encodeDocuments } from "./r22-bids-documents";
import {
  type Context,
  type Copy,
  type Desk,
  type Line,
  type Part,
  type Submit,
  dateTime,
  fileError,
  fingerprint,
  get,
  ranges,
  say,
} from "./v3-volumes-data";
import { ProofShelf, Response as ResponseForm } from "./v3-volumes-proofs";
import {
  VolumeNavigation,
  MappingPicker,
  needsReview,
} from "./v3-volumes-navigation";
import { CommercialIcon } from "./icons";
import { LotAccess } from "./v3-volumes-access";
import { DocumentInspection } from "./v4-documents";
import styles from "./v3-volumes.module.css";

type Props = {
  board: Board;
  lang: Language;
  oid: string;
  token: string;
  userId: string;
  dirty: boolean;
  invalidate: (status: number, code?: string) => void;
};
type Name = { t: Copy; desk: Desk; submit: Submit; board: Board };
type Tab = "access" | "read" | "register" | "evidence" | "inspect";
function instant(s: string) {
  const d = new Date(s);
  const offset = -d.getTimezoneOffset();
  const pad = (n: number) => String(n).padStart(2, "0");
  return (
    s +
    (s.length === 16 ? ":00" : "") +
    (offset < 0 ? "-" : "+") +
    pad(Math.floor(Math.abs(offset) / 60)) +
    ":" +
    pad(Math.abs(offset) % 60)
  );
}
function Register({ t, board, desk, submit }: Name) {
  const [pieces, setPieces] = useState<File[]>([]);
  const [lot, select] = useState("");
  const [saved, remember] = useState("");
  const replaces = desk.volumes.find((v) => v.lot === lot.trim());
  const deadline = board.feed?.lots.find((item) => item.lot === lot)?.deadline;
  return (
    <form
      className={styles.stack}
      onSubmit={submit(async (d) => {
        const parts = [];
        for (const [i, file] of pieces.entries()) {
          parts.push({
            name: file.name,
            start: Number(get(d, "start" + i)),
            end: Number(get(d, "end" + i)),
            digest: await fingerprint(file),
          });
        }
        return {
          action: "register",
          title: get(d, "title"),
          total: Number(get(d, "total")),
          lot,
          replaces: replaces?.id ?? null,
          issuer: get(d, "issuer"),
          product: get(d, "product"),
          bidder: get(d, "bidder"),
          delegated: d.has("delegated"),
          deadline: deadline || instant(get(d, "deadline")),
          opening: instant(get(d, "opening")),
          performance: instant(get(d, "performance")),
          parts,
        };
      })}
    >
      <p>
        {t(
          "先按原始页码登记获准的分册，再逐份提交。每份 PDF 限 5 MiB、200 页、500 行，最多 24 份。",
          "Register authorised parts by original page number, then submit them individually. Up to 24 PDFs, each 5 MiB, 200 pages and 500 lines.",
        )}
      </p>
      <div className={styles.grid}>
        <label>
          {t("标包编号", "Lot code")}
          {desk.lot_access?.restricted && !desk.roles.includes("manager") ? (
            <select
              required
              value={lot}
              onChange={(event) => select(event.target.value)}
            >
              <option value="">{t("请选择", "Choose")}</option>
              {desk.volumes.map((item) => (
                <option key={item.id}>{item.lot}</option>
              ))}
            </select>
          ) : board.feed ? (
            <select
              value={lot}
              required
              onChange={(e) => select(e.target.value)}
            >
              <option value="">{t("请选择", "Choose")}</option>
              {board.feed.lots
                .filter((l) => l.available)
                .map((l) => (
                  <option key={l.lot}>{l.lot}</option>
                ))}
            </select>
          ) : (
            <input
              required
              value={lot}
              onChange={(e) => select(e.target.value)}
              maxLength={80}
            />
          )}
        </label>
        <label>
          {t("卷名与版次", "Volume and edition")}
          <input name="title" required maxLength={100} />
        </label>
        <label>
          {t("整卷页数", "Original page count")}
          <input name="total" type="number" required min={1} max={3000} />
        </label>
        {(["issuer", "bidder", "product"] as const).map((k) => (
          <label key={k}>
            {say(t, k)}
            <input name={k} required maxLength={80} />
          </label>
        ))}
        <label className={styles.check}>
          <input name="delegated" type="checkbox" />
          {t("要求转授权", "Requires delegation")}
        </label>
        {(["deadline", "opening", "performance"] as const).map((k) => (
          <label key={k}>
            {say(t, k)} · {t("本地时间", "Local time")}
            {k === "deadline" && deadline ? (
              <span>{dateTime(deadline)}</span>
            ) : (
              <input type="datetime-local" name={k} required />
            )}
          </label>
        ))}
      </div>
      <label>
        {t(
          "选择全部分册，仅登记文件摘要",
          "Choose PDF parts to register their digests",
        )}
        <input
          type="file"
          multiple
          accept=".pdf"
          required
          onChange={(e) => {
            const files = Array.from(e.target.files ?? []);
            const valid =
              files.length <= 24 &&
              files.every(
                (f) =>
                  /\.pdf$/i.test(f.name) && f.size && f.size <= 5 * 1024 * 1024,
              );
            remember(valid ? "" : say(t, "bidroom_document_size"));
            setPieces(valid ? files : []);
          }}
        />
      </label>
      {saved && <p role="alert">{saved}</p>}
      {pieces.map((file, i) => (
        <div key={file.name + i} className={styles.grid}>
          <strong>{file.name}</strong>
          <label>
            {t("起页", "First page")}
            <input
              required
              type="number"
              name={"start" + i}
              min={1}
              max={3000}
            />
          </label>
          <label>
            {t("止页", "Last page")}
            <input required type="number" name={"end" + i} min={1} max={3000} />
          </label>
        </div>
      ))}
      {replaces && (
        <label className={styles.check}>
          <input type="checkbox" required />
          {t(
            "确认替换当前卷。旧进度与复核结论不会继承。",
            "Replace this volume. Progress and approvals will not carry over.",
          )}{" "}
          · {replaces.title}
        </label>
      )}
      <button className="primary" disabled={!pieces.length}>
        {t("登记分册清单", "Register manifest")}
      </button>
    </form>
  );
}
function UploadPart({
  part: p,
  volume,
  t,
  submit,
  prior = false,
}: Pick<Context, "volume" | "t" | "submit"> & { part: Part; prior?: boolean }) {
  const recheck = p.recheckable ? (prior ? "prior" : "current") : undefined;
  return (
    <form
      className={styles.toolbar}
      onSubmit={submit(async (d) => {
        const file = d.get("file") as File;
        if ((await fingerprint(file)) !== p.digest)
          throw new Error("bidroom_document_changed");
        const data = await encodeDocuments(
          { manifest: p.name, files: [file] },
          new AbortController().signal,
        );
        return {
          action: "parse",
          volume: volume.id,
          part: p.part,
          digest: p.digest,
          recheck,
          content: data.documents[0].content,
        };
      })}
    >
      {recheck && (
        <p className={styles.alert}>
          {t(
            "请核对原件。复验成功会清除相关映射、答复及复核，其他条款保持不变。",
            "Use the original. Rechecking clears affected mappings, answers and reviews only.",
          )}
        </p>
      )}
      <label>
        {t("重选同一分册", "Reselect matching file")} · {p.name}
        <input type="file" name="file" accept=".pdf" required />
      </label>
      <button>
        {recheck
          ? t("复验原件", "Recheck original")
          : p.attempts
            ? t("重新解析", "Retry part")
            : t("解析分册", "Parse part")}
      </button>
    </form>
  );
}

function Parts({
  volume: v,
  t,
  submit,
  writer,
  manager,
  name,
  board,
}: { board: Board } & Context) {
  return (
    <div className={styles.stack}>
      {!!v.manifest_missing.length && (
        <p className={styles.alert}>
          {t(
            "登记缺页，请登记修正版",
            "Manifest gap. Register a corrected edition",
          )}{" "}
          · {ranges(v.manifest_missing)}
        </p>
      )}
      {!!v.missing.length && (
        <p>
          {t("未完整读取", "Unverified pages")} · {ranges(v.missing)}
        </p>
      )}
      {!!v.invalid_prior?.length && (
        <div className={styles.stack}>
          <strong className={styles.alert}>
            {t(
              "旧版分册失效，需重新验证后再对照和冻结。",
              "Earlier parts unavailable. Recheck before comparison or handoff.",
            )}
          </strong>
          {v.invalid_prior.map((p) => (
            <details open key={p.digest}>
              <summary>
                {t("旧版", "Prior")} · {p.start}–{p.end} · {p.name}
              </summary>
              <code>{p.digest}</code>
              {writer && p.recheckable && (
                <UploadPart part={p} volume={v} t={t} submit={submit} prior />
              )}
            </details>
          ))}
        </div>
      )}
      <ol className={styles.list}>
        {v.parts.map((p) => (
          <li key={p.part}>
            <details open={!p.readable}>
              <summary>
                {p.start}–{p.end} · {p.name} ·{" "}
                {p.readable
                  ? say(t, p.status)
                  : p.status === "done"
                    ? say(t, "authority")
                    : say(t, p.status)}{" "}
                · {p.count || 0} {t("行", "lines")}
              </summary>
              <p>
                {p.version} · {p.attempts}/3 · <code>{p.digest}</code>
              </p>
              {p.issue && (
                <strong className={styles.alert}>{say(t, p.issue)}</strong>
              )}
              {p.warnings?.map((w, i) => (
                <p key={i}>{w}</p>
              ))}
              {writer &&
                ((p.status !== "done" && p.attempts < 3) || p.recheckable) && (
                  <UploadPart part={p} volume={v} t={t} submit={submit} />
                )}
            </details>
          </li>
        ))}
      </ol>
      <details>
        <summary>
          {t("责任范围与交接", "Reading assignments")} ·{" "}
          {v.unassigned.length
            ? t("未分工 ", "Unassigned ") + ranges(v.unassigned)
            : t("已分工", "Assigned")}
        </summary>
        {v.spans.map((s) => (
          <p key={s.id + "-" + s.start}>
            {s.start}–{s.end} · {name(s.owner.actor)} {s.reason}
          </p>
        ))}
        {writer && (
          <form
            className={styles.toolbar}
            onSubmit={submit((d) => ({
              action: "assign",
              volume: v.id,
              start: Number(get(d, "start")),
              end: Number(get(d, "end")),
              owner: get(d, "owner"),
              arbitration: get(d, "arbitration") || null,
            }))}
          >
            <label>
              {t("起页", "First page")}
              <input
                type="number"
                name="start"
                min={1}
                max={v.total}
                required
              />
            </label>
            <label>
              {t("止页", "Last page")}
              <input type="number" name="end" min={1} max={v.total} required />
            </label>
            <label>
              {t("主责", "Owner")}
              <select required name="owner" defaultValue="">
                <option value="">{t("请选择", "Choose")}</option>
                {board.team.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
            {manager && (
              <label>
                {t(
                  "重分工理由（将重置区间内的回复和审批）",
                  "Reassignment reason (clears replies and approvals in range)",
                )}
                <input name="arbitration" minLength={3} />
              </label>
            )}
            <button>{t("分配页段", "Assign range")}</button>
          </form>
        )}
      </details>
    </div>
  );
}
function Mapping({
  volume: v,
  t,
  submit,
  writer,
  row,
  oldOnly = false,
}: Context & { row: Line; oldOnly?: boolean }) {
  const suggestion = v.suggestions[row.ref];
  const existing = v.maps.find((item) => item.after.includes(row.ref));
  const [multiple, select] = useState(oldOnly ? "removed" : "link");
  return (
    <details open={oldOnly || row.status === "mapping"}>
      <summary>
        {t("新旧条款对照", "Compare editions")} ·{" "}
        {t("旧版未处理", "Old lines pending")}{" "}
        {v.before.filter((r) => r.pending).length}
      </summary>
      {!oldOnly && existing && (
        <p>
          {say(t, existing.decision)} · {existing.reason} ·{" "}
          {existing.before
            .map((ref) => v.before.find((r) => r.ref === ref)?.text)
            .join(" / ")}
        </p>
      )}
      {!oldOnly && suggestion && (
        <p>
          {suggestion.count}{" "}
          {t("个候选，需人工选定", "candidates. Confirm manually.")}
        </p>
      )}
      {!oldOnly &&
        suggestion?.candidates.map((c) => (
          <blockquote key={c.ref}>
            {v.before.find((r) => r.ref === c.ref)?.text} ·{" "}
            {c.cues.map((k) => say(t, k)).join(" · ")}
          </blockquote>
        ))}
      {writer && (
        <form
          className={styles.stack}
          onSubmit={submit((d) => ({
            action: "map",
            volume: v.id,
            decision: multiple,
            before: d.getAll("before"),
            after: d.getAll("after"),
            reason: get(d, "reason"),
            carry: d.has("carry"),
          }))}
        >
          <label>
            {t("处置方式", "Disposition")}
            <select
              disabled={oldOnly}
              value={multiple}
              onChange={(e) => select(e.target.value)}
            >
              {["link", "added", "removed", "unmatched"].map((s) => (
                <option key={s} value={s}>
                  {say(t, s)}
                </option>
              ))}
            </select>
          </label>
          <div className={styles.pair}>
            {multiple !== "added" && (
              <MappingPicker
                field="before"
                rows={oldOnly ? v.before.filter((r) => r.pending) : v.before}
                t={t}
              />
            )}
            {multiple !== "removed" && (
              <MappingPicker
                field="after"
                rows={v.rows.filter((r) => v.parts[r.part - 1]?.readable)}
                t={t}
                initial={row.ref}
              />
            )}
          </div>
          {multiple === "link" && (
            <label className={styles.check}>
              <input type="checkbox" name="carry" />
              {t(
                "仅编号变化时引用旧稿，不继承批准",
                "Reuse approved draft text for numbering changes only. Never carry approvals.",
              )}
            </label>
          )}
          <label>
            {t(
              "映射理由（重新对照后需重新回复）",
              "Mapping reason (remapping clears earlier replies)",
            )}
            <input name="reason" required minLength={3} />
          </label>
          <button>{t("记录对照", "Save mapping")}</button>
        </form>
      )}
    </details>
  );
}

function Read(
  props: Context & { board: Board; initial: string; leave: () => boolean },
) {
  const { t, volume: v, desk, submit, name, manager, userId, leave } = props;
  const [ref, pick] = useState(props.initial),
    [query, setQuery] = useState(""),
    [filter, setFilter] = useState(""),
    [part, changePart] = useState(0),
    [mine, onlyMine] = useState(false);
  const [returnView, saveView] = useState<{
    ref: string;
    query: string;
    part: number;
    mine: boolean;
    filter: string;
  }>();
  const counts = v.counts;
  const needle = query.trim().toLowerCase();
  const choices = v.rows.filter(
    (row) =>
      v.parts[row.part - 1]?.readable &&
      (!needle ||
        row.text.toLowerCase().includes(needle) ||
        String(row.page) === needle) &&
      (!part || part === row.part) &&
      (!mine || row.owner === userId) &&
      (!filter ||
        row.status === filter ||
        (filter === "proofs" &&
          !["shared", "exclude"].includes(row.status) &&
          (row.needs_proof || row.check)) ||
        (filter === "applicable" &&
          !["shared", "exclude"].includes(row.status)) ||
        (filter === "arbitration" &&
          ["mapping", "scope"].includes(row.status))),
  );
  const ix = Math.max(
    0,
    choices.findIndex((row) => row.ref === ref),
  );
  const row = choices[ix];
  const pos = desk.position;
  const heading = useRef<HTMLHeadingElement>(null);
  const selectedButton = useRef<HTMLButtonElement>(null);
  const pending = choices.filter(needsReview);
  const nextPending =
    choices.find((r, i) => i > ix && needsReview(r)) ??
    pending.find((r) => r !== row);
  const listStart = Math.max(0, ix - 8);

  // Only scroll the results pane. Typing into the filter must never scroll the
  // outer document or take focus away from the input.
  useEffect(() => {
    const button = selectedButton.current;
    const pane = button?.parentElement;
    if (!button || !pane) return;
    const item = button.getBoundingClientRect();
    const bounds = pane.getBoundingClientRect();
    if (item.top < bounds.top + 5) pane.scrollTop += item.top - bounds.top - 5;
    else if (item.bottom > bounds.bottom - 5)
      pane.scrollTop += item.bottom - bounds.bottom + 5;
  }, [row, ix, listStart, choices.length]);
  function selectLine(target: Line, destination?: "list" | "detail") {
    if (row !== target && !leave()) return;
    pick(target.ref);
    if (destination)
      requestAnimationFrame(() => {
        if (destination === "detail") heading.current?.focus();
        else selectedButton.current?.focus();
      });
  }
  useEffect(() => {
    if (props.initial) heading.current?.focus();
  }, [props.initial]);
  const reset = (next: string) => {
    if (!leave()) return false;
    saveView(
      (previous) =>
        previous ?? { ref: row?.ref ?? "", query, filter, part, mine },
    );
    pick(next);
    setQuery("");
    setFilter("");
    changePart(0);
    onlyMine(false);
    requestAnimationFrame(() => heading.current?.focus());
    return true;
  };
  const back = () => {
    if (!returnView || !leave()) return;
    pick(returnView.ref);
    setQuery(returnView.query);
    setFilter(returnView.filter);
    changePart(returnView.part);
    onlyMine(returnView.mine);
    saveView(undefined);
    requestAnimationFrame(() => heading.current?.focus());
  };
  const statuses = Array.from(new Set(v.rows.map((row) => row.status)));
  const unmatchedPrior = v.before.filter((entry) => entry.pending);
  const canComparePrior =
    filter === "arbitration" &&
    !mine &&
    !query &&
    !part &&
    unmatchedPrior.length > 0 &&
    !row;
  const fallback = v.rows.find((r) => v.parts[r.part - 1]?.readable);
  return (
    <div className={styles.stack}>
      <div className={styles.totals}>
        {[
          ["", t("原页", "Original pages"), counts.pages + "/" + counts.total],
          [
            "applicable",
            t("适用条款已核", "Applicable reviewed"),
            counts.reviewed + "/" + counts.applicable,
          ],
          [
            "proofs",
            t("证明可用", "With usable proof"),
            counts.usable + "/" + counts.proofs,
          ],
          [
            "arbitration",
            t("待裁决（含旧版）", "Pending incl. prior"),
            String(counts.arbitrations),
          ],
        ].map(([key, caption, value]) => (
          <button
            type="button"
            key={key}
            aria-pressed={filter === key}
            onClick={() => {
              if (!leave()) return;
              setQuery("");
              onlyMine(false);
              changePart(0);
              setFilter(key);
              pick("");
            }}
          >
            <span>{caption}</span>
            <strong>{value}</strong>
          </button>
        ))}
      </div>
      <p>
        {[
          v.bidder,
          v.issuer,
          v.product,
          v.delegated ? t("要求转授权", "Delegation required") : "",
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      <p>
        {(["deadline", "opening", "performance"] as const)
          .map((k) => say(t, k) + " " + dateTime(v[k]))
          .join(" · ")}
      </p>
      {v.block && (
        <p role="alert" className={styles.alert}>
          {label(v.block, t("", "1") === "1") ??
            t("当前卷已锁定", "Volume locked")}
        </p>
      )}
      <fieldset className={styles.stack} disabled={!!v.block}>
        <Parts {...props} />
        {!!v.rows.length && (
          <>
            <div className={styles.toolbar}>
              <label>
                {t("原页或关键词", "Page or keyword")}
                <input
                  type="search"
                  value={query}
                  onChange={(e) => {
                    if (leave()) setQuery(e.target.value);
                  }}
                />
              </label>
              <label>
                {t("分册", "Part")}
                <select
                  value={part}
                  onChange={(e) => {
                    if (leave()) changePart(Number(e.target.value));
                  }}
                >
                  <option value={0}>{t("全部分册", "All parts")}</option>
                  {v.parts.map((p) => (
                    <option key={p.part} value={p.part}>
                      {p.start}–{p.end} · {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {t("办理状态", "Status")}
                <select
                  value={filter}
                  onChange={(e) => {
                    if (leave()) setFilter(e.target.value);
                  }}
                >
                  <option value="">{t("全部条款", "All lines")}</option>
                  <option value="applicable">
                    {t("适用条款", "Applicable")}
                  </option>
                  <option value="proofs">
                    {t("需要证明", "Proof required")}
                  </option>
                  <option value="arbitration">
                    {t("待裁决", "Needs decision")}
                  </option>
                  {statuses.map((k) => (
                    <option key={k} value={k}>
                      {say(t, k)}
                    </option>
                  ))}
                </select>
              </label>
              <label className={styles.check}>
                <input
                  type="checkbox"
                  checked={mine}
                  onChange={(e) => {
                    if (leave()) onlyMine(e.target.checked);
                  }}
                />
                {t("只看我的", "Mine")}
              </label>
            </div>
            <VolumeNavigation
              t={t}
              name={name}
              volume={v}
              current={row}
              visit={reset}
              back={returnView ? back : undefined}
            />
            {pos?.volume === v.id && (
              <div className={styles.toolbar}>
                <button type="button" onClick={() => reset(pos.ref)}>
                  {t("续读原页", "Resume page")}{" "}
                  {v.rows.find((r) => r.ref === pos.ref)?.page}
                </button>
                <form
                  onSubmit={submit(() => ({
                    action: "position",
                    volume: v.id,
                    position_revision: desk.position_revision,
                    ref: null,
                  }))}
                >
                  <button>{t("清除个人位置", "Clear position")}</button>
                </form>
              </div>
            )}
            {canComparePrior && fallback && (
              <div className={styles.stack}>
                <p>
                  {t(
                    "仅剩旧版条款待处理。请核对是否已删除，不要沿用旧版批准。",
                    "Review pending prior lines for removal. Do not carry prior approvals.",
                  )}
                </p>
                <Mapping
                  {...props}
                  row={fallback}
                  oldOnly
                  key={desk.revision}
                />
              </div>
            )}
            {row ? (
              <div className={styles.split}>
                <div className={styles.stack}>
                  <div className={styles.toolbar}>
                    <button
                      type="button"
                      disabled={!ix}
                      onClick={() => {
                        selectLine(choices[ix - 1]);
                      }}
                    >
                      {t("上一条", "Previous")}
                    </button>
                    <span role="status" aria-atomic="true">
                      {ix + 1} / {choices.length}
                    </span>
                    <button
                      type="button"
                      disabled={ix === choices.length - 1}
                      onClick={() => {
                        selectLine(choices[ix + 1]);
                      }}
                    >
                      {t("下一条", "Next")}
                    </button>
                  </div>
                  <button
                    type="button"
                    className={styles.pending}
                    disabled={!nextPending}
                    onClick={() => {
                      if (nextPending) selectLine(nextPending, "detail");
                    }}
                  >
                    <CommercialIcon name="review" size={16} />
                    {t("下一条待核", "Next pending line")} · {pending.length}
                  </button>
                  <div
                    className={styles.scroller}
                    role="group"
                    aria-label={t(
                      "筛选结果，用上下键逐条核对",
                      "Filtered lines, use up and down arrows to review",
                    )}
                  >
                    {choices.slice(listStart, ix + 12).map((r, offset) => (
                      <button
                        type="button"
                        key={r.ref}
                        ref={r === row ? selectedButton : undefined}
                        aria-pressed={r === row}
                        onClick={() => selectLine(r, "detail")}
                        onKeyDown={(e) => {
                          if (e.altKey || e.metaKey || e.ctrlKey || e.shiftKey)
                            return;
                          const index = listStart + offset;
                          const destinations: Record<string, number> = {
                            ArrowDown: index + 1,
                            ArrowUp: index - 1,
                            Home: 0,
                            End: choices.length - 1,
                          };
                          if (!Object.hasOwn(destinations, e.key)) return;
                          e.preventDefault();
                          const target = choices[destinations[e.key]];
                          if (target) selectLine(target, "list");
                        }}
                      >
                        <small>
                          {r.page} · {say(t, r.status)}{" "}
                          {r.mandatory && t("· 强制", "· Mandatory")}
                        </small>
                        <span>{r.text}</span>
                      </button>
                    ))}
                  </div>
                </div>
                <div className={styles.stack} key={row.ref}>
                  <h4
                    className={styles.lineHeading}
                    tabIndex={-1}
                    ref={heading}
                  >
                    {t("原页", "Original page")} {row.page} ·{" "}
                    {v.parts[row.part - 1].name} · {t("行序", "Line")}{" "}
                    {row.line}
                  </h4>
                  <blockquote className={styles.excerpt}>{row.text}</blockquote>
                  <p>
                    {say(t, row.task)} · {say(t, row.status)} ·{" "}
                    {row.owner ? name(row.owner) : say(t, "unassigned")}
                  </p>
                  <form
                    onSubmit={submit(() => ({
                      action: "position",
                      volume: v.id,
                      ref: row.ref,
                      position_revision: desk.position_revision,
                    }))}
                  >
                    <button>
                      {t("保存个人阅读位置", "Save reading position")}
                    </button>
                  </form>
                  {v.replaces && (
                    <Mapping {...props} row={row} key={desk.revision} />
                  )}
                  {!!row.common.length && (
                    <p>
                      {t("其他包也有相同条款", "Same line also in")} ·{" "}
                      {row.common.join(", ")}
                    </p>
                  )}
                  {row.scope && (
                    <p>
                      {say(t, row.scope.decision)} · {name(row.scope.actor)} ·{" "}
                      {row.scope.source} · {row.scope.reason}
                    </p>
                  )}
                  {manager && (
                    <details open={row.status === "scope"}>
                      <summary>
                        {t("确定本包适用范围", "Set lot scope")}
                      </summary>
                      <form
                        className={styles.stack}
                        onSubmit={submit((d) => ({
                          action: "scope",
                          volume: v.id,
                          ref: row.ref,
                          decision: get(d, "decision"),
                          reason: get(d, "reason"),
                          source: get(d, "source"),
                        }))}
                      >
                        <label>
                          {t("适用范围", "Scope")}
                          <select name="decision">
                            {["include", "exclude", "shared"].map((s) => (
                              <option
                                key={s}
                                value={s}
                                disabled={
                                  s === "shared" &&
                                  (row.mandatory || row.needs_proof)
                                }
                              >
                                {say(t, s)}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          {t("依据位置", "Source location")}
                          <input name="source" required />
                        </label>
                        <label>
                          {t(
                            "理由（修改后需重新回复）",
                            "Reason (requires a fresh response)",
                          )}
                          <input name="reason" required minLength={3} />
                        </label>
                        <button>
                          {t("确认本包范围", "Confirm for this lot")}
                        </button>
                      </form>
                    </details>
                  )}
                  {[
                    "respond",
                    "returned",
                    "approved",
                    "review",
                    "proof",
                  ].includes(row.status) && (
                    <ResponseForm {...props} row={row} />
                  )}
                </div>
              </div>
            ) : canComparePrior && fallback ? null : (
              <p>
                {t(
                  "当前没有符合条件的条款。可重置筛选，在新旧对照中核对旧版未处理项。",
                  "No matching lines. Reset filters and check pending lines under Compare editions.",
                )}{" "}
                <button type="button" onClick={() => reset("")}>
                  {t("重置筛选", "Reset filters")}
                </button>
              </p>
            )}
          </>
        )}
        <p>
          {v.frozen
            ? t("内部交接清单已冻结", "Internal checklist frozen")
            : v.ready
              ? t("可以冻结内部清单", "Ready for internal handoff")
              : t("整卷尚未就绪", "Volume not ready")}
        </p>
        {v.handoff && (
          <p>
            {name(v.handoff.actor)} · {dateTime(v.handoff.at)} ·{" "}
            <code>{v.handoff.checksum}</code>
          </p>
        )}
        {manager && v.ready && !v.frozen && (
          <form
            onSubmit={submit(() => ({
              action: "freeze",
              volume: v.id,
              checksum: v.checksum,
            }))}
          >
            <button className="primary">
              {t("冻结内部交接清单", "Freeze internal checklist")}
            </button>
          </form>
        )}
      </fieldset>
    </div>
  );
}
export function VolumeReader({
  board,
  oid,
  token,
  userId,
  lang,
  dirty,
  invalidate,
}: Props) {
  const t: Copy = (zh, en) => (lang === "en" ? en : zh);
  const [open, toggle] = useState(false),
    [desk, set] = useState<Desk>(),
    [selected, choose] = useState(""),
    [tab, go] = useState<Tab>("read"),
    [busy, wait] = useState(false),
    [error, fail] = useState(""),
    [notice, announce] = useState("");
  const [draft, edit] = useState(false);
  const [inspection, trace] = useState<{
    from: string;
    lot: string;
    line: string;
    proof: string;
  }>();
  function goTab(tab: Tab) {
    trace(undefined);
    go(tab);
  }
  const release = useWorkspaceUnsaved(draft);
  const active = useRef<AbortController | null>(null);
  const accessUntil = useRef<number | undefined>(undefined);
  useEffect(() => {
    const until = accessUntil.current;
    if (!desk?.lot_access?.expires || until === undefined) return;
    let timer: number;
    function checkExpiry() {
      window.clearTimeout(timer);
      const remaining = (until ?? 0) - Date.now();
      if (remaining > 0) {
        timer = window.setTimeout(
          checkExpiry,
          Math.min(remaining, 2_000_000_000),
        );
        return;
      }
      active.current?.abort();
      active.current = null;
      accessUntil.current = undefined;
      wait(false);
      edit(false);
      release();
      set(undefined);
      trace(undefined);
      choose("");
      go("read");
      announce("");
      fail(
        lang === "en"
          ? "Lot access expired. Reload after a manager renews access."
          : "标包授权已到期。请联系项目负责人续期后重新读取。",
      );
    }
    timer = window.setTimeout(
      checkExpiry,
      Math.max(0, Math.min(until - Date.now(), 2_000_000_000)),
    );
    document.addEventListener("visibilitychange", checkExpiry);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", checkExpiry);
    };
  }, [desk, lang, release]);
  const idempotency = useIdempotency();
  const path = projectPath(oid) + "/bidroom/volumes";
  const name = (id: string) =>
    board.team.find((p) => p.id === id)?.name ?? t("原经办人", "Former member");
  const leave = () => {
    if (
      draft &&
      !window.confirm(t("放弃当前未保存的内容？", "Discard unsaved changes?"))
    )
      return false;
    edit(false);
    release();
    return true;
  };
  useEffect(
    () => () => {
      active.current?.abort();
    },
    [],
  );
  async function load(build?: () => Promise<Record<string, unknown>>) {
    if (document.hidden || active.current || dirty) return;
    const ctrl = new AbortController();
    active.current = ctrl;
    wait(true);
    fail("");
    announce("");
    try {
      const command = build ? await build() : undefined;
      if (ctrl.signal.aborted || document.hidden) return;
      const payload = command && {
        ...command,
        basis: board.basis,
        expected_revision: desk?.revision,
      };
      const signature = payload && { ...payload, content: undefined };
      const started = Date.now();
      const next = await commercialRequest<Desk>(path, token, {
        signal: ctrl.signal,
        cache: "no-store",
        ...(payload
          ? {
              method: "POST",
              body: JSON.stringify({
                ...payload,
                idempotency_key: idempotency(signature),
              }),
            }
          : {}),
      });
      if (ctrl.signal.aborted) return;
      if (next.basis !== board.basis) {
        set(undefined);
        fail(failureText(lang, 409));
        return;
      }
      accessUntil.current =
        next.lot_access?.expires && next.as_of
          ? started +
            Date.parse(next.lot_access.expires) -
            Date.parse(next.as_of)
          : undefined;
      set(next);
      // A bookmark write never saves the current business draft.
      if (command?.action !== "position") {
        edit(false);
        release();
      }
      if (command?.action === "register") {
        choose(next.volumes.find((v) => v.lot === command.lot)?.id ?? "");
        go("read");
      }
      if (command)
        announce(
          command.action === "position"
            ? draft
              ? t(
                  "已更新个人位置，当前编辑仍未保存。",
                  "Position updated. Your draft is still unsaved.",
                )
              : t("已更新个人位置", "Position updated")
            : command.action === "parse" &&
                !command.recheck &&
                next.volumes.find((v) => v.id === command.volume)?.parts[
                  Number(command.part) - 1
                ]?.status !== "done"
              ? t(
                  "本次未读完，请检查分册提示。",
                  "Part incomplete. Check the extraction details.",
                )
              : t("已保存", "Saved"),
        );
    } catch (err) {
      if (ctrl.signal.aborted) return;
      const status = err instanceof CommercialApiError ? err.status : 0;
      const code =
        err instanceof CommercialApiError
          ? err.code
          : err instanceof Error
            ? err.message
            : fileError;
      if ([401, 403, 404].includes(status)) {
        set(undefined);
        edit(false);
        release();
        invalidate(status, code);
        return;
      }
      if (status === 409 && !code) {
        set(undefined);
        edit(false);
        release();
      }
      fail(say(t, code || "", failureText(lang, status)));
    } finally {
      if (!ctrl.signal.aborted) {
        active.current = null;
        wait(false);
      }
    }
  }
  const submit: Submit = (task) => (event) => {
    event.preventDefault();
    const d = new FormData(event.currentTarget);
    void load(async () => task(d));
  };
  const volume =
    desk?.volumes.find((v) => v.id === selected) ?? desk?.volumes[0];
  const writer = !!desk?.roles.some((r) =>
    ["sales", "sa", "manager"].includes(r),
  );
  const manager = !!desk?.roles.includes("manager");
  const ctx =
    desk && volume
      ? { volume, desk, t, name, manager, writer, submit, userId }
      : null;
  return (
    <section
      className={styles.panel}
      aria-label={t("长卷与证明", "Volumes and evidence")}
      aria-busy={busy}
    >
      <button
        type="button"
        className={styles.trigger}
        aria-label={t("长卷与证明", "Volumes and evidence")}
        disabled={dirty || busy}
        aria-expanded={open}
        onClick={() => {
          if (!leave()) return;
          toggle(!open);
          if (!open) void load();
          else {
            trace(undefined);
            set(undefined);
            fail("");
            announce("");
          }
        }}
      >
        {t("长卷与证明", "Volumes and evidence")}{" "}
        <span>{open ? t("收起", "Close") : t("打开", "Open")}</span>
      </button>
      {open && (
        <div className={styles.stack}>
          <div className={styles.toolbar}>
            <span role="status">
              {busy ? t("正在处理…", "Working…") : notice}
            </span>
            <button
              type="button"
              disabled={busy || dirty}
              onClick={() => {
                if (leave()) void load();
              }}
            >
              {t("重新读取", "Reload volumes")}
            </button>
          </div>
          {error && (
            <p role="alert" className={styles.alert}>
              {error}
            </p>
          )}
          {desk && (
            <fieldset
              disabled={busy || dirty || board.closed}
              className={styles.stack}
              onChange={(event) => {
                if ((event.target as HTMLElement).closest("form")) edit(true);
              }}
            >
              {desk.lot_access?.expires && (
                <p>
                  {t("本次标包访问截止", "Lot access until")} ·{" "}
                  {dateTime(desk.lot_access.expires)}
                </p>
              )}
              <div className={styles.toolbar}>
                {volume && (
                  <label>
                    {t("在办长卷", "Active volume")}
                    <select
                      value={volume.id}
                      onChange={(e) => {
                        if (leave()) {
                          choose(e.target.value);
                          goTab("read");
                        }
                      }}
                    >
                      {desk.volumes.map((v) => (
                        <option value={v.id} key={v.id}>
                          {v.lot} · {v.title}{" "}
                          {v.id === desk.position?.volume
                            ? t("（有书签）", " (bookmarked)")
                            : ""}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                {volume && (
                  <button
                    type="button"
                    aria-pressed={tab === "read"}
                    onClick={() => {
                      if (leave()) goTab("read");
                    }}
                  >
                    {t("条款核对", "Read and review")}
                  </button>
                )}
                {volume && (
                  <button
                    type="button"
                    aria-pressed={tab === "evidence"}
                    onClick={() => {
                      if (leave()) goTab("evidence");
                    }}
                  >
                    {t("证明版本", "Evidence versions")}
                  </button>
                )}
                {volume && (
                  <button
                    type="button"
                    aria-pressed={tab === "inspect"}
                    onClick={() => {
                      if (leave()) goTab("inspect");
                    }}
                  >
                    {t("附件核读", "Inspect attachments")}
                  </button>
                )}
                {manager && desk.lot_access && (
                  <button
                    type="button"
                    aria-pressed={tab === "access"}
                    onClick={() => {
                      if (leave()) goTab("access");
                    }}
                  >
                    {t("标包授权", "Lot permissions")}
                  </button>
                )}
                {writer &&
                  (!desk.lot_access?.restricted || manager || volume) && (
                    <button
                      type="button"
                      aria-pressed={tab === "register"}
                      onClick={() => {
                        if (leave()) goTab("register");
                      }}
                    >
                      {t("登记或换版", "Register or replace")}
                    </button>
                  )}
              </div>
              {tab === "access" && manager && desk.lot_access ? (
                <LotAccess key={desk.revision} {...{ desk, t, submit, name }} />
              ) : tab === "register" &&
                writer &&
                (!desk.lot_access?.restricted || manager || volume) ? (
                <Register {...{ t, board, desk, submit }} />
              ) : ctx ? (
                tab === "inspect" ? (
                  <DocumentInspection
                    key={ctx.volume.id}
                    {...ctx}
                    {...{ oid, lang, token, leave, invalidate }}
                    clear={() => {
                      edit(false);
                      release();
                    }}
                  />
                ) : tab === "evidence" ? (
                  <ProofShelf
                    {...ctx}
                    key={ctx.volume.id + desk.revision}
                    activeProof={inspection?.proof}
                    visit={(lot, line, proof) => {
                      if (!leave()) return;
                      trace({ from: ctx.volume.id, lot, line, proof });
                      choose(lot);
                      go("read");
                    }}
                  />
                ) : (
                  <>
                    {inspection && inspection.lot === ctx.volume.id && (
                      <div className={styles.toolbar}>
                        <button
                          type="button"
                          onClick={() => {
                            if (leave()) {
                              choose(inspection.from);
                              go("evidence");
                            }
                          }}
                        >
                          {t("返回所查证明", "Back to evidence")} ·{" "}
                          {
                            desk.proofs.find((p) => p.id === inspection.proof)
                              ?.serial
                          }
                        </button>
                      </div>
                    )}
                    <Read
                      {...ctx}
                      board={board}
                      leave={leave}
                      key={ctx.volume.id}
                      initial={
                        inspection?.lot === ctx.volume.id ? inspection.line : ""
                      }
                    />
                  </>
                )
              ) : (
                <p>
                  {desk.lot_access?.restricted && !manager
                    ? t(
                        "暂无已授权的标包。请联系项目负责人确认范围和有效期。",
                        "No authorised lots. Ask the project manager to check scope and expiry.",
                      )
                    : t(
                        "还没有长卷。请由销售、售前或负责人登记。",
                        "No volumes yet. Sales, presales or a manager can register one.",
                      )}
                </p>
              )}
            </fieldset>
          )}
        </div>
      )}
    </section>
  );
}
