"use client";
import { useEffect, useRef, useState } from "react";
import {
  commercialRequest,
  commercialResponse,
  CommercialApiError,
} from "@/lib/api/commercial";
import { useReturnState, useWorkspaceUnsaved } from "./workspace-navigation";
import type { ReviewProps } from "./wave-lab";
import type {
  SlideDeck,
  SlideMode,
  SlideResult,
  SlideTheme,
} from "./slides-types";
import { SlidePreview, SlidesEditor, chartNotesFont } from "./slides-editor";
import { SlidesInspection } from "./slides-inspection";
import { SlidesStage } from "./slides-stage";
import {
  BriefPreview,
  singleExample,
  isSingleExample,
  type Composition,
} from "./slides-brief";
import {
  localChoice,
  providerHeaders,
  SlidesProvider,
  type SlideProvider,
} from "./slides-provider";
import {
  changedSlides,
  downloadFile,
  fileBytes,
  filename,
  reviewSlides,
  samplePage,
  studioExample,
  themes,
} from "./slides-workflow";
import { CommercialIcon } from "./icons";
import styles from "./slides-studio.module.css";

type Brief = {
  prompt: string;
  material: string;
  origin: string;
  composition?: Composition;
  craft?: SlideResult["craft"];
};
type Frame = { deck: SlideDeck; index: number; source?: Brief };
type Draft = Frame & { dirty: boolean };
type Proposal = SlideResult & { changed: number[] };
type Status = {
  model: string | null;
  revision: number;
  providers?: SlideProvider[];
  icon_review?: boolean;
};
type T = (zh: string, en: string) => string;
const blank = { prompt: "", material: "" };
const styleName = (id: SlideTheme, en: boolean) =>
  themes.find((t) => t[0] === id)?.[en ? 2 : 1];

function StylePicker({
  theme,
  select,
  t,
  disabled = false,
}: {
  theme: SlideTheme;
  select: (theme: SlideTheme) => void;
  t: T;
  disabled?: boolean;
}) {
  return (
    <div
      role="group"
      aria-label={t("全稿主题", "Deck theme")}
      className={styles.styles}
    >
      {themes.map(([id, zh, en, colour]) => (
        <button
          type="button"
          disabled={disabled}
          key={id}
          aria-pressed={id === theme}
          onClick={() => select(id)}
        >
          <i style={{ background: colour }} />
          {t(zh, en)}
        </button>
      ))}
    </div>
  );
}

export function SlidesStudio(props: ReviewProps) {
  const {
    language: lang,
    opportunity: opp,
    space,
    userId,
    token,
    onExpired,
    onForbidden,
  } = props;
  const en = lang === "en";
  const t: T = (z, e) => (en ? e : z);
  const base =
    "/api/commercial/opportunities/" +
    encodeURIComponent(opp.id) +
    "/review-lab/slides";
  const scope = JSON.stringify([
    "slides",
    space.space_id,
    userId,
    space.role,
    opp.id,
    opp.revision,
  ]);
  const [draft, save] = useReturnState<Draft | null>(scope, null);
  const [brief, setBrief] = useReturnState(scope + "-brief", blank);
  const [past, setPast] = useState<Frame[]>([]),
    [future, setFuture] = useState<Frame[]>([]);
  const [theme, setTheme] = useState<SlideTheme>("azure");
  const [count, setCount] = useState(0);
  const [composition, setComposition] = useReturnState<Composition | null>(
    scope + "-composition",
    null,
  );
  const example = composition && singleExample(en, composition);
  const canClearExample = !!composition && isSingleExample(brief);
  const [status, setStatus] = useState<Status>();
  const [retry, refresh] = useState(0);
  const [unavailable, block] = useState(false);
  const [withModel, chooseModel] = useState(true);
  const [choice, setChoice] = useState(localChoice);
  const [busy, setBusy] = useState("");
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  const [proposal, propose] = useState<Proposal>();
  const [compareAt, compare] = useState(0);
  const [feedback, requestEdit] = useState("");
  const [includeNotes, notes] = useState(false);
  const [showCheck, check] = useState(false);
  const [presenting, present] = useState(false);
  const launch = useRef<HTMLButtonElement>(null);
  const [starting, start] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const studio = useRef<HTMLDivElement>(null);
  const editorProvider = useRef<HTMLDivElement>(null);
  const request = useRef<AbortController | null>(null);
  const deck = draft?.deck,
    index = draft?.index ?? 0;
  const issues = deck ? reviewSlides(deck, en) : [];
  const overflow =
    deck?.slides.findIndex(
      (page) => page.chart && chartNotesFont(page.body) < 10,
    ) ?? -1;
  const anyLocked = deck?.slides.some((s) => s.locked),
    allLocked = deck?.slides.every((s) => s.locked);
  const providers = status?.providers ?? [];
  const provider = providers.find((p) => p.id === choice.id);
  const usingAi = !!provider || (!!status?.model && withModel);
  const needsApproval = !!provider && !(choice.verified && choice.consent);
  const name = deck ? filename(deck.title) : "Anti-FOMO";
  function invalidateConsent() {
    // An edited request needs fresh approval, but the verified provider stays.
    setChoice((current) =>
      current.consent ? { ...current, consent: false } : current,
    );
  }
  function resetConsent() {
    invalidateConsent();
    fail("");
    notify("");
  }
  function updateInput(input: typeof blank) {
    resetConsent();
    setBrief(input);
  }
  function chooseComposition(next: Composition | null) {
    if (composition === next) return;
    resetConsent();
    setComposition(next);
  }
  const dirty =
    !!draft?.dirty || !!proposal || !!(brief.prompt || brief.material);
  useWorkspaceUnsaved(dirty);
  const auth = useRef({ onExpired, onForbidden });
  useEffect(() => {
    auth.current = { onExpired, onForbidden };
  }, [onExpired, onForbidden]);
  useEffect(() => {
    const abort = new AbortController();
    commercialRequest<Status>(base, token, { signal: abort.signal })
      .then((r) => {
        if (abort.signal.aborted) return;
        setChoice(localChoice);
        setStatus(r);
      })
      .catch((e) => {
        if (abort.signal.aborted) return;
        setChoice(localChoice);
        block(true);
        if (e instanceof CommercialApiError) {
          if (e.status === 401) auth.current.onExpired();
          if (e.status === 403) auth.current.onForbidden();
        }
      });
    return () => {
      abort.abort();
      request.current?.abort();
    };
  }, [base, token, opp.revision, retry]);
  useEffect(() => {
    if (!dirty) return;
    const stop = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = true;
    };
    window.addEventListener("beforeunload", stop);
    return () => window.removeEventListener("beforeunload", stop);
  }, [dirty]);
  const focus = () =>
    requestAnimationFrame(() =>
      studio.current?.focus({ preventScroll: false }),
    );
  function focusApproval() {
    const consent = editorProvider.current?.querySelector<HTMLInputElement>(
      'input[type="checkbox"]',
    );
    if (consent) consent.focus();
    else focus();
  }
  function commit(
    next: SlideDeck,
    at = index,
    dirty = true,
    source: Brief | null | undefined = draft?.source,
  ) {
    invalidateConsent();
    if (draft)
      setPast((list) => [
        ...list.slice(-14),
        { deck: draft.deck, index: draft.index, source: draft.source },
      ]);
    setFuture([]);
    save({
      deck: next,
      source: source ?? undefined,
      index: Math.min(next.slides.length - 1, Math.max(0, at)),
      dirty,
    });
    propose(undefined);
    check(false);
    notes(false);
    start(false);
    fail("");
    notify("");
  }
  function select(next: number) {
    if (next !== index) invalidateConsent();
    if (draft) save({ ...draft, index: next });
  }
  function step(back: boolean) {
    if (!draft) return;
    const list = back ? past : future,
      frame = list.at(-1);
    if (!frame) return;
    invalidateConsent();
    (back ? setPast : setFuture)(list.slice(0, -1));
    (back ? setFuture : setPast)((rows) => [
      ...rows,
      { deck: draft.deck, index, source: draft.source },
    ]);
    save({ ...frame, dirty: true });
    fail("");
    notify("");
    check(false);
  }
  function validate() {
    if (!deck) return false;
    const bad = deck.slides.findIndex((p) => !p.title.trim());
    if (bad >= 0) select(bad);
    if (!deck.title.trim() || bad >= 0) {
      fail(
        t(
          "请先补齐文稿名称和各页标题。",
          "Name the deck and title each slide first.",
        ),
      );
      return false;
    }
    return true;
  }
  async function run(
    label: string,
    work: (signal: AbortSignal) => Promise<void>,
    failure?: string,
  ) {
    if (request.current || !status || unavailable) return;
    const ctrl = new AbortController();
    request.current = ctrl;
    setBusy(label);
    fail("");
    notify("");
    try {
      await work(ctrl.signal);
    } catch (e) {
      if (ctrl.signal.aborted) {
        notify(t("已取消，原稿未变。", "Cancelled. Your deck is unchanged."));
        return;
      }
      if (e instanceof CommercialApiError) {
        if (e.status === 409) {
          // Recheck permission for this project before offering recovery.
          setChoice(localChoice);
          setStatus(undefined);
          refresh((n) => n + 1);
          return;
        }
        if ([401, 403, 404].includes(e.status)) {
          setChoice(localChoice);
          block(true);
          if (e.status === 401) onExpired();
          if (e.status === 403) onForbidden();
          return;
        }
        if (e.status === 429) {
          fail(
            t("工作台忙，请稍后重试。", "Studio is busy. Try again shortly."),
          );
          return;
        }
        if (e.status === 413) {
          fail(
            t(
              "材料超过大小上限，请减小图片或拆分文件。",
              "Reduce image sizes or split the source file.",
            ),
          );
          return;
        }
        if (e.code === "slides_insecure_endpoint") {
          fail(
            t(
              "传送个人密钥需要 HTTPS 或本机回环连接。",
              "Use HTTPS or a loopback connection for personal keys.",
            ),
          );
          return;
        }
        if (e.code === "slides_provider_input") {
          fail(
            t(
              "材料可能含凭据或超过模型输入上限。请检查或拆分，尚未发送。",
              "Check the content for credentials or shorten it. Nothing was sent.",
            ),
          );
          return;
        }
        if (
          e.code === "slides_provider_config" ||
          e.code === "slides_provider_failed"
        ) {
          fail(
            failure ??
              t(
                "所选模型未返回可用文稿。请核对配置、缩小范围后重试，或切换到本地处理。",
                "The model did not return a usable deck. Check settings, try fewer slides, or switch to local processing.",
              ),
          );
          return;
        }
        if (e.code === "slides_icon_unavailable") {
          fail(
            t(
              "图标核对服务暂不可用，请稍后重试或手动核对。文稿未改动。",
              "Icon review is unavailable. Retry later or check manually. The deck is unchanged.",
            ),
          );
          return;
        }
        if (e.code === "slides_layout_invalid") {
          fail(
            t(
              "此页内容过密，请拆页或移到演讲备注。",
              "Split dense slides or move details into notes.",
            ),
          );
          return;
        }
        if (e.code === "slides_file_invalid") {
          fail(
            t(
              "无法安全提取原稿。请另存为无加密、无宏、最多 32 页的 PPTX，或直接粘贴文案。",
              "Use an unencrypted, macro-free PPTX of up to 32 slides or paste the text.",
            ),
          );
          return;
        }
      }
      fail(
        failure ??
          t(
            "未能完成这次操作。请检查文件、标题和网络后重试，现有内容仍保留。",
            "Check the file, titles and connection, then retry. Your current work is intact.",
          ),
      );
    } finally {
      if (request.current === ctrl) {
        request.current = null;
        setBusy("");
      }
    }
  }
  const post = (data: object, signal: AbortSignal): RequestInit => ({
    method: "POST",
    signal,
    body: JSON.stringify({ revision: opp.revision, ...data }),
  });
  function probeProvider() {
    if (!provider || (provider.requires_key && !choice.key.trim())) return;
    setChoice({ ...choice, verified: false, consent: false });
    void run(
      t("正在用示例文字检测模型…", "Testing the model with sample text…"),
      async (signal) => {
        const probe = await commercialRequest<{
          ready: boolean;
          model: string;
        }>(base + "/probe", token, {
          ...post({ provider_id: provider.id }, signal),
          headers: providerHeaders(provider, choice),
        });
        if (signal.aborted) return;
        if (probe.ready !== true || probe.model !== provider.model)
          throw Error("probe");
        setChoice({ ...choice, verified: true, consent: false });
      },
      t(
        "模型检测未通过。请核对密钥与模型配置后重试，尚未发送文稿内容。",
        "Model test failed. Check the key and model settings, then retry. No slide content was sent.",
      ),
    );
  }
  function generate(mode: SlideMode, instruction = "") {
    const create = mode === "create";
    if (!create && !validate()) return;
    const prompt = (create ? brief.prompt : instruction).trim();
    if (!prompt) {
      fail(
        t(
          "先说说主题、听众或希望改进的地方。",
          "Describe the topic, audience or desired changes.",
        ),
      );
      return;
    }
    const ai = usingAi && mode !== "beautify";
    const external = ai ? provider : undefined;
    if (external && needsApproval) {
      fail(
        t(
          "请先检测模型并同意本次发送，或切换到本地处理。",
          "Test the model and allow this request, or switch to local processing.",
        ),
      );
      focusApproval();
      return;
    }
    invalidateConsent();
    void run(
      external
        ? t("正在使用所选模型处理文稿…", "Working with the selected model…")
        : ai
          ? t(
              "本地 AI 正在起草，完成后请核对原文…",
              "Local AI is drafting. Check the result against the source.",
            )
          : t("正在编排页面…", "Composing slides…"),
      async (signal) => {
        const result = await commercialRequest<SlideResult>(
          base + "/plan",
          token,
          {
            ...post(
              {
                ...(external && {
                  provider_id: external.id,
                  external_consent: true,
                }),
                prompt,
                mode,
                lang,
                theme: create ? theme : deck?.theme,
                count: create ? (composition ? 1 : count) : 0,
                ...(create && composition ? { composition } : {}),
                use_ai: ai,
                material: create ? brief.material : "",
                deck: create ? null : deck,
                index: mode === "revise" ? index : null,
              },
              signal,
            ),
            ...(external && { headers: providerHeaders(external, choice) }),
          },
        );
        if (signal.aborted) return;
        if (create) {
          commit(result.deck, 0, true, {
            ...brief,
            origin: result.message,
            ...(composition && { composition, craft: result.craft }),
          });
          setBrief(blank);
          requestEdit("");
          notes(false);
        } else if (deck) {
          const changed = changedSlides(deck, result.deck);
          if (changed.length) {
            propose({ ...result, changed });
            compare(changed.includes(index) ? index : changed[0]);
            check(false);
          } else if (result.engine !== "fallback") {
            notify(
              t(
                "本次没有可见修改，原稿未变。可以指定某页的标题、布局或要点。",
                "No changes. Try a specific title, layout or point.",
              ),
            );
            return;
          }
        }
        notify(
          result.craft
            ? result.message
            : [result.route, result.message].filter(Boolean).join(" · "),
        );
        focus();
      },
      external
        ? t(
            "所选模型未完成请求。请核对配置后重试，或改用本地处理。现有内容仍保留。",
            "The selected model did not complete the request. Check its settings and retry, or switch to local processing. Your work is intact.",
          )
        : undefined,
    );
  }
  function loadFile(file: File) {
    if (!file) return;
    const isDraft = /\.afslides$/i.test(file.name);
    if (
      file.size > 10 * 1024 * 1024 ||
      (!isDraft && !/\.pptx$/i.test(file.name))
    ) {
      fail(
        t(
          "请选择不超过 10 MiB 的 PPTX 或 .afslides 工作稿。",
          "Choose a PPTX or .afslides file up to 10 MiB.",
        ),
      );
      return;
    }
    void run(
      t(
        "正在检查文件结构和可复用内容…",
        "Checking the file and reusable content…",
      ),
      async (signal) => {
        let data;
        if (isDraft) {
          const raw = JSON.parse(await file.text());
          if (
            raw?.format !== "af.slides.1" ||
            raw.project !== opp.id ||
            raw.space !== space.space_id
          ) {
            fail(
              t(
                "该工作稿不属于当前商机，或格式不受支持。",
                "This working copy belongs to a different project or format.",
              ),
            );
            return;
          }
          data = { deck: raw.deck };
        } else data = { content: await fileBytes(file), lang };
        const parsed = await commercialRequest<SlideDeck>(
          base + (isDraft ? "/resume" : "/import"),
          token,
          post(data, signal),
        );
        if (signal.aborted) return;
        commit(parsed, 0, !isDraft, null);
        setChoice(localChoice);
        setBrief(blank);
        requestEdit("");
        notes(false);
        notify(
          isDraft
            ? t(
                "已恢复工作稿。工作稿不保存起稿原文和引用映射，选版按当前页判断。",
                "Working copy restored. Original briefs and citation maps are not saved. Layouts use the current slide.",
              )
            : t(
                "已提取可编辑内容，原件未改动。请核对排版和来源。",
                "Editable content extracted. Check layout and sources. The original is untouched.",
              ),
        );
        focus();
      },
    );
  }
  function storeCopy() {
    if (!deck || !validate()) return;
    void run(
      t("正在保存工作稿…", "Preparing your working copy…"),
      async (signal) => {
        const copy = await commercialRequest<SlideDeck>(
          base + "/resume",
          token,
          post({ deck, revision: status?.revision ?? opp.revision }, signal),
        );
        if (signal.aborted) return;
        downloadFile(
          new Blob(
            [
              JSON.stringify({
                format: "af.slides.1",
                project: opp.id,
                space: space.space_id,
                deck: copy,
              }),
            ],
            { type: "application/json" },
          ),
          name + ".afslides",
        );
        save({ deck, index, source: draft?.source, dirty: false });
        notify(
          t(
            "工作稿含备注和图片，请保存在受控位置。",
            "Working copies include notes and images. Store securely.",
          ),
        );
      },
    );
  }
  function exportDeck(withNotes: boolean) {
    if (!deck || !validate()) return;
    if (overflow >= 0) {
      select(overflow);
      fail(
        t(
          "第 " + (overflow + 1) + " 页图旁文字过密，请精简或拆页后再导出。",
          "Shorten the chart notes on slide " +
            (overflow + 1) +
            " or split the slide before export.",
        ),
      );
      return;
    }
    void run(
      t("正在生成 PowerPoint 文件…", "Building the PowerPoint file…"),
      async (signal) => {
        const response = await commercialResponse(
          base + "/export",
          token,
          post(
            {
              deck: withNotes
                ? deck
                : {
                    ...deck,
                    slides: deck.slides.map((page) => ({ ...page, notes: "" })),
                  },
              include_notes: withNotes,
            },
            signal,
          ),
        );
        const file = await response.blob();
        if (signal.aborted) return;
        if (!file.size || !file.type.includes("presentationml.presentation"))
          throw Error("unexpected format");
        notes(false);
        downloadFile(file, name + ".pptx");
        check(false);
        notify(
          t(
            (withNotes
              ? "已生成含讲稿的可编辑 PPTX。"
              : "已生成不含讲稿的可编辑 PPTX。") +
              "请在目标设备确认字体与分页。",
            (withNotes
              ? "Editable PPTX includes notes. "
              : "Editable PPTX excludes notes. ") +
              "Check fonts and pagination on your device.",
          ),
        );
      },
    );
  }
  if (unavailable)
    return (
      <div className={styles.error} role="alert">
        {t(
          "项目版本或访问权限可能已变化。请重新打开商机后再试。",
          "The project or your access may have changed. Reopen the opportunity.",
        )}{" "}
        <button
          type="button"
          className="cu-button cu-button-secondary"
          onClick={() => {
            setChoice(localChoice);
            setStatus(undefined);
            block(false);
            refresh((n) => n + 1);
          }}
        >
          {t("重新核对", "Recheck")}
        </button>
      </div>
    );
  if (!status)
    return (
      <p role="status">{t("正在确认项目权限…", "Checking project access…")}</p>
    );
  if (status.revision !== opp.revision)
    return (
      <div className={styles.root}>
        <div className={styles.warning} role="alert">
          {t(
            "商机已更新，已暂停编辑。请先另存当前工作稿，再重新打开商机核对资料。",
            "The project changed. Save this working copy, then reopen the project to check the latest information.",
          )}
        </div>
        {deck && (
          <button
            type="button"
            className={styles.secondary}
            onClick={storeCopy}
            disabled={!!busy}
          >
            {t("另存工作稿", "Recover working copy")}
          </button>
        )}
        {notice && <p role="status">{notice}</p>}
        {error && <p role="alert">{error}</p>}
      </div>
    );
  const tNew = t("新建文稿", "New presentation");
  const currentTheme = deck?.theme ?? theme;
  const craft = draft?.source?.craft;
  const inputLines =
    draft?.source?.material.split(/\r\n?|\n|\u2028|\u2029/u) ?? [];
  const missing = craft?.missing ?? [];
  const missingSet = new Set(missing);
  const warnings = (deck?.warnings ?? []).filter(
    (warning) => !craft?.flags.includes(warning),
  );
  const lineNumbers = (lines: number[]) =>
    lines.slice(0, 10).join(en ? ", " : "、") + (lines.length > 10 ? "…" : "");
  const openPanel = !deck || starting;
  const chooseFile = (
    <button
      type="button"
      className={styles.secondary}
      onClick={() => picker.current?.click()}
    >
      <CommercialIcon name="import" size={16} />
      {t("导入 PPTX 或工作稿", "Open PPTX or working copy")}
    </button>
  );
  const existing = (
    <div className={styles.import}>
      <h3>{t("已有一份 PPT？", "Start with your deck")}</h3>
      <p>
        {t(
          "提取文字、备注和可用主图，重新编排成可编辑页面。原文件不变。复杂母版、图表和动画不会原样保留。",
          "Rebuild editable slides from text, notes and supported images. The original stays intact. Masters, charts and animations may not transfer.",
        )}
      </p>
      {chooseFile}
      <small>
        {t(
          "原稿最多 10 MiB，工作台最多 32 页。草稿不自动存到服务器。",
          "Up to 10 MiB and 32 slides. No automatic server storage.",
        )}
      </small>
    </div>
  );
  const localControl = status.model ? (
    <label className={styles.check}>
      <input
        type="checkbox"
        checked={withModel}
        onChange={(e) => chooseModel(e.target.checked)}
      />
      {t("用服务端本地 AI", "Use server-local AI")} · {status.model}
    </label>
  ) : (
    <span className={styles.hint}>
      {t("使用本地编排规则 · 未配置模型", "Local rules · no model configured")}
    </span>
  );
  const modelControl = providers.length ? (
    <SlidesProvider
      providers={providers}
      provider={provider}
      choice={choice}
      change={(next) => {
        setChoice(next);
        fail("");
      }}
      probe={probeProvider}
      local={localControl}
      en={en}
    />
  ) : (
    localControl
  );
  const finish = (
    <>
      <div className={styles.row}>
        <StylePicker
          theme={theme}
          t={t}
          select={(next) => {
            if (next !== theme) resetConsent();
            setTheme(next);
          }}
        />
        {!composition && (
          <select
            aria-label={t("页数", "Slide count")}
            value={count}
            onChange={(e) => {
              resetConsent();
              setCount(+e.target.value);
            }}
          >
            <option value={0}>{t("自动页数", "Auto length")}</option>
            {Array.from({ length: 16 }, (_, i) => (
              <option key={i} value={i + 1}>
                {i + 1}
                {t(" 页", " slides")}
              </option>
            ))}
          </select>
        )}
      </div>
      <div className={styles.row}>
        {modelControl}
        <button
          type="button"
          className={styles.primary}
          disabled={!brief.prompt.trim() || needsApproval}
          onClick={() => generate("create")}
        >
          <CommercialIcon name="spark" size={16} />
          {usingAi
            ? t("AI 生成初稿", "Draft with AI")
            : t("生成初稿", "Create draft")}
        </button>
      </div>
      {!status.model && !providers.length && (
        <details className={styles.help}>
          <summary>{t("如何启用 AI？", "Enable AI")}</summary>
          {t(
            "由管理员在后端配置本地 Ollama 模型及校验摘要。未启用时可按场景规则编排和导出。",
            "Configure server-side Ollama and the installed model digest. Drafting and export also work with local rules.",
          )}{" "}
          <code>COMMERCIAL_LOCAL_MODEL · COMMERCIAL_LOCAL_DIGEST</code>
          <p>
            {t(
              "如需自定义模型 API，请管理员在后端配置服务列表。",
              "For a custom model API, ask an administrator to configure the server's provider list.",
            )}{" "}
            <code>COMMERCIAL_SLIDES_PROVIDERS</code>
          </p>
        </details>
      )}
    </>
  );
  return (
    <div className={styles.root} tabIndex={-1} ref={studio}>
      <input
        ref={picker}
        type="file"
        hidden
        accept=".pptx,.afslides"
        aria-label={t("选择演示文件", "Select a presentation")}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) loadFile(file);
        }}
      />
      {error && (
        <p role="alert" className={styles.error}>
          {error}
        </p>
      )}
      {busy ? (
        <div className={styles.progress} role="status">
          <span>{busy}</span>
          <button type="button" onClick={() => request.current?.abort()}>
            {t("取消", "Cancel")}
          </button>
        </div>
      ) : (
        notice && (
          <p className={styles.notice} role="status">
            {notice}
          </p>
        )
      )}
      <fieldset disabled={!!busy} className={styles.fieldset}>
        {openPanel ? (
          <div className={styles.start} data-single={!!composition}>
            <div className={styles.write}>
              <div className={styles.row}>
                <h2>{t("AI 演示文稿", "AI presentation studio")}</h2>
                <div
                  className={styles.mode}
                  role="group"
                  aria-label={t("起稿方式", "Draft format")}
                >
                  <button
                    type="button"
                    aria-pressed={!composition}
                    onClick={() => chooseComposition(null)}
                  >
                    {t("整套演示", "Full deck")}
                  </button>
                  <button
                    type="button"
                    aria-pressed={!!composition}
                    onClick={() => chooseComposition(composition || "auto")}
                  >
                    {t("单页精作", "Single slide")}
                  </button>
                </div>
                {deck && (
                  <button
                    type="button"
                    className={styles.ghost}
                    onClick={() => {
                      setChoice(localChoice);
                      start(false);
                    }}
                  >
                    {t("返回原稿", "Back to deck")}
                  </button>
                )}
              </div>
              <label className={styles.label}>
                {t(
                  "这次给谁讲，想推动什么决定？",
                  "Who is the audience and what should they decide?",
                )}
                <textarea
                  rows={composition ? 2 : 3}
                  maxLength={1600}
                  placeholder={
                    composition
                      ? t(
                          "给谁看？想用哪句话让对方做什么决定？可用《》标出标题。",
                          "Name the audience, main point and decision. Put a proposed title in quotes.",
                        )
                      : t(
                          "例如，给运营负责人做 5 页门店知识库试点方案，重点讲清怎么验收。",
                          "For example, pitch a five-slide store pilot to operations. Focus on acceptance criteria.",
                        )
                  }
                  value={brief.prompt}
                  onChange={(e) =>
                    updateInput({ ...brief, prompt: e.target.value })
                  }
                />
              </label>
              <div className={styles.line}>
                <button
                  type="button"
                  className={styles.ghost}
                  disabled={
                    !canClearExample && !!(brief.prompt || brief.material)
                  }
                  onClick={() => {
                    if (canClearExample) updateInput(blank);
                    else if (example)
                      updateInput({
                        prompt: example.prompt,
                        material: example.material,
                      });
                    else {
                      updateInput(studioExample(en));
                      setCount(5);
                    }
                  }}
                >
                  {canClearExample
                    ? t("清空案例", "Clear example")
                    : example
                      ? example.name
                      : t("试用门店案例", "Try a store pilot")}
                </button>
                <button
                  type="button"
                  className={styles.ghost}
                  disabled={
                    !opp.title ||
                    brief.material.includes(opp.title) ||
                    brief.material.length +
                      opp.title?.length +
                      (opp.next_action?.length ?? 0) +
                      60 >
                      12000
                  }
                  onClick={() =>
                    updateInput({
                      ...brief,
                      material: [brief.material, opp.title, opp.next_action]
                        .filter(Boolean)
                        .join("\n"),
                    })
                  }
                >
                  {t(
                    "带入商机名称与下一步",
                    "Insert project title and next step",
                  )}
                </button>
              </div>
              <label className={styles.label}>
                {t("参考材料", "Source material")}
                <textarea
                  rows={4}
                  maxLength={12000}
                  placeholder={
                    composition
                      ? t(
                          "一行一条，写明事实、条件和下一步。可用「小标题｜依据」分组。",
                          "One fact, condition or action per line. Use “Heading｜Detail” to group evidence.",
                        )
                      : t(
                          "每行写一条事实、客户原话或验收条件。请只使用有权处理的内容。",
                          "One fact, quote or criterion per line. Only include authorized material.",
                        )
                  }
                  value={brief.material}
                  onChange={(e) =>
                    updateInput({ ...brief, material: e.target.value })
                  }
                />
              </label>
              {!composition && (
                <details className={styles.materialGuide}>
                  <summary>
                    {t(
                      "怎样按原文自动排版？",
                      "How to preserve a structured outline",
                    )}
                  </summary>
                  <p>
                    {t(
                      "用「# 标题」开头，每行一项，空行分页。页数与段落数保持一致。可用指标、输入与输出、问题诊断或前后对照。关闭文案模型时保留原句。",
                      "Start with # and a heading, one fact per line. Use blank lines between slides and match the slide count. Turn off copy generation to keep your wording.",
                    )}
                  </p>
                  <pre>
                    {t(
                      "# 答复依据\n输入：脱敏问题\n推理：核对有效条款\n输出：附上出处的答复草稿\n\n# 复核工作量\n待核对：12 条\n已处理：8 条",
                      "# Evidence\nInput: Redacted question\nInference: Check valid terms\nOutput: Draft with citations\n\n# Review workload\nPending: 12\nReviewed: 8",
                    )}
                  </pre>
                </details>
              )}
              {!composition && finish}
            </div>
            {composition ? (
              <>
                <div className={styles.preview}>
                  <BriefPreview
                    input={brief}
                    composition={composition}
                    choose={chooseComposition}
                    theme={theme}
                    en={en}
                  />
                </div>
                <div className={`${styles.write} ${styles.finish}`}>
                  {finish}
                </div>
                <div className={`${styles.preview} ${styles.file}`}>
                  {existing}
                </div>
              </>
            ) : (
              <div className={styles.preview}>
                <div className={styles.row}>
                  <strong>{t("版式示例", "Layout example")}</strong>
                  <span>{styleName(theme, en)} · 16∶9</span>
                </div>
                <SlidePreview
                  slide={samplePage(en)}
                  theme={theme}
                  index={1}
                  total={5}
                  lang={lang}
                />
                {existing}
              </div>
            )}
          </div>
        ) : proposal ? (
          <div className={styles.panel}>
            <div className={styles.row}>
              <h2>{t("核对建议稿", "Review proposed changes")}</h2>
              <span>
                {proposal.changed.length}
                {t(" 页有变化", " changed slides")}
              </span>
            </div>
            <div className={styles.line}>
              {proposal.changed.map((i) => (
                <button
                  type="button"
                  aria-pressed={compareAt === i}
                  className={styles.secondary}
                  key={i}
                  onClick={() => compare(i)}
                >
                  {t("第 ", "Slide ")}
                  {i + 1}
                  {t(" 页", "")}
                </button>
              ))}
            </div>
            <div className={styles.pair}>
              {[deck, proposal.deck].map((d, j) => (
                <div key={j} className={styles.side}>
                  <strong>
                    {j ? t("建议稿", "Proposed") : t("当前稿", "Current")}
                  </strong>
                  <SlidePreview
                    slide={d.slides[compareAt]}
                    theme={d.theme}
                    brand={d.brand}
                    index={compareAt}
                    total={d.slides.length}
                    lang={lang}
                  />
                  <p>{d.slides[compareAt].source}</p>
                  <p>{d.slides[compareAt].notes}</p>
                </div>
              ))}
            </div>
            <div className={styles.line}>
              <button
                type="button"
                className={styles.primary}
                onClick={() => {
                  commit(proposal.deck, compareAt);
                  requestEdit("");
                  notify(
                    t(
                      "已采用，可撤销。",
                      "Changes applied. Undo is available.",
                    ),
                  );
                }}
              >
                {t("采用全部修改", "Apply all")}
              </button>
              {proposal.changed.length > 1 && (
                <button
                  type="button"
                  className={styles.secondary}
                  onClick={() => {
                    commit(
                      {
                        ...deck,
                        slides: deck.slides.map((s, i) =>
                          i === compareAt ? proposal.deck.slides[i] : s,
                        ),
                      },
                      compareAt,
                    );
                    notify(
                      t(
                        "仅采用本页，其他页保持原样。",
                        "Applied this page only.",
                      ),
                    );
                  }}
                >
                  {t("仅采用本页", "Apply this slide only")}
                </button>
              )}
              <button
                type="button"
                className={styles.ghost}
                onClick={() => {
                  propose(undefined);
                  notify(t("已保留原稿。", "Kept the original."));
                }}
              >
                {t("保留原稿", "Keep original")}
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className={styles.toolbar}>
              <input
                className={styles.title}
                aria-label={t("文稿名称", "Deck title")}
                maxLength={120}
                value={deck.title}
                onChange={(e) => commit({ ...deck, title: e.target.value })}
              />
              <div className={styles.line}>
                <button
                  type="button"
                  className={styles.ghost}
                  disabled={!past.length}
                  onClick={() => step(true)}
                >
                  {t("撤销", "Undo")}
                </button>
                <button
                  type="button"
                  className={styles.ghost}
                  disabled={!future.length}
                  onClick={() => step(false)}
                >
                  {t("重做", "Redo")}
                </button>
                <button
                  type="button"
                  className={styles.ghost}
                  onClick={() => {
                    setChoice(localChoice);
                    start(true);
                    check(false);
                    notify("");
                    fail("");
                  }}
                >
                  {tNew}
                </button>
                <button
                  type="button"
                  className={styles.secondary}
                  onClick={storeCopy}
                >
                  {t("保存工作稿", "Save working copy")}
                </button>
                <button
                  type="button"
                  disabled={!!busy}
                  ref={launch}
                  className={styles.secondary}
                  onClick={() => {
                    if (validate()) present(true);
                  }}
                >
                  {t("试讲与转场", "Rehearse & transitions")}
                </button>
                <button
                  type="button"
                  className={styles.secondary}
                  onClick={() => {
                    if (validate()) {
                      notes(false);
                      check(!showCheck);
                      fail("");
                    }
                  }}
                  aria-expanded={showCheck}
                >
                  {t("检查与导出", "Check & export")}
                </button>
                <button
                  type="button"
                  className={styles.primary}
                  title={t(
                    "下载可编辑文稿，保留页面出处，排除演讲备注",
                    "Download editable slides with visible sources and no speaker notes",
                  )}
                  onClick={() => exportDeck(false)}
                >
                  {t("一键导出 PPTX", "Quick export PPTX")}
                </button>
              </div>
            </div>
            {presenting && (
              <SlidesStage
                deck={deck}
                start={index}
                lang={lang}
                onExit={(at) => {
                  if (at !== index) select(at);
                  present(false);
                  requestAnimationFrame(() => launch.current?.focus());
                }}
                onEffect={(at, effect) => {
                  if (
                    deck.slides[at].locked ||
                    (deck.slides[at].transition ?? undefined) === effect
                  )
                    return;
                  const page = { ...deck.slides[at] };
                  if (effect) page.transition = effect;
                  else delete page.transition;
                  commit(
                    {
                      ...deck,
                      slides: deck.slides.map((s, i) => (i === at ? page : s)),
                    },
                    at,
                  );
                }}
              />
            )}
            {draft?.source && (
              <details
                className={styles.sources}
                data-review={!!(missing.length || craft?.flags.length)}
                open={!!(missing.length || craft?.flags.length) || undefined}
              >
                <summary>
                  {t(
                    "核对原始要求与材料",
                    "Check the original brief and sources",
                  )}
                </summary>
                {craft && (
                  <div className={styles.coverage}>
                    <strong>
                      {t("起稿时的原文引用", "Source references at generation")}
                    </strong>
                    {craft.covered.length > 0 && (
                      <span>
                        {t("已引用第 ", "Cited lines ")}
                        {lineNumbers(craft.covered)}
                        {t(" 行", "")}
                      </span>
                    )}
                    {missing.length > 0 && (
                      <span>
                        {t("第 ", "Lines ")}
                        {lineNumbers(missing)}
                        {t(
                          " 行未标注引用，请核查。",
                          " are uncited. Check the source.",
                        )}
                      </span>
                    )}
                    {craft.flags.map((tip, i) => (
                      <p key={i}>{tip}</p>
                    ))}
                  </div>
                )}
                {craft?.citations?.length ? (
                  <div className={styles.citations}>
                    {craft.citations.map(({ label, lines }, i) => (
                      <details key={i}>
                        <summary>
                          {label}
                          <span>
                            {t("原文第 ", "Lines ")}
                            {lineNumbers(lines)}
                            {t(" 行", "")}
                          </span>
                        </summary>
                        {lines.map((n) => (
                          <p key={n}>
                            <b>{n}</b>
                            {inputLines[n - 1]}
                          </p>
                        ))}
                      </details>
                    ))}
                  </div>
                ) : null}
                {notice !== draft.source.origin && <p>{draft.source.origin}</p>}
                <p>{draft.source.prompt}</p>
                {draft.source.material && (
                  <ol>
                    {inputLines.map((line, n) => (
                      <li key={n} data-missing={missingSet.has(n + 1)}>
                        {line || "—"}
                        {missingSet.has(n + 1) && (
                          <strong>{t("未引用", "Uncited")}</strong>
                        )}
                      </li>
                    ))}
                  </ol>
                )}
                <small>
                  {t(
                    "仅在当前会话保留原始输入。文件仅保存已写入页面的内容。",
                    "The original input stays in this session. Files contain only slide content.",
                  )}
                </small>
                <div>
                  <button
                    type="button"
                    className={styles.secondary}
                    onClick={() => {
                      if (!draft.source) return;
                      setBrief({
                        prompt: draft.source.prompt,
                        material: draft.source.material,
                      });
                      setComposition(draft.source.composition ?? null);
                      setCount(
                        draft.source.composition
                          ? 0
                          : Math.min(deck.slides.length, 16),
                      );
                      setTheme(deck.theme);
                      setChoice(localChoice);
                      check(false);
                      start(true);
                    }}
                    disabled={!!(brief.prompt || brief.material)}
                  >
                    {t("用原材料重新编排", "Reuse the original brief")}
                  </button>
                </div>
              </details>
            )}
            {warnings.length > 0 && (
              <details className={styles.warning}>
                <summary>
                  {t("材料处理提示", "Source notices")} · {warnings.length}
                </summary>
                <ul>
                  {warnings.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ul>
              </details>
            )}
            {showCheck && (
              <div className={styles.panel}>
                <h3>{t("交付前核对", "Before sharing")}</h3>
                {overflow >= 0 && (
                  <button
                    type="button"
                    className={styles.secondary}
                    onClick={() => {
                      select(overflow);
                      check(false);
                    }}
                  >
                    {t(
                      "第 " + (overflow + 1) + " 页图旁文字超出容量，去精简",
                      "Chart notes overflow on slide " +
                        (overflow + 1) +
                        ". Edit slide",
                    )}
                  </button>
                )}
                <p>
                  {t(
                    "出处将显示在页面上。已检查版面、数字出处和待核实表述。图表会附带可编辑数据表，分享前请核对数据、备注与配图元数据。",
                    "Sources appear on slides. Checks cover layout and wording. Charts include editable data. Check sources, notes and image metadata before sharing.",
                  )}
                </p>
                <div className={styles.line}>
                  {issues.length ? (
                    issues.map((x) => (
                      <button
                        type="button"
                        className={styles.secondary}
                        key={x.index}
                        onClick={() => {
                          select(x.index);
                          check(false);
                        }}
                      >
                        {x.index + 1} · {x.issues.join(" / ")}
                      </button>
                    ))
                  ) : (
                    <span>
                      {t(
                        "未发现常见问题，仍请核实原文。",
                        "No common issues flagged. Verify the sources.",
                      )}
                    </span>
                  )}
                </div>
                <div className={styles.row}>
                  <label className={styles.check}>
                    <input
                      type="checkbox"
                      checked={includeNotes}
                      onChange={(e) => notes(e.target.checked)}
                    />
                    {t(
                      "包含演讲备注（可能含内部信息）",
                      "Include speaker notes (may contain internal details)",
                    )}
                  </label>
                  <button
                    type="button"
                    className={styles.primary}
                    onClick={() => exportDeck(includeNotes)}
                  >
                    {t("下载可编辑 PPTX", "Download editable PPTX")}
                  </button>
                </div>
              </div>
            )}
            <div className={styles.row} ref={editorProvider}>
              <div className={styles.line}>
                <StylePicker
                  theme={currentTheme}
                  select={(next) => commit({ ...deck, theme: next })}
                  t={t}
                  disabled={anyLocked || !!deck.brand}
                />
                {anyLocked && (
                  <span className={styles.hint}>
                    {t(
                      "锁定页保留整稿配色",
                      "Unlock all slides to change theme",
                    )}
                  </span>
                )}
              </div>
              {modelControl}
            </div>
            <SlidesInspection
              iconReview={status.icon_review === true}
              deck={deck}
              index={index}
              lang={lang}
              goal={
                deck.slides.length === 1 ? draft?.source?.prompt : undefined
              }
              run={run}
              validate={validate}
              commit={commit}
              selectSlide={select}
              alert={fail}
              send={(route, data, signal) =>
                commercialRequest(base + "/" + route, token, post(data, signal))
              }
            />
            <SlidesEditor
              designGoal={
                deck.slides.length === 1 ? draft?.source?.prompt : undefined
              }
              deck={deck}
              index={index}
              lang={lang}
              disabled={!!busy}
              onChange={commit}
              onSelect={select}
              onInstructionChange={invalidateConsent}
              onRevise={(s) => generate("revise", s)}
            />
            <div className={styles.panel}>
              <div className={styles.row}>
                <h3>{t("整稿优化", "Refine the deck")}</h3>
                <button
                  type="button"
                  disabled={allLocked}
                  className={styles.secondary}
                  onClick={() =>
                    generate(
                      "beautify",
                      t(
                        "只调整构图，保留全部文字",
                        "Improve composition without changing copy",
                      ),
                    )
                  }
                >
                  {t("只美化版式", "Restyle only")}
                </button>
              </div>
              <div className={styles.line}>
                <textarea
                  aria-label={t("整稿修改要求", "Deck instructions")}
                  maxLength={1600}
                  disabled={allLocked}
                  value={feedback}
                  onChange={(e) => {
                    invalidateConsent();
                    requestEdit(e.target.value);
                  }}
                  placeholder={t(
                    "如，改成给业务负责人讲，精简要点，补充演讲提示。",
                    "Adapt for executives. Shorten points and add speaking cues.",
                  )}
                  rows={2}
                />
                <button
                  type="button"
                  className={styles.primary}
                  disabled={allLocked || needsApproval}
                  onClick={() =>
                    generate(
                      "rewrite",
                      feedback ||
                        t(
                          "精简表述并补充演讲提示",
                          "Tighten wording and add speaking cues",
                        ),
                    )
                  }
                >
                  {t("预览优化稿", "Preview edits")}
                </button>
              </div>
              {needsApproval && choice.verified && !allLocked && (
                <button
                  type="button"
                  className={styles.ghost}
                  onClick={focusApproval}
                >
                  {t("前往确认本次发送", "Review permission for this request")}
                </button>
              )}
              <small>
                {t(
                  "锁定页不会改写。建议稿经你确认后才替换当前内容。关闭页面前请保存工作稿，文件包含图片、来源及备注。",
                  "Locked pages stay unchanged. Review before applying. Save before closing. Working copies include pictures, sources and notes.",
                )}
              </small>
            </div>
          </>
        )}
      </fieldset>
    </div>
  );
}
