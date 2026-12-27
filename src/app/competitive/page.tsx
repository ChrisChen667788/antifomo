import { CompetitiveIntelligenceWorkspace } from "@/components/competitive-intelligence/competitive-intelligence-workspace";
import { PageShell } from "@/components/layout/page-shell";

export default function CompetitiveIntelligencePage() {
  return (
    <PageShell
      title="竞品策略"
      description="核对竞品声明、来源时效与验证记录，评估下一步产品决策。"
    >
      <CompetitiveIntelligenceWorkspace />
    </PageShell>
  );
}
