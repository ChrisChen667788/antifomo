"use client";
import { useEffect, useState } from "react";
import {
  commercialRequest,
  commercialResponse,
  CommercialApiError,
} from "@/lib/api/commercial";
import {
  intelligenceApi,
  type IntelligenceSignal,
} from "@/lib/api/intelligence";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { libraryApi, type LibraryEntry } from "@/lib/api/commercial-library";
import type { ProjectProps } from "./project-tools";
import { ProjectForm } from "./project-form";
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
            key={(section?.id ?? "new") + book.revision}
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
function Editor({ bid, ...props }: ProjectProps & { bid: Bid }) {
  const nav = useWorkspaceNavigation();
  const [book, setBook] = useState<Book | null>(null),
    [refresh, setRefresh] = useState(0),
    [page, setPage] = useState("clauses");
  const [entries, setEntries] = useState<LibraryEntry[]>([]),
    [notices, setNotices] = useState<IntelligenceSignal[]>([]);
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
    const data = {
      ...fields,
      bid_revision: current.bid_revision,
      expected_revision: current.revision,
    };
    const result = await perform(async () => {
      try {
        return await commercialRequest<Book>(
          url,
          props.token,
          sendJSON({ ...data, idempotency_key: idem(data) }),
        );
      } catch (e) {
        if (
          e instanceof CommercialApiError &&
          [401, 403, 404].includes(e.status)
        ) {
          setBook(null);
          setEntries([]);
          setNotices([]);
          setVerified("");
          const possible = await recoveryFor(url, props.token, editor, e);
          setRecovery(possible);
          if (possible) return null;
        }
        throw e;
      }
    });
    if (!result?.value) return false;
    setBook(result.value);
    setRecovery(null);
    setVerified("");
    setMessage(
      fields.action === "restart"
        ? "旧稿已封存，已从当前授权标包建立空白稿。"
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
  async function findNotices() {
    const result = await perform(() =>
      intelligenceApi.signals(props.token, props.space.space_id),
    );
    if (result) {
      const candidates = result.value.filter(
        (n) =>
          n.kind === "procurement" &&
          n.project?.package_number?.toLowerCase() ===
            bid.data.package_key.toLowerCase() &&
          /答疑|答复|采购人回复/.test(
            n.title + " " + n.spans.map((s) => s.text).join(" "),
          ),
      );
      setNotices(candidates);
      setMessage("当前可选的采购答疑公告 " + candidates.length + " 份");
    }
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
  return (
    <div className="space-y-3">
      <Notice error={error} message={message} />
      <button
        type="button"
        className={secondaryClass}
        disabled={busy}
        onClick={() => {
          if (nav.canLeave()) {
            setBook(null);
            setVerified("");
            setEntries([]);
            setNotices([]);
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
          <nav aria-label="标包响应流程" className="flex flex-wrap gap-2">
            {[
              ["clauses", "条款与验收"],
              ["evidence", "证明与澄清"],
              ["draft", "响应正文"],
              ["sign", "截标检查与签发"],
            ].map(([id, title]) => (
              <button
                type="button"
                key={id}
                className={secondaryClass}
                aria-current={id === page ? "step" : undefined}
                disabled={busy}
                onClick={() => {
                  if (nav.canLeave()) setPage(id);
                }}
              >
                {title}
              </button>
            ))}
          </nav>
          {page === "clauses" && (
            <Clauses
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
              book={book}
              edit={edit}
              editor={editor}
              busy={busy}
              send={send}
              assignees={props.assignees}
              userId={props.userId}
              entries={entries}
              getEntries={proofLibrary}
              notices={notices}
              findNotices={findNotices}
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
                    {book.blockers.map((b, i) => (
                      <li key={i}>{b.label}</li>
                    ))}
                  </ul>
                </>
              ) : (
                <p>原文、证明、正文和标包签字已通过截标前检查。</p>
              )}
              <details>
                <summary>核对待签正文</summary>
                <pre className="whitespace-pre-wrap break-words">
                  {book.document}
                </pre>
                <small className="break-all">SHA-256 {book.sha256}</small>
              </details>
              {editor &&
                !book.blockers.length &&
                !book.receipts.some((r) => r.valid) && (
                  <button
                    type="button"
                    className={buttonClass}
                    disabled={
                      busy ||
                      book.sections.some((s) => s.author === props.userId)
                    }
                    onClick={() =>
                      void send({
                        action: "sign",
                        expected_sha256: book.sha256,
                      })
                    }
                  >
                    按当前正文指纹签发
                  </button>
                )}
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
  const bid = bids?.find((b) => b.id === id) ?? bids?.[0];
  return (
    <section className="cu-panel space-y-3">
      <h3 className="cu-panel-title">标包响应编审</h3>
      <Notice error={error} />
      {!bids && busy && <p role="status">正在读取标包…</p>}
      {!bid && !busy && (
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
          <Editor key={bid.id} bid={bid} {...props} />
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
