"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import type {
  SlideDeck,
  SlideBrand,
  SlideMetrics,
  RenderReview,
  SlideLayout,
} from "./slides-types";
import {
  audiences,
  audienceOptions,
  rankRendered,
  applyReflow,
  proofInput,
  type Audience,
} from "./slides-audience";
import { directionLabels } from "./slides-design";
import { SlidePreview } from "./slides-editor";
import { fileBytes } from "./slides-workflow";
import css from "./slides-inspection.module.css";

type Label = (zh: string, en: string) => string;
type Plan = ReturnType<typeof audienceOptions>;
type BrandResult = { brand: SlideBrand; warnings: string[] };
type Modal =
  | { type: "brand"; result: BrandResult }
  | { type: "proof"; report: RenderReview; options?: Plan; audience: Audience };
type Props = {
  deck: SlideDeck;
  index: number;
  lang: "zh" | "en";
  goal?: string;
  run: (
    label: string,
    work: (signal: AbortSignal) => Promise<void>,
    failure: string,
  ) => void;
  send: <T>(
    route: "brand" | "proof",
    body: object,
    signal: AbortSignal,
  ) => Promise<T>;
  validate: () => boolean;
  commit: (deck: SlideDeck, index?: number) => void;
  selectSlide: (i: number) => void;
  alert: (message: string) => void;
};

function Sheet({
  label,
  dismiss,
  t,
  children,
}: {
  label: string;
  dismiss: () => void;
  t: Label;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = dialog.current!,
      last = document.activeElement;
    if (el.showModal) el.showModal();
    else el.setAttribute("open", "");
    return () => {
      el.close?.();
      if (last instanceof HTMLElement && last.isConnected)
        last.focus({ preventScroll: true });
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      className={css.sheet}
      aria-label={label}
      onCancel={(e) => {
        e.preventDefault();
        dismiss();
      }}
    >
      <header>
        <h3>{label}</h3>
        <button type="button" onClick={dismiss}>
          {t("关闭", "Close")}
        </button>
      </header>
      {children}
    </dialog>
  );
}
function Picture({ src, alt }: { src: string; alt: string }) {
  if (!/^data:image\/(jpeg|png);base64,/.test(src)) return null;
  // eslint-disable-next-line @next/next/no-img-element
  return <img className={css.photo} alt={alt} src={src} />;
}
function Measures({ t, info }: { t: Label; info: SlideMetrics }) {
  return (
    <div className={css.findings}>
      <dl>
        {[
          [t("文字密度", "Text density"), info.density + "%"],
          [t("较重半区", "Heavier half"), info.balance + "%"],
          [
            t("标题与正文", "Type ratio"),
            info.hierarchy ? info.hierarchy + "×" : "—",
          ],
          [t("疑似重叠", "Overlaps"), info.collisions],
        ].map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {info.issues.length ? (
        <ul>
          {info.issues.map((issue) => (
            <li key={issue}>{issue}</li>
          ))}
        </ul>
      ) : (
        <p>
          {t(
            "未检出排版异常，仍需核对文字与业务事实。",
            "No layout flags. Check wording and evidence.",
          )}
        </p>
      )}
    </div>
  );
}

export function SlidesInspection({
  deck,
  index,
  lang,
  run,
  send,
  validate,
  commit,
  selectSlide,
  alert,
  goal,
}: Props) {
  const t: Label = (z, e) => (lang === "zh" ? z : e);
  const [audience, choose] = useState<Audience>("auto");
  const [view, open] = useState<{
    data: Modal;
    deck: SlideDeck;
    index: number;
  }>();
  const [at, select] = useState(0),
    [revised, toggle] = useState(false),
    [logo, include] = useState(true);
  const picker = useRef<HTMLInputElement>(null);
  const current = deck.slides[index],
    locked = deck.slides.some((s) => s.locked);
  const options = audienceOptions(current, lang, audience, goal);
  const item =
    view?.deck === deck && view.index === index ? view.data : undefined;
  const dismiss = () => open(undefined);
  function apply(next: SlideDeck, i = index) {
    dismiss();
    commit(next, i);
  }
  function changeBrand(brand?: SlideBrand) {
    if (locked) return;
    const updated = { ...deck };
    if (brand) updated.brand = brand;
    else delete updated.brand;
    apply(updated);
  }
  function template(file?: File) {
    if (!file || locked || !validate()) return;
    if (!/\.pptx$/i.test(file.name) || !file.size || file.size > 10485760) {
      alert(
        t(
          "请选择不超过 10 MiB 的 PPTX 模板副本。",
          "Choose a PPTX template up to 10 MiB.",
        ),
      );
      return;
    }
    run(
      t("正在从母版提取品牌样式…", "Reading the master…"),
      async (signal) => {
        const content = await fileBytes(file);
        if (signal.aborted) return;
        const result = await send<BrandResult>(
          "brand",
          { lang, content },
          signal,
        );
        if (signal.aborted) return;
        include(true);
        open({ deck, index, data: { type: "brand", result } });
      },
      t(
        "无法读取主题。请检查母版、文字对比度及外链，原稿未改动。",
        "Check the master, contrast and links. The draft is unchanged.",
      ),
    );
  }
  function inspect(plan?: Plan) {
    if (!validate() || (plan && plan.length < 2)) return;
    run(
      plan
        ? t("正在渲染候选版式…", "Rendering candidates…")
        : t(
            "正在逐页渲染，复测可改善的页面…",
            "Rendering and checking possible fixes…",
          ),
      async (signal) => {
        const report = await send<RenderReview>(
          "proof",
          { lang, deck: proofInput(deck, index, plan) },
          signal,
        );
        if (signal.aborted) return;
        if (!report.available) {
          alert(report.message);
          return;
        }
        if (
          !report.pages.length ||
          report.pages.length !== (plan?.length ?? deck.slides.length) ||
          report.pages.some(
            (p, i) =>
              p.index !== i ||
              p.layout !== (plan?.[i].id ?? deck.slides[i].layout),
          )
        )
          throw Error("proof scope");
        select(
          plan
            ? 0
            : (report.changed[0] ??
                report.pages.find((p) => p.before.issues.length)?.index ??
                index),
        );
        toggle(false);
        open({
          deck,
          index,
          data: { type: "proof", report, options: plan, audience },
        });
      },
      t(
        "渲染未完成。请检查内容密度及服务端渲染组件，原稿未改动。",
        "Rendering incomplete. Check copy length and server tools.",
      ),
    );
  }
  const theme = item?.type === "brand" ? item.result : undefined;
  const brand = theme
    ? { ...theme.brand, logo: logo ? theme.brand.logo : null }
    : undefined;
  const report = item?.type === "proof" ? item.report : undefined;
  const ranked =
    item?.type === "proof" && item.options
      ? rankRendered(item.options, item.report)
      : [];
  const winner = ranked[at];
  const page = winner?.page ?? report?.pages[at];
  const display = !!(!winner && revised && page?.revised);
  const language = lang === "zh" ? 0 : 1;
  const rail = useRef<HTMLElement>(null);
  useEffect(() => {
    const strip = rail.current;
    const selected = strip?.querySelector<HTMLButtonElement>(
      "button[aria-pressed=true]",
    );
    if (strip && selected) {
      const rect = strip.getBoundingClientRect(),
        chosen = selected.getBoundingClientRect();
      if (chosen.left < rect.left || chosen.right > rect.right)
        strip.scrollLeft += chosen.left - rect.left;
      if (chosen.top < rect.top || chosen.bottom > rect.bottom)
        strip.scrollTop += chosen.top - rect.top;
    }
  }, [at, report]);
  const need = !current.body.some((x) => x.trim())
    ? t("添加正文后可实测版式。", "Add body text to compare renders.")
    : t(
        "锁定、封面、图片和图表页只做整稿复审。",
        "Locked slides, covers, pictures and charts use deck review only.",
      );
  const updates = new Map<number, SlideLayout>(
    report?.pages
      .filter((p) => p.revised && p.layout !== p.proposed)
      .map((p) => [p.index, p.proposed] as const),
  );
  return (
    <>
      <div
        className={css.tools}
        role="group"
        aria-label={t("设计与复审", "Design and review")}
      >
        <div>
          <input
            ref={picker}
            type="file"
            accept=".pptx"
            hidden
            aria-label={t("品牌模板文件", "Brand file")}
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              template(file);
            }}
          />
          {deck.brand && (
            <span className={css.tag}>
              <i style={{ background: "#" + deck.brand.accent }} />
              {deck.brand.heading}
            </span>
          )}
          <button
            type="button"
            disabled={locked}
            onClick={() => picker.current?.click()}
          >
            {deck.brand
              ? t("更换品牌", "Replace brand")
              : t("套用品牌模板", "Use brand template")}
          </button>
          {deck.brand && (
            <button
              type="button"
              disabled={locked}
              onClick={() => changeBrand()}
            >
              {t("移除品牌", "Remove brand")}
            </button>
          )}
        </div>
        <div>
          <select
            value={audience}
            aria-label={t("演示受众", "Audience")}
            onChange={(e) => choose(e.target.value as Audience)}
          >
            {(Object.keys(audiences) as Audience[]).map((id) => (
              <option key={id} value={id}>
                {audiences[id][language]}
              </option>
            ))}
          </select>
          <button
            type="button"
            title={options.length < 2 ? need : undefined}
            disabled={options.length < 2}
            onClick={() => inspect(options)}
          >
            {t("实测选版", "Test layouts")}
          </button>
          <button
            type="button"
            className={css.outline}
            onClick={() => inspect()}
          >
            {t("逐页复审", "Review renders")}
          </button>
        </div>
        {options.length < 2 && <small>{need}</small>}
      </div>
      {brand && theme && (
        <Sheet
          t={t}
          label={t("确认品牌样式", "Review brand")}
          dismiss={dismiss}
        >
          <div className={css.scroller}>
            <div className={css.pair}>
              {[deck.brand, brand].map((b, i) => (
                <div key={i}>
                  <h4>
                    {i ? t("套用后", "With brand") : t("当前稿", "Current")}
                  </h4>
                  <SlidePreview
                    slide={current}
                    theme={deck.theme}
                    brand={b}
                    index={index}
                    total={deck.slides.length}
                    lang={lang}
                  />
                </div>
              ))}
            </div>
            <p className={css.paints}>
              {[brand.paper, brand.ink, brand.accent].map((c, i) => (
                <span key={i}>
                  <i style={{ background: "#" + c }} />#{c}
                </span>
              ))}
            </p>
            <div className={css.fonts}>
              <span>
                {t("标题", "Heading")}　{brand.heading} / {brand.headingLatin}
              </span>
              <span>
                {t("正文", "Body")}　{brand.body} / {brand.bodyLatin}
              </span>
            </div>
            {theme.brand.logo && (
              <label>
                <input
                  type="checkbox"
                  checked={logo}
                  onChange={(e) => include(e.target.checked)}
                />
                {t(
                  "在全稿页眉使用识别出的标志",
                  "Use the detected logo in the header",
                )}
              </label>
            )}
            {theme.warnings.map((w) => (
              <p key={w}>{w}</p>
            ))}
            <p>
              {t(
                "仅使用母版中的可支持元素。请核对标志及本机字体，应用后可撤销。",
                "Review the logo and installed fonts. Only supported master elements transfer. You can undo this.",
              )}
            </p>
          </div>
          <footer>
            <button type="button" onClick={dismiss}>
              {t("取消", "Cancel")}
            </button>
            <button
              type="button"
              className={css.apply}
              onClick={() => changeBrand(brand)}
            >
              {t("应用到全稿", "Apply to deck")}
            </button>
          </footer>
        </Sheet>
      )}
      {report && page && (
        <Sheet
          t={t}
          dismiss={dismiss}
          label={
            winner
              ? t("实测选版", "Test layouts") +
                " · " +
                audiences[audience][language]
              : t("逐页复审", "Review renders") + " · " + report.pages.length
          }
        >
          <div className={css.scroller}>
            <div className={css.review}>
              <nav
                ref={rail}
                data-short={!!winner}
                aria-label={
                  winner
                    ? t("候选版式", "Candidates")
                    : t("渲染页", "Rendered pages")
                }
              >
                {(winner ? ranked.map((o) => o.page) : report.pages).map(
                  (p, i) => (
                    <button
                      type="button"
                      key={i}
                      aria-pressed={at === i}
                      onClick={() => {
                        select(i);
                        toggle(false);
                      }}
                    >
                      <Picture src={p.preview} alt="" />
                      <span>
                        {winner
                          ? directionLabels[ranked[i].id][language]
                          : String(i + 1).padStart(2, "0") +
                            " · " +
                            deck.slides[i].title}
                      </span>
                      <small>
                        {winner
                          ? ranked[i].page.before.blocked
                            ? t("排版风险", "Layout risk")
                            : i === 0
                              ? t("优先查看", "First pick")
                              : t("备选", "Alternative")
                          : p.revised
                            ? t("有改稿", "Reflow")
                            : p.before.issues.length
                              ? t("需复核", "Check")
                              : t("已渲染", "Rendered")}
                      </small>
                    </button>
                  ),
                )}
              </nav>
              <section>
                {winner ? (
                  <p>
                    {winner.reason} {winner.tradeoff}
                  </p>
                ) : (
                  <div className={css.switcher}>
                    <strong>{page.action}</strong>
                    {page.revised && (
                      <>
                        <button
                          type="button"
                          aria-pressed={!display}
                          onClick={() => toggle(false)}
                        >
                          {t("原稿", "Original")}
                        </button>
                        <button
                          type="button"
                          aria-pressed={display}
                          onClick={() => toggle(true)}
                        >
                          {t("自动改稿", "Revised")}
                        </button>
                      </>
                    )}
                  </div>
                )}
                <Picture
                  src={display ? page.revised : page.preview}
                  alt={
                    winner
                      ? directionLabels[winner.id][language]
                      : deck.slides[page.index].title
                  }
                />
                <Measures t={t} info={display ? page.after : page.before} />
                {page.revised && !winner && (
                  <p>
                    {t("排版检查分", "Layout checks")}　{page.before.score} →{" "}
                    {page.after.score}
                  </p>
                )}
                {report.message && <p>{report.message}</p>}
                <small>
                  {winner
                    ? t(
                        "根据受众、内容结构和实测排版排序。候选稿按独立页序渲染，应用时保留原页码。",
                        "Ranked by audience, content and rendering. Candidate folios are temporary. ",
                      )
                    : t(
                        "排版检查不会核实业务结论。只在确认后替换版式。",
                        "Checks cover layout only. You decide whether to apply changes.",
                      )}
                </small>
              </section>
            </div>
          </div>
          <footer>
            <button type="button" onClick={dismiss}>
              {t("保留原稿", "Keep original")}
            </button>
            {winner ? (
              <button
                type="button"
                disabled={
                  winner.id === current.layout ||
                  winner.page.before.blocked ||
                  winner.page.before.effectiveLayout !== winner.id ||
                  winner.page.before.collisions > 0
                }
                className={css.apply}
                onClick={() =>
                  apply(applyReflow(deck, new Map([[index, winner.id]])))
                }
              >
                {winner.id === current.layout
                  ? t("当前版式", "Current layout")
                  : t("使用此方案", "Use layout")}
              </button>
            ) : (
              <>
                <button type="button" onClick={() => applyAt(at)}>
                  {t("回到本页编辑", "Edit this slide")}
                </button>
                {page.revised && (
                  <button
                    type="button"
                    onClick={() =>
                      apply(
                        applyReflow(deck, new Map([[at, page.proposed]])),
                        at,
                      )
                    }
                  >
                    {t("采用本页改稿", "Accept this change")}
                  </button>
                )}
                {updates.size > 1 && (
                  <button
                    type="button"
                    className={css.apply}
                    onClick={() => apply(applyReflow(deck, updates), at)}
                  >
                    {t("采用全部改稿", "Accept all") + " · " + updates.size}
                  </button>
                )}
              </>
            )}
          </footer>
        </Sheet>
      )}
    </>
  );
  function applyAt(i: number) {
    dismiss();
    selectSlide(i);
  }
}
