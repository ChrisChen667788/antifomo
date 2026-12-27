import { DecisionStudioWorkspace } from "@/components/decision-studio/decision-studio-workspace";
import { PageShell } from "@/components/layout/page-shell";


export default function StudioPage() {
  return (
    <PageShell
      title="Decision Studio"
      description="整理项目资料，核对每条结论的来源，再生成交付文档。"
    >
      <DecisionStudioWorkspace />
    </PageShell>
  );
}
