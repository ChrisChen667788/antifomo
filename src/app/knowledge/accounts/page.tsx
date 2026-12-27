import Link from "next/link";
import { PageShell } from "@/components/layout/page-shell";
import { KnowledgeCommercialHub } from "@/components/knowledge/knowledge-commercial-hub";
import { getKnowledgeDashboard, listKnowledgeAccounts, listKnowledgeOpportunities } from "@/lib/api";

async function loadAccountWorkspace() {
  try {
    const [dashboard, accounts, opportunities] = await Promise.all([
      getKnowledgeDashboard(),
      listKnowledgeAccounts(24),
      listKnowledgeOpportunities(16),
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

export default async function KnowledgeAccountsPage() {
  const data = await loadAccountWorkspace();
  return (
    <PageShell
      title="账户情报"
      description="查看客户、机会和下一步动作。"
    >
      {!data ? (
        <section className="af-glass p-5" role="alert">
          <h2 className="font-semibold">暂时无法读取账户情报</h2>
          <p className="my-3 text-sm">请检查经典工作区的连接与访问权限。数据恢复后再判断账户数量。</p>
          <div className="flex flex-wrap gap-2">
            <form action="/knowledge/accounts" method="get">
              <button className="af-btn af-btn-primary px-4 py-2" type="submit">重试</button>
            </form>
            <Link href="/knowledge" className="af-btn af-btn-secondary border px-4 py-2">返回知识库</Link>
          </div>
        </section>
      ) : <KnowledgeCommercialHub
        dashboard={data.dashboard}
        accounts={data.accounts}
        opportunities={data.opportunities}
        expanded
      />}
    </PageShell>
  );
}
