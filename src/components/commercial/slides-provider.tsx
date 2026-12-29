"use client";

import type { ReactNode } from "react";
import styles from "./slides-studio.module.css";

export type SlideProvider = {
  id: string;
  label: string;
  model: string;
  requires_key: boolean;
};

// Page-local only. This must never be part of a draft, navigation or undo state.
export const localChoice = { id: "", key: "", verified: false, consent: false };
type Choice = typeof localChoice;

export function providerHeaders(provider: SlideProvider, choice: Choice) {
  return provider.requires_key
    ? { "X-Slides-Api-Key": choice.key.trim() }
    : undefined;
}

export function SlidesProvider({
  providers,
  provider,
  choice,
  change,
  probe,
  local,
  en,
}: {
  providers: SlideProvider[];
  provider?: SlideProvider;
  choice: Choice;
  change: (choice: Choice) => void;
  probe: () => void;
  local: ReactNode;
  en: boolean;
}) {
  const t = (zh: string, english: string) => (en ? english : zh);
  const keyNeeded = provider?.requires_key;
  return (
    <div className={styles.provider}>
      <div className={styles.providerHead}>
        <label>
          <span>{t("模型服务", "Model service")}</span>
          <select
            aria-label={t("模型服务", "Model service")}
            value={choice.id}
            onChange={(e) => change({ ...localChoice, id: e.target.value })}
          >
            <option value="">{t("本地处理", "Local processing")}</option>
            {providers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label} · {p.model}
              </option>
            ))}
          </select>
        </label>
        {provider && (
          <span
            className={styles.indicator}
            data-ok={choice.verified}
            role="status"
          >
            {choice.verified
              ? t("检测通过", "Verified")
              : t("待检测", "Not verified")}
          </span>
        )}
      </div>
      {!provider ? (
        local
      ) : (
        <>
          <div className={styles.connection}>
            {keyNeeded ? (
              <label className={styles.providerKey}>
                <span>{t("API 密钥", "API key")}</span>
                <input
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  autoCapitalize="none"
                  autoCorrect="off"
                  maxLength={4096}
                  value={choice.key}
                  placeholder={t("仅本次页面使用", "For this page only")}
                  onChange={(e) =>
                    change({
                      ...localChoice,
                      id: provider.id,
                      key: e.target.value,
                    })
                  }
                />
              </label>
            ) : (
              <span className={styles.hint}>
                {t(
                  "使用服务端已配置的凭据",
                  "Uses the configured server credential",
                )}
              </span>
            )}
            <button
              type="button"
              className={styles.secondary}
              onClick={probe}
              disabled={keyNeeded && !choice.key.trim()}
            >
              {choice.verified
                ? t("重新检测", "Test again")
                : t("检测模型", "Test model")}
            </button>
            {keyNeeded && choice.key && (
              <button
                type="button"
                className={styles.ghost}
                onClick={() => change({ ...localChoice, id: provider.id })}
              >
                {t("清除密钥", "Clear key")}
              </button>
            )}
          </div>
          <small>
            {keyNeeded &&
              t(
                "密钥经工作台后端转发，不写入工作稿。",
                "The workbench server forwards the key. It stays out of your draft. ",
              )}
            {t(
              "检测只发送示例文字。检测和生成可能产生费用。",
              "The test sends sample text only. Testing and generation may incur charges.",
            )}
          </small>
          {choice.verified && (
            <div className={styles.consent}>
              <p>
                {t(
                  "仅本次操作向所选模型发送要求或主题、待改页标题与正文，以及相关材料原文。讲稿备注、图片和原文件不会发给模型。",
                  "This request sends the brief or topic, selected slide titles and text, and relevant source excerpts to the selected model. Speaker notes, images and original files stay out of model requests.",
                )}
              </p>
              <label className={styles.check}>
                <input
                  type="checkbox"
                  checked={choice.consent}
                  onChange={(e) =>
                    change({ ...choice, consent: e.target.checked })
                  }
                />
                {t("同意本次发送", "Allow this request")}
              </label>
            </div>
          )}
        </>
      )}
    </div>
  );
}
