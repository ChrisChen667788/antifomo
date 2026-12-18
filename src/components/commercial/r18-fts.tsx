"use client";
import { useEffect, useRef, useState } from "react";
import { bins, compare, fieldTime, parseFile } from "./r18-fts-data";
import { secondaryClass, fieldClass } from "./ui";
import styles from "./r17-screening.module.css";

type Batch = ReturnType<typeof parseFile>;

export function PublicNoticePreview({ close }: { close: () => void }) {
  const [files, setFiles] = useState<Batch[]>([]);
  const [error, setError] = useState("");
  const [show, setShow] = useState("");
  const [changes, setChanges] = useState(false);
  const [detail, setDetail] = useState("");
  const [clock, tick] = useState(() => Date.now());
  const generation = useRef(0);
  useEffect(() => {
    const invalidate = () => { generation.current++; };
    const reset = () => {
      invalidate();
      setFiles([]);
      setDetail("");
    };
    const hidden = () => {
      if (document.hidden) reset();
    };
    const timer = window.setInterval(() => tick(Date.now()), 30000);
    document.addEventListener("visibilitychange", hidden);
    window.addEventListener("pagehide", reset);
    return () => {
      invalidate();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", hidden);
      window.removeEventListener("pagehide", reset);
    };
  }, []);
  async function choose(list: File[]) {
    const epoch = ++generation.current;
    setFiles([]);
    setError("");
    setShow("");
    setChanges(false);
    setDetail("");
    if (!list.length) return;
    if (
      list.length > 2 ||
      list.some(
        (f) => f.size > 524288 || !f.name.toLowerCase().endsWith(".json"),
      )
    ) {
      setError("请选择一至两份预检文件，每份不超过 512 KB。");
      return;
    }
    try {
      const batches = await Promise.all(
        list.map(async (file) => parseFile(await file.text())),
      );
      const now = Date.now();
      compare(
        batches.flatMap((b) => b.rows),
        now,
      );
      if (generation.current === epoch && !document.hidden) {
        tick(now);
        setFiles(batches);
      }
    } catch {
      if (generation.current === epoch)
        setError(
          "文件格式不符或同一公告的内容冲突。请使用官方采集命令重新生成。",
        );
    }
  }
  const all = compare(
    files.flatMap((f) => f.rows),
    clock,
  );
  const visible = all.filter(
    (r) =>
      (!show || r.bin === show) &&
      (!changes ||
        r.changed ||
        r.stale ||
        r.row.stage === "update" ||
        r.history.length > 1),
  );
  return (
    <section className={styles.screen} aria-label="英国公开采购预检">
      <header className="af-monitor-header">
        <h2>英国公开采购预检</h2>
        <button className={secondaryClass} onClick={close}>
          返回订阅
        </button>
      </header>
      <p>
        核对 Find a Tender
        文件中的标包和变更。仅在此页读取，切到后台即清空。来源未核验，不写入团队库。
      </p>
      <details className={styles.scope}>
        <summary>如何获取公开公告文件</summary>
        <p>
          在 backend 目录使用项目 Python 环境运行下列命令，读取一批英国官方 OCDS
          公开公告。换用另一文件名保留上批。
        </p>
        <code>
          python -m app.services.commercial_track_fts --limit 100 --output
          notices.json
        </code>
        <p>
          支持该命令产生的精简 JSON，最多两份，每份不超过 512
          KB。摘要只能识别批次，不能验证来源。CPV 48 和 72 开头分别指软件包与 IT
          服务大类，项目级分类可能与本包无关。
        </p>
      </details>
      <div className="af-monitor-header">
        <label>
          选择一至两批文件　
          <input
            type="file"
            accept=".json"
            multiple
            className={fieldClass}
            onChange={(e) => {
              const list = Array.from(e.target.files ?? []);
              e.target.value = "";
              void choose(list);
            }}
          />
        </label>
        {files.length > 0 && (
          <button className={secondaryClass} onClick={() => void choose([])}>
            清空文件
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className={styles.warning}>
          {error}
        </p>
      )}
      {files.length > 0 && (
        <>
          <small>
            {files
              .map(
                (f) =>
                  fieldTime(f.collected) + " · " + f.fingerprint.slice(0, 10),
              )
              .join(" / ")}
            　北京时间
          </small>
          <div
            className={styles.groups}
            role="group"
            aria-label="按交付范围筛选"
          >
            {[["", "全部"], ...Object.entries(bins)].map(([id, title]) => (
              <button
                key={id}
                aria-pressed={id === show}
                onClick={() => setShow(id)}
              >
                {title} {all.filter((r) => !id || r.bin === id).length}
              </button>
            ))}
            <label className="af-monitor-check">
              <input
                type="checkbox"
                checked={changes}
                onChange={(e) => setChanges(e.target.checked)}
              />
              仅看变更与多版本
            </label>
          </div>
          {!visible.length ? (
            <p>当前筛选没有符合的标包。</p>
          ) : (
            <div className={styles.grid} aria-label="公开标包清单">
              <div className={styles.heading}>
                <span>项目与采购分类</span>
                <span>下一步</span>
                <span>响应截止 · 北京</span>
              </div>
              {visible.map(
                ({ row, history, status, changed, bin, enquiryPassed }) => {
                  const id = row.process + "/" + row.lot;
                  return (
                    <article key={id} className={styles.record}>
                      <button
                        className={styles.line}
                        aria-expanded={detail === id}
                        onClick={() => setDetail(detail === id ? "" : id)}
                      >
                        <span className={styles.project}>
                          <span>
                            <strong>
                              {row.subject || row.title || row.notice}
                            </strong>
                            <small>
                              {row.lot ? "包 " + row.lot : "未分包"} ·{" "}
                              {bins[bin]} · {history.length} 版
                            </small>
                          </span>
                        </span>
                        <span>
                          <b
                            data-q={status === "查原公告" ? "ready" : "verify"}
                          >
                            {status}
                          </b>
                          {changed && <small>响应时间有变化</small>}
                        </span>
                        <span>
                          <strong>{fieldTime(row.deadline)}</strong>
                          {enquiryPassed && <small>提问已截止</small>}
                        </span>
                      </button>
                      {detail === id && (
                        <div className={styles.detail}>
                          <h4>{row.title || row.process}</h4>
                          <p>
                            本包 CPV　{row.own.join("、") || "未列明"}
                            <br />
                            项目 CPV　{row.shared.join("、") || "未列明"}
                          </p>
                          {!!row.unmapped && (
                            <p>
                              另有 {row.unmapped}{" "}
                              条采购明细未能对应标包，未用于本包归类。
                            </p>
                          )}
                          {history.map((item) => (
                            <div key={item.notice}>
                              <a
                                className="underline"
                                rel="noreferrer noopener"
                                target="_blank"
                                href={
                                  "https://www.find-tender.service.gov.uk/Notice/" +
                                  item.notice
                                }
                              >
                                查看官方公告 {item.notice}
                              </a>
                              <p>
                                发布 {fieldTime(item.published)}　提问截止{" "}
                                {fieldTime(item.enquiry)}　响应截止{" "}
                                {fieldTime(item.deadline)}
                              </p>
                            </div>
                          ))}
                          <small>
                            {row.process} ·
                            仅比较所选文件。核实最新公告和准入后再决定是否跟进。
                          </small>
                        </div>
                      )}
                    </article>
                  );
                },
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
