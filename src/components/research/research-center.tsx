"use client";

import Link from "next/link";
import { AppIcon } from "@/components/ui/app-icon";
import { useAppPreferences } from "@/components/settings/app-preferences-provider";
import { ResearchConsolePanel } from "@/components/research/research-console-panel";
import { ResearchCenterExperimentControlSection } from "@/components/research/research-center-experiment-control-section";
import { ResearchCenterLowQualityReviewSection } from "@/components/research/research-center-low-quality-review-section";
import { ResearchCenterSourceSettingsSection } from "@/components/research/research-center-source-settings-section";
import { ResearchCenterSidebarControls } from "@/components/research/research-center-sidebar-controls";
import { ResearchCenterReleaseReadinessSection } from "@/components/research/research-center-release-readiness-section";
import { ResearchCenterAssuranceSection } from "@/components/research/research-center-assurance-section";
import { ResearchCenterUpgradeDiagnosticsSection } from "@/components/research/research-center-upgrade-diagnostics-section";
import { ResearchIndustryKnowledgeRetrievalRankingSection } from "@/components/research/research-industry-knowledge-retrieval-ranking-section";
import { ResearchIndustryKnowledgeRetrievalAssuranceSection } from "@/components/research/research-industry-knowledge-retrieval-assurance-section";
import { ResearchIndustryKnowledgeRetrievalEvidenceOperationsSection } from "@/components/research/research-industry-knowledge-retrieval-evidence-operations-section";
import { ResearchCenterResultsSection } from "@/components/research/research-center-results-section";
import { ResearchCenterWatchlistSection } from "@/components/research/research-center-watchlist-section";
import { ResearchCenterWorkspaceSections } from "@/components/research/research-center-workspace-sections";
import { ResearchCenterMarkdownArchivesSection } from "@/components/research/research-center-markdown-archives-section";
import { useResearchCenterController } from "@/components/research/use-research-center-controller";
import { ClassicSection } from "@/components/layout/classic-section";
import { classicLabels } from "@/components/layout/classic-labels";

export function ResearchCenter() {
  const { t, preferences } = useAppPreferences();
  const labels = classicLabels(preferences.language);
  const controller = useResearchCenterController({ t });

  return (
    <div className="space-y-5">
      <section className="af-glass rounded-lg p-5">
        <div data-research-tools className="flex flex-wrap items-center gap-2">
          <a className="af-btn af-btn-primary" href="#research-results">
            <AppIcon name="density" width={16} />
            {labels.results}
          </a>
          <a className="af-btn af-btn-secondary" href="#research-filters">
            <AppIcon name="filter" width={16} />
            {labels.filters}
          </a>
          <Link href={controller.heroProps.compareHref} className="af-btn af-btn-secondary border px-4 py-2">
            <AppIcon name="compare" width={16} />
            {t("research.centerOpenCompare", "打开对比矩阵")}
          </Link>
          <Link href="/inbox" className="af-btn af-btn-secondary border px-4 py-2">
            <AppIcon name="inbox" width={16} />
            {t("nav.inbox", "解决方案智囊")}
          </Link>
        </div>

        <details className="mt-4 text-sm">
          <summary className="font-medium text-[var(--af-text-secondary)]">
            {t("research.centerSourceToggle", "公开源")} · {controller.sourceSettingsSectionProps.sourceError ? "—" : controller.heroProps.enabledSourceCount}
          </summary>
          <ResearchCenterSourceSettingsSection {...controller.sourceSettingsSectionProps} />
        </details>

        <div data-summary-strip aria-busy={controller.resultsSectionProps.loading} className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
          {controller.heroProps.overviewStats.map((stat) => (
            <div key={stat.label} className="px-3 py-1">
              <p className="text-xs text-[var(--af-text-secondary)]">{stat.label}</p>
              <p className="mt-1 text-xl font-semibold tabular-nums text-[var(--af-text-primary)]">
                {controller.resultsSectionProps.error || controller.resultsSectionProps.loading ? "—" : stat.value}
              </p>
            </div>
          ))}
        </div>
      </section>

      <ResearchConsolePanel {...controller.consolePanelProps} />

      <div className="grid min-w-0 gap-5 xl:grid-cols-[300px_minmax(0,1fr)]">
        <aside id="research-filters" tabIndex={-1} className="min-w-0 space-y-4 xl:self-start">
          <ResearchCenterSidebarControls {...controller.sidebarControlsProps} />

          <ClassicSection label={t("research.markdownArchiveKicker", "历史归档")} hint={controller.markdownArchivesSectionProps.visibleMarkdownArchives.length}>
            <ResearchCenterMarkdownArchivesSection {...controller.markdownArchivesSectionProps} />
          </ClassicSection>
          <ClassicSection label={[
            t("research.compareSnapshotTitle", "已保存对比"),
            t("research.centerSavedViewsTitle", "保存视图"),
            t("research.centerTrackingKicker", "长期专题"),
          ].join(" · ")}>
            <ResearchCenterWorkspaceSections {...controller.workspaceSectionsProps} />
          </ClassicSection>
          <ClassicSection label="报告复核" hint={controller.lowQualityReviewSectionProps.lowQualityQueue?.flagged_reports}>
            <ResearchCenterLowQualityReviewSection {...controller.lowQualityReviewSectionProps} />
          </ClassicSection>
          <ClassicSection label={t("research.watchlistTitle", "长期监控")} hint={controller.watchlistSectionProps.watchlists.length}>
            <ResearchCenterWatchlistSection {...controller.watchlistSectionProps} />
          </ClassicSection>
        </aside>

        <div id="research-results" tabIndex={-1} className="min-w-0">
          <ResearchCenterResultsSection {...controller.resultsSectionProps} />
        </div>
      </div>
      <details className="af-glass p-4">
        <summary className="font-semibold">{labels.diagnostics}</summary>
        <ResearchCenterReleaseReadinessSection t={t} />
        <ResearchCenterAssuranceSection t={t} />
        <ResearchCenterUpgradeDiagnosticsSection t={t} />
        <ResearchCenterExperimentControlSection {...controller.experimentControlSectionProps} />
      </details>
      <details className="af-glass space-y-4 p-4">
        <summary className="font-semibold">{labels.ranking}</summary>
        <ResearchIndustryKnowledgeRetrievalRankingSection t={t} />
        <ResearchIndustryKnowledgeRetrievalAssuranceSection t={t} />
        <ResearchIndustryKnowledgeRetrievalEvidenceOperationsSection t={t} />
      </details>
    </div>
  );
}
