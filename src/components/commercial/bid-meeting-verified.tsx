"use client";
import { useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath } from "@/lib/api/commercial-project";
import { useCommercialAction } from "./use-commercial-action";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { buttonClass, secondaryClass } from "./ui";
import { Picker, type Book } from "./r12-bid-editor";
import {
  type Handoff,
  type Lot,
  type Timing,
  beijing,
  verifiedClocks,
  duration,
  isCurrent,
} from "./bid-meeting-logic";
import type { ProjectProps } from "./project-tools";
import styles from "./bid-meeting.module.css";

type Params = { book: Book; bid: Lot; project: ProjectProps };
function read<T>(project: ProjectProps, bid: Lot, query: string) {
  const path =
    projectPath(project.opportunity.id) +
    "/response-book/" +
    encodeURIComponent(bid.id) +
    "?brief=" +
    query;
  return commercialRequest<T>(path, project.token);
}
// These results depend on other objects too. Don't let slow reads repopulate
// a view after it lost visibility, and never persist signed handoff text.
function useInspection<T>(project: ProjectProps) {
  const { busy, error, perform, setError } = useCommercialAction(project);
  const [result, show] = useState<T | null>(null);
  const serial = useRef(0);
  useEffect(() => {
    function clear() {
      serial.current++;
      show(null);
    }
    window.addEventListener("blur", clear);
    window.addEventListener("pagehide", clear);
    document.addEventListener("visibilitychange", clear);
    return () => {
      window.removeEventListener("blur", clear);
      window.removeEventListener("pagehide", clear);
      document.removeEventListener("visibilitychange", clear);
    };
  }, []);
  useEffect(() => {
    if (!result) return;
    const end = window.setTimeout(() => show(null), 30000);
    return () => window.clearTimeout(end);
  }, [result]);
  async function inspect(run: () => Promise<T | null>) {
    const turn = ++serial.current;
    show(null);
    const response = await perform(run);
    if (response && serial.current === turn && !document.hidden) {
      if (!response.value)
        setError("标包或编审内容有变化，请重新读取标包后再核对。");
      else show(response.value);
    }
  }
  return { result, busy, error, inspect };
}
export function CompareLots({
  bids,
  selectBid,
  ...params
}: Params & { bids: Lot[]; selectBid: (id: string) => void }) {
  const peers = bids.filter((b) => b.id !== params.bid.id);
  const [id, select] = useState(peers[0]?.id ?? "");
  const peer = peers.find((b) => b.id === id) ?? peers[0];
  return (
    <>
      <h4>两个包，分别核对截标时间</h4>
      {!peer ? (
        <p>本项目还没有可对照的其他标包。</p>
      ) : (
        <>
          <Picker
            label="对照标包"
            value={peer.id}
            options={peers.map((b) => [
              b.id,
              b.data.package_key + " · " + b.data.title,
            ])}
            onChange={select}
          />
          <Pair key={peer.id} {...params} peer={peer} selectBid={selectBid} />
        </>
      )}
    </>
  );
}
function Pair({
  bid,
  book,
  project,
  peer,
  selectBid,
}: Params & { peer: Lot; selectBid: (id: string) => void }) {
  const nav = useWorkspaceNavigation();
  const { result, busy, error, inspect } =
    useInspection<NonNullable<ReturnType<typeof verifiedClocks>>>(project);
  const lots: [Lot, Lot] = [bid, peer];
  return (
    <>
      <div className={styles.line}>
        <button
          type="button"
          className={buttonClass}
          disabled={busy}
          onClick={() =>
            inspect(async () =>
              verifiedClocks(
                book,
                lots,
                (await Promise.all(
                  lots.map((l) => read<Timing>(project, l, "timing")),
                )) as [Timing, Timing],
              ),
            )
          }
        >
          {busy ? "正在核对…" : "核对两包时点"}
        </button>
        <button
          className={secondaryClass}
          type="button"
          disabled={busy}
          onClick={() => {
            if (nav.canLeave()) selectBid(peer.id);
          }}
        >
          转到标包 {peer.data.package_key}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {result && (
        <div role="status" className={styles.stack}>
          <div className={styles.columns}>
            {lots.map((lot, i) => (
              <div key={lot.id} className={styles.tile}>
                <span className={styles.hint}>
                  {i ? "对照包" : "当前包"} · {lot.data.package_key}
                </span>
                <strong>{beijing(result.clocks[i])}</strong>
                <span>{lot.data.title}</span>
              </div>
            ))}
          </div>
          <div className={styles.notice}>
            {result.difference === null
              ? "有标包状态或时点待核，不计算差额。"
              : result.difference === 0
                ? "两个标包同时截标。"
                : "标包 " +
                  lots[result.difference > 0 ? 0 : 1].data.package_key +
                  " 先截标，相差 " +
                  duration(result.difference)}
          </div>
          <p className={styles.hint}>
            核对时间 {beijing(new Date(result.asOf).toISOString())} ·
            北京时间，离开窗口或 30 秒后清空
          </p>
        </div>
      )}
    </>
  );
}
export function SignedItems({ book, bid, project }: Params) {
  const { result, busy, error, inspect } = useInspection<Handoff>(project);
  const last = book.receipts.at(-1);
  return (
    <>
      <h4>交付前，核对签发原文</h4>
      {!last ? (
        <p>尚无签发回执，请先完成签发。</p>
      ) : (
        <>
          <p className={styles.hint}>
            使用最近一张回执重新核对适用包、原文和证明。核对结果保留 30
            秒，离开窗口即清空。
          </p>
          <div>
            <button
              type="button"
              className={buttonClass}
              disabled={busy}
              onClick={() =>
                inspect(async () => {
                  const data = await read<Handoff>(
                    project,
                    bid,
                    "handoff&receipt_id=" + encodeURIComponent(last.id),
                  );
                  return isCurrent(book, bid, data) ? data : null;
                })
              }
            >
              {busy ? "正在读取…" : "核验回执并查看清单"}
            </button>
          </div>
          {error && <p role="alert">{error}</p>}
          {result && (
            <div className={styles.stack}>
              <p className={styles.notice} role="status">
                标包 {result.package_key} · {result.sections.length} 段承诺 ·{" "}
                {result.sections.reduce((n, s) => n + s.requirements.length, 0)}{" "}
                处验收引用
              </p>
              <div className={styles.hint}>
                签发于 {beijing(result.signed_at)}（北京时间） · 正文指纹{" "}
                {result.sha256.slice(0, 12)}…
              </div>
              {result.sections.map((s, i) => (
                <article className={styles.record} key={s.id}>
                  <strong>
                    {i + 1}. {s.heading}
                  </strong>
                  <p>{s.wording}</p>
                  {s.requirements.map((r) => (
                    <blockquote className={styles.quote} key={r.id}>
                      验收原句　{r.quote}
                    </blockquote>
                  ))}
                </article>
              ))}
              <p className={styles.hint}>
                此处仅供核读。请由交付负责人在交接页选择签发条目并确认接收。
              </p>
            </div>
          )}
        </>
      )}
    </>
  );
}
