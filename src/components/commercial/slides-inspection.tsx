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
import {
  relativeLuminance,
  localStyleBrand,
  readLocalStyle,
  type LocalStyle,
} from "./slides-learning";
import { SlidePreview } from "./slides-editor";
import { fileBytes } from "./slides-workflow";
import { canDirect } from "./slides-director";
import { DirectorReview } from "./slides-director-review";
import { IconCheck, type IconReview } from "./slides-icon-review";
import css from "./slides-inspection.module.css";

type Label = (zh: string, en: string) => string;
type Plan = ReturnType<typeof audienceOptions>;
type BrandOption = {
  brand: SlideBrand;
  warnings: string[];
  firstPage?: number;
};
type BrandResult = BrandOption & { alternatives?: BrandOption[] };
type Modal =
  | { type: "director"; single: boolean }
  | { type: "brand"; result: BrandResult; local?: boolean }
  | { type: "proof"; report: RenderReview; options?: Plan; audience: Audience };
type Props = {
  deck: SlideDeck;
  index: number;
  lang: "zh" | "en";
  goal?: string;
  iconReview?: boolean;
  run: (
    label: string,
    work: (signal: AbortSignal) => Promise<void>,
    failure: string,
  ) => void;
  send: <T>(
    route: "brand" | "proof" | "icon-review",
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
  iconReview,
}: Props) {
  const t: Label = (z, e) => (lang === "zh" ? z : e);
  const [audience, choose] = useState<Audience>("auto");
  const [projection, setProjection] = useState(false);
  const [view, open] = useState<{
    data: Modal;
    deck: SlideDeck;
    index: number;
  }>();
  const [at, select] = useState(0),
    [revised, toggle] = useState(false),
    [logo, include] = useState(true),
    [ornaments, setOrnaments] = useState(true),
    [master, setMaster] = useState(0);
  const picker = useRef<HTMLInputElement>(null);
  const profilePicker = useRef<HTMLInputElement>(null);
  const [style, setStyle] = useState<LocalStyle>();
  const current = deck.slides[index],
    locked = deck.slides.some((s) => s.locked);
  const options = audienceOptions(current, lang, audience, goal, style);
  const preserveBrand = !!deck.brand || locked;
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
  function loadProfile(file?: File) {
    if (!file) return;
    run(
      t("正在读取本地风格…", "Reading local style…"),
      async (signal) => {
        const parsed = await readLocalStyle(file);
        if (signal.aborted) return;
        if (!parsed) {
          alert(
            t(
              "请选择不超过 16 KiB、格式为 af-style-1 的 JSON 文件。请确认强调色与白底的对比度至少为 4.5。",
              "Choose an af-style-1 JSON file up to 16 KiB. The accent needs at least 4.5 to 1 contrast on white.",
            ),
          );
          return;
        }
        dismiss();
        setStyle(parsed);
      },
      t(
        "无法读取本地风格，原稿未改动。",
        "Could not read local style. The deck is unchanged.",
      ),
    );
  }
  function previewStyle() {
    if (!style || preserveBrand || !validate()) return;
    open({
      deck,
      index,
      data: {
        type: "brand",
        local: true,
        result: { brand: localStyleBrand(style), warnings: [] },
      },
    });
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
        setMaster(0);
        include(true);
        setOrnaments(true);
        open({ deck, index, data: { type: "brand", result } });
      },
      t(
        "无法读取主题。请检查母版、文字对比度及外链，原稿未改动。",
        "Check the master, contrast and links. The draft is unchanged.",
      ),
    );
  }
  function direct(single: boolean) {
    if (!validate()) return;
    open({ deck, index, data: { type: "director", single } });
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
  const isLocal = item?.type === "brand" && item.local;
  const masters =
    item?.type === "brand" && !(isLocal && preserveBrand)
      ? [item.result, ...(item.result.alternatives ?? [])]
      : [];
  const theme = masters[isLocal ? 0 : master];
  const brand = theme
    ? {
        ...theme.brand,
        logo: logo ? theme.brand.logo : null,
        ...(!ornaments && theme.brand.graphics?.length ? { graphics: [] } : {}),
      }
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
          <input
            ref={profilePicker}
            type="file"
            hidden
            accept=".json"
            aria-label={t("本地风格文件", "Local style file")}
            onChange={(e) => {
              const files = e.target.files;
              const file = files?.length === 1 ? files[0] : undefined;
              e.target.value = "";
              loadProfile(file);
            }}
          />
          <button
            type="button"
            onClick={() => profilePicker.current?.click()}
            title={t(
              "仅在本次编辑中读取风格 JSON，不上传文件。",
              "Read a style JSON file in this editor session without uploading it.",
            )}
          >
            {style
              ? t("更换本地风格", "Change local style")
              : t("导入本地风格", "Import local style")}
          </button>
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
            className={css.outline}
            aria-haspopup="dialog"
            disabled={!deck.slides.some(canDirect)}
            onClick={() => direct(false)}
          >
            {t("整稿自动选版", "Auto-layout deck")}
          </button>
          <button
            type="button"
            aria-haspopup="dialog"
            disabled={!canDirect(current)}
            onClick={() => direct(true)}
          >
            {t("本页返工", "Rework slide")}
          </button>
          <button
            type="button"
            title={options.length < 2 ? need : undefined}
            disabled={options.length < 2}
            onClick={() => inspect(options)}
          >
            {t("实测选版", "Test layouts")}
          </button>
          <button type="button" onClick={() => inspect()}>
            {t("逐页复审", "Review renders")}
          </button>
        </div>
        {style && (
          <div className={css.profile}>
            <div className={css.profileText} role="status">
              <b>{t("本地风格", "Local style")}</b>
              <span>
                {lang === "zh"
                  ? style.decks +
                    " 份文稿 · " +
                    style.pages +
                    " 页 · " +
                    style.assets +
                    " 份素材"
                  : style.decks +
                    " decks · " +
                    style.pages +
                    " slides · " +
                    style.assets +
                    " assets"}
              </span>
              <span className={css.tag}>
                <i style={{ background: "#" + style.accent }} />#{style.accent}
              </span>
              <span>Noto Sans CJK SC / Liberation Sans</span>
              <small>
                {t(
                  "仅在本次编辑中调整选版顺序，文件不上传。",
                  "Layout ranking is active for this session only. The file stays on your device.",
                )}{" "}
                {deck.brand
                  ? t("已保留文稿品牌。", "The existing brand is protected.")
                  : locked
                    ? t(
                        "有锁定页，已保留配色。",
                        "Locked slides preserve the deck colors.",
                      )
                    : t(
                        "确认后才会套用配色和字体。",
                        "Colors and fonts require confirmation.",
                      )}
              </small>
            </div>
            <div className={css.profileActions}>
              <button
                type="button"
                disabled={preserveBrand}
                onClick={previewStyle}
              >
                {t("预览配色", "Preview colors")}
              </button>
              <button
                type="button"
                onClick={() => {
                  dismiss();
                  setStyle(undefined);
                }}
              >
                {t("清除本地风格", "Clear local style")}
              </button>
            </div>
          </div>
        )}
        {iconReview && current.image ? (
          <IconCheck
            key={index}
            slide={current}
            lang={lang}
            check={(done) =>
              run(
                t(
                  "正在核对图标与标题…",
                  "Checking the icon against the title…",
                ),
                async (signal) => {
                  const result = await send<IconReview>(
                    "icon-review",
                    {
                      title: current.title,
                      image: current.image,
                    },
                    signal,
                  );
                  if (!signal.aborted) done(result);
                },
                t(
                  "图标核对未完成。请检查图片后重试，原稿未改动。",
                  "Could not check the icon. Check the image and retry. The slide is unchanged.",
                ),
              )
            }
          />
        ) : (
          options.length < 2 && <small>{need}</small>
        )}
      </div>
      {item?.type === "director" && (
        <Sheet
          t={t}
          dismiss={dismiss}
          label={
            item.single
              ? t("本页返工", "Rework slide")
              : t("整稿自动选版", "Auto-layout deck")
          }
        >
          <DirectorReview
            deck={deck}
            index={index}
            lang={lang}
            audience={audience}
            goal={goal}
            style={style}
            single={item.single}
            projection={projection}
            setProjection={setProjection}
            apply={apply}
            dismiss={dismiss}
          />
        </Sheet>
      )}
      {brand && theme && (
        <Sheet
          t={t}
          label={
            isLocal
              ? t("确认本地风格", "Review local style")
              : t("确认品牌样式", "Review brand")
          }
          dismiss={dismiss}
        >
          <div className={css.scroller}>
            {masters.length > 1 && (
              <div
                className={css.masters}
                role="group"
                aria-label={t("选择母版", "Choose a master")}
              >
                {masters.map(({ brand: b, firstPage }, i) => (
                  <button
                    type="button"
                    key={i}
                    aria-pressed={master === i}
                    onClick={() => setMaster(i)}
                  >
                    <span
                      style={{
                        backgroundColor: "#" + b.paper,
                        color: "#" + b.ink,
                      }}
                    >
                      Aa <i style={{ backgroundColor: "#" + b.accent }} />
                    </span>
                    {t("母版 ", "Master ")}
                    {i + 1}
                    {firstPage && (
                      <small>
                        {t(
                          "始于第 " + firstPage + " 页",
                          "From slide " + firstPage,
                        )}
                      </small>
                    )}
                  </button>
                ))}
              </div>
            )}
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
              {!isLocal && (
                <strong>
                  {relativeLuminance(brand.paper) < relativeLuminance(brand.ink)
                    ? t("深色母版", "Dark master")
                    : t("浅色母版", "Light master")}
                </strong>
              )}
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
            {!!theme.brand.graphics?.length && (
              <label className={css.inherit}>
                <input
                  type="checkbox"
                  checked={ornaments}
                  onChange={(e) => setOrnaments(e.target.checked)}
                />
                {t("继承母版与版式边饰", "Inherit master and layout graphics")}{" "}
                · {theme.brand.graphics.length}
              </label>
            )}
            {theme.brand.logo && (
              <label className={css.inherit}>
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
              {isLocal
                ? t(
                    "将配色和字体写入全稿。清除本地风格只会恢复默认选版顺序。若要还原外观，可撤销或移除品牌。",
                    "Colors and fonts will be saved to this deck. Clearing the local style resets ranking only. Undo or remove the brand to restore the previous appearance.",
                  )
                : t(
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
              onClick={() => {
                if (isLocal && preserveBrand) return;
                changeBrand(brand);
              }}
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
                    ? style
                      ? t(
                          "结合本地风格、受众、内容和实测排版排序。应用时保留原页码。",
                          "Ranked by local style, audience, content and rendering. Original slide numbers are preserved.",
                        )
                      : t(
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
