"use client";
import { useState } from "react";
import dynamic from "next/dynamic";
import type { ProjectProps } from "./project-tools";
import { canReview } from "./ui";
import { preferLanguage } from "./wave-links";
import styles from "./wave-lab.module.css";

export type ReviewProps = ProjectProps & { language: "zh" | "en" };
const loading = () => <p role="status">正在读取工作区… / Opening review…</p>;
const cases = {
  slides: dynamic<ReviewProps>(
    () => import("./slides-studio").then((m) => m.SlidesStudio),
    { loading },
  ),
  followupCheck: dynamic<ReviewProps>(
    () => import("./wave-sales").then((m) => m.WaveSales),
    { loading },
  ),
  tenderCheck: dynamic<ReviewProps>(
    () => import("./wave-bid").then((m) => m.WaveBid),
    { loading },
  ),
  deliveryCheck: dynamic<ReviewProps>(
    () => import("./wave-delivery").then((m) => m.WaveDelivery),
    { loading },
  ),
  evidenceCheck: dynamic<ReviewProps>(
    () => import("./wave-evidence").then((m) => m.WaveEvidence),
    { loading },
  ),
  coachCheck: dynamic<ReviewProps>(
    () => import("./wave-coach").then((m) => m.WaveCoach),
    { loading },
  ),
  partnerCheck: dynamic<ReviewProps>(
    () => import("./wave-partner").then((m) => m.WavePartner),
    { loading },
  ),
};
export function isReview(key: string): key is keyof typeof cases {
  return Object.hasOwn(cases, key);
}
export function WaveLab({
  section,
  ...props
}: ProjectProps & { section: keyof typeof cases }) {
  const [language, setLanguage] = useState<"zh" | "en">(() => {
    try {
      return sessionStorage.getItem("af.review.locale") === "en" ? "en" : "zh";
    } catch {
      return "zh";
    }
  });
  function switchLanguage() {
    const next = language === "zh" ? "en" : "zh";
    setLanguage(next);
    preferLanguage(next);
  }
  const Component = cases[section];
  if (!canReview(props.space.role))
    return (
      <p className="cu-panel" role="status">
        当前账号只有查看权限。请联系项目负责人核对参与范围。
      </p>
    );
  return (
    <div className={styles.root} lang={language === "en" ? "en" : "zh-CN"}>
      <div className={styles.bar}>
        <span>
          {section === "slides"
            ? language === "en"
              ? "Presentations"
              : "演示文稿"
            : language === "en"
              ? "Project review"
              : "项目核对"}
          　/　
          {props.opportunity.title}
        </span>
        <button
          type="button"
          className="cu-button cu-button-secondary"
          onClick={switchLanguage}
        >
          {language === "en" ? "简体中文" : "English"}
        </button>
      </div>
      <Component {...props} language={language} />
    </div>
  );
}
