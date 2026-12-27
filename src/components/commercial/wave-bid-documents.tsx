import { useRef, useState } from "react";
import { type Panel, type Position, Trail } from "./wave-bid";
import styles from "./wave-lab.module.css";
type RecordInfo = {
  sections: { id: string; heading: string }[];
  book_stamp: string;
  replies: { source: string; excerpt: string }[];
  questions: number;
  formats: string[];
};
type Bound = Panel & { data: RecordInfo };
type Matches = {
  matches: {
    label: string;
    status: string;
    in_reply: number;
    positions: Position[];
  }[];
};
type Diff = {
  count: number;
  items: {
    line: number;
    question: string;
    state: string;
    changes: { before: number[]; after: number[] }[] | null;
  }[];
};
type Seal = {
  filename: string;
  count: number;
  count_changed: boolean;
  placements: { page: number; number: number; issues: string[] }[];
};
type Archive = {
  archive: string;
  inventory: {
    name: string;
    sha256: string;
    bytes: number;
    pages: number | null;
  }[];
};

export function Documents({
  books,
  t,
  run,
  clear,
  readable,
}: Panel & { books: { id: string }[]; readable: boolean }) {
  const [id, select] = useState(books[0].id),
    [data, show] = useState<RecordInfo>();
  const [tool, open] = useState("compare");
  const call: Panel["run"] = (cmd, done) =>
    run({ ...cmd, bid_id: id, book_stamp: data?.book_stamp }, done);
  const common = { t, run: call, clear };
  return (
    <>
      <div className={styles.fields}>
        <label>
          {t("响应书", "Response")}
          <select
            value={id}
            onChange={(e) => {
              clear();
              select(e.target.value);
              show(undefined);
            }}
          >
            {books.map((b) => (
              <option key={b.id} value={b.id}>
                {b.id.slice(0, 12)}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="cu-button cu-button-secondary"
          onClick={() => {
            show(undefined);
            run<RecordInfo>({ action: "book", bid_id: id }, (out) => {
              show(out.result);
              open("compare");
            });
          }}
        >
          {t("读取响应书", "Load response")}
        </button>
      </div>
      {data && (
        <>
          <label>
            {t("文件复核", "Document review")}
            <select
              value={tool}
              onChange={(e) => {
                clear();
                open(e.target.value);
              }}
            >
              <option value="compare">
                {t("回传表格逐段比对", "Compare returned workbooks")} ·{" "}
                {data.questions}
              </option>
              <option value="reply">
                {t("答疑影响定位", "Trace amendments")} · {data.replies.length}
              </option>
              <option value="seals">{t("签章遮挡", "Seal placement")}</option>
              <option value="freeze">
                {t("承诺快照与重建", "Commitments and reconstruction")}
              </option>
            </select>
          </label>
          {tool === "compare" ? (
            <Excel {...common} />
          ) : tool === "reply" ? (
            readable && data.replies.length ? (
              <Impact {...common} data={data} />
            ) : (
              <p>
                {t(
                  "同一标包须同时具备完整原卷和已引用答疑。",
                  "Requires both a complete volume and cited replies in this lot.",
                )}
              </p>
            )
          ) : !data.formats.length ? (
            <p>
              {t(
                "需要有效、经独立复核的签发包。",
                "An active, independently reviewed package is required.",
              )}
            </p>
          ) : tool === "seals" ? (
            <Overlay {...common} data={data} />
          ) : data.formats.length === 3 ? (
            <Freeze {...common} data={data} />
          ) : (
            <p>{t("重建需要完整三卷。", "All three volumes are required.")}</p>
          )}
        </>
      )}
    </>
  );
}

function Impact({ data, t, clear, run }: Bound) {
  const [result, show] = useState<Matches>();
  return (
    <form
      className={styles.stack}
      onChange={() => {
        clear();
        show(undefined);
      }}
      onSubmit={(e) => {
        e.preventDefault();
        const fields = new FormData(e.currentTarget);
        show(undefined);
        run<Matches>(
          {
            action: "reply",
            source: fields.get("source"),
            targets: String(fields.get("targets"))
              .trim()
              .split(/[\s,，]+/u),
          },
          (res) => show(res.result),
        );
      }}
    >
      <label>
        {t("已引用答疑", "Cited reply")}
        <select name="source">
          {data.replies.map((r) => (
            <option value={r.source} key={r.source}>
              {r.excerpt}
            </option>
          ))}
        </select>
      </label>
      <label>
        {t(
          "报价行或技术条款编号，以逗号分隔",
          "Quote or clause IDs, separated by commas",
        )}
        <input name="targets" required placeholder="Q-11, TECH-3" />
      </label>
      <div>
        <button type="submit" className="cu-button">
          {t("定位原页", "Locate source pages")}
        </button>
      </div>
      {result?.matches.map((r) => (
        <div className={styles.item} key={r.label}>
          <strong>
            {r.label} ·{" "}
            {r.status === "candidate"
              ? t("唯一候选", "Single candidate")
              : t("需人工定位", "Manual review")}
          </strong>
          <small>
            {t("答疑命中", "Reply hits")} {r.in_reply} ·{" "}
            {t("原卷行数", "Source rows")} {r.positions.length}
          </small>
          {r.positions.length > 0 && <Trail points={r.positions} t={t} />}
        </div>
      ))}
    </form>
  );
}

function read(file: FormDataEntryValue | null) {
  return new Promise<string>((ok, fail) => {
    if (
      !(file instanceof File) ||
      !file.size ||
      file.size > 1000000 ||
      !file.name.toLowerCase().endsWith(".xlsx")
    )
      return fail();
    const reader = new FileReader();
    reader.onload = () => ok(String(reader.result).split(",")[1]);
    reader.onabort = reader.onerror = () => fail();
    reader.readAsDataURL(file);
  });
}
function Excel({ t, run, clear }: Panel) {
  const [report, show] = useState<Diff>();
  const [failed, warn] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const sequence = useRef(0);
  const state: Record<string, string> = {
    blank: t("两版均空", "Both blank"),
    cleared: t("已清空", "Cleared"),
    changed: t("内容变化", "Changed"),
    added: t("补答", "Added"),
  };
  return (
    <form
      ref={form}
      className={styles.stack}
      onChange={() => {
        sequence.current++;
        clear();
        show(undefined);
        warn(false);
      }}
      onSubmit={async (e) => {
        e.preventDefault();
        const fields = new FormData(e.currentTarget);
        const version = ++sequence.current;
        clear();
        show(undefined);
        warn(false);
        try {
          const [before, after] = await Promise.all([
            read(fields.get("before")),
            read(fields.get("after")),
          ]);
          if (form.current && sequence.current === version)
            run<Diff>({ action: "compare", sheets: { before, after } }, (res) =>
              show(res.result),
            );
        } catch {
          if (form.current && sequence.current === version) warn(true);
        }
      }}
    >
      <small>
        {t(
          "选择当前问答模板的两个版本，每份不超过 1 MB。仅返回段落位置，不导入答案。",
          "Choose two copies of the current template, each up to 1 MB. Only paragraph positions are returned. No answers are imported.",
        )}
      </small>
      <div className={styles.fields}>
        <label>
          {t("已审版", "Reviewed copy")}
          <input type="file" accept=".xlsx" required name="before" />
        </label>
        <label>
          {t("复传版", "Returned copy")}
          <input type="file" accept=".xlsx" required name="after" />
        </label>
      </div>
      <div>
        <button type="submit" className="cu-button">
          {t("比对段落", "Compare paragraphs")}
        </button>
      </div>
      {failed && (
        <p role="alert">
          {t("请检查文件类型和大小。", "Check the file type and size.")}
        </p>
      )}
      {report && (
        <div className={styles.card}>
          <strong role="status">
            {t("变动或空白", "Changed or blank")} · {report.items.length}/
            {report.count}
          </strong>
          {report.items.map((item) => (
            <div key={item.question} className={styles.item}>
              {item.line} · {state[item.state]} · {item.question}
              {item.changes ? (
                item.changes.map((c, i) => (
                  <small key={i}>
                    {t("起始段 / 段数", "First paragraph / count")} ·{" "}
                    {c.before.join(" / ")} → {c.after.join(" / ")}
                  </small>
                ))
              ) : (
                <small>
                  {t("超长，请人工核对", "Long answer, review manually")}
                </small>
              )}
            </div>
          ))}
        </div>
      )}
    </form>
  );
}

function box(text: string) {
  const parts = text.trim().split(/[\s,，]+/u);
  if (parts.length !== 4 || parts.some((v) => !/^\d+(\.\d+)?$/.test(v)))
    throw new Error();
  const [left, top, right, bottom] = parts.map((v) => Number(v) / 100);
  if (right > 1 || bottom > 1 || left >= right || top >= bottom)
    throw new Error();
  return { left, top, right, bottom };
}
function Overlay({ data, t, clear, run }: Bound) {
  const [number, count] = useState(1);
  const [report, show] = useState<Seal>();
  const [failed, warn] = useState(false);
  const reset = () => {
    clear();
    warn(false);
    show(undefined);
  };
  const names: Record<string, string> = {
    bid_summary: t("商务卷", "Commercial"),
    bid_sources: t("证明卷", "Evidence"),
    bid_technical: t("技术卷", "Technical"),
  };
  const issues: Record<string, string> = {
    missing_page: t("缺页", "Page missing"),
    rotated_page: t("核对旋转", "Check rotation"),
    outside_zone: t("超出签章区", "Outside zone"),
    obscured_content: t("遮挡正文", "Overlaps content"),
    seal_collision: t("印章重叠", "Overlapping seals"),
    content_map_missing: t("未标注保护区", "Content not mapped"),
  };
  return (
    <form
      className={styles.stack}
      onChange={reset}
      onSubmit={(e) => {
        e.preventDefault();
        reset();
        const fields = new FormData(e.currentTarget);
        try {
          const seals = Array.from({ length: number }, (_, i) => {
            const text = (name: string) => String(fields.get(name + i)).trim();
            return {
              page: Number(text("page")),
              allowed: box(text("allowed")),
              proposed: box(text("proposed")),
              protected: text("protected")
                ? text("protected").split(/[;；]/u).map(box)
                : [],
            };
          });
          run<Seal>(
            {
              action: "seals",
              layout: { document: fields.get("document"), seals },
            },
            (out) => show(out.result),
          );
        } catch {
          warn(true);
        }
      }}
    >
      <label>
        {t("文件", "Document")}
        <select name="document">
          {data.formats.map((k) => (
            <option value={k} key={k}>
              {names[k]}
            </option>
          ))}
        </select>
      </label>
      <small>
        {t(
          "从 PDF 左上角起，按左、上、右、下填写百分比坐标。仅检查人工标注区，不鉴定印章。",
          "Enter percentages from the top left in left, top, right, bottom order. Only marked areas are checked. Seals are not authenticated.",
        )}
      </small>
      {Array.from({ length: number }, (_, i) => (
        <div key={i} className={styles.fields}>
          <label>
            {t("页码", "Page")}
            <input
              name={"page" + i}
              required
              type="number"
              min={1}
              max={3000}
            />
          </label>
          <label>
            {t("签章区", "Allowed zone")}
            <input name={"allowed" + i} required placeholder="10, 20, 40, 60" />
          </label>
          <label>
            {t("拟盖章区", "Proposed mark")}
            <input
              name={"proposed" + i}
              required
              placeholder="15, 25, 35, 45"
            />
          </label>
          <label>
            {t("正文区，分号分隔", "Content zones, separate with ;")}
            <input name={"protected" + i} placeholder="20, 30, 60, 75" />
          </label>
        </div>
      ))}
      <div className={styles.actions}>
        <button
          type="button"
          className="cu-button cu-button-secondary"
          disabled={number >= 100}
          onClick={() => {
            reset();
            count(number + 1);
          }}
        >
          {t("增加位置", "Add mark")}
        </button>
        {number > 1 && (
          <button
            type="button"
            className="cu-button cu-button-secondary"
            onClick={() => {
              reset();
              count(number - 1);
            }}
          >
            {t("移除末项", "Remove last")}
          </button>
        )}
        <button className="cu-button" type="submit">
          {t("检查遮挡", "Check overlap")}
        </button>
      </div>
      {failed && (
        <p role="alert">
          {t(
            "每个区域需要四个 0 至 100 的有效坐标。",
            "Each area needs four valid coordinates from 0 to 100.",
          )}
        </p>
      )}
      {report && (
        <div className={styles.card}>
          <strong role="status">
            {report.filename} · {report.count} {t("页", "pages")}{" "}
            {report.count_changed && t("清单页数不符", "Page count mismatch")}
          </strong>
          {report.placements.map((p) => (
            <p key={p.number}>
              #{p.number} · {t("页", "p.")} {p.page} ·{" "}
              {p.issues.map((k) => issues[k]).join(" / ") ||
                t(
                  "未发现标注区冲突，仍需目检",
                  "No marked overlap, inspect visually",
                )}
            </p>
          ))}
        </div>
      )}
    </form>
  );
}

function Freeze({ data, t, clear, run }: Bound) {
  const [snapshot, show] = useState<string>();
  const [archive, report] = useState<Archive>();
  const [invalid, warn] = useState(false);
  const reset = () => {
    clear();
    show(undefined);
    report(undefined);
    warn(false);
  };
  return (
    <form
      className={styles.stack}
      onChange={reset}
      onSubmit={(e) => {
        e.preventDefault();
        clear();
        warn(false);
        report(undefined);
        const fields = new FormData(e.currentTarget);
        const keys = (key: string) =>
          data.sections
            .filter((s) => fields.get(s.id) === key)
            .map((s) => s.id);
        const terms = {
          scope: keys("scope"),
          acceptance: keys("acceptance"),
          exclusions: keys("exclusions"),
        };
        if (!terms.scope.length || !terms.acceptance.length) {
          warn(true);
          return;
        }
        if (snapshot)
          run<Archive>({ action: "restore", terms, snapshot }, (out) =>
            report(out.result),
          );
        else
          run<{ snapshot: string }>({ action: "freeze", terms }, (out) =>
            show(out.result.snapshot),
          );
      }}
    >
      <small>
        {t(
          "将签发章节逐项归类。范围和验收条件均必填。快照仅在此次核对中使用。",
          "Classify each released section. Include both scope and acceptance. This snapshot is temporary.",
        )}
      </small>
      <div className={styles.fields}>
        {data.sections.map((s) => (
          <label key={s.id}>
            {s.heading}
            <select required name={s.id} defaultValue="">
              <option value="">{t("待归类", "Select")}</option>
              <option value="scope">{t("交付范围", "Scope")}</option>
              <option value="exclusions">{t("排除项", "Exclusions")}</option>
              <option value="acceptance">{t("验收条件", "Acceptance")}</option>
            </select>
          </label>
        ))}
      </div>
      {invalid && (
        <p role="alert">
          {t(
            "请分别选出范围和验收章节。",
            "Choose scope and acceptance sections.",
          )}
        </p>
      )}
      {snapshot && (
        <small>
          {t("承诺快照", "Snapshot")} · {snapshot}
        </small>
      )}
      <div>
        <button className="cu-button" type="submit">
          {snapshot
            ? t("重建三卷并比对", "Rebuild and compare")
            : t("核对承诺快照", "Check snapshot")}
        </button>
      </div>
      {archive && (
        <div className={styles.card}>
          <strong role="status">
            {t("重建字节一致", "Byte-for-byte match")} ·{" "}
            {archive.inventory.length}
          </strong>
          <small>ZIP · {archive.archive}</small>
          {archive.inventory.map((f) => (
            <details key={f.name}>
              <summary>
                {f.name} · {f.bytes} B
              </summary>
              <small>SHA-256 · {f.sha256}</small>
            </details>
          ))}
        </div>
      )}
    </form>
  );
}
