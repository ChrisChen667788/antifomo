"use client";
import { useEffect, useState } from "react";
import { type Book, type Send, states } from "./r12-bid-editor";
import type { ProjectProps } from "./project-tools";
import { useWorkspaceNavigation } from "./workspace-navigation";

import { CompareLots, SignedItems } from "./bid-meeting-verified";
import { Ask, Reading, CompetitorTrial } from "./bid-meeting-workshops";
import {
  beijing,
  duration,
  type Lot,
  clarificationImpact,
  schedule,
  proofWindow,
} from "./bid-meeting-logic";
import styles from "./bid-meeting.module.css";

type Page = (page: string, target?: string) => void;
type Detail = { book: Book; open: Page };
function Impact({ book, open }: Detail) {
  const items = clarificationImpact(book);
  const pending = items.filter((row) => row.pending);
  const direct = new Set(pending.flatMap((row) => row.direct.map((s) => s.id)));
  const shared = new Set(
    pending
      .flatMap((row) => row.indirect.map((s) => s.id))
      .filter((id) => !direct.has(id)),
  );
  return (
    <>
      <h4>
        待澄清 {pending.length} 问　直接涉及 {direct.size} 段　共用证明另涉{" "}
        {shared.size} 段
      </h4>
      <p className={styles.hint}>
        只列当前问题。共用证明的段落需要交叉核对，不据此判定违规。
      </p>
      {!items.length && (
        <p>本包还没有登记澄清。如条款不明确，可在「新人提问」起草。</p>
      )}
      {items.map(({ q, c, state, direct, indirect, shared, pending }) => (
        <article key={q.id} className={styles.record}>
          <div className={styles.line}>
            <span className={pending ? styles.warning : styles.hint}>
              {state}
            </span>
            <strong>{c?.check}</strong>
          </div>
          <p>{q.question}</p>
          {q.reply && !pending && (
            <blockquote className={styles.quote}>
              正式答复　{q.reply.quote}
            </blockquote>
          )}
          <p>
            直接引用　
            {direct.map((s) => s.heading).join("、") || "尚未编入正文"}
          </p>
          {!!shared.length && (
            <p>
              共用证明　{shared.join("、")}　
              {indirect.map((s) => s.heading).join("、")}
            </p>
          )}
          {c && (
            <button
              className={styles.link}
              type="button"
              onClick={() =>
                open(c.status === "changed" ? "clauses" : "evidence", c.id)
              }
            >
              {c.status === "changed" ? "重定原句" : "查看问题与正式答复"}
            </button>
          )}
        </article>
      ))}
    </>
  );
}
function Queue({ book, open, project }: Detail & { project: ProjectProps }) {
  const [now, tick] = useState(() => Date.now());
  const [filter, pick] = useState("全部");
  useEffect(() => {
    const id = window.setInterval(() => tick(Date.now()), 30000);
    return () => window.clearInterval(id);
  }, []);
  const rows = schedule(book, now);
  const scopes = [
    { label: "全部", rows },
    { label: "待分派", rows: rows.filter((r) => r.rank === 1) },
    {
      label: "临期或逾期",
      rows: rows.filter((r) => [0, 2, 3].includes(r.rank)),
    },
    { label: "待复核", rows: rows.filter((r) => r.stage === "独立复核") },
  ];
  if (project.userId)
    scopes.push({
      label: "分给我",
      rows: rows.filter((r) => r.c.assignment?.owner_id === project.userId),
    });
  const selected = scopes.find((s) => s.label === filter) ?? scopes[0];
  return (
    <>
      <h4>补证排期与复核分工</h4>
      <div className={styles.line}>
        {scopes.map((scope) => (
          <button
            key={scope.label}
            type="button"
            className={styles.selector}
            aria-pressed={scope === selected}
            onClick={() => pick(scope.label)}
          >
            {scope.label} {scope.rows.length}
          </button>
        ))}
      </div>
      <p className={styles.hint}>
        按北京时间排序。预留时间从补件截止算至截标，已提交的证明还需其他成员复核。
      </p>
      {!selected.rows.length && <p>当前范围没有待办。</p>}
      {selected.rows.map(({ c, stage, label, buffer, rank }) => (
        <article key={c.id} className={styles.record}>
          <div className={styles.line}>
            <strong>{c.check}</strong>
            <span className={rank < 3 ? styles.warning : styles.hint}>
              {label}
            </span>
            <span>{stage}</span>
          </div>
          {c.assignment && (
            <p>
              {project.assignees.find(
                (a) => a.user_id === c.assignment?.owner_id,
              )?.name ?? "已登记成员"}
              　补件截止 {beijing(c.assignment.due_at)}
              {buffer !== null ? "　预留 " + duration(buffer) : ""}
            </p>
          )}
          <p className={styles.hint}>
            {c.review?.reason || c.assignment?.reason || c.pin.quote}
          </p>
          <button
            className={styles.link}
            type="button"
            onClick={() =>
              open(c.status === "changed" ? "clauses" : "evidence", c.id)
            }
          >
            {c.status === "changed"
              ? "定位原句"
              : c.status === "submitted"
                ? "查看待复核证明"
                : "查看证明与分派"}
          </button>
        </article>
      ))}
    </>
  );
}
function Proofs({ book, open }: Detail) {
  const groups = proofWindow(book);
  return (
    <>
      <h4>
        授权与证明 · {groups.length} 份依据，
        {groups.filter((g) => g.notes.size).length} 份需核实
      </h4>
      <p className={styles.hint}>
        按证明指纹归并，逐项核对本包范围与截标时点。未写明包号或有效期时，需回看原件。
      </p>
      {!groups.length && <p>还没有关联证明，请在「证明与澄清」提交依据。</p>}
      {groups.map(({ items, notes }, i) => (
        <article className={styles.record} key={items[0].id}>
          <div className={styles.line}>
            <strong>
              依据 {i + 1} · {items.length} 项引用
            </strong>
            <span className={notes.size ? styles.warning : styles.hint}>
              {[...notes].join(" · ") || "未发现包号与时点冲突"}
            </span>
          </div>
          {items.map((c) => (
            <div className={styles.line} key={c.id}>
              <button
                type="button"
                className={styles.link}
                onClick={() =>
                  open(c.status === "changed" ? "clauses" : "evidence", c.id)
                }
              >
                {c.check}
              </button>
              <span>{states[c.status] ?? "待核对"}</span>
              <span className={styles.hint}>
                有效至 {beijing(c.proof_check?.expires_at)}（北京时间）
              </span>
            </div>
          ))}
        </article>
      ))}
    </>
  );
}

const pages = [
  ["clock", "标包对时"],
  ["impact", "澄清影响"],
  ["queue", "补证排期"],
  ["proof", "授权核对"],
  ["compare", "竞品复测"],
  ["question", "新人提问"],
  ["read", "签发核读"],
  ["signed", "交接清单"],
] as const;
export function BidMeeting({
  book,
  bid,
  bids,
  selectBid,
  project,
  busy,
  send,
  edit,
  open,
}: Detail & {
  bid: Lot;
  bids: Lot[];
  selectBid: (id: string) => void;
  project: ProjectProps;
  busy: boolean;
  send: Send;
  edit: boolean;
}) {
  const nav = useWorkspaceNavigation();
  const [page, select] = useState<string>(bids.length > 1 ? "clock" : "queue");
  const revision = [book.bid_revision, book.revision, book.sha256].join("/");
  return (
    <section className={styles.panel} aria-label="标包会审工作单">
      <nav className={styles.tabs} aria-label="会审任务">
        {pages.map(([key, title]) => (
          <button
            type="button"
            key={key}
            disabled={busy}
            aria-current={page === key ? "page" : undefined}
            onClick={() => {
              if (page !== key && nav.canLeave()) select(key);
            }}
          >
            {title}
          </button>
        ))}
      </nav>
      <div className={styles.content}>
        {page === "clock" && (
          <CompareLots
            key={revision}
            book={book}
            bid={bid}
            project={project}
            bids={bids}
            selectBid={selectBid}
          />
        )}
        {page === "impact" && <Impact book={book} open={open} />}
        {page === "queue" && (
          <Queue book={book} open={open} project={project} />
        )}
        {page === "proof" && <Proofs book={book} open={open} />}
        {page === "compare" && <CompetitorTrial />}
        {page === "question" && (
          <Ask
            book={book}
            lot={bid.data.package_key}
            busy={busy}
            send={send}
            edit={edit}
            open={open}
          />
        )}
        {page === "read" && <Reading key={revision} book={book} open={open} />}
        {page === "signed" && (
          <SignedItems key={revision} book={book} bid={bid} project={project} />
        )}
      </div>
    </section>
  );
}
