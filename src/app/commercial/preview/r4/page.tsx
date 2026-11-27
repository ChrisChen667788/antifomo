import type { Metadata } from "next";
import { R4Preview } from "@/components/commercial/r4/r4-preview";

export const metadata: Metadata = {
  title: "Anti-FOMO · 商业工作台示例",
  description: "保留旧版商业赋能能力的交互设计原型，全部为合成资料。",
  robots: { index: false, follow: false },
};

export default function Page() { return <R4Preview />; }
