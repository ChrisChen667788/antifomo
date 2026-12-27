"use client";
import { BidStrategy } from "./bid-strategy";
import { BidMeeting } from "./bid-meeting";
import { BidFinalCheck } from "./bid-final-check";
import { DemandSubmission } from "./demand-events";
import { BidPublication } from "./bid-publication";
import { useEffect, useState } from "react";
import {
  commercialRequest,
  commercialResponse,
  CommercialApiError,
  commercialErrorMessage,
} from "@/lib/api/commercial";
import { ResponseCollaboration } from "./response-collaboration";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { libraryApi, type LibraryEntry } from "@/lib/api/commercial-library";
import type { ProjectProps } from "./project-tools";
import { ProjectForm, ProjectFieldError } from "./project-form";
import { canReview, canEdit, Notice, secondaryClass, buttonClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  useWorkspaceNavigation,
  useWorkspaceUnsaved,
} from "./workspace-navigation";
import {
  Book,
  BookReader,
  Clauses,
  Evidence,
  Picker,
  Send,
} from "./r12-bid-editor";

type Bid = { id: string; data: { package_key: string; title: string } };
function Manuscript({
  book,
  edit,
  send,
  busy,
}: {
  book: Book;
  edit: boolean;
  send: Send;
  busy: boolean;
}) {
  const [selected, setSelected] = useState("");
  const section = book.sections.find((s) => s.id === selected);
  return (
    <div className="space-y-3">
      {book.sections.length > 0 && (
        <ol>
          {book.sections.map((s, i) => (
            <li key={s.id}>
              <strong>
                {i + 1}. {s.heading}
              </strong>{" "}
              · {s.criteria.length} 项依据
              {edit && i > 0 && (
                <button
                  className={secondaryClass}
                  disabled={busy}
                  onClick={() => {
                    const order = book.sections.map((s) => s.id);
                    [order[i - 1], order[i]] = [order[i], order[i - 1]];
                    void send({ action: "order", sections: order });
                  }}
                >
                  上移「{s.heading}」
                </button>
              )}
            </li>
          ))}
        </ol>
      )}
      {edit && (
        <>
          <Picker
            label="编审段落"
            value={section?.id ?? ""}
            options={[
              ["", "新增段落"],
              ...book.sections.map((s) => [s.id, s.heading] as const),
            ]}
            onChange={setSelected}
            disabled={busy}
          />
          <ParagraphForm
            key={section?.id ?? "new"}
            book={book}
            section={section}
            send={send}
            busy={busy}
          />
          {section && (
            <ProjectForm
              key={"rm" + section.id}
              disclosure="从正文移除这一段"
              fields={[]}
              busy={busy}
              submit="确认移除段落"
              send={() =>
                send({ action: "remove_paragraph", target: section.id })
              }
            />
          )}
        </>
      )}
      {book.sections.length > 0 && (
        <details>
          <summary>预览对外正文与引用目录（{book.citation_count} 处）</summary>
          <pre className="whitespace-pre-wrap break-words">{book.document}</pre>
        </details>
      )}
    </div>
  );
}
function ParagraphForm({
  book,
  section,
  send,
  busy,
}: {
  book: Book;
  section?: Book["sections"][number];
  send: Send;
  busy: boolean;
}) {
  const ready = book.criteria.filter((c) => c.ready);
  const original = section?.criteria ?? [];
  const [pins, setPins] = useState(
    original.filter((id) => ready.some((c) => c.id === id)),
  );
  useWorkspaceUnsaved(
    original.filter((id) => ready.some((c) => c.id === id)).join() !==
      pins.join(),
  );
  if (!ready.length)
    return <p>完成子项证明复核后，即可撰写引用这些要求的对外段落。</p>;
  return (
    <>
      <fieldset className="space-y-1">
        <legend>此段回应哪些已核验子项</legend>
        {ready.map((c) => (
          <label key={c.id} className="block">
            <input
              type="checkbox"
              checked={pins.includes(c.id)}
              disabled={busy}
              onChange={(e) =>
                setPins(
                  e.target.checked
                    ? [...pins, c.id]
                    : pins.filter((id) => id !== c.id),
                )
              }
            />{" "}
            {c.check}
          </label>
        ))}
      </fieldset>
      <ProjectForm
        busy={busy || !pins.length}
        submit="保存响应段落"
        fields={[
          {
            key: "heading",
            label: "段落标题",
            required: true,
            initial: section?.heading,
          },
          {
            key: "wording",
            label: "写入对外响应稿的正文",
            kind: "textarea",
            required: true,
            initial: section?.wording,
          },
        ]}
        send={(f) =>
          send({
            ...f,
            action: "paragraph",
            target: section?.id,
            criteria: pins,
          })
        }
      />
    </>
  );
}
type Recovery = {
  restart_available: boolean;
  revision: number;
  bid_revision: number;
};
type Loaded = { book: Book } | { recovery: Recovery };
async function recoveryFor(
  url: string,
  token: string,
  editor: boolean,
  failure: unknown,
): Promise<Recovery | null> {
  if (
    !editor ||
    !(failure instanceof CommercialApiError) ||
    ![403, 404].includes(failure.status)
  )
    return null;
  const result = await commercialRequest<Recovery>(
    url + "?recovery=true",
    token,
  );
  return result.restart_available ? result : null;
}
async function fetchBook(
  url: string,
  token: string,
  editor: boolean,
): Promise<Loaded> {
  try {
    return { book: await commercialRequest<Book>(url, token) };
  } catch (failure) {
    const possible = await recoveryFor(url, token, editor, failure);
    if (possible) return { recovery: possible };
    throw failure;
  }
}
function Editor({
  bid,
  bids,
  selectBid,
  ...props
}: ProjectProps & { bid: Bid; bids: Bid[]; selectBid: (id: string) => void }) {
  const nav = useWorkspaceNavigation();
  const [book, setBook] = useState<Book | null>(null),
    [refresh, setRefresh] = useState(0),
    [page, setPage] = useState("clauses");
  const [locate, setLocate] = useState("");
  function openAt(page: string, criterion = "") {
    if (busy || !nav.canLeave()) return;
    setLocate(criterion);
    setPage(page);
  }
  const [entries, setEntries] = useState<LibraryEntry[]>([]);
  const [conflict, setConflict] = useState(false);
  const [verified, setVerified] = useState("");
  const [recovery, setRecovery] = useState<Recovery | null>(null);
  const { perform, error, busy, message, setMessage, setError } =
    useCommercialAction(props);
  const url =
    projectPath(props.opportunity.id) +
    "/response-book/" +
    encodeURIComponent(bid.id);
  const idem = useIdempotency(),
    edit = canReview(props.space.role),
    editor = canEdit(props.space.role);
  useEffect(() => {
    let live = true;
    void perform(() => fetchBook(url, props.token, editor)).then((result) => {
      if (live) {
        const value = result?.value;
        setBook(value && "book" in value ? value.book : null);
        setRecovery(value && "recovery" in value ? value.recovery : null);
      }
    });
    return () => {
      live = false;
    };
  }, [url, props.token, perform, refresh, editor]);
  const send: Send = async (fields) => {
    const current = book ?? recovery;
    if (!current) return false;
    if (book?.reference_mode === "frozen") {
      setError(
        "本项目正在核对迁移备份，暂时只读。请保留草稿，待管理员恢复写入后刷新标包。",
      );
      return false;
    }
    const data = {
      ...fields,
      bid_revision: current.bid_revision,
      expected_revision: current.revision,
    };
    let invalidField: ProjectFieldError | null = null;
    const result = await perform(async () => {
      try {
        const bind =
          book?.reference_mode === "bound" &&
          fields.decision === "accept" &&
          (fields.action === "review" || fields.action === "review_many");
        const selection = bind
          ? await commercialRequest<{ reference_ids: string[]; epoch: number }>(
              url + "/reference-options",
              props.token,
              sendJSON({
                targets:
                  fields.action === "review" ? [fields.target] : fields.targets,
                expected_revision: current.revision,
              }),
            )
          : null;
        if (selection && selection.epoch !== book?.reference_epoch) {
          throw new Error("项目引用模式已切换，请刷新标包后重新核对。");
        }
        const request = { ...data, ...selection };
        return await commercialRequest<Book>(
          bind ? url + "/bound-review" : url,
          props.token,
          sendJSON({ ...request, idempotency_key: idem(request) }),
        );
      } catch (e) {
        if (
          e instanceof CommercialApiError &&
          e.code === "bid_revision_changed"
        ) {
          setConflict(true);
        } else if (
          e instanceof CommercialApiError &&
          e.code.startsWith("bid_") &&
          typeof e.detail === "object" &&
          e.detail &&
          "field" in e.detail &&
          typeof e.detail.field === "string" &&
          [409, 422].includes(e.status)
        ) {
          invalidField = new ProjectFieldError(
            e.detail.field,
            commercialErrorMessage(e),
          );
          return null;
        }
        if (
          e instanceof CommercialApiError &&
          [401, 403, 404].includes(e.status)
        ) {
          setBook(null);
          setEntries([]);
          setVerified("");
          const possible = await recoveryFor(url, props.token, editor, e);
          setRecovery(possible);
          if (possible) return null;
        }
        throw e;
      }
    });
    if (invalidField) throw invalidField;
    if (!result?.value) return false;
    setConflict(false);
    setBook(result.value);
    setRecovery(null);
    setVerified("");
    setMessage(
      fields.action === "restart"
        ? "旧稿已封存，已从当前授权标包建立空白稿。"
        : fields.action === "assign_gap"
          ? "缺口和补证责任人已一并保存。补齐前不可签发。"
          : "标包响应记录已保存",
    );
    return true;
  };
  async function proofLibrary() {
    const all = await perform(() =>
      Promise.all(
        (["knowledge-entries", "capability-claims"] as const).map((kind) =>
          libraryApi.list(
            props.token,
            kind,
            props.space.space_id,
            props.opportunity.id,
            "",
          ),
        ),
      ),
    );
    if (all) {
      const approved = all.value
        .flatMap((x) => x.items)
        .filter((e) => e.usable);
      setEntries(approved);
      setMessage("已载入 " + approved.length + " 项已审核证明");
    }
  }
  async function readConflict() {
    const r = await perform(() => fetchBook(url, props.token, editor));
    if (!r || !("book" in r.value)) {
      setBook(null);
      setEntries([]);
      setRecovery(r && "recovery" in r.value ? r.value.recovery : null);
      return;
    }
    setBook(r.value.book);
    setConflict(false);
    setMessage(
      "已载入第 " +
        r.value.book.revision +
        " 版。请核对当前条款与保留的输入后，再次提交。",
    );
  }
  async function download(rid: string) {
    const file = await perform(async () => {
      const r = await commercialResponse(
        url + "/download?receipt_id=" + encodeURIComponent(rid),
        props.token,
      );
      return r.blob();
    });
    if (!file) return;
    const href = URL.createObjectURL(file.value);
    const a = document.createElement("a");
    a.href = href;
    a.download = "bid-response-" + rid + ".md";
    a.click();
    setTimeout(() => URL.revokeObjectURL(href), 1500);
  }
  async function verify(rid: string) {
    const result = await perform(() =>
      commercialRequest<{ valid: boolean; sha256: string }>(
        url + "/verify/" + rid,
        props.token,
      ),
    );
    if (result)
      setVerified(
        (result.value.valid ? "签发有效" : "签发已失效") +
          " · SHA-256 " +
          result.value.sha256,
      );
  }
  if (
    book &&
    ((book.package_key && book.package_key !== bid.data.package_key) ||
      (book.impact &&
        (book.impact.bid_id !== bid.id ||
          book.impact.package_key !== bid.data.package_key)))
  ) {
    return (
      <p role="alert">
        返回的包号或标包编号与当前选择不一致。请重新载入本项目后核对。
      </p>
    );
  }
  return (
    <div className="space-y-3">
      <Notice error={error} message={message} />
      {book?.reference_recheck_required && (
        <p role="alert">
          原件、交接或岗位授权有变动。原回执已停用，请重新核对依据。
        </p>
      )}
      {book?.reference_mode === "frozen" && (
        <p role="status">
          引用迁移中 · 正式响应暂停写入，请保留草稿。恢复后可刷新标包。
        </p>
      )}
      {book?.reference_mode === "bound" && (
        <p>
          独立复核 ·
          通过时将重新核对原文与证明。若缺少映射，请先联系项目管理员。
        </p>
      )}
      {conflict && (
        <button
          type="button"
          disabled={busy}
          className={secondaryClass}
          onClick={() => void readConflict()}
        >
          核对最新版本并保留草稿
        </button>
      )}
      <button
        type="button"
        className={secondaryClass}
        disabled={busy}
        onClick={() => {
          if (nav.canLeave()) {
            setBook(null);
            setVerified("");
            setEntries([]);
            setRefresh((v) => v + 1);
          }
        }}
      >
        刷新标包编审
      </button>
      {recovery && editor && (
        <section aria-label="重新建稿">
          <h4>旧稿的依据已不可读取</h4>
          <p>
            当前标包原文仍可查阅。重新建稿会封存整份旧稿及旧回执，新稿从空白开始。
          </p>
          <ProjectForm
            busy={busy}
            submit="确认封存并重新建稿"
            fields={[
              { key: "reason", label: "重新建稿原因", required: true },
              {
                key: "confirmation",
                label: "输入“封存旧稿并重新建稿”以确认",
                required: true,
              },
            ]}
            send={(f) => {
              if (f.confirmation !== "封存旧稿并重新建稿") {
                setError("确认短句须完整匹配。");
                return Promise.resolve(false);
              }
              return send({ ...f, action: "restart" });
            }}
          />
        </section>
      )}
      {book && (
        <BookReader.Provider value={props}>
          {book.restart && (
            <details>
              <summary>本稿重建记录</summary>
              <p>
                {new Date(book.restart.at).toLocaleString("zh-CN")} ·{" "}
                {props.assignees.find((a) => a.user_id === book.restart?.by)
                  ?.name ?? "已登记成员"}{" "}
                · {book.restart.reason} · 封存至编审第{" "}
                {book.restart.sealed_through} 版
              </p>
            </details>
          )}
          <p>
            标包 {bid.data.package_key} · {book.rows.length} 条要求 ·{" "}
            {book.criteria.filter((c) => c.ready).length}/{book.criteria.length}{" "}
            项已复核满足 · {book.sections.length} 段正文
          </p>
          {book.criteria.length > 0 && (
            <DemandSubmission
              props={props}
              kind="r12_bid_book"
              id={bid.id}
              revision={book.revision}
            />
          )}
          {editor && (
            <ResponseCollaboration
              key={JSON.stringify([url, props.token, props.space.role])}
              url={url}
              token={props.token}
              revision={book.revision}
              admin={props.space.role === "owner"}
              disabled={busy || book.reference_mode === "frozen"}
              update={(value) => {
                setBook(value);
                setVerified("");
              }}
            />
          )}
          <nav aria-label="标包响应流程" className="flex flex-wrap gap-2">
            {[
              ["clauses", "条款与验收"],
              ["evidence", "证明与澄清"],
              ["draft", "响应正文"],
              ["sign", "截标检查与签发"],
              ["meeting", "会审工作单"],
              ["strategy", "推演与核查"],
            ].map(([id, title]) => (
              <button
                type="button"
                key={id}
                className={secondaryClass}
                aria-current={id === page ? "step" : undefined}
                disabled={busy}
                onClick={() => {
                  if (id !== page) openAt(id);
                }}
              >
                {title}
              </button>
            ))}
          </nav>
          {page === "strategy" && (
            <BidStrategy
              project={props}
              book={book}
              bidId={bid.id}
              url={url}
              send={send}
              busy={busy}
              open={openAt}
            />
          )}
          {page === "meeting" && (
            <BidMeeting
              book={book}
              bid={bid}
              bids={bids}
              selectBid={selectBid}
              project={props}
              edit={edit}
              open={openAt}
              busy={busy}
              send={send}
            />
          )}
          {page === "clauses" && (
            <Clauses
              initialCriterion={locate}
              openProof={(id) => openAt("evidence", id)}
              book={book}
              edit={edit}
              canRebase={editor}
              busy={busy}
              send={send}
              openBid={
                nav.modern
                  ? () =>
                      nav.go({
                        section: "presales",
                        tool: "bid",
                        bidId: bid.id,
                        rowId: undefined,
                      })
                  : undefined
              }
            />
          )}
          {page === "evidence" && (
            <Evidence
              initialCriterion={locate}
              book={book}
              edit={edit}
              editor={editor}
              busy={busy}
              send={send}
              assignees={props.assignees}
              userId={props.userId}
              entries={entries}
              getEntries={proofLibrary}
              clarificationUrl={url + "/clarifications"}
            />
          )}
          {page === "draft" && (
            <Manuscript book={book} edit={edit} send={send} busy={busy} />
          )}
          {page === "sign" && (
            <div className="space-y-3">
              <p>
                {book.clock
                  ? "本标包截标 " + new Date(book.clock).toLocaleString("zh-CN")
                  : "截标时间待核实"}
              </p>
              {book.blockers.length ? (
                <>
                  <h4>待处理 {book.blockers.length} 项</h4>
                  <ul>
                    {book.blockers.map((b, i) => {
                      const id =
                        b.code === "question"
                          ? book.questions.find(
                              (q) => q.id === b.target && !q.superseded,
                            )?.target
                          : b.target;
                      const c = book.criteria.find((c) => c.id === id);
                      const draft = [
                        "no_sections",
                        "undrafted",
                        "section_stale",
                      ].includes(b.code);
                      const locate =
                        b.code === "changed" || book.impact?.manual;
                      const action = draft
                        ? "打开响应正文"
                        : c
                          ? locate
                            ? "回到原条款"
                            : "处理证明与澄清"
                          : null;
                      return (
                        <li
                          className="flex flex-wrap items-center gap-2 py-1"
                          key={i}
                        >
                          {b.label}
                          {action && (
                            <button
                              type="button"
                              className={secondaryClass}
                              disabled={busy}
                              onClick={() =>
                                openAt(
                                  draft
                                    ? "draft"
                                    : locate
                                      ? "clauses"
                                      : "evidence",
                                  c?.id,
                                )
                              }
                            >
                              {action}
                            </button>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </>
              ) : (
                <p>原文、证明、正文和标包签字已通过截标前检查。</p>
              )}
              <BidFinalCheck
                key={[url, book.revision, book.bid_revision, book.sha256].join(
                  "/",
                )}
                book={book}
                editor={editor}
                busy={busy}
                send={send}
                actor={props.userId}
                member={(id) =>
                  props.assignees.find((a) => a.user_id === id)?.name ??
                  "空间成员 " + id.slice(0, 8)
                }
              />
              {book.receipts.length > 0 && <h4>签发回执</h4>}
              {book.receipts.map((r) => (
                <div key={r.id} className="space-x-2">
                  <span>
                    {new Date(r.at).toLocaleString("zh-CN")} ·{" "}
                    {r.valid ? "有效" : "已失效"}
                  </span>
                  <button
                    type="button"
                    className={secondaryClass}
                    disabled={busy}
                    onClick={() => void verify(r.id)}
                  >
                    核验回执
                  </button>
                  {editor && r.valid && (
                    <button
                      type="button"
                      className={buttonClass}
                      disabled={busy}
                      onClick={() => void download(r.id)}
                    >
                      下载已签响应稿
                    </button>
                  )}
                  {editor && r.valid && (
                    <BidPublication
                      url={url}
                      token={props.token}
                      receipt={r.id}
                      revision={book.revision}
                    />
                  )}
                </div>
              ))}
              {verified && (
                <p role="status" className="break-all">
                  {verified}
                </p>
              )}
              {editor && book.receipts.some((r) => r.valid) && (
                <ProjectForm
                  busy={busy}
                  submit="撤回签发"
                  disclosure="撤回当前回执"
                  fields={[
                    { key: "reason", label: "撤回理由", required: true },
                  ]}
                  send={(f) => send({ ...f, action: "recall" })}
                />
              )}
            </div>
          )}
        </BookReader.Provider>
      )}
    </div>
  );
}
function Books(props: ProjectProps) {
  const nav = useWorkspaceNavigation(),
    [bids, setBids] = useState<Bid[] | null>(null),
    [id, setId] = useState(nav.route.bidId ?? "");
  const { perform, busy, error } = useCommercialAction(props);
  const url = projectPath(props.opportunity.id) + "/bids";
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let live = true;
    void perform(() =>
      commercialRequest<{ items: Bid[] }>(url, props.token),
    ).then((r) => {
      if (r && live) setBids(r.value.items);
    });
    return () => {
      live = false;
    };
  }, [perform, url, props.token, refresh]);
  const bid = id ? bids?.find((b) => b.id === id) : bids?.[0];
  return (
    <section className="cu-panel space-y-3">
      <h3 className="cu-panel-title">标包响应编审</h3>
      <Notice error={error} />
      {!bids && busy && <p role="status">正在读取标包…</p>}
      {!bid && !busy && !!bids?.length && (
        <>
          <p role="alert">原标包已不可选，请按包号重新核对。</p>
          <Picker
            label="响应标包"
            value=""
            options={[
              ["", "请选择本次标包"],
              ...bids.map(
                (b) =>
                  [b.id, b.data.package_key + " · " + b.data.title] as const,
              ),
            ]}
            onChange={setId}
          />
        </>
      )}
      {!bids?.length && !busy && (
        <>
          <p>先在本项目登记带采购原文的标包，再开始响应编审。</p>
          <button
            type="button"
            className={secondaryClass}
            onClick={() => setRefresh((v) => v + 1)}
          >
            重新读取标包
          </button>
        </>
      )}
      {bid && (
        <>
          <Picker
            label="响应标包"
            value={bid.id}
            options={(bids ?? []).map((b) => [
              b.id,
              b.data.package_key + " · " + b.data.title,
            ])}
            onChange={setId}
          />
          <Editor
            key={bid.id}
            bid={bid}
            bids={bids ?? []}
            selectBid={setId}
            {...props}
          />
        </>
      )}
    </section>
  );
}
export function R12BidBook(props: ProjectProps) {
  return (
    <Books
      key={[
        props.opportunity.id,
        props.space.space_id,
        props.space.role,
        props.token,
      ].join("|")}
      {...props}
    />
  );
}
