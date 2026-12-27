"use client";
import { useRef, useState } from "react";
import {
  usePreview,
  type Props,
  type Copy,
  type Response,
  type Request,
} from "./wave-bid-net";
import { ScanResults, type Report } from "./wave-scan-results";
import styles from "./wave-lab.module.css";

type Volume = { id: string; lot: string; pages: number };
type View = { volumes: Volume[] };
function read(file: File, mode: "data" | "text" | "bytes") {
  return new Promise<string | ArrayBuffer>((resolve, reject) => {
    const reader = new FileReader();
    reader.onabort = reader.onerror = () => reject();
    reader.onload = () => (reader.result ? resolve(reader.result) : reject());
    if (mode === "text") reader.readAsText(file, "utf-8");
    else if (mode === "bytes") reader.readAsArrayBuffer(file);
    else reader.readAsDataURL(file);
  });
}
function rect(text: string) {
  const coords = text.split(/[,，\s]+/u);
  if (coords.length !== 4 || coords.some((v) => !/^\d{1,5}$/.test(v)))
    throw new Error();
  return coords.map(Number);
}
function lines(text: string) {
  return text
    .split(/\r?\n/)
    .map((row) => row.trim())
    .filter(Boolean);
}
async function simple(file: File, form: FormData) {
  const hash = await crypto.subtle.digest(
    "SHA-256",
    (await read(file, "bytes")) as ArrayBuffer,
  );
  const sha256 = Array.from(new Uint8Array(hash), (n) =>
    n.toString(16).padStart(2, "0"),
  ).join("");
  const get = (name: string) => String(form.get(name) ?? "").trim();
  const table = lines(get("rows")).map((row) => ({
    cells: row.split(/[|｜]/u).map((cell) => cell.trim()),
  }));
  const blocks = lines(get("blocks")).map((row) => {
    const [kind, box, raw, truth, ...extra] = row
      .split(/[|｜]/u)
      .map((value) => value.trim());
    if (extra.length || !kind || !box || !raw) throw new Error();
    return { kind, rect: rect(box), raw, truth: truth || undefined };
  });
  return JSON.stringify({
    schema_version: "scan/1",
    declared_total: get("total") || undefined,
    pages: [
      {
        file: file.name,
        order: 1,
        sha256,
        clockwise: Number(get("clockwise")),
        rows: table,
        seals: lines(get("seals")).map((box) => ({ rect: rect(box) })),
        blocks,
        dpi: get("dpi") ? Number(get("dpi")) : undefined,
        gutter: get("gutter") ? Number(get("gutter")) : undefined,
        background: get("background")
          ? { rect: rect(get("background")) }
          : undefined,
      },
    ],
  });
}
function QuickFields({ t }: { t: Copy }) {
  return (
    <>
      <div className={styles.fields}>
        <label>
          {t("顺时针旋转", "Rotate clockwise")}
          <select name="clockwise">
            {[0, 90, 180, 270].map((n) => (
              <option key={n} value={n}>
                {n}°
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("申报合计（元）", "Declared total (CNY)")}
          <input name="total" inputMode="decimal" placeholder="128.00" />
        </label>
      </div>
      <label>
        {t(
          "明细，每行依次填事项、金额、大写、起止日",
          "Rows with item, amount, Chinese amount, start and end date",
        )}
        <textarea
          rows={3}
          name="rows"
          placeholder="运维 | 128.00 | 壹佰贰拾捌元整 | 2027-05-01 | 2027-10-31"
        />
      </label>
      <details>
        <summary>
          {t(
            "分栏、印章和转录（选填）",
            "Columns, seals and transcript (optional)",
          )}
        </summary>
        <div className={styles.stack}>
          <small>
            {t(
              "矩形从旋转后左上角起，以像素填写左、上、右、下。每行一个区域。",
              "Use pixel coordinates after rotation, from the upper left. Enter left, top, right, bottom. One region per line.",
            )}
          </small>
          <div className={styles.fields}>
            <label>
              {t("分栏线 X", "Column split X")}
              <input type="number" name="gutter" min="1" />
            </label>
            <label>
              {t("分辨率 DPI", "Resolution DPI")}
              <input type="number" name="dpi" min="1" max="9600" />
            </label>
            <label>
              {t("空白底色采样框", "Background sample")}
              <input name="background" placeholder="40,60,90,120" />
            </label>
          </div>
          <label>
            {t("印章矩形", "Seal rectangles")}
            <textarea name="seals" placeholder="30,80,130,180" />
          </label>
          <label>
            {t(
              "正文 body、编号 code 或手写 note | 矩形 | 转录 | 参考原文（可空）",
              "body, code or note | rectangle | transcript | reference (optional)",
            )}
            <textarea
              name="blocks"
              rows={3}
              placeholder="code | 15,65,80,90 | Q-O1 | Q-01"
            />
          </label>
        </div>
      </details>
    </>
  );
}
function Upload({
  source,
  t,
  run,
  clear,
}: {
  source: Volume;
  t: Copy;
  run: Request;
  clear: () => void;
}) {
  const [advanced, toggle] = useState(false);
  const [report, show] = useState<Report>();
  const [failed, warn] = useState(false);
  const [reading, readBusy] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const seq = useRef(0);
  const reset = () => {
    seq.current++;
    clear();
    show(undefined);
    warn(false);
    readBusy(false);
  };
  return (
    <form
      ref={form}
      className={styles.stack}
      onChange={reset}
      onSubmit={async (e) => {
        e.preventDefault();
        const body = new FormData(e.currentTarget);
        reset();
        readBusy(true);
        const version = seq.current;
        try {
          const pics = body.getAll("images") as File[];
          const sourceFile = body.get("manifest") as File | null;
          if (
            (advanced && (!sourceFile || sourceFile.size > 512000)) ||
            pics.length > 32 ||
            new Set(pics.map((f) => f.name)).size !== pics.length ||
            pics.reduce((sum, f) => sum + f.size, 0) > 4500000 ||
            pics.some((f) => !f.size || !/\.(png|jpe?g)$/i.test(f.name))
          )
            throw new Error();
          const manifest = sourceFile
            ? await read(sourceFile, "text")
            : await simple(pics[0], body);
          const files = Object.fromEntries(
            await Promise.all(
              pics.map(async (f) => [
                f.name,
                String(await read(f, "data")).split(",")[1],
              ]),
            ),
          );
          if (form.current && seq.current === version)
            run<Report>(
              {
                action: "inspect",
                start: Number(body.get("start")),
                lot: source.lot,
                files,
                manifest,
              },
              (out) => show(out.result),
            );
        } catch {
          if (form.current && seq.current === version) warn(true);
        } finally {
          if (form.current && seq.current === version) readBusy(false);
        }
      }}
    >
      <div className={styles.fields}>
        <label>
          {t("原卷起始页", "First source page")}
          <input
            type="number"
            name="start"
            defaultValue={1}
            required
            min={1}
            max={source.pages}
          />
        </label>
        <label>
          {t("录入方式", "Input mode")}
          <select
            value={advanced ? "manifest" : "simple"}
            onChange={(e) => toggle(e.target.value === "manifest")}
          >
            <option value="simple">{t("单页快速核对", "Single page")}</option>
            <option value="manifest">
              {t("多页与局部补扫", "Batch or local rescan")}
            </option>
          </select>
        </label>
      </div>
      <small>
        {t(
          "仅提交获授权的 PNG / JPEG，图片合计最多 4.5 MB。由你确认同原卷页码的对应关系。",
          "Submit authorised PNG / JPEG files only, up to 4.5 MB combined. Confirm the mapping to original pages.",
        )}
      </small>
      <label>
        {advanced
          ? t("页图与补扫图", "Pages and rescan images")
          : t("页图", "Page image")}
        <input
          key={String(advanced)}
          type="file"
          accept=".png,.jpg,.jpeg"
          required
          name="images"
          multiple={advanced}
        />
      </label>
      {advanced ? (
        <>
          <label>
            {t("scan/1 清单（最多 12 页）", "scan/1 manifest (up to 12 pages)")}
            <input required name="manifest" type="file" accept=".json" />
          </label>
          <small>
            {t(
              "沿用离线工具清单。补扫需携带原件、同一标注框摘要和等尺寸替换图。",
              "Use the offline manifest. Rescans require the original file, bound rectangle hash and an equal-size replacement.",
            )}
          </small>
        </>
      ) : (
        <QuickFields t={t} />
      )}
      <div>
        <button type="submit" disabled={reading} className="cu-button">
          {reading
            ? t("读取中…", "Reading…")
            : t("预览校正与差异", "Review pages and differences")}
        </button>
      </div>
      {failed && (
        <p role="alert">
          {t(
            "请检查图片大小、矩形坐标、分隔符与安全浏览环境。",
            "Check file sizes, rectangle coordinates, separators and secure browser context.",
          )}
        </p>
      )}
      {report && <ScanResults data={report} t={t} />}
    </form>
  );
}
export function WaveScan(props: Props) {
  return (
    <Scanner
      key={JSON.stringify([
        props.opportunity.id,
        props.opportunity.revision,
        props.space.space_id,
        props.space.role,
        props.userId,
        props.token,
      ])}
      {...props}
    />
  );
}
function Scanner(props: Props) {
  const [scan, setScan] = useState<Response<View>>();
  const [id, setId] = useState("");
  const { t, busy, message, clear, request } = usePreview(props, "scan", () =>
    setScan(undefined),
  );
  const source = scan?.result.volumes.find((v) => v.id === id);
  const run: Request = (body, ok) =>
    request({ ...body, stamp: scan?.stamp }, ok);
  return (
    <section className={styles.panel} aria-busy={busy}>
      <div className={styles.line}>
        <h2>{t("扫描件校读", "Scan review")}</h2>
        <button
          type="button"
          className="cu-button cu-button-secondary"
          disabled={busy}
          onClick={() => {
            setScan(undefined);
            request<View>({}, (res) => {
              setScan(res);
              setId(res.result.volumes[0]?.id ?? "");
            });
          }}
        >
          {scan
            ? t("重读原卷", "Refresh volumes")
            : t("选择原卷", "Find source volumes")}
        </button>
      </div>
      <small>
        {t(
          "从可读原卷开始。使用人工转录核对，结果仅供复核，离开后清空。",
          "Start with a readable source. This checks supplied transcripts. Results are temporary and for review only.",
        )}
      </small>
      {scan &&
        (!source ? (
          <p role="status">
            {t(
              "请先导入完整标书，并核实可见标包。",
              "Import a complete bid and confirm lot access first.",
            )}
          </p>
        ) : (
          <fieldset
            disabled={busy}
            className={styles.stack}
            style={{ margin: 0, padding: 0, border: 0 }}
          >
            <label>
              {t("标包与页数", "Lot and page count")}
              <select
                value={id}
                onChange={(e) => {
                  clear();
                  setId(e.target.value);
                }}
              >
                {scan.result.volumes.map((v) => (
                  <option value={v.id} key={v.id}>
                    {v.lot} · {v.pages} {t("页", "pages")}
                  </option>
                ))}
              </select>
            </label>
            <Upload
              t={t}
              run={run}
              clear={clear}
              source={source}
              key={source.id}
            />
          </fieldset>
        ))}
      {busy && <p role="status">{t("正在核验原件…", "Checking sources…")}</p>}
      {message && (
        <p role="alert" className={styles.warn}>
          {message}
        </p>
      )}
    </section>
  );
}
