"use client";

import { useRouter } from "next/navigation";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { AppIcon } from "@/components/ui/app-icon";
import { ExternalLinkActions, normalizeExternalUrl } from "@/components/ui/external-link-actions";
import {
  createResearchMarkdownArchive,
  createResearchCompareSnapshot,
  getResearchCompareSnapshot,
  getResearchOfflineEvaluation,
  listKnowledgeEntries,
  type ApiKnowledgeEntry,
  type ApiResearchCompareSnapshotDetail,
  type ApiResearchOfflineEvaluation,
} from "@/lib/api";
import {
  buildResearchCompareExecBrief,
  buildResearchCompareExecBriefFilename,
  buildResearchCompareExportFilename,
  buildResearchCompareMarkdown,
  buildResearchComparePdfFilename,
  buildResearchComparePlainText,
  buildResearchCompareRows,
  summarizeResearchCompareEvidence,
  summarizeResearchCompareSectionDiagnostics,
  type ResearchCompareRow,
  type ResearchCompareRole,
} from "@/lib/research-compare";
import { buildSimplePdfFromText, triggerFileDownload } from "@/lib/research-delivery-export";
import { useAppPreferences } from "@/components/settings/app-preferences-provider";

type CompareRoleFilter = "all" | ResearchCompareRole;

function sourceTierLabel(tier: "official" | "media" | "aggregate", t: (key: string, fallback: string) => string) {
  if (tier === "official") return t("research.sourceOfficial", "官方源");
  if (tier === "aggregate") return t("research.sourceAggregate", "聚合源");
  return t("research.sourceMedia", "媒体源");
}

function diffStatusTone(status: string) {
  if (status === "aligned") return "af-chip af-chip-success";
  if (status === "expanded") return "af-chip af-chip-info";
  if (status === "trimmed") return "af-chip af-chip-warning";
  if (status === "mixed") return "af-chip af-chip-danger";
  return "af-chip";
}

function diffStatusLabel(status: string, t: (key: string, fallback: string) => string) {
  if (status === "aligned") return t("research.compareSnapshotDiffAligned", "主线一致");
  if (status === "expanded") return t("research.compareSnapshotDiffExpanded", "当前扩展");
  if (status === "trimmed") return t("research.compareSnapshotDiffTrimmed", "当前收敛");
  if (status === "mixed") return t("research.compareSnapshotDiffMixed", "双向差异");
  return t("research.compareSnapshotDiffUnavailable", "无法比较");
}

function offlineStatusTone(status: string) {
  if (status === "good") return "af-chip af-chip-success";
  if (status === "watch") return "af-chip af-chip-warning";
  return "af-chip af-chip-danger";
}

function offlineStatusLabel(status: string) {
  if (status === "good") return "达标";
  if (status === "watch") return "观察";
  return "偏弱";
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function asPositiveNumber(value: unknown): number {
  const parsed = Number(value || 0);
  return Number.isFinite(parsed) && parsed > 0 ? Math.round(parsed) : 0;
}

function asStringList(value: unknown, limit = 8): string[] {
  return Array.isArray(value)
    ? value
        .map((item) => String(item || "").trim())
        .filter(Boolean)
        .filter((item, index, list) => list.indexOf(item) === index)
        .slice(0, limit)
    : [];
}

function asCleanString(value: unknown): string {
  return String(value || "").trim();
}

function formatSnapshotMetadataTime(value: string | null): string {
  if (!value) {
    return "";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed.toLocaleString();
}

function parseSnapshotOfflineEvaluation(metadata: Record<string, unknown> | null | undefined): ApiResearchOfflineEvaluation | null {
  const summary = asRecord(asRecord(metadata).offline_evaluation_snapshot);
  if (!Object.keys(summary).length) {
    return null;
  }
  const metrics = Array.isArray(summary.metrics)
    ? summary.metrics
        .map((metric) => {
          const record = asRecord(metric);
          const key = String(record.key || "").trim();
          const label = String(record.label || "").trim();
          if (!key && !label) {
            return null;
          }
          return {
            key: key || label,
            label: label || key,
            numerator: asPositiveNumber(record.numerator),
            denominator: asPositiveNumber(record.denominator),
            rate: Number(record.rate || 0),
            percent: asPositiveNumber(record.percent),
            benchmark: Number(record.benchmark || 0),
            status: String(record.status || "bad"),
            summary: String(record.summary || "").trim(),
          };
        })
        .filter((metric): metric is ApiResearchOfflineEvaluation["metrics"][number] => Boolean(metric))
    : [];
  return {
    generated_at: String(summary.generated_at || new Date().toISOString()),
    total_reports: asPositiveNumber(summary.total_reports),
    evaluated_reports: asPositiveNumber(summary.evaluated_reports),
    invalid_payloads: asPositiveNumber(summary.invalid_payloads),
    metrics,
    weakest_reports: Array.isArray(summary.weakest_reports)
      ? summary.weakest_reports
          .map((item) => {
            const record = asRecord(item);
            const deliveryQualityStatus: ApiResearchOfflineEvaluation["weakest_reports"][number]["delivery_quality_status"] =
              record.delivery_quality_status === "pass" || record.delivery_quality_status === "fail"
                ? record.delivery_quality_status
                : "watch";
            return {
              entry_id: String(record.entry_id || ""),
              entry_title: String(record.entry_title || ""),
              report_title: String(record.report_title || ""),
              keyword: String(record.keyword || ""),
              weakness_score: asPositiveNumber(record.weakness_score),
              retrieval_hit: Boolean(record.retrieval_hit),
              supported_target_accounts: asPositiveNumber(record.supported_target_accounts),
              unsupported_target_accounts: asPositiveNumber(record.unsupported_target_accounts),
              unsupported_targets: asStringList(record.unsupported_targets, 6),
              quota_passed_section_count: asPositiveNumber(record.quota_passed_section_count),
              quota_total_section_count: asPositiveNumber(record.quota_total_section_count),
              failing_sections: asStringList(record.failing_sections, 6),
              official_source_ratio: Number(record.official_source_ratio || 0),
              strict_match_ratio: Number(record.strict_match_ratio || 0),
              retrieval_quality: String(record.retrieval_quality || "low"),
              solution_delivery_quality_score: asPositiveNumber(record.solution_delivery_quality_score),
              project_proposal_quality_score: asPositiveNumber(record.project_proposal_quality_score),
              delivery_quality_status: deliveryQualityStatus,
              delivery_missing_axes: asStringList(record.delivery_missing_axes, 6),
            };
          })
          .filter((item) => item.entry_id || item.entry_title || item.report_title)
      : [],
    summary_lines: asStringList(summary.summary_lines, 6),
  };
}

function parseSnapshotSectionDiagnosticsSummary(
  metadata: Record<string, unknown> | null | undefined,
): ReturnType<typeof summarizeResearchCompareSectionDiagnostics> | null {
  const summary = asRecord(asRecord(metadata).section_diagnostics_summary);
  if (!Object.keys(summary).length) {
    return null;
  }
  return {
    sourceReportCount: asPositiveNumber(summary.sourceReportCount ?? summary.source_report_count),
    weakSectionCount: asPositiveNumber(summary.weakSectionCount ?? summary.weak_section_count),
    quotaRiskSectionCount: asPositiveNumber(summary.quotaRiskSectionCount ?? summary.quota_risk_section_count),
    contradictionSectionCount: asPositiveNumber(summary.contradictionSectionCount ?? summary.contradiction_section_count),
    highlightedSections: asStringList(summary.highlightedSections ?? summary.highlighted_sections, 8),
  };
}

function sortEntries(items: ApiKnowledgeEntry[]): ApiKnowledgeEntry[] {
  return [...items].sort((left, right) => {
    const leftTime = new Date(left.updated_at || left.created_at).getTime();
    const rightTime = new Date(right.updated_at || right.created_at).getTime();
    return rightTime - leftTime;
  });
}

function serializeSnapshotRows(rows: ResearchCompareRow[]): Array<Record<string, unknown>> {
  return rows.map((row) => ({
    ...row,
    targetDepartments: [...row.targetDepartments],
    publicContacts: [...row.publicContacts],
    candidateProfileCompanies: [...row.candidateProfileCompanies],
    candidateProfileSourceLabels: [...row.candidateProfileSourceLabels],
    partnerHighlights: [...row.partnerHighlights],
    competitorHighlights: [...row.competitorHighlights],
    benchmarkCases: [...row.benchmarkCases],
    evidenceLinks: row.evidenceLinks.map((item) => ({ ...item })),
  }));
}

export function ResearchCompareMatrix({
  initialQuery = "",
  initialRegion = "",
  initialIndustry = "",
  initialSnapshotId = "",
  initialTopicId = "",
}: {
  initialQuery?: string;
  initialRegion?: string;
  initialIndustry?: string;
  initialSnapshotId?: string;
  initialTopicId?: string;
}) {
  const router = useRouter();
  const { t } = useAppPreferences();
  const [entries, setEntries] = useState<ApiKnowledgeEntry[]>([]);
  const [listError, setListError] = useState(false);
  const [reload, retry] = useState(0);
  const [loadedQuery, setLoadedQuery] = useState<string | null>(null);
  const [query, setQuery] = useState(initialQuery);
  const [regionFilter, setRegionFilter] = useState(initialRegion);
  const [industryFilter, setIndustryFilter] = useState(initialIndustry);
  const [roleFilter, setRoleFilter] = useState<CompareRoleFilter>("all");
  const [statusNotice, setStatusNotice] = useState("");
  const [statusTone, setStatusTone] = useState<"success" | "error">("success");
  const [snapshotDetail, setSnapshotDetail] = useState<ApiResearchCompareSnapshotDetail | null>(null);
  const [offlineEvaluation, setOfflineEvaluation] = useState<ApiResearchOfflineEvaluation | null>(null);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const [snapshotError, setSnapshotError] = useState("");
  const [savingSnapshot, setSavingSnapshot] = useState(false);
  const [archivingMarkdown, setArchivingMarkdown] = useState(false);
  const loading = loadedQuery !== initialQuery || snapshotLoading;

  useEffect(() => {
    let active = true;
    listKnowledgeEntries(80, {
      sourceDomain: "research.report",
      query: initialQuery || undefined,
    })
      .then((response) => {
        if (!active) return;
        setListError(false);
        setEntries(sortEntries(response.items || []));
      })
      .catch(() => {
        if (!active) return;
        setListError(true);
        setEntries([]);
      })
      .finally(() => {
        if (!active) return;
        setLoadedQuery(initialQuery);
      });
    return () => {
      active = false;
    };
  }, [initialQuery, reload]);

  useEffect(() => {
    let active = true;
    getResearchOfflineEvaluation(6)
      .then((evaluation) => {
        if (!active) return;
        setOfflineEvaluation(evaluation);
      })
      .catch(() => {
        if (!active) return;
        setOfflineEvaluation(null);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!initialSnapshotId) {
      setSnapshotDetail(null);
      setSnapshotError("");
      return;
    }
    let active = true;
    setSnapshotLoading(true);
    setSnapshotError("");
    getResearchCompareSnapshot(initialSnapshotId)
      .then((snapshot) => {
        if (!active) return;
        setSnapshotDetail(snapshot);
        setQuery(snapshot.query || "");
        setRegionFilter(snapshot.region_filter || "");
        setIndustryFilter(snapshot.industry_filter || "");
        setRoleFilter(snapshot.role_filter || "all");
      })
      .catch(() => {
        if (!active) return;
        setSnapshotDetail(null);
        setSnapshotError(t("research.compareSnapshotLoadFailed", "保存的对比加载失败，请返回工作台重试"));
      })
      .finally(() => {
        if (!active) return;
        setSnapshotLoading(false);
      });
    return () => {
      active = false;
    };
  }, [initialSnapshotId, t]);

  const rows = useMemo<ResearchCompareRow[]>(
    () => (snapshotDetail?.rows as ResearchCompareRow[] | undefined) || buildResearchCompareRows(entries),
    [entries, snapshotDetail],
  );
  const regionOptions = useMemo(
    () => ["", ...new Set(rows.map((row) => row.region).filter(Boolean))],
    [rows],
  );
  const industryOptions = useMemo(
    () => ["", ...new Set(rows.map((row) => row.industry).filter(Boolean))],
    [rows],
  );

  const visibleRows = useMemo(
    () =>
      rows.filter((row) => {
        if (roleFilter !== "all" && row.role !== roleFilter) return false;
        if (regionFilter && row.region !== regionFilter) return false;
        if (industryFilter && row.industry !== industryFilter) return false;
        if (query) {
          const haystack = [
            row.name,
            row.clue,
            row.keyword,
            row.sourceEntryTitle,
            ...(row.targetDepartments || []),
            ...(row.publicContacts || []),
            ...(row.competitorHighlights || []),
            ...(row.partnerHighlights || []),
            ...(row.benchmarkCases || []),
          ]
            .join(" ")
            .toLowerCase();
          if (!haystack.includes(query.toLowerCase())) return false;
        }
        return true;
      }),
    [rows, roleFilter, regionFilter, industryFilter, query],
  );
  const evidenceSummary = useMemo(() => summarizeResearchCompareEvidence(visibleRows), [visibleRows]);
  const derivedSectionDiagnosticsSummary = useMemo(
    () => summarizeResearchCompareSectionDiagnostics(visibleRows),
    [visibleRows],
  );
  const snapshotOfflineEvaluation = useMemo(
    () => parseSnapshotOfflineEvaluation(snapshotDetail?.metadata_payload),
    [snapshotDetail],
  );
  const snapshotSectionDiagnosticsSummary = useMemo(
    () => parseSnapshotSectionDiagnosticsSummary(snapshotDetail?.metadata_payload),
    [snapshotDetail],
  );
  const snapshotMetadata = useMemo(() => asRecord(snapshotDetail?.metadata_payload), [snapshotDetail]);
  const snapshotMetadataOrigin = asCleanString(snapshotMetadata.snapshot_metadata_origin);
  const snapshotMetadataBackfilledAt = asCleanString(snapshotMetadata.snapshot_metadata_backfilled_at) || null;
  const snapshotMetadataBackfilledAtLabel = formatSnapshotMetadataTime(snapshotMetadataBackfilledAt);
  const isLegacyBackfilledSnapshot = snapshotMetadataOrigin === "legacy_backfill";
  const effectiveOfflineEvaluation = snapshotOfflineEvaluation || offlineEvaluation;
  const effectiveSectionDiagnosticsSummary = snapshotSectionDiagnosticsSummary || derivedSectionDiagnosticsSummary;
  const hasFrozenSnapshotMetadata = Boolean(snapshotOfflineEvaluation || snapshotSectionDiagnosticsSummary);

  const roleStats = useMemo(
    () =>
      ["甲方", "中标方", "竞品", "伙伴"].map((role) => ({
        role,
        count: rows.filter((row) => row.role === role).length,
      })),
    [rows],
  );

  const activeTopicId = snapshotDetail?.tracking_topic_id || initialTopicId || "";
  const liveCompareHref = useMemo(() => {
    const params = new URLSearchParams();
    if (query.trim()) params.set("query", query.trim());
    if (regionFilter) params.set("region", regionFilter);
    if (industryFilter) params.set("industry", industryFilter);
    if (activeTopicId) params.set("topicId", activeTopicId);
    const queryString = params.toString();
    return queryString ? `/research/compare?${queryString}` : "/research/compare";
  }, [activeTopicId, industryFilter, query, regionFilter]);

  const buildExportBundle = (generatedAt: Date) => {
    const exportOptions = {
      query,
      region: regionFilter,
      industry: industryFilter,
      role: roleFilter,
      generatedAt,
      snapshotName: snapshotDetail?.name,
      linkedVersionTitle: snapshotDetail?.report_version_title || undefined,
      linkedVersionRefreshedAt: snapshotDetail?.report_version_refreshed_at || null,
      linkedDiff: snapshotDetail?.linked_report_diff || null,
      offlineEvaluation: effectiveOfflineEvaluation,
      hasFrozenSnapshotMetadata,
      snapshotMetadataOrigin,
      snapshotMetadataBackfilledAt,
    };
    return {
      markdownFilename: buildResearchCompareExportFilename(exportOptions),
      pdfFilename: buildResearchComparePdfFilename(exportOptions),
      execBriefFilename: buildResearchCompareExecBriefFilename(exportOptions),
      markdown: buildResearchCompareMarkdown(visibleRows, exportOptions),
      plainText: buildResearchComparePlainText(visibleRows, exportOptions),
      execBrief: buildResearchCompareExecBrief(visibleRows, exportOptions),
      evidenceSummary,
      sectionDiagnosticsSummary: effectiveSectionDiagnosticsSummary,
      offlineEvaluationSnapshot: effectiveOfflineEvaluation,
    };
  };

  const handleExportMarkdown = () => {
    const generatedAt = new Date();
    const bundle = buildExportBundle(generatedAt);
    triggerFileDownload(bundle.markdownFilename, bundle.markdown, "text/markdown;charset=utf-8");
    setStatusTone("success");
    setStatusNotice(t("research.compareExported", "对比原文已导出"));
  };

  const handleExportPdf = () => {
    const generatedAt = new Date();
    const bundle = buildExportBundle(generatedAt);
    triggerFileDownload(bundle.pdfFilename, buildSimplePdfFromText(bundle.plainText), "application/pdf");
    setStatusTone("success");
    setStatusNotice(t("research.comparePdfExported", "对比矩阵 PDF 已导出"));
  };

  const handleExportExecBrief = () => {
    const generatedAt = new Date();
    const bundle = buildExportBundle(generatedAt);
    triggerFileDownload(bundle.execBriefFilename, bundle.execBrief, "text/markdown;charset=utf-8");
    setStatusTone("success");
    setStatusNotice(t("research.compareExecBriefExported", "对比简报已导出"));
  };

  const handleArchiveMarkdown = async () => {
    if (!visibleRows.length) return;
    const generatedAt = new Date();
    const bundle = buildExportBundle(generatedAt);
    const defaultName = snapshotDetail?.name
      ? `${snapshotDetail.name} · 历史归档`
      : `${query.trim() || "对比矩阵"} · 历史归档`;
    const name = window.prompt(
      t("research.compareArchivePrompt", "输入一个归档名称，便于在商机情报中心回看"),
      defaultName,
    )?.trim();
    if (!name) return;
    const summary =
      snapshotDetail?.summary ||
      snapshotDetail?.linked_report_diff?.summary_lines?.[0] ||
      `${visibleRows.length} 个实体，覆盖 ${
        ["甲方", "中标方", "竞品", "伙伴"].filter((role) => visibleRows.some((row) => row.role === role)).join(" / ") || "当前筛选角色"
      }`;
    setArchivingMarkdown(true);
    try {
      const saved = await createResearchMarkdownArchive({
        archive_kind: "compare_markdown",
        name,
        filename: bundle.markdownFilename,
        query: query.trim(),
        region_filter: regionFilter,
        industry_filter: industryFilter,
        tracking_topic_id: activeTopicId || undefined,
        compare_snapshot_id: snapshotDetail?.id || undefined,
        report_version_id: snapshotDetail?.report_version_id || undefined,
        summary,
        content: bundle.markdown,
        metadata_payload: {
          row_count: visibleRows.length,
          role_filter: roleFilter,
          snapshot_name: snapshotDetail?.name || "",
          linked_report_diff_status: snapshotDetail?.linked_report_diff?.status || "unavailable",
          evidence_appendix_summary: bundle.evidenceSummary,
          section_diagnostics_summary: bundle.sectionDiagnosticsSummary,
          offline_evaluation_snapshot: bundle.offlineEvaluationSnapshot || {},
          snapshot_metadata_origin: snapshotMetadataOrigin,
          snapshot_metadata_backfilled_at: snapshotMetadataBackfilledAt,
        },
      });
      setStatusTone("success");
      setStatusNotice(t("research.compareArchiveSaved", `已保存历史归档：${saved.name}`));
    } catch {
      setStatusTone("error");
      setStatusNotice(t("research.compareArchiveSaveFailed", "保存历史归档失败，请稍后重试"));
    } finally {
      setArchivingMarkdown(false);
    }
  };

  const handleSaveSnapshot = async () => {
    if (!visibleRows.length) return;
    const defaultName = `${query.trim() || snapshotDetail?.name || "对比矩阵"} · ${new Date().toLocaleDateString()}`;
    const name = window.prompt(
      t("research.compareSnapshotPrompt", "输入一个名称，便于后续回访"),
      defaultName,
    )?.trim();
    if (!name) return;
    setSavingSnapshot(true);
    try {
      const savedAt = new Date().toISOString();
      const saved = await createResearchCompareSnapshot({
        name,
        query: query.trim(),
        region_filter: regionFilter,
        industry_filter: industryFilter,
        role_filter: roleFilter,
        tracking_topic_id: activeTopicId || undefined,
        summary: `${visibleRows.length} 个实体，覆盖 ${
          ["甲方", "中标方", "竞品", "伙伴"]
            .filter((role) => visibleRows.some((row) => row.role === role))
            .join(" / ") || "当前筛选角色"
        }`,
        rows: serializeSnapshotRows(visibleRows),
        metadata_payload: {
          evidence_appendix_summary: evidenceSummary,
          section_diagnostics_summary: derivedSectionDiagnosticsSummary,
          offline_evaluation_snapshot: offlineEvaluation || {},
          snapshot_metadata_origin: "saved",
          snapshot_metadata_saved_at: savedAt,
        },
      });
      setStatusTone("success");
      setStatusNotice(t("research.compareSnapshotSaved", `已保存对比：${saved.name}`));
      const params = new URLSearchParams({ snapshot: saved.id });
      if (activeTopicId) params.set("topicId", activeTopicId);
      router.replace(`/research/compare?${params.toString()}`);
    } catch {
      setStatusTone("error");
      setStatusNotice(t("research.compareSnapshotSaveFailed", "保存对比失败，请稍后重试"));
    } finally {
      setSavingSnapshot(false);
    }
  };

  return (
    <div className="space-y-5">
      {snapshotDetail ? (
        <section className="af-glass rounded-[30px] p-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="max-w-3xl">
              <p className="af-kicker">{t("research.compareSnapshotKicker", "已保存对比")}</p>
              <h3 className="mt-2 text-xl font-semibold text-[var(--af-text-primary)]">{snapshotDetail.name}</h3>
              <p className="mt-2 text-sm leading-6 text-[var(--af-text-tertiary)]">
                {snapshotDetail.summary || t("research.compareSnapshotDesc", "当前查看的是已保存结果。")}
              </p>
              <div className="mt-3 flex flex-wrap gap-2 text-xs">
                <span className="rounded-full af-chip px-2.5 py-1 ">
                  {t("research.compareSnapshotRows", "实体数")} · {snapshotDetail.row_count}
                </span>
                <span className="rounded-full af-chip px-2.5 py-1 ">
                  {t("research.compareSnapshotSources", "来源研报")} · {snapshotDetail.source_entry_count}
                </span>
                <span className="rounded-full af-chip px-2.5 py-1 ">
                  {t("research.compareUpdated", "更新")} · {new Date(snapshotDetail.updated_at).toLocaleString()}
                </span>
                {snapshotDetail.tracking_topic_name ? (
                  <span className="rounded-full af-chip af-chip-info px-2.5 py-1 ">
                    {t("research.compareSnapshotTopic", "关联专题")} · {snapshotDetail.tracking_topic_name}
                  </span>
                ) : null}
                {snapshotDetail.report_version_title ? (
                  <span className="rounded-full af-chip af-chip-warning px-2.5 py-1 ">
                    {t("research.compareSnapshotVersion", "关联版本")} · {snapshotDetail.report_version_title}
                  </span>
                ) : null}
                {isLegacyBackfilledSnapshot ? (
                  <span className="rounded-full af-chip af-chip-warning px-2.5 py-1 ">
                    历史结果已更新
                  </span>
                ) : hasFrozenSnapshotMetadata ? (
                  <span className="rounded-full af-chip af-chip-success px-2.5 py-1 ">
                    结果已固定
                  </span>
                ) : null}
              </div>
              {isLegacyBackfilledSnapshot ? (
                <div className="mt-4 rounded-[22px] af-state-panel-warning px-4 py-3 text-sm leading-6 text-[var(--af-warning)]">
                  历史结果已补齐必要信息，已
                  {snapshotMetadataBackfilledAtLabel ? `于 ${snapshotMetadataBackfilledAtLabel} ` : ""}
                  完成复核；当前页面和导出文件都会使用这份结果。
                </div>
              ) : null}
            </div>
            <div className="flex flex-wrap gap-3">
              <Link href={liveCompareHref} className="af-btn af-btn-secondary border px-4 py-2 text-sm">
                {t("research.compareOpenLive", "查看实时结果")}
              </Link>
              {snapshotDetail.tracking_topic_id ? (
                <Link href={`/research/topics/${snapshotDetail.tracking_topic_id}`} className="af-btn af-btn-secondary border px-4 py-2 text-sm">
                  {t("research.openTopicWorkspace", "专题工作台")}
                </Link>
              ) : null}
            </div>
          </div>
        </section>
      ) : null}

      {snapshotDetail?.linked_report_diff && snapshotDetail.linked_report_diff.status !== "unavailable" ? (
        <section className="af-glass rounded-[30px] p-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="max-w-3xl">
              <p className="af-kicker">{t("research.compareSnapshotDiffKicker", "关联版本变化")}</p>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <h3 className="text-xl font-semibold text-[var(--af-text-primary)]">{snapshotDetail.linked_report_diff.headline}</h3>
                <span className={`rounded-full px-2.5 py-1 text-xs ${diffStatusTone(snapshotDetail.linked_report_diff.status)}`}>
                  {diffStatusLabel(snapshotDetail.linked_report_diff.status, t)}
                </span>
              </div>
              <ul className="mt-4 space-y-2 text-sm leading-6 text-[var(--af-text-secondary)]">
                {snapshotDetail.linked_report_diff.summary_lines.map((line) => (
                  <li key={line} className="flex gap-2">
                    <span className="mt-[7px] h-1.5 w-1.5 rounded-full bg-[var(--af-info)]" />
                    <span>{line}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
          {snapshotDetail.linked_report_diff.axes.length ? (
            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
              {snapshotDetail.linked_report_diff.axes.map((axis) => (
                <article key={axis.key} className="rounded-[22px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-sm font-semibold text-[var(--af-text-primary)]">{axis.label}</p>
                    <span className="rounded-full af-chip px-2.5 py-1 text-xs ">
                      当前 {axis.snapshot_count} · 版本 {axis.linked_count}
                    </span>
                  </div>
                  <div className="mt-3 space-y-2 text-xs leading-5 text-[var(--af-text-tertiary)]">
                    <p>
                      当前独有：{axis.snapshot_only.length ? axis.snapshot_only.join(" / ") : "无"}
                    </p>
                    <p>
                      关联版本独有：{axis.linked_only.length ? axis.linked_only.join(" / ") : "无"}
                    </p>
                    <p>重合：{axis.overlap_count}</p>
                  </div>
                </article>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}

      <section className="af-glass rounded-[34px] p-5 md:p-7">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <h2 className="text-base font-semibold" aria-live="polite">
            {loading ? t("common.loading", "加载中") : listError && !snapshotDetail
              ? t("research.compareUnavailable", "研报读取失败")
              : t("research.compareMatches", "符合条件") + " · " + visibleRows.length + " / " + rows.length}
          </h2>
          <div className="flex flex-wrap gap-2">
            {visibleRows.length > 0 && <>
            <button
              type="button"
              onClick={() => void handleSaveSnapshot()}
              disabled={!visibleRows.length || savingSnapshot}
              className="af-btn af-btn-secondary border px-4 py-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {savingSnapshot
                ? t("research.compareSavingSnapshot", "保存中...")
                : t("research.compareSaveSnapshot", "保存对比")}
            </button>
            <button
              type="button"
              onClick={() => void handleArchiveMarkdown()}
              disabled={!visibleRows.length || archivingMarkdown}
              className="af-btn af-btn-secondary border px-4 py-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {archivingMarkdown
                ? t("research.compareArchiving", "归档中...")
                : t("research.compareArchiveMarkdown", "保存到历史归档")}
            </button>
            <button
              type="button"
              onClick={handleExportMarkdown}
              disabled={!visibleRows.length}
              className="af-btn af-btn-secondary border px-4 py-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {t("research.compareExport", "导出原文")}
            </button>
            <button
              type="button"
              onClick={handleExportPdf}
              disabled={!visibleRows.length}
              className="af-btn af-btn-secondary border px-4 py-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {t("research.compareExportPdf", "导出 PDF")}
            </button>
            <button
              type="button"
              onClick={handleExportExecBrief}
              disabled={!visibleRows.length}
              className="af-btn af-btn-secondary border px-4 py-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {t("research.compareExportExecBrief", "导出简报")}
            </button>
            </>}
            <Link href="/research" className="af-btn af-btn-secondary border px-4 py-2">
              {t("research.compareBack", "返回商机情报中心")}
            </Link>
          </div>
        </div>
        {isLegacyBackfilledSnapshot ? (
          <div className="mt-5 rounded-[24px] af-state-panel-warning p-4 text-sm leading-6 text-[var(--af-warning)]">
            导出文件会使用当前展示的结果。
          </div>
        ) : null}
        {rows.length > 0 && <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {roleStats.map((item) => (
            <button key={item.role} type="button"
              className="af-btn af-btn-secondary flex items-center justify-between gap-2 border px-3 py-2 tabular-nums aria-pressed:ring-2"
              aria-pressed={roleFilter === item.role}
              onClick={() => setRoleFilter(roleFilter === item.role ? "all" : item.role as CompareRoleFilter)}>
              <span>{item.role}</span><b>{item.count}</b>
            </button>
          ))}
        </div>}
        <details className="mt-3 border-t border-[var(--af-border-subtle)]">
          <summary className="cursor-pointer py-3 text-sm font-medium">{t("research.compareQuality", "查看研报质量与评估依据")}</summary>
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          <article className="rounded-[26px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-5 shadow-[var(--af-shadow-soft)]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-[11px] font-medium uppercase tracking-[0.22em] text-[var(--af-text-tertiary)]">章节质量</p>
                <h3 className="mt-2 text-lg font-semibold text-[var(--af-text-primary)]">重点章节检查</h3>
              </div>
              <span className="rounded-full af-chip px-2.5 py-1 text-xs ">
                来源研报 · {effectiveSectionDiagnosticsSummary.sourceReportCount}
              </span>
            </div>
            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-[20px] af-state-panel-warning p-3">
                <p className="text-[11px] uppercase tracking-[0.16em] text-[var(--af-warning)]">待核验章节</p>
                <p className="mt-2 text-2xl font-semibold text-[var(--af-warning)]">{effectiveSectionDiagnosticsSummary.weakSectionCount}</p>
              </div>
              <div className="rounded-[20px] af-state-panel-danger p-3">
                <p className="text-[11px] uppercase tracking-[0.16em] text-[var(--af-danger)]">待补章节</p>
                <p className="mt-2 text-2xl font-semibold text-[var(--af-danger)]">{effectiveSectionDiagnosticsSummary.quotaRiskSectionCount}</p>
              </div>
              <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-muted)] p-3">
                <p className="text-[11px] uppercase tracking-[0.16em] text-[var(--af-text-tertiary)]">冲突提醒</p>
                <p className="mt-2 text-2xl font-semibold text-[var(--af-text-primary)]">{effectiveSectionDiagnosticsSummary.contradictionSectionCount}</p>
              </div>
            </div>
            <p className="mt-4 text-sm leading-6 text-[var(--af-text-secondary)]">
              重点章节 · {effectiveSectionDiagnosticsSummary.highlightedSections.length ? effectiveSectionDiagnosticsSummary.highlightedSections.join(" / ") : "当前筛选下没有显著章节风险。"}
            </p>
          </article>

          <article className="rounded-[26px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-5 shadow-[var(--af-shadow-soft)]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-[11px] font-medium uppercase tracking-[0.22em] text-[var(--af-text-tertiary)]">质量复核</p>
                <h3 className="mt-2 text-lg font-semibold text-[var(--af-text-primary)]">
                  {isLegacyBackfilledSnapshot ? "历史复核" : hasFrozenSnapshotMetadata ? "保存时复核" : "当前复核"}
                </h3>
              </div>
              <span className="rounded-full af-chip px-2.5 py-1 text-xs ">
                {effectiveOfflineEvaluation ? `已评估 ${effectiveOfflineEvaluation.evaluated_reports} 份` : "暂未加载"}
              </span>
            </div>
            {effectiveOfflineEvaluation?.metrics?.length ? (
              <>
                <div className="mt-4 flex flex-wrap gap-2">
                  {effectiveOfflineEvaluation.metrics.slice(0, 3).map((metric) => (
                    <span
                      key={metric.key}
                      className={`rounded-full px-2.5 py-1 text-xs font-medium ${offlineStatusTone(metric.status)}`}
                    >
                      {metric.label} {metric.percent}% · {offlineStatusLabel(metric.status)}
                    </span>
                  ))}
                </div>
                <div className="mt-4 space-y-2 text-sm leading-6 text-[var(--af-text-secondary)]">
                  {effectiveOfflineEvaluation.summary_lines.slice(0, 2).map((line) => (
                    <p key={line}>{line}</p>
                  ))}
                </div>
                {effectiveOfflineEvaluation.weakest_reports.length ? (
                  <p className="mt-4 text-sm leading-6 text-[var(--af-text-secondary)]">
                    待优化 · {effectiveOfflineEvaluation.weakest_reports.slice(0, 3).map((item) => item.report_title || item.entry_title).join(" / ")}
                  </p>
                ) : null}
                <p className="mt-3 text-xs text-[var(--af-text-tertiary)]">
                  {isLegacyBackfilledSnapshot
                    ? `展示保存时的复核结果${
                        snapshotMetadataBackfilledAtLabel ? `（${snapshotMetadataBackfilledAtLabel}）` : ""
                      }。`
                    : hasFrozenSnapshotMetadata
                      ? "展示保存时的复核结果。"
                      : "展示当前复核结果。"}
                </p>
              </>
            ) : (
              <p className="mt-4 text-sm text-[var(--af-text-tertiary)]">当前没有可展示的复核结果。</p>
            )}
          </article>
        </div>
        </details>
      </section>

      <section className="af-glass rounded-[30px] p-5">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="flex items-center gap-2 rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] px-3 py-2 shadow-[var(--af-shadow-soft)]">
            <AppIcon name="search" className="h-4 w-4 text-[var(--af-text-tertiary)]" />
            <input
              type="search"
              aria-label={t("research.compareSearch", "搜索对比对象")}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder={t("research.compareSearchPlaceholder", "搜索公司名、甲方、竞品、伙伴...")}
              className="min-w-0 flex-1 bg-transparent text-sm text-[var(--af-text-secondary)] outline-none placeholder:text-[var(--af-text-tertiary)]"
            />
          </div>
          <select aria-label={t("research.compareRoleFilter", "按角色筛选")} value={roleFilter} onChange={(event) => setRoleFilter(event.target.value as CompareRoleFilter)} className="af-input bg-[var(--af-surface-elevated)]">
            <option value="all">{t("research.compareRoleAll", "全部角色")}</option>
            <option value="甲方">甲方</option>
            <option value="中标方">中标方</option>
            <option value="竞品">竞品</option>
            <option value="伙伴">伙伴</option>
          </select>
          <select aria-label={t("research.compareRegionFilter", "按区域筛选")} value={regionFilter} onChange={(event) => setRegionFilter(event.target.value)} className="af-input bg-[var(--af-surface-elevated)]">
            <option value="">{t("research.centerRegionAll", "全部区域")}</option>
            {regionOptions.filter(Boolean).map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
          <select aria-label={t("research.compareIndustryFilter", "按行业筛选")} value={industryFilter} onChange={(event) => setIndustryFilter(event.target.value)} className="af-input bg-[var(--af-surface-elevated)]">
            <option value="">{t("research.centerIndustryAll", "全部行业")}</option>
            {industryOptions.filter(Boolean).map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </div>
        {(query || roleFilter !== "all" || regionFilter || industryFilter) && (
          <button type="button" className="af-btn af-btn-secondary mt-3 border px-3 py-2" onClick={()=>{
            setRoleFilter("all");
            setRegionFilter("");
            setIndustryFilter("");
            setQuery("");
          }}>{t("research.resetFilters", "清除当前筛选")}</button>
        )}
        {statusNotice ? (
          <p className={`mt-3 text-sm ${statusTone === "error" ? "text-[var(--af-danger)]" : "text-[var(--af-success)]"}`}>{statusNotice}</p>
        ) : null}
        {snapshotError ? (
          <p className="mt-3 text-sm text-[var(--af-danger)]">{snapshotError}</p>
        ) : null}
      </section>

      {loading ? (
        <section className="af-glass rounded-[30px] p-5 text-sm text-[var(--af-text-tertiary)]">{t("common.loading", "加载中")}</section>
      ) : null}

      {!loading && visibleRows.length === 0 ? (
        <section className="af-glass rounded-[30px] p-5 text-sm text-[var(--af-text-tertiary)]">
          {listError && !snapshotDetail ? (
            <div role="alert">
              <p>{t("research.compareRetryHelp", "未能读取研报，请检查连接或访问权限后重试。")}</p>
              <button className="af-btn af-btn-primary mt-3 px-4 py-2" type="button" onClick={() => { setLoadedQuery(null); retry(n=>n+1); }}>
                {t("common.retry", "重试")}
              </button>
            </div>
          ) : rows.length > 0
            ? t("research.compareFilteredEmpty", "没有符合筛选条件的对象，请放宽筛选条件。")
            : <div role="status">
                <p>{t("research.compareEmpty", "当前没有可用于对比的实体线索。")}</p>
              </div>}
        </section>
      ) : null}

      {!loading && visibleRows.length ? (
        <section className="space-y-3">
          {visibleRows.map((row) => (
            <article
              key={row.id}
              className="af-glass rounded-[28px] p-5 transition duration-200 hover:-translate-y-0.5 hover:shadow-[var(--af-shadow-card)]"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full af-chip af-chip-info px-2.5 py-1 text-[11px] font-semibold ">
                      {row.role}
                    </span>
                    {row.region ? <span className="rounded-full af-chip px-2.5 py-1 text-[11px] ">{row.region}</span> : null}
                    {row.industry ? <span className="rounded-full af-chip px-2.5 py-1 text-[11px] ">{row.industry}</span> : null}
                  </div>
                  <h3 className="mt-3 text-xl font-semibold tracking-[-0.03em] text-[var(--af-text-primary)]">{row.name}</h3>
                  <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--af-text-secondary)]">{row.clue}</p>
                </div>
                <Link href={`/knowledge/${row.sourceEntryId}`} className="af-btn af-btn-secondary border px-3 py-1.5 text-sm">
                  {t("research.compareOpenSource", "打开来源研报")}
                </Link>
              </div>
              <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-4">
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">{t("research.compareBudget", "预算信号")}</p>
                  <p className="mt-2 text-sm leading-6 text-[var(--af-text-secondary)]">{row.budgetSignal}</p>
                  <p className="mt-3 text-xs text-[var(--af-text-tertiary)]">
                    {t("research.compareBudgetRange", "预算区间")} · {row.budgetRange}
                  </p>
                </div>
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">{t("research.compareProject", "项目/招采")}</p>
                  <p className="mt-2 text-sm leading-6 text-[var(--af-text-secondary)]">{row.projectSignal}</p>
                </div>
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">{t("research.compareStrategy", "战略/讲话")}</p>
                  <p className="mt-2 text-sm leading-6 text-[var(--af-text-secondary)]">{row.strategySignal}</p>
                </div>
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">{t("research.compareCompetition", "竞合压力")}</p>
                  <p className="mt-2 text-sm leading-6 text-[var(--af-text-secondary)]">{row.competitionSignal}</p>
                </div>
              </div>
              <div className="mt-4 grid grid-cols-1 gap-3 xl:grid-cols-5">
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">
                    {t("research.compareDepartments", "高概率决策部门")}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {row.targetDepartments.length ? (
                      row.targetDepartments.map((item) => (
                        <span key={item} className="rounded-full af-chip px-3 py-1.5 text-xs ">
                          {item}
                        </span>
                      ))
                    ) : (
                      <span className="text-sm text-[var(--af-text-tertiary)]">{t("research.compareNoDepartments", "暂无明确部门线索")}</span>
                    )}
                  </div>
                </div>
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">
                    {t("research.compareContacts", "公开业务联系方式")}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {row.publicContacts.length ? (
                      row.publicContacts.map((item) => (
                        <span key={item} className="rounded-full af-chip px-3 py-1.5 text-xs ">
                          {item}
                        </span>
                      ))
                    ) : (
                      <span className="text-sm text-[var(--af-text-tertiary)]">{t("research.compareNoContacts", "暂无公开联系方式")}</span>
                    )}
                  </div>
                  {row.candidateProfileCompanies.length || row.candidateProfileHitCount > 0 ? (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {row.candidateProfileCompanies.length ? (
                        <span className="rounded-full af-chip af-chip-info px-3 py-1.5 text-xs ">
                          建议核验公司 {row.candidateProfileCompanies.length}
                        </span>
                      ) : null}
                      {row.candidateProfileHitCount > 0 ? (
                        <span className="rounded-full af-chip af-chip-info px-3 py-1.5 text-xs ">
                          公开来源 {row.candidateProfileHitCount}
                        </span>
                      ) : null}
                      {row.candidateProfileOfficialHitCount > 0 ? (
                        <span className="rounded-full af-chip af-chip-info px-3 py-1.5 text-xs ">
                          其中官方源 {row.candidateProfileOfficialHitCount}
                        </span>
                      ) : null}
                      {row.candidateProfileCompanies.map((item) => (
                        <span key={`candidate-${row.id}-${item}`} className="rounded-full af-chip af-chip-info px-3 py-1.5 text-xs ">
                          候选公司 · {item}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">
                    {t("research.compareCompetitorSet", "竞品公司")}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {row.competitorHighlights.length ? (
                      row.competitorHighlights.map((item) => (
                        <span key={item} className="rounded-full af-chip px-3 py-1.5 text-xs ">
                          {item}
                        </span>
                      ))
                    ) : (
                      <span className="text-sm text-[var(--af-text-tertiary)]">{t("research.compareNoCompetitors", "暂无明确竞品线索")}</span>
                    )}
                  </div>
                </div>
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">
                    {t("research.comparePartnerSet", "生态伙伴")}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {row.partnerHighlights.length ? (
                      row.partnerHighlights.map((item) => (
                        <span key={item} className="rounded-full af-chip px-3 py-1.5 text-xs ">
                          {item}
                        </span>
                      ))
                    ) : (
                      <span className="text-sm text-[var(--af-text-tertiary)]">{t("research.compareNoPartners", "暂无明确伙伴线索")}</span>
                    )}
                  </div>
                </div>
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">
                    {t("research.compareBenchmarks", "标杆案例")}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {row.benchmarkCases.length ? (
                      row.benchmarkCases.map((item) => (
                        <span key={item} className="rounded-full af-chip px-3 py-1.5 text-xs ">
                          {item}
                        </span>
                      ))
                    ) : (
                      <span className="text-sm text-[var(--af-text-tertiary)]">{t("research.compareNoBenchmarks", "暂无明确标杆案例")}</span>
                    )}
                  </div>
                </div>
              </div>
              <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1fr),minmax(0,1.1fr)]">
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">
                    {t("research.compareBenchmarks", "标杆案例证据摘要")}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {row.benchmarkCases.length ? (
                      row.benchmarkCases.map((item) => (
                        <span key={item} className="rounded-full af-chip px-3 py-1.5 text-xs ">
                          {item}
                        </span>
                      ))
                    ) : (
                      <span className="text-sm text-[var(--af-text-tertiary)]">{t("research.compareNoBenchmarks", "暂无明确标杆案例")}</span>
                    )}
                  </div>
                </div>
                <div className="rounded-[20px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] p-4">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-[var(--af-text-tertiary)]">
                    {t("research.compareEvidence", "依据链接")}
                  </p>
                  <div className="mt-3 space-y-2">
                    {row.evidenceLinks.length ? (
                      row.evidenceLinks.map((item) => (
                        <div
                          key={item.url}
                          className="rounded-[16px] border border-[var(--af-border-subtle)] bg-[var(--af-surface-elevated)] px-3 py-2 text-sm text-[var(--af-text-secondary)] transition hover:bg-[var(--af-surface-hover)]"
                        >
                          <div className="flex items-start justify-between gap-3">
                            <div className="min-w-0">
                              <a
                                href={normalizeExternalUrl(item.url)}
                                target="_blank"
                                rel="noreferrer"
                                className="line-clamp-1 block underline-offset-4 hover:text-[var(--af-info)] hover:underline"
                              >
                                {item.title}
                              </a>
                              <div className="mt-1 flex flex-wrap gap-2">
                                <span className="rounded-full af-chip af-chip-info px-2 py-0.5 text-[10px] font-medium ">
                                  {sourceTierLabel(item.sourceTier, t)}
                                </span>
                                {item.sourceLabel ? (
                                  <span className="rounded-full af-chip px-2 py-0.5 text-[10px] ">
                                    {item.sourceLabel}
                                  </span>
                                ) : null}
                                {row.candidateProfileSourceLabels.map((label) => (
                                  <span key={`${item.url}-${label}`} className="rounded-full af-chip af-chip-info px-2 py-0.5 text-[10px] ">
                                    {label}
                                  </span>
                                ))}
                              </div>
                            </div>
                            <AppIcon name="external" className="mt-0.5 h-4 w-4 shrink-0 text-[var(--af-text-tertiary)]" />
                          </div>
                          <ExternalLinkActions url={item.url} className="mt-2" openLabel={t("research.openEvidenceLink", "网页打开")} />
                        </div>
                      ))
                    ) : (
                      <span className="text-sm text-[var(--af-text-tertiary)]">{t("research.compareNoEvidence", "暂无可直接打开的依据链接")}</span>
                    )}
                  </div>
                </div>
              </div>
              <div className="mt-4 flex flex-wrap gap-3 text-xs text-[var(--af-text-tertiary)]">
                <span>{t("research.compareKeyword", "关键词")} · {row.keyword || "—"}</span>
                <span>{t("research.compareSourceCount", "来源数")} · {row.sourceCount || 0}</span>
                <span>{t("research.compareUpdated", "更新")} · {new Date(row.updatedAt).toLocaleDateString()}</span>
              </div>
            </article>
          ))}
        </section>
      ) : null}
    </div>
  );
}
