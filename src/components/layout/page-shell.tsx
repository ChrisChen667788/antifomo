"use client";

import type { ReactNode } from "react";
import { useAppPreferences } from "@/components/settings/app-preferences-provider";
import { classicLabels } from "./classic-labels";
import css from "./classic.module.css";

interface PageShellProps {
  title: string;
  description?: string;
  titleKey?: string;
  descriptionKey?: string;
  children: ReactNode;
}

export function PageShell({ title, description, titleKey, descriptionKey, children }: PageShellProps) {
  const { t, preferences } = useAppPreferences();
  const labels = classicLabels(preferences.language);
  const heading = titleKey === "page.feed.title" ? labels.feed : titleKey ? t(titleKey, title) : title;
  const hint =
    descriptionKey === "page.feed.description"
      ? labels.feedHint
      : descriptionKey
        ? t(descriptionKey, description)
        : description;
  return (
    <main className={css.page} id="classic-main" tabIndex={-1}>
      <div className={css.canvas}>
        <header className={css.heading}>
          <h1>{heading}</h1>
          {hint ? <p>{hint}</p> : null}
        </header>
        {children}
      </div>
    </main>
  );
}
