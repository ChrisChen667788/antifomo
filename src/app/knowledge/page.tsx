import { AppIcon } from "@/components/ui/app-icon";
import { PageShell } from "@/components/layout/page-shell";
import { KnowledgeCommercialHub } from "@/components/knowledge/knowledge-commercial-hub";
import { KnowledgeList } from "@/components/knowledge/knowledge-list";
import { getKnowledgeDashboard, listKnowledgeAccounts, listKnowledgeEntries, listKnowledgeOpportunities } from "@/lib/api";

async function loadKnowledgeEntries() {
  try {
    const response = await listKnowledgeEntries(30);
    return response.items;
  } catch {
    return null;
  }
}

async function loadCommercialData() {
  try {
    const [dashboard, accounts, opportunities] = await Promise.all([
      getKnowledgeDashboard(),
      listKnowledgeAccounts(6),
      listKnowledgeOpportunities(6),
    ]);
    return {
      dashboard,
      accounts: accounts.items,
      opportunities: opportunities.items,
    };
  } catch {
    return null;
  }
}

export default async function KnowledgePage() {
  const [items, commercial] = await Promise.all([loadKnowledgeEntries(), loadCommercialData()]);
  const unavailable = [!items && "知识卡片", !commercial && "账户和商机"].filter(Boolean).join("、");

  return (
    <PageShell
      title="知识库列表"
      description="查看已沉淀的知识卡片，并回到原始内容继续延展。"
      titleKey="page.knowledge.title"
      descriptionKey="page.knowledge.description"
    >
      <div className="space-y-5">
        {unavailable && (
          <section role="alert" className="af-glass flex flex-wrap items-center justify-between gap-4 p-5">
            <div className="flex items-start gap-3">
              <AppIcon name="warning" width={20} className="mt-0.5 shrink-0 text-[var(--af-warning)]" />
              <div>
                <h2 className="font-semibold">暂时无法读取{unavailable}</h2>
                <p className="mt-1 text-sm text-[var(--af-text-secondary)]">请检查网络连接和工作区权限，再重新加载。</p>
              </div>
            </div>
            <form action="/knowledge" method="get">
              <button className="af-btn af-btn-secondary" type="submit">
                <AppIcon name="refresh" width={16} /> 重新加载
              </button>
            </form>
          </section>
        )}
        {commercial && <KnowledgeCommercialHub {...commercial} />}
        {items && <KnowledgeList items={items} />}
      </div>
    </PageShell>
  );
}
