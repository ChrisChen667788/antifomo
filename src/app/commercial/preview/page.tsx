import type { Metadata } from "next";
import { CommercialPreview } from "@/components/commercial/commercial-preview";

export const metadata: Metadata = {
  title: "Anti-FOMO · R3 交互预览",
  description: "使用合成资料的商业工作台交互预览，不连接真实客户、来源或记忆服务。",
  robots: { index: false, follow: false },
};

export default function CommercialPreviewPage() {
  return <CommercialPreview />;
}
